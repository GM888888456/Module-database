import asyncio
import json
from collections.abc import Awaitable, Callable
from datetime import datetime
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from amo_data.config import get_settings
from amo_data.db import database


class LeaseLostError(RuntimeError):
    pass


class PermanentJobError(RuntimeError):
    pass


class IdempotencyConflictError(RuntimeError):
    pass


@dataclass(frozen=True)
class ClaimedJob:
    id: UUID
    job_type: str
    payload: dict[str, Any]
    attempts: int
    max_attempts: int
    lease_owner: str


async def enqueue_job(
    conn,
    *,
    job_type: str,
    payload: dict[str, Any],
    idempotency_key: str | None,
    priority: int = 50,
    max_attempts: int = 5,
    available_at: datetime | None = None,
    created_by: UUID | None = None,
) -> UUID:
    row = await conn.fetchrow(
        """
        INSERT INTO async_jobs(
            job_type, payload, idempotency_key, priority, max_attempts,
            available_at, created_by
        ) VALUES ($1,$2::jsonb,$3,$4,$5,coalesce($6,now()),$7)
        ON CONFLICT (idempotency_key) DO NOTHING
        RETURNING id
        """,
        job_type, json.dumps(payload), idempotency_key, priority, max_attempts,
        available_at, created_by,
    )
    if row:
        return row["id"]
    if idempotency_key is None:
        raise RuntimeError("job insert returned no row without an idempotency key")
    existing = await conn.fetchrow(
        "SELECT id, job_type, payload FROM async_jobs WHERE idempotency_key = $1",
        idempotency_key,
    )
    if existing is None:
        raise RuntimeError("idempotent job disappeared during enqueue")
    existing_payload = existing["payload"]
    if isinstance(existing_payload, str):
        existing_payload = json.loads(existing_payload)
    if existing["job_type"] != job_type or existing_payload != payload:
        raise IdempotencyConflictError("idempotency key was reused with a different job payload")
    return existing["id"]


async def claim_next_job(worker_id: str, allowed_job_types: list[str] | None = None) -> ClaimedJob | None:
    settings = get_settings()
    async with database.connection() as conn:
        async with conn.transaction():
            candidate = await conn.fetchrow(
                """
                SELECT id, status, attempts
                FROM async_jobs
                WHERE (
                    (status IN ('QUEUED','RETRY_WAIT') AND available_at <= now())
                    OR (status = 'RUNNING' AND lease_until < now())
                )
                  AND ($1::text[] IS NULL OR job_type = ANY($1::text[]))
                ORDER BY priority DESC, available_at ASC, created_at ASC
                FOR UPDATE SKIP LOCKED
                LIMIT 1
                """,
                allowed_job_types,
            )
            if candidate is None:
                return None

            if candidate["status"] == "RUNNING":
                await conn.execute(
                    """
                    UPDATE async_job_attempts
                    SET outcome = 'LEASE_EXPIRED', finished_at = now(),
                        error_code = 'lease_expired',
                        error_summary = 'Worker lease expired before completion'
                    WHERE job_id = $1 AND attempt_number = $2 AND outcome IS NULL
                    """,
                    candidate["id"], candidate["attempts"],
                )

            row = await conn.fetchrow(
                """
                UPDATE async_jobs
                SET status = 'RUNNING',
                    attempts = attempts + 1,
                    lease_owner = $2,
                    lease_until = now() + ($3::double precision * interval '1 second'),
                    started_at = coalesce(started_at, now()),
                    updated_at = now()
                WHERE id = $1
                RETURNING id, job_type, payload, attempts, max_attempts
                """,
                candidate["id"], worker_id, settings.job_lease_seconds,
            )
            await conn.execute(
                """
                INSERT INTO async_job_attempts(job_id, attempt_number, worker_id)
                VALUES ($1,$2,$3)
                """,
                row["id"], row["attempts"], worker_id,
            )
            payload = row["payload"]
            if isinstance(payload, str):
                payload = json.loads(payload)
            return ClaimedJob(
                id=row["id"],
                job_type=row["job_type"],
                payload=payload,
                attempts=row["attempts"],
                max_attempts=row["max_attempts"],
                lease_owner=worker_id,
            )


async def heartbeat_job(job: ClaimedJob) -> None:
    settings = get_settings()
    async with database.connection() as conn:
        result = await conn.execute(
            """
            UPDATE async_jobs
            SET lease_until = now() + ($3::double precision * interval '1 second'),
                updated_at = now()
            WHERE id = $1 AND lease_owner = $2 AND status = 'RUNNING'
            """,
            job.id, job.lease_owner, settings.job_lease_seconds,
        )
    if result.endswith(" 0"):
        raise LeaseLostError(str(job.id))


