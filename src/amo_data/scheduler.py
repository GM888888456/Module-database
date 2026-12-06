import asyncio
import json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dateutil.rrule import rrulestr

from amo_data import memory_observability
from amo_data.config import get_settings
from amo_data.db import database
from amo_data.jobs import enqueue_job
from amo_data.memory_instrumentation import (
    maybe_persist_snapshot,
    record_scheduler_boot,
    refresh_pipeline_metrics,
)


def _parse_datetime(value: str, zone: ZoneInfo) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=zone)
    return parsed.astimezone(zone)


def next_schedule_time(
    recurrence: dict,
    timezone_name: str,
    *,
    now: datetime | None = None,
    exceptions: list[str] | None = None,
) -> datetime | None:
    try:
        zone = ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError as error:
        raise ValueError(f"unknown timezone: {timezone_name}") from error

    now_local = (now or datetime.now(timezone.utc)).astimezone(zone)
    excluded = set(exceptions or [])
    kind = recurrence.get("kind")

    if kind == "once":
        value = recurrence.get("run_at")
        if not value:
            raise ValueError("once recurrence requires run_at")
        candidate = _parse_datetime(value, zone)
        if candidate.isoformat() in excluded or candidate.date().isoformat() in excluded:
            return None
        return candidate.astimezone(timezone.utc)

    if kind != "rrule":
        raise ValueError("recurrence kind must be once or rrule")

    rule_text = recurrence.get("rule")
    dtstart_text = recurrence.get("dtstart")
    if not rule_text or not dtstart_text:
        raise ValueError("rrule recurrence requires rule and dtstart")

    dtstart = _parse_datetime(dtstart_text, zone)
    rule = rrulestr(rule_text, dtstart=dtstart)
    candidate = rule.after(now_local, inc=True)

    while candidate is not None:
        if candidate.isoformat() not in excluded and candidate.date().isoformat() not in excluded:
            return candidate.astimezone(timezone.utc)
        candidate = rule.after(candidate, inc=False)

    return None


def _json_value(value):
    if isinstance(value, str):
        return json.loads(value)
    return value


async def enqueue_due_schedules(batch_size: int = 50) -> int:
    queued = 0
    now = datetime.now(timezone.utc)

    async with database.connection() as conn:
        async with conn.transaction():
            rows = await conn.fetch(
                """
                SELECT s.id, s.owner_entity_id, s.recurrence, s.timezone, s.next_run_at,
                       s.exceptions, s.payload, s.priority, s.created_by, s.effective_to
                FROM schedules s
                LEFT JOIN LATERAL (
                    SELECT new_status
                    FROM record_verification_events e
                    WHERE e.source_type = 'SCHEDULE' AND e.source_id = s.id
                    ORDER BY e.occurred_at DESC
                    LIMIT 1
                ) v ON true
                WHERE s.enabled = true
                  AND coalesce(v.new_status, s.verification)
                      IN ('OBSERVED','CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN')
                  AND s.next_run_at IS NOT NULL
                  AND s.next_run_at <= now()
                  AND (s.effective_from IS NULL OR s.effective_from <= now())
                  AND (s.effective_to IS NULL OR s.effective_to >= now())
                ORDER BY s.next_run_at ASC, s.priority DESC
                FOR UPDATE OF s SKIP LOCKED
                LIMIT $1
                """,
                batch_size,
            )

            for row in rows:
                recurrence = _json_value(row["recurrence"])
                exceptions = _json_value(row["exceptions"]) or []
                action = _json_value(row["payload"]) or {}
                job_type = action.get("job_type", "SCHEDULE_TRIGGER")
                scheduled_for = row["next_run_at"]
                idempotency_key = f"schedule:{row['id']}:{scheduled_for.isoformat()}"
                job_payload = {
                    "schedule_id": str(row["id"]),
                    "owner_entity_id": str(row["owner_entity_id"]) if row["owner_entity_id"] else None,
                    "scheduled_for": scheduled_for.isoformat(),
                    "action": action,
                }
                job_id = await enqueue_job(
                    conn,
                    job_type=job_type,
                    payload=job_payload,
                    idempotency_key=idempotency_key,
                    priority=row["priority"],
                    created_by=row["created_by"],
                )
                await conn.execute(
                    """
                    INSERT INTO schedule_executions(schedule_id, scheduled_for, job_id, status)
                    VALUES ($1,$2,$3,'ENQUEUED')
                    ON CONFLICT (schedule_id, scheduled_for) DO NOTHING
                    """,
                    row["id"], scheduled_for, job_id,
                )

                if recurrence.get("kind") == "once":
                    next_run = None
                    enabled = False
                else:
                    misfire_policy = recurrence.get("misfire_policy", "SKIP")
                    anchor = (
                        scheduled_for + timedelta(microseconds=1)
                        if misfire_policy == "CATCH_UP"
                        else now + timedelta(microseconds=1)
                    )
                    next_run = next_schedule_time(
                        recurrence,
                        row["timezone"],
                        now=anchor,
                        exceptions=exceptions,
                    )
                    if row["effective_to"] and next_run and next_run > row["effective_to"]:
                        next_run = None
                    enabled = next_run is not None

                await conn.execute(
                    """
                    UPDATE schedules
                    SET next_run_at = $2, enabled = $3, updated_at = now()
                    WHERE id = $1
                    """,
                    row["id"], next_run, enabled,
                )
                await conn.execute(
                    """
                    INSERT INTO audit_events
                        (principal_id, action, resource_type, resource_id, outcome, metadata)
                    VALUES ($1,'SCHEDULE_ENQUEUE','SCHEDULE',$2,'ALLOW',$3::jsonb)
                    """,
                    row["created_by"],
                    str(row["id"]),
                    json.dumps({
                        "schedule_id": str(row["id"]),
                        "job_id": str(job_id),
                        "scheduled_for": scheduled_for.isoformat(),
                    }),
                )
                queued += 1

    return queued


async def run_scheduler() -> None:
    """调度主循环（Agent 7 接入 observability，§6）。

    - 每轮打心跳 + 记录 enqueue 延迟/成功失败结局；
    - 每轮只读刷新管线指标（队列深度/死信/失败率/索引新鲜度/召回延迟），
      并按最小间隔把快照持久化到 audit_events；
    - 单轮异常不再击穿进程（原行为：异常上抛→容器重启→内存指标全丢）；
      改为记录失败结局后下一轮重试，health() 可持续反映故障。
    """
    settings = get_settings()
    record_scheduler_boot()
    while True:
        memory_observability.heartbeat()
        try:
            try:
                with memory_observability.observe("scheduler.enqueue_due_schedules"):
                    await enqueue_due_schedules()
            except Exception:
                # observe 已记录失败结局；调度循环存活，下一轮重试。
                pass
            # 观测刷新必须在每轮执行（包括 enqueue 失败轮）：finally 保证
            # 故障期间指标/审计持久化仍然工作，health 才能反映故障。
            try:
                async with database.connection() as conn:
                    await refresh_pipeline_metrics(conn)
                    await maybe_persist_snapshot(conn)
            except Exception:
                # 观测刷新失败不得影响调度主循环。
                memory_observability.record_metric(
                    "scheduler.observability_refresh_errors", kind="counter"
                )
        finally:
            await asyncio.sleep(settings.scheduler_poll_seconds)
