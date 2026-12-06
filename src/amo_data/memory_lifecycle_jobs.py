"""Scheduler wiring for the memory lifecycle loops (spec §2.3/§2.4/§6).

Bridges :mod:`amo_data.memory_lifecycle` (pure logic + interim store) to the
platform job machinery (:mod:`amo_data.jobs`) and the periodic scheduler
(``schedules`` table), so ``consolidate``/``maintain`` run as real periodic
job types instead of dormant interfaces:

- ``MEMORY_CONSOLIDATION`` / ``MEMORY_MAINTENANCE`` handlers are dispatched by
  :func:`run_lifecycle_worker`, which claims with
  ``allowed_job_types=LIFECYCLE_JOB_TYPES`` — the shared queue's other job
  types (e.g. ``SCHEDULE_TRIGGER``) are never dead-lettered by this worker.
  Lease heartbeat/retry/backoff/dead-letter come from ``jobs.py`` unchanged.
- G1 dedicated store: :func:`consolidate_into_summary_table` writes summaries
  to ``memory_consolidated_summaries`` (055) with the SourcePointer chain in
  both ``source_pointers`` jsonb and normalized ``memory_consolidation_sources``
  rows; originals are read-only. :func:`trace_consolidated_summary` traces a
  summary back to its originals from the new tables.
- L5 self knowledge: :func:`record_self_knowledge` / :func:`retire_self_knowledge`
  / :func:`list_active_self_knowledge` over ``self_knowledge_entries``
  (supersede-only, never hard-deleted by workers).
- Restart recovery (§6): :func:`recover_stale_lifecycle_jobs` audits RUNNING
  lifecycle jobs whose lease expired; ``claim_next_job`` re-claims them
  automatically (marking the attempt ``LEASE_EXPIRED``), so recovery is
  audit + automatic requeue, no state is lost.
- Periodic tasks: :func:`seed_lifecycle_schedules` idempotently seeds the
  consolidation (15 min, §7 P95), maintenance (6 h) and event-drain (1 min,
  §7 correction P95 ≤ 60s) schedules; the existing ``enqueue_due_schedules``
  loop turns them into jobs.
- Event drain (§2.1/§2.2): ``MEMORY_EVENT_DRAIN`` runs
  :func:`drain_memory_events` — claim→extract→policy gate→write
  ``memory_items`` (source_type='MEMORY_EVENT', content_hash dedup,
  source_ref traces back to the originating event); the job handler returns
  per-candidate counts as ``result_ref``.
- Audit (§6): every lifecycle write (consolidation run, per-summary write,
  self-knowledge record/retire, job outcome, recovery, seeding) lands in
  ``audit_events``.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from amo_data.config import get_settings
from amo_data.db import database
from amo_data.jobs import (
    JobHandler,
    LeaseLostError,
    PermanentJobError,
    _run_handler_with_lease,
    claim_next_job,
    complete_job,
    fail_job,
)
from amo_data.memory_lifecycle import (
    TRACEABLE_SOURCE_TABLES,
    build_summary,
    maintain,
    normalize_fragment,
    plan_consolidation,
)
from amo_data.event_bridge import CandidateWriter, EventBridge
from amo_data.memory_events import (
    EPISTEMIC_STATUS_TO_STORE,
    SENSITIVITY_TO_STORE,
    MemoryCandidate,
    MemoryEventIngestor,
)

__all__ = [
    "MEMORY_CONSOLIDATION_JOB",
    "MEMORY_MAINTENANCE_JOB",
    "MEMORY_EVENT_DRAIN_JOB",
    "MEMORY_EVENT_DRAIN_SCHEDULE_NAME",
    "MEMORY_EVENT_DRAIN_RULE",
    "MEMORY_EVENT_DRAIN_WORKER_ID",
    "MEMORY_EVENT_DRAIN_BATCH_SIZE",
    "LIFECYCLE_JOB_TYPES",
    "LIFECYCLE_JOB_HANDLERS",
    "SELF_KNOWLEDGE_ENTRY_TYPES",
    "SELF_KNOWLEDGE_STATUSES",
    "CONSOLIDATION_SCHEDULE_NAME",
    "MAINTENANCE_SCHEDULE_NAME",
    "consolidate_into_summary_table",
    "trace_consolidated_summary",
    "list_consolidated_summaries",
    "record_self_knowledge",
    "retire_self_knowledge",
    "list_active_self_knowledge",
    "recover_stale_lifecycle_jobs",
    "seed_lifecycle_schedules",
    "run_lifecycle_worker",
    "handle_memory_consolidation",
    "handle_memory_maintenance",
    "handle_memory_event_drain",
    "drain_memory_events",
    "write_candidate_to_memory",
]

MEMORY_CONSOLIDATION_JOB = "MEMORY_CONSOLIDATION"
MEMORY_MAINTENANCE_JOB = "MEMORY_MAINTENANCE"
MEMORY_EVENT_DRAIN_JOB = "MEMORY_EVENT_DRAIN"
LIFECYCLE_JOB_TYPES: tuple[str, ...] = (
    MEMORY_CONSOLIDATION_JOB,
    MEMORY_MAINTENANCE_JOB,
    MEMORY_EVENT_DRAIN_JOB,
)

SELF_KNOWLEDGE_ENTRY_TYPES: tuple[str, ...] = (
    "CAPABILITY", "TOOL", "LIMITATION", "VERSION", "RUNBOOK", "CONSTRAINT",
)
SELF_KNOWLEDGE_STATUSES: tuple[str, ...] = ("ACTIVE", "DEPRECATED", "RETIRED")

CONSOLIDATION_SCHEDULE_NAME = "memory-consolidation"
MAINTENANCE_SCHEDULE_NAME = "memory-maintenance"
# §7: event→long-term-memory consolidation P95 ≤ 15 minutes (configurable);
# maintenance is a slower patrol cadence.
CONSOLIDATION_RULE = "FREQ=MINUTELY;INTERVAL=15"
MAINTENANCE_RULE = "FREQ=HOURLY;INTERVAL=6"
# §2.1/§2.2 + §7: 用户纠正捕获→记忆 P95 ≤ 60s，事件队列每分钟排空一次。
MEMORY_EVENT_DRAIN_SCHEDULE_NAME = "memory-event-drain"
MEMORY_EVENT_DRAIN_RULE = "FREQ=MINUTELY;INTERVAL=1"
MEMORY_EVENT_DRAIN_PRIORITY = 70
MEMORY_EVENT_DRAIN_WORKER_ID = "memory-event-drain"
MEMORY_EVENT_DRAIN_BATCH_SIZE = 25

_SUMMARY_TABLE = "memory_consolidated_summaries"
_SOURCES_TABLE = "memory_consolidation_sources"

# Same read path as memory_lifecycle.consolidate: unconsolidated episodic
# fragments from the two L1 tables, superseded/rejected rows excluded.
_FRAGMENT_SQL = """
    SELECT * FROM (
        SELECT 'memory_items' AS source_table, id, owner_entity_id, domain,
               title, content AS body, recorded_at, confidence, verification,
               visibility, partition, source_type, source_ref, memory_type
        FROM memory_items
        WHERE deleted_at IS NULL
          AND source_type <> 'CONSOLIDATION'
          AND verification NOT IN ('SUPERSEDED', 'REJECTED')
          AND ($2::uuid IS NULL OR owner_entity_id = $2::uuid)
        UNION ALL
        SELECT 'timeline_events' AS source_table, id, owner_entity_id, domain,
               title, narrative AS body, recorded_at, confidence, verification,
               visibility, partition, source_type, source_ref, NULL::text AS memory_type
        FROM timeline_events
        WHERE ($2::uuid IS NULL OR owner_entity_id = $2::uuid)
    ) fragments
    WHERE NOT EXISTS (
        -- 已巩固过的片段不再进入窗口：否则 LIMIT+ASC 会被旧片段
        -- 永久占满（head-of-line blocking），新片段静默饿死。
        -- 双列匹配命中 idx_consolidation_sources_original(source_table, source_id)。
        SELECT 1 FROM memory_consolidation_sources cs
        WHERE cs.source_table = fragments.source_table
          AND cs.source_id = fragments.id
    )
    ORDER BY recorded_at ASC
    LIMIT $1
    """

_INSERT_SUMMARY_SQL = f"""
    INSERT INTO {_SUMMARY_TABLE} (
        owner_entity_id, target, domain, title, summary, body,
        visibility, partition, verification, confidence,
        event_start, event_end, conflict_group, fingerprint,
        source_pointers, fragment_count, generated_at
    ) VALUES (
        $1, $2, $3, $4, $5, $6,
        $7, $8, $9, $10,
        $11::timestamptz, $12::timestamptz, $13, $14,
        $15::jsonb, $16, $17::timestamptz
    )
    ON CONFLICT (fingerprint) DO NOTHING
    RETURNING id
    """

_INSERT_SOURCE_SQL = f"""
    INSERT INTO {_SOURCES_TABLE}
        (summary_id, ordinal, source_table, source_id, source_label, source_recorded_at)
    VALUES ($1, $2, $3, $4, $5, $6::timestamptz)
    """

_AUDIT_SQL = """
    INSERT INTO audit_events (action, resource_type, resource_id, outcome, metadata)
    VALUES ($1, $2, $3, $4, $5::jsonb)
    """


def _json_default(value: Any) -> str:
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def _parse_uuid(value: str | None) -> UUID | None:
    if value is None:
        return None
    try:
        return UUID(str(value))
    except (TypeError, ValueError):
        return None


def _to_datetime(value: str | datetime | None) -> datetime | None:
    """asyncpg timestamptz 参数要求 datetime 实例；ISO 字符串需先解析。

    解析失败返回 None（列可空），避免单条脏时间戳击穿整个巩固作业。
    """
    if value is None or isinstance(value, datetime):
        return value
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


async def _audit(
    conn,
    *,
    action: str,
    resource_type: str,
    resource_id: str | None,
    outcome: str,
    metadata: Mapping[str, Any],
) -> None:
    await conn.execute(
        _AUDIT_SQL,
        action,
        resource_type,
        resource_id,
        outcome,
        json.dumps(dict(metadata), ensure_ascii=False, default=_json_default),
    )


# ---------------------------------------------------------------------------
# G1: consolidation into the dedicated summary store
# ---------------------------------------------------------------------------


async def consolidate_into_summary_table(
    conn,
    *,
    owner_entity_id: str | None = None,
    min_fragments: int = 2,
    batch_size: int = 500,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Run consolidation writing into ``memory_consolidated_summaries`` (G1).

    Reuses the pure planning/summary builders from ``memory_lifecycle``; the
    storage target is the dedicated table plus its normalized source-pointer
    rows. Original episodic rows are only read (SELECT), never updated or
    deleted. Idempotent via the deterministic fingerprint (unique column +
    ON CONFLICT DO NOTHING). Every created summary and the run itself are
    audited into ``audit_events`` (§6).
    """
    moment = now or datetime.now(timezone.utc)
    errors: list[str] = []

    try:
        rows = await conn.fetch(_FRAGMENT_SQL, batch_size, owner_entity_id)
    except Exception as error:
        errors.append(f"fragment query failed: {error}")
        rows = []

    fragments = [
        normalize_fragment(
            {key: row[key] for key in row.keys()},
            source_table=str(row["source_table"]),
        )
        for row in rows
    ]

    try:
        covered_rows = await conn.fetch(
            # noqa: S608 — constant table name
            f"SELECT fingerprint FROM {_SUMMARY_TABLE} WHERE deleted_at IS NULL"
        )
        covered = {row["fingerprint"] for row in covered_rows}
    except Exception as error:
        covered = set()
        errors.append(f"fingerprint query failed: {error}")

    plan = plan_consolidation(fragments, min_fragments=min_fragments)
    created: list[dict[str, Any]] = []
    skipped = 0

    for target, members in plan.groups.items():
        try:
            summary = build_summary(target, members, generated_at=moment)
        except ValueError as error:
            errors.append(f"summary build failed for {target}: {error}")
            continue
        if summary.fingerprint in covered:
            skipped += 1
            continue
        pointer_payload = {
            "source_type": "CONSOLIDATION",
            "target": target,
            "generated_at": summary.generated_at,
            "fingerprint": summary.fingerprint,
            "fragment_count": len(summary.fragments),
            "source_pointers": [pointer.to_dict() for pointer in summary.source_pointers],
        }
        try:
            row = await conn.fetchrow(
                _INSERT_SUMMARY_SQL,
                _parse_uuid(summary.owner_entity_id),
                target,
                summary.domain,
                summary.title,
                summary.body[:300],
                summary.body,
                summary.visibility,
                summary.partition,
                summary.verification,
                summary.confidence,
                _to_datetime(summary.event_start),
                _to_datetime(summary.event_end),
                summary.conflict_group,
                summary.fingerprint,
                json.dumps(pointer_payload, ensure_ascii=False),
                len(summary.fragments),
                _to_datetime(summary.generated_at),
            )
        except Exception as error:
            errors.append(f"summary insert failed for {target}: {error}")
            continue
        if row is None:
            # fingerprint race lost to a concurrent run — nothing to do.
            skipped += 1
            continue
        summary_id = str(row["id"])
        try:
            await conn.executemany(
                _INSERT_SOURCE_SQL,
                [
                    (
                        _parse_uuid(summary_id),
                        ordinal,
                        pointer.source_table,
                        pointer.source_id,
                        pointer.label,
                        _to_datetime(pointer.recorded_at),
                    )
                    for ordinal, pointer in enumerate(summary.source_pointers)
                ],
            )
        except Exception as error:
            # Summary exists without its normalized chain: the jsonb snapshot
            # still carries the pointers; report so maintenance can repair.
            errors.append(f"source chain insert failed for {summary.fingerprint}: {error}")
        await _audit(
            conn,
            action="MEMORY_CONSOLIDATE",
            resource_type="MEMORY_SUMMARY",
            resource_id=summary_id,
            outcome="ALLOW",
            metadata={
                "target": target,
                "fingerprint": summary.fingerprint,
                "fragment_count": len(summary.fragments),
                "source_document_ids": list(summary.source_document_ids),
                "verification": summary.verification,
            },
        )
        created.append(
            {
                "id": summary_id,
                "target": target,
                "fingerprint": summary.fingerprint,
                "fragment_count": len(summary.fragments),
            }
        )
        covered.add(summary.fingerprint)

    await _audit(
        conn,
        action="MEMORY_CONSOLIDATION_RUN",
        resource_type="MEMORY_LIFECYCLE",
        resource_id=moment.isoformat(),
        outcome="ERROR" if errors else "ALLOW",
        metadata={
            "summaries_created": len(created),
            "fragments_seen": len(fragments),
            "skipped_already_consolidated": skipped,
            "singleton_fragments": len(plan.singletons),
            "errors": errors,
        },
    )
    return {
        "summaries_created": created,
        "fragments_seen": len(fragments),
        "skipped_already_consolidated": skipped,
        "singleton_fragments": len(plan.singletons),
        "errors": errors,
    }