async def complete_job(job: ClaimedJob, result_ref: str | None = None) -> None:
    async with database.connection() as conn:
        async with conn.transaction():
            row = await conn.fetchrow(
                """
                UPDATE async_jobs
                SET status = 'SUCCEEDED', result_ref = $3, lease_owner = NULL,
                    lease_until = NULL, finished_at = now(), updated_at = now()
                WHERE id = $1 AND lease_owner = $2 AND status = 'RUNNING'
                RETURNING id
                """,
                job.id, job.lease_owner, result_ref,
            )
            if row is None:
                raise LeaseLostError(str(job.id))
            await conn.execute(
                """
                UPDATE async_job_attempts
                SET outcome = 'SUCCEEDED', finished_at = now()
                WHERE job_id = $1 AND attempt_number = $2
                """,
                job.id, job.attempts,
            )
            if job.job_type == "SCHEDULE_TRIGGER":
                await conn.execute(
                    "UPDATE schedule_executions SET status = 'COMPLETED' WHERE job_id = $1",
                    job.id,
                )
            await conn.execute(
                """
                INSERT INTO outbox_events(event_type, aggregate_type, aggregate_id, payload)
                VALUES ('JOB_SUCCEEDED','ASYNC_JOB',$1,$2::jsonb)
                """,
                str(job.id),
                json.dumps({
                    "job_type": job.job_type,
                    "job_payload": job.payload,
                    "result_ref": result_ref,
                }),
            )


async def fail_job(job: ClaimedJob, error: Exception) -> None:
    permanent = isinstance(error, PermanentJobError)
    retryable = not permanent and job.attempts < job.max_attempts
    delay_seconds = min(3600, 2 ** min(job.attempts, 10))
    async with database.connection() as conn:
        async with conn.transaction():
            row = await conn.fetchrow(
                """
                UPDATE async_jobs
                SET status = $3,
                    available_at = CASE WHEN $3 = 'RETRY_WAIT'
                        THEN now() + ($4::double precision * interval '1 second')
                        ELSE available_at END,
                    lease_owner = NULL, lease_until = NULL,
                    last_error_code = $5, last_error = $6,
                    finished_at = CASE WHEN $3 = 'DEAD_LETTER' THEN now() ELSE NULL END,
                    updated_at = now()
                WHERE id = $1 AND lease_owner = $2 AND status = 'RUNNING'
                RETURNING id
                """,
                job.id, job.lease_owner,
                "RETRY_WAIT" if retryable else "DEAD_LETTER",
                delay_seconds,
                type(error).__name__[:80],
                str(error)[:2000],
            )
            if row is None:
                raise LeaseLostError(str(job.id))
            await conn.execute(
                """
                UPDATE async_job_attempts
                SET outcome = $3, finished_at = now(),
                    error_code = $4, error_summary = $5
                WHERE job_id = $1 AND attempt_number = $2
                """,
                job.id, job.attempts,
                "RETRY" if retryable else "FAILED",
                type(error).__name__[:80],
                str(error)[:2000],
            )
            if not retryable:
                if job.job_type == "SCHEDULE_TRIGGER":
                    await conn.execute(
                        "UPDATE schedule_executions SET status = 'FAILED' WHERE job_id = $1",
                        job.id,
                    )
                await conn.execute(
                    """
                    INSERT INTO outbox_events(event_type, aggregate_type, aggregate_id, payload)
                    VALUES ('JOB_DEAD_LETTER','ASYNC_JOB',$1,$2::jsonb)
                    """,
                    str(job.id),
                    json.dumps({
                        "job_type": job.job_type,
                        "job_payload": job.payload,
                        "error": str(error)[:1000],
                    }),
                )


JobHandler = Callable[[dict[str, Any]], Awaitable[str | None]]


async def _heartbeat_loop(job: ClaimedJob, stop: asyncio.Event) -> None:
    lease_seconds = get_settings().job_lease_seconds
    interval = max(1.0, lease_seconds / 3)
    while not stop.is_set():
        try:
            await asyncio.wait_for(stop.wait(), timeout=interval)
        except TimeoutError:
            await heartbeat_job(job)


async def _run_handler_with_lease(job: ClaimedJob, handler: JobHandler) -> str | None:
    stop = asyncio.Event()
    heartbeat = asyncio.create_task(_heartbeat_loop(job, stop))
    execution = asyncio.create_task(handler(job.payload))
    try:
        done, _ = await asyncio.wait(
            {heartbeat, execution},
            return_when=asyncio.FIRST_COMPLETED,
        )
        if heartbeat in done:
            error = heartbeat.exception()
            if error is not None:
                execution.cancel()
                await asyncio.gather(execution, return_exceptions=True)
                raise error
        result_ref = await execution
        stop.set()
        await heartbeat
        return result_ref
    finally:
        stop.set()
        if not heartbeat.done():
            heartbeat.cancel()
        await asyncio.gather(heartbeat, return_exceptions=True)


async def run_worker(worker_id: str, handlers: dict[str, JobHandler]) -> None:
    settings = get_settings()
    while True:
        job = await claim_next_job(worker_id)
        if job is None:
            await asyncio.sleep(settings.job_poll_seconds)
            continue

        handler = handlers.get(job.job_type)
        try:
            if handler is None:
                raise PermanentJobError(f"no handler registered for {job.job_type}")
            result_ref = await _run_handler_with_lease(job, handler)
            await complete_job(job, result_ref)
        except LeaseLostError:
            continue
        except Exception as error:
            await fail_job(job, error)
