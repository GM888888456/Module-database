import json
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException

from amo_data.auth import Principal, require_scope
from amo_data.config import get_settings
from amo_data.db import database
from amo_data.jobs import (
    ClaimedJob,
    IdempotencyConflictError,
    LeaseLostError,
    PermanentJobError,
    claim_next_job,
    complete_job,
    enqueue_job,
    fail_job,
    heartbeat_job,
)
from amo_data.schemas import (
    ClaimedJobResponse,
    JobCompleteRequest,
    JobCreatedResponse,
    JobEnqueueRequest,
    JobFailureRequest,
    JobLeaseRequest,
)

router = APIRouter(prefix="/v1/jobs", tags=["async-jobs"])


def _require_job_type_scope(principal: Principal, action: str, job_type: str) -> None:
    if "admin:*" in principal.scopes or f"data:jobs:{action}:all" in principal.scopes:
        return
    required = f"data:jobs:{action}:{job_type}"
    if required not in principal.scopes:
        raise HTTPException(status_code=403, detail="job_type_scope_required")


def _decode_payload(value):
    return json.loads(value) if isinstance(value, str) else value


async def _leased_job(job_id: UUID, principal: Principal, lease_owner: str) -> ClaimedJob:
    if not lease_owner.startswith(f"{principal.code}:"):
        raise HTTPException(status_code=403, detail="lease_token_principal_mismatch")
    async with database.connection() as conn:
        row = await conn.fetchrow(
            """
            SELECT id, job_type, payload, attempts, max_attempts, lease_owner
            FROM async_jobs
            WHERE id = $1 AND status = 'RUNNING' AND lease_owner = $2
            """,
            job_id, lease_owner,
        )
    if row is None:
        raise HTTPException(status_code=409, detail="job_lease_not_owned")
    _require_job_type_scope(principal, "claim", row["job_type"])
    return ClaimedJob(
        id=row["id"],
        job_type=row["job_type"],
        payload=_decode_payload(row["payload"]),
        attempts=row["attempts"],
        max_attempts=row["max_attempts"],
        lease_owner=lease_owner,
    )


@router.post("", response_model=JobCreatedResponse)
async def create_job(
    request: JobEnqueueRequest,
    principal: Annotated[Principal, Depends(require_scope("data:jobs:enqueue"))],
) -> JobCreatedResponse:
    _require_job_type_scope(principal, "enqueue", request.job_type)
    key = f"{principal.code}:{request.idempotency_key}" if request.idempotency_key else None

    async with database.connection() as conn:
        async with conn.transaction():
            try:
                job_id = await enqueue_job(
                    conn,
                    job_type=request.job_type,
                    payload=request.payload,
                    idempotency_key=key,
                    priority=request.priority,
                    max_attempts=request.max_attempts,
                    available_at=request.available_at,
                    created_by=principal.id,
                )
            except IdempotencyConflictError as error:
                raise HTTPException(status_code=409, detail="idempotency_key_payload_conflict") from error
            row = await conn.fetchrow("SELECT status FROM async_jobs WHERE id = $1", job_id)
            await conn.execute(
                """
                INSERT INTO audit_events
                    (principal_id, action, resource_type, resource_id, outcome, metadata)
                VALUES ($1,'ENQUEUE','ASYNC_JOB',$2,'ALLOW',$3::jsonb)
                """,
                principal.id, str(job_id),
                json.dumps({"job_type": request.job_type}),
            )

    return JobCreatedResponse(id=job_id, status=row["status"])


@router.post("/claim", response_model=ClaimedJobResponse | None)
async def claim_job(
    principal: Annotated[Principal, Depends(require_scope("data:jobs:claim"))],
) -> ClaimedJobResponse | None:
    if "admin:*" in principal.scopes or "data:jobs:claim:all" in principal.scopes:
        allowed_types = None
    else:
        allowed_types = sorted(
            scope.removeprefix("data:jobs:claim:")
            for scope in principal.scopes
            if scope.startswith("data:jobs:claim:")
        )
        if not allowed_types:
            raise HTTPException(status_code=403, detail="job_claim_type_scope_required")

    lease_owner = f"{principal.code}:{uuid4()}"
    job = await claim_next_job(lease_owner, allowed_types)
    if job is None:
        return None

    async with database.connection() as conn:
        await conn.execute(
            """
            INSERT INTO audit_events
                (principal_id, action, resource_type, resource_id, outcome, metadata)
            VALUES ($1,'CLAIM','ASYNC_JOB',$2,'ALLOW',$3::jsonb)
            """,
            principal.id, str(job.id),
            json.dumps({"job_type": job.job_type, "attempt": job.attempts}),
        )

    return ClaimedJobResponse(
        id=job.id,
        job_type=job.job_type,
        payload=job.payload,
        attempts=job.attempts,
        max_attempts=job.max_attempts,
        lease_owner=job.lease_owner,
        lease_seconds=get_settings().job_lease_seconds,
    )


@router.post("/{job_id}/heartbeat")
async def renew_job_lease(
    job_id: UUID,
    request: JobLeaseRequest,
    principal: Annotated[Principal, Depends(require_scope("data:jobs:claim"))],
) -> dict[str, str]:
    job = await _leased_job(job_id, principal, request.lease_owner)
    try:
        await heartbeat_job(job)
    except LeaseLostError as error:
        raise HTTPException(status_code=409, detail="job_lease_lost") from error
    async with database.connection() as conn:
        await conn.execute(
            """
            INSERT INTO audit_events(principal_id, action, resource_type, resource_id, outcome)
            VALUES ($1,'HEARTBEAT','ASYNC_JOB',$2,'ALLOW')
            """,
            principal.id, str(job_id),
        )
    return {"status": "lease_renewed"}


@router.post("/{job_id}/complete")
async def finish_job(
    job_id: UUID,
    request: JobCompleteRequest,
    principal: Annotated[Principal, Depends(require_scope("data:jobs:claim"))],
) -> dict[str, str]:
    job = await _leased_job(job_id, principal, request.lease_owner)
    try:
        await complete_job(job, request.result_ref)
    except LeaseLostError as error:
        raise HTTPException(status_code=409, detail="job_lease_lost") from error
    async with database.connection() as conn:
        await conn.execute(
            """
            INSERT INTO audit_events(principal_id, action, resource_type, resource_id, outcome)
            VALUES ($1,'COMPLETE','ASYNC_JOB',$2,'ALLOW')
            """,
            principal.id, str(job_id),
        )
    return {"status": "succeeded"}


@router.post("/{job_id}/fail")
async def reject_job(
    job_id: UUID,
    request: JobFailureRequest,
    principal: Annotated[Principal, Depends(require_scope("data:jobs:claim"))],
) -> dict[str, str]:
    job = await _leased_job(job_id, principal, request.lease_owner)
    error_message = f"{request.error_code}: {request.error_summary}"
    error = PermanentJobError(error_message) if request.permanent else RuntimeError(error_message)
    try:
        await fail_job(job, error)
    except LeaseLostError as lease_error:
        raise HTTPException(status_code=409, detail="job_lease_lost") from lease_error
    async with database.connection() as conn:
        await conn.execute(
            """
            INSERT INTO audit_events
                (principal_id, action, resource_type, resource_id, outcome, metadata)
            VALUES ($1,'FAIL','ASYNC_JOB',$2,'ALLOW',$3::jsonb)
            """,
            principal.id, str(job_id),
            json.dumps({"error_code": request.error_code, "permanent": request.permanent}),
        )
    return {"status": "dead_letter" if request.permanent or job.attempts >= job.max_attempts else "retry_wait"}