async def trace_consolidated_summary(conn, summary_id: str) -> dict[str, Any] | None:
    """Trace a summary in the G1 store back to its original records (§2.3).

    Returns None when the summary does not exist. ``missing`` lists pointers
    whose original row is gone — that is a BROKEN_LINK incident for
    maintenance, because originals are append-only evidence (§6).
    """
    summary = await conn.fetchrow(
        f"""
        SELECT id::text, owner_entity_id::text, target, domain, title, summary,
               verification, confidence, fingerprint, generated_at,
               source_pointers, fragment_count
        FROM {_SUMMARY_TABLE}
        WHERE id = $1 AND deleted_at IS NULL
        """,  # noqa: S608 (constant table name)
        _parse_uuid(summary_id),
    )
    if summary is None:
        return None
    sources = await conn.fetch(
        f"""
        SELECT ordinal, source_table, source_id::text, source_label, source_recorded_at
        FROM {_SOURCES_TABLE}
        WHERE summary_id = $1
        ORDER BY ordinal
        """,  # noqa: S608 (constant table name)
        _parse_uuid(summary_id),
    )
    found: list[dict[str, Any]] = []
    missing: list[dict[str, Any]] = []
    for source in sources:
        table = str(source["source_table"])
        if table not in TRACEABLE_SOURCE_TABLES:
            missing.append(
                {"source_table": table, "source_id": source["source_id"]}
            )
            continue
        # Table name is allow-listed above; interpolation is safe.
        original = await conn.fetchrow(
            f"SELECT id::text, title, recorded_at FROM {table} WHERE id = $1",  # noqa: S608
            _parse_uuid(source["source_id"]),
        )
        if original is None:
            missing.append(
                {"source_table": table, "source_id": source["source_id"]}
            )
        else:
            found.append({key: original[key] for key in original.keys()})
    return {
        "summary": {key: summary[key] for key in summary.keys()},
        "originals_found": found,
        "missing": missing,
        "complete": not missing,
    }


async def list_consolidated_summaries(
    conn,
    *,
    target: str | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    rows = await conn.fetch(
        f"""
        SELECT id::text, target, domain, title, verification, confidence,
               fingerprint, generated_at, fragment_count
        FROM {_SUMMARY_TABLE}
        WHERE deleted_at IS NULL
          AND ($1::text IS NULL OR target = $1)
        ORDER BY generated_at DESC
        LIMIT $2
        """,  # noqa: S608 (constant table name)
        target,
        limit,
    )
    return [{key: row[key] for key in row.keys()} for row in rows]


# ---------------------------------------------------------------------------
# L5: self knowledge (Amo capability/tool/limitation/version/runbook)
# ---------------------------------------------------------------------------


async def record_self_knowledge(
    conn,
    *,
    entry_type: str,
    subject_key: str,
    title: str,
    body: str,
    version_semantic: str | None = None,
    source_ref: str | None = None,
    status: str = "ACTIVE",
    supersedes_id: str | None = None,
    created_by: str | None = None,
    valid_from: str | None = None,
    valid_until: str | None = None,
) -> str:
    """Record one L5 self-knowledge entry; supersedes-only updates (§6)."""
    if entry_type not in SELF_KNOWLEDGE_ENTRY_TYPES:
        raise ValueError(f"invalid self-knowledge entry_type: {entry_type}")
    if status not in SELF_KNOWLEDGE_STATUSES:
        raise ValueError(f"invalid self-knowledge status: {status}")
    row = await conn.fetchrow(
        """
        INSERT INTO self_knowledge_entries (
            entry_type, subject_key, title, body, status, version_semantic,
            valid_from, valid_until, supersedes_id, source_type, source_ref,
            created_by
        ) VALUES (
            $1, $2, $3, $4, $5, $6,
            $7::timestamptz, $8::timestamptz, $9, 'SYSTEM', $10, $11
        )
        RETURNING id::text
        """,
        entry_type,
        subject_key,
        title,
        body,
        status,
        version_semantic,
        _to_datetime(valid_from),
        _to_datetime(valid_until),
        _parse_uuid(supersedes_id),
        source_ref,
        _parse_uuid(created_by),
    )
    entry_id = str(row["id"])
    await _audit(
        conn,
        action="SELF_KNOWLEDGE_RECORD",
        resource_type="SELF_KNOWLEDGE",
        resource_id=entry_id,
        outcome="ALLOW",
        metadata={
            "entry_type": entry_type,
            "subject_key": subject_key,
            "status": status,
            "version_semantic": version_semantic,
            "supersedes_id": supersedes_id,
        },
    )
    return entry_id


async def retire_self_knowledge(conn, entry_id: str, *, status: str = "RETIRED") -> bool:
    """Retire/deprecate a self-knowledge entry; the row is kept (§6)."""
    if status not in SELF_KNOWLEDGE_STATUSES:
        raise ValueError(f"invalid self-knowledge status: {status}")
    row = await conn.fetchrow(
        """
        UPDATE self_knowledge_entries
        SET status = $2, updated_at = now()
        WHERE id = $1 AND deleted_at IS NULL
        RETURNING id::text
        """,
        _parse_uuid(entry_id),
        status,
    )
    if row is None:
        return False
    await _audit(
        conn,
        action="SELF_KNOWLEDGE_RETIRE",
        resource_type="SELF_KNOWLEDGE",
        resource_id=str(row["id"]),
        outcome="ALLOW",
        metadata={"status": status},
    )
    return True


async def list_active_self_knowledge(
    conn,
    *,
    entry_type: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    rows = await conn.fetch(
        """
        SELECT id::text, entry_type, subject_key, title, body, status,
               version_semantic, valid_from, valid_until, supersedes_id::text,
               source_ref, recorded_at, updated_at
        FROM self_knowledge_entries
        WHERE deleted_at IS NULL
          AND ($1::text IS NULL OR entry_type = $1)
        ORDER BY entry_type, subject_key, recorded_at DESC
        LIMIT $2
        """,
        entry_type,
        limit,
    )
    return [{key: row[key] for key in row.keys()} for row in rows]


# ---------------------------------------------------------------------------
# Restart recovery + periodic schedule seeding (§6)
# ---------------------------------------------------------------------------


async def recover_stale_lifecycle_jobs(conn) -> list[dict[str, Any]]:
    """Audit RUNNING lifecycle jobs whose lease expired (restart recovery).

    ``claim_next_job`` already re-claims such jobs (``status='RUNNING' AND
    lease_until < now()``) and marks the stale attempt ``LEASE_EXPIRED``, so
    no state rewrite is needed here — recovery is audit + automatic requeue,
    which keeps the trail (§6: worker health checks and heartbeat).
    """
    rows = await conn.fetch(
        """
        SELECT id::text, job_type, attempts, lease_owner, lease_until
        FROM async_jobs
        WHERE job_type = ANY($1::text[])
          AND status = 'RUNNING'
          AND lease_until < now()
        """,
        list(LIFECYCLE_JOB_TYPES),
    )
    recovered: list[dict[str, Any]] = []
    for row in rows:
        await _audit(
            conn,
            action="MEMORY_LIFECYCLE_JOB_RECOVERED",
            resource_type="ASYNC_JOB",
            resource_id=row["id"],
            outcome="ALLOW",
            metadata={
                "job_type": row["job_type"],
                "attempts": row["attempts"],
                "previous_lease_owner": row["lease_owner"],
                "note": "lease expired; claim_next_job re-claims with LEASE_EXPIRED attempt",
            },
        )
        recovered.append(
            {
                "id": row["id"],
                "job_type": row["job_type"],
                "attempts": row["attempts"],
            }
        )
    return recovered


async def seed_lifecycle_schedules(conn, *, now: datetime | None = None) -> list[str]:
    """Idempotently seed the periodic lifecycle schedules (job_type tasks).

    ``enqueue_due_schedules`` turns due schedules into jobs whose job_type
    comes from ``payload.job_type``; ``verification='OBSERVED'`` satisfies the
    enqueue filter. Re-running never duplicates: existing names are skipped.
    """
    moment = now or datetime.now(timezone.utc)
    specs = (
        (
            CONSOLIDATION_SCHEDULE_NAME,
            "Memory consolidation loop (§2.3, P95 <= 15min)",
            CONSOLIDATION_RULE,
            60,
            MEMORY_CONSOLIDATION_JOB,
        ),
        (
            MAINTENANCE_SCHEDULE_NAME,
            "Memory maintenance patrol (§2.4)",
            MAINTENANCE_RULE,
            40,
            MEMORY_MAINTENANCE_JOB,
        ),
        (
            MEMORY_EVENT_DRAIN_SCHEDULE_NAME,
            "Memory event queue drain (§2.1/§2.2, event→memory P95 <= 60s)",
            MEMORY_EVENT_DRAIN_RULE,
            MEMORY_EVENT_DRAIN_PRIORITY,
            MEMORY_EVENT_DRAIN_JOB,
        ),
    )
    seeded: list[str] = []
    for name, description, rule, priority, job_type in specs:
        try:
            exists = await conn.fetchval(
                "SELECT 1 FROM schedules WHERE name = $1", name
            )
        except Exception:
            exists = None
        if exists:
            continue
        recurrence = {
            "kind": "rrule",
            "rule": rule,
            "dtstart": moment.isoformat(),
            "misfire_policy": "SKIP",
        }
        await conn.execute(
            """
            INSERT INTO schedules
                (name, description, timezone, recurrence, next_run_at,
                 enabled, priority, payload, verification)
            VALUES ($1, $2, 'UTC', $3::jsonb, now(), true, $4, $5::jsonb, 'OBSERVED')
            """,
            name,
            description,
            json.dumps(recurrence, ensure_ascii=False),
            priority,
            json.dumps({"job_type": job_type}, ensure_ascii=False),
        )
        await _audit(
            conn,
            action="MEMORY_LIFECYCLE_SCHEDULE_SEEDED",
            resource_type="SCHEDULE",
            resource_id=name,
            outcome="ALLOW",
            metadata={"job_type": job_type, "rule": rule},
        )
        seeded.append(name)
    return seeded


# ---------------------------------------------------------------------------
# Job handlers + scoped worker loop
# ---------------------------------------------------------------------------


async def handle_memory_consolidation(payload: dict[str, Any]) -> str | None:
    """Job handler: consolidation run (result_ref = JSON summary)."""
    async with database.connection() as conn:
        result = await consolidate_into_summary_table(
            conn,
            owner_entity_id=payload.get("owner_entity_id"),
            min_fragments=int(payload.get("min_fragments", 2)),
            batch_size=int(payload.get("batch_size", 500)),
        )
    return json.dumps(result, ensure_ascii=False, default=_json_default)[:2000]


async def handle_memory_maintenance(payload: dict[str, Any]) -> str | None:
    """Job handler: maintenance patrol (report persisted to audit_events)."""
    async with database.connection() as conn:
        report = await maintain(
            conn,
            sample_size=int(payload.get("sample_size", 5000)),
            low_confidence_threshold=float(payload.get("low_confidence_threshold", 0.5)),
            stale_project_days=float(payload.get("stale_project_days", 30.0)),
            persist=True,
        )
    return json.dumps(
        {"counts_by_category": report.by_category(), "findings": len(report.findings)},
        ensure_ascii=False,
    )


# ---------------------------------------------------------------------------
# Memory event queue drain (§2.1/§2.2): memory_events → 提取 → 门 → memory_items
# ---------------------------------------------------------------------------

_CANDIDATE_INSERT_SQL = """
INSERT INTO memory_items (
    owner_entity_id, memory_type, domain, title, summary, content,
    event_precision, clarity, importance,
    partition, visibility, verification, confidence,
    source_type, source_ref, epistemic_status, sensitivity, content_hash
) VALUES (
    $1, $2, $3, $4, $5, $6,
    'UNKNOWN', 'UNKNOWN', $7,
    'GROWTH', 'PRIVATE', $8, $9,
    'MEMORY_EVENT', $10, $11, $12, $13
) RETURNING id
"""

_VERIFICATION_BY_EPISTEMIC = {
    "observed": "OBSERVED",
    "inferred": "INFERRED",
    "unconfirmed": "UNCONFIRMED",
}


async def write_candidate_to_memory(conn, candidate: MemoryCandidate) -> str | None:
    """门通过的候选写入 memory_items（source_type='MEMORY_EVENT'），返回行 id。

    - owner：候选 owner_entity_id（memory_items.owner_entity_id NOT NULL + FK
      entities）；缺失/不可解析则不写返回 None（桥接层已审计「未写入」，
      不静默丢失，待巩固/维护层认领归属）；
    - 去重：content_hash（054）已存在且未删除 → 不写返回 None，审计留痕；
      逻辑重复的合并归 consolidation/maintenance（§2.3/§2.4）；
    - 溯源：source_ref=``memory_event:<dedup_key>`` 回指原始事件行；
      epistemic_status/sensitivity 走 054 CHECK 词表映射（054 列）。
    """
    owner = _parse_uuid(candidate.owner_entity_id)
    if owner is None:
        return None
    existing = await conn.fetchval(
        "SELECT id FROM memory_items"
        " WHERE content_hash = $1 AND deleted_at IS NULL LIMIT 1",
        candidate.content_hash,
    )
    if existing is not None:
        return None
    source_binding = candidate.source or {}
    # 溯源：优先事件行 id（process_claimed_event 已注入），退而用 dedup_key。
    event_ref = source_binding.get("event_id") or source_binding.get("dedup_key")
    row = await conn.fetchrow(
        _CANDIDATE_INSERT_SQL,
        owner,
        candidate.memory_type.upper(),
        "ACTIVE_MEMORY",
        candidate.title,
        candidate.body[:200],
        candidate.body,
        50,
        _VERIFICATION_BY_EPISTEMIC.get(candidate.epistemic_status, "UNCONFIRMED"),
        float(candidate.confidence),
        "memory_event:%s" % (event_ref or candidate.content_hash[:16]),
        EPISTEMIC_STATUS_TO_STORE.get(candidate.epistemic_status, "UNKNOWN"),
        SENSITIVITY_TO_STORE.get(candidate.sensitivity, "NORMAL"),
        candidate.content_hash,
    )
    if row is None:
        raise RuntimeError("write_candidate_to_memory: INSERT RETURNING produced no row")
    return str(row["id"])


async def _default_candidate_writer(candidate: MemoryCandidate) -> str | None:
    """默认 writer：自取池连接写 memory_items（writer 契约无 conn 参数）。"""
    async with database.connection() as conn:
        return await write_candidate_to_memory(conn, candidate)


async def drain_memory_events(
    *,
    batch_size: int = MEMORY_EVENT_DRAIN_BATCH_SIZE,
    worker_id: str = MEMORY_EVENT_DRAIN_WORKER_ID,
    writer: CandidateWriter | None = None,
    ingestor: MemoryEventIngestor | None = None,
    bridge: EventBridge | None = None,
) -> dict[str, int]:
    """排空 memory_events 队列：claim→提取→门→写记忆（作业 handler/单测用）。

    返回 ``{processed, allowed, held, rejected, errored}``：processed 为处理
    的事件数（事件状态由管线分诊 succeeded/retry/failed/dead_letter），
    allowed/held/rejected/errored 为候选级计数（make_drain_handler 累计）。
    ``ingestor``/``bridge``/``writer`` 均可注入，便于无库单测。
    """
    ingestor = ingestor or MemoryEventIngestor()
    bridge = bridge or EventBridge(ingestor=ingestor)
    stats: dict[str, int] = {
        "processed": 0,
        "allowed": 0,
        "held": 0,
        "rejected": 0,
        "errored": 0,
    }
    handler = bridge.make_drain_handler(
        writer=writer or _default_candidate_writer, stats=stats
    )
    stats["processed"] = await ingestor.drain_events(
        handler, worker_id=worker_id, batch_size=batch_size
    )
    return stats


async def handle_memory_event_drain(payload: Mapping[str, Any]) -> str | None:
    """Job handler：排空事件队列（result_ref = JSON 计数）。"""
    batch = int(
        payload.get("batch_size", MEMORY_EVENT_DRAIN_BATCH_SIZE)
        or MEMORY_EVENT_DRAIN_BATCH_SIZE
    )
    stats = await drain_memory_events(batch_size=batch)
    return json.dumps(stats, ensure_ascii=False)


LIFECYCLE_JOB_HANDLERS: dict[str, JobHandler] = {
    MEMORY_CONSOLIDATION_JOB: handle_memory_consolidation,
    MEMORY_MAINTENANCE_JOB: handle_memory_maintenance,
    MEMORY_EVENT_DRAIN_JOB: handle_memory_event_drain,
}


async def _audit_job_outcome(
    job,
    outcome: str,
    *,
    result_ref: str | None = None,
    error: BaseException | None = None,
) -> None:
    """Best-effort job-outcome audit; never masks the job result itself."""
    try:
        async with database.connection() as conn:
            await _audit(
                conn,
                action=f"MEMORY_LIFECYCLE_JOB_{outcome}",
                resource_type="ASYNC_JOB",
                resource_id=str(job.id),
                outcome="ALLOW" if outcome == "SUCCEEDED" else "ERROR",
                metadata={
                    "job_type": job.job_type,
                    "attempts": job.attempts,
                    "result_ref": result_ref,
                    "error": str(error)[:500] if error is not None else None,
                },
            )
    except Exception:
        pass  # audit is supplementary; the handler already audited its work


async def run_lifecycle_worker(worker_id: str) -> None:
    """Lease-scoped worker loop for the lifecycle job types only.

    Mirrors ``jobs.run_worker`` but claims with ``allowed_job_types``, so the
    shared queue's other job types are never dead-lettered by this worker
    (``run_worker`` would PermanentJobError → DEAD_LETTER anything unhandled).
    """
    settings = get_settings()
    while True:
        job = await claim_next_job(worker_id, allowed_job_types=list(LIFECYCLE_JOB_TYPES))
        if job is None:
            await asyncio.sleep(settings.job_poll_seconds)
            continue

        handler = LIFECYCLE_JOB_HANDLERS.get(job.job_type)
        try:
            if handler is None:
                raise PermanentJobError(f"no handler registered for {job.job_type}")
            result_ref = await _run_handler_with_lease(job, handler)
            await complete_job(job, result_ref)
            await _audit_job_outcome(job, "SUCCEEDED", result_ref=result_ref)
        except LeaseLostError:
            continue
        except Exception as error:
            try:
                await fail_job(job, error)
            finally:
                await _audit_job_outcome(job, "FAILED", error=error)