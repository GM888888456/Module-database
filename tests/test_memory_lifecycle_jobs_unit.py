"""Unit tests for amo_data.memory_lifecycle_jobs — scheduler wiring, pure logic.

No database: a FakeConn stand-in records every SQL statement so we can assert

- consolidation writes the G1 summary table + normalized SourcePointer chain
  and audits into audit_events (never UPDATE/DELETE of originals);
- fingerprint idempotency skips re-consolidation;
- back-tracing reports missing originals;
- L5 self-knowledge record/retire validation + audit;
- restart recovery audits stale RUNNING lifecycle jobs;
- schedule seeding is idempotent and produces job_type payloads;
- the worker loop claims only lifecycle job types and audits outcomes.
"""

import json
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from uuid import UUID

import pytest

import amo_data.memory_lifecycle_jobs as mlj
from amo_data.jobs import ClaimedJob
from amo_data.memory_lifecycle import normalize_fragment, plan_consolidation

NOW = datetime(2026, 12, 6, 4, 0, tzinfo=timezone.utc)
OWNER = "22222222-2222-2222-2222-222222222222"
SUMMARY_ID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
FRAGMENT_ID_1 = "11111111-1111-1111-1111-000000000001"
FRAGMENT_ID_2 = "11111111-1111-1111-1111-000000000002"


class FakeRecord:
    def __init__(self, data: dict):
        self._data = dict(data)

    def keys(self):
        return self._data.keys()

    def __getitem__(self, key):
        return self._data[key]


class FakeConn:
    """Records every statement; dispatches canned results by SQL content."""

    def __init__(
        self,
        *,
        fragment_rows=(),
        known_fingerprints=(),
        summary_row=None,
        source_rows=(),
        original_lookup=None,
        stale_jobs=(),
        existing_schedules=(),
    ):
        self.fragment_rows = list(fragment_rows)
        self.known_fingerprints = list(known_fingerprints)
        self.summary_row = summary_row
        self.source_rows = list(source_rows)
        self.original_lookup = original_lookup or {}
        self.stale_jobs = list(stale_jobs)
        self.existing_schedules = set(existing_schedules)
        self.executed: list[tuple[str, tuple]] = []
        self.executed_many: list[tuple[str, list]] = []
        self._summary_counter = 0

    async def fetch(self, query, *args):
        self.executed.append((query, args))
        if "UNION ALL" in query:
            return [FakeRecord(row) for row in self.fragment_rows]
        if "SELECT fingerprint FROM memory_consolidated_summaries" in query:
            return [FakeRecord({"fingerprint": fp}) for fp in self.known_fingerprints]
        if "memory_consolidation_sources" in query and "SELECT" in query:
            return [FakeRecord(row) for row in self.source_rows]
        if "FROM async_jobs" in query:
            return [FakeRecord(row) for row in self.stale_jobs]
        return []

    async def fetchrow(self, query, *args):
        self.executed.append((query, args))
        if "INSERT INTO memory_consolidated_summaries" in query:
            self._summary_counter += 1
            return FakeRecord({"id": SUMMARY_ID})
        if "FROM memory_consolidated_summaries" in query:
            return FakeRecord(self.summary_row) if self.summary_row else None
        if "FROM memory_items WHERE id" in query or "FROM timeline_events WHERE id" in query:
            table = "memory_items" if "memory_items" in query else "timeline_events"
            found = self.original_lookup.get((table, str(args[0])))
            return FakeRecord(found) if found else None
        if "INSERT INTO self_knowledge_entries" in query:
            return FakeRecord({"id": SUMMARY_ID})
        if "UPDATE self_knowledge_entries" in query:
            return FakeRecord({"id": str(args[0])}) if args and args[0] else None
        return None

    async def fetchval(self, query, *args):
        self.executed.append((query, args))
        if "SELECT 1 FROM schedules" in query:
            return 1 if args and args[0] in self.existing_schedules else None
        return 0

    async def execute(self, query, *args):
        self.executed.append((query, args))
        return "UPDATE 1" if query.strip().upper().startswith("UPDATE") else "INSERT 0 1"

    async def executemany(self, query, rows):
        self.executed_many.append((query, list(rows)))

    # -- assertion helpers -------------------------------------------------
    def audit_actions(self):
        return [args[0] for query, args in self.executed if "audit_events" in query]

    def statements(self):
        return [query for query, _ in self.executed]


def decision_row(suffix: int) -> dict:
    return {
        "source_table": "memory_items",
        "id": FRAGMENT_ID_1 if suffix == 1 else FRAGMENT_ID_2,
        "owner_entity_id": OWNER,
        "domain": "life.family",
        "title": f"搬家决定 {suffix}",
        "body": f"正文 {suffix}",
        "recorded_at": f"2026-12-0{suffix}T08:00:00+00:00",
        "confidence": "0.900",
        "verification": "OBSERVED",
        "visibility": "PRIVATE",
        "partition": "GROWTH",
        "source_type": "PLUGIN_EVENT",
        "source_ref": "src",
        "memory_type": "DECISION",
    }


# ---------------------------------------------------------------------------
# G1 consolidation into the dedicated store
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_consolidate_writes_summary_source_chain_and_audit():
    conn = FakeConn(fragment_rows=[decision_row(1), decision_row(2)])
    result = await mlj.consolidate_into_summary_table(conn, now=NOW)

    assert result["errors"] == []
    assert result["fragments_seen"] == 2
    assert result["singleton_fragments"] == 0
    assert len(result["summaries_created"]) == 1
    summary = result["summaries_created"][0]
    assert summary["target"] == "DECISION_LOG"
    assert summary["fragment_count"] == 2

    # G1 summary table insert happened (fetchrow RETURNING id)
    assert any("INSERT INTO memory_consolidated_summaries" in q for q in conn.statements())
    # asyncpg timestamptz params must be datetime instances (prod bug regression):
    # $11/$12 = event_start/event_end, $17 = generated_at
    summary_args = next(
        args for query, args in conn.executed
        if "INSERT INTO memory_consolidated_summaries" in query
    )
    from datetime import datetime as _dt
    assert isinstance(summary_args[10], _dt) and isinstance(summary_args[11], _dt)
    assert isinstance(summary_args[16], _dt)
    # source-chain rows: recorded_at converted too
    source_rows = conn.executed_many[0][1]
    assert all(row[5] is None or isinstance(row[5], _dt) for row in source_rows)
    # normalized SourcePointer chain: one row per original, in recorded order
    assert len(conn.executed_many) == 1
    source_rows = conn.executed_many[0][1]
    assert [row[1] for row in source_rows] == [0, 1]  # ordinals
    assert [row[3] for row in source_rows] == [FRAGMENT_ID_1, FRAGMENT_ID_2]
    assert all(row[2] == "memory_items" for row in source_rows)

    # §6 audit: per-summary write + run-level row
    assert "MEMORY_CONSOLIDATE" in conn.audit_actions()
    assert "MEMORY_CONSOLIDATION_RUN" in conn.audit_actions()

    # originals are never updated/deleted by consolidation
    assert not any("UPDATE memory_items" in q or "DELETE FROM memory_items" in q
                   for q in conn.statements())
    assert not any("UPDATE timeline_events" in q or "DELETE FROM timeline_events" in q
                   for q in conn.statements())


@pytest.mark.asyncio
async def test_consolidate_idempotent_by_fingerprint():
    rows = [decision_row(1), decision_row(2)]
    conn = FakeConn(fragment_rows=rows)
    first = await mlj.consolidate_into_summary_table(conn, now=NOW)
    assert len(first["summaries_created"]) == 1

    # fingerprint captured from the summary INSERT ($14 → args[13])
    insert_args = next(
        args for query, args in conn.executed
        if "INSERT INTO memory_consolidated_summaries" in query
    )
    fingerprint = insert_args[13]
    assert fingerprint.startswith("consol-")

    conn.known_fingerprints.append(fingerprint)
    second = await mlj.consolidate_into_summary_table(conn, now=NOW)
    assert second["summaries_created"] == []
    assert second["skipped_already_consolidated"] == 1
    # still only one summary insert overall
    assert sum(1 for q in conn.statements()
               if "INSERT INTO memory_consolidated_summaries" in q) == 1


@pytest.mark.asyncio
async def test_fragment_window_excludes_already_consolidated_fragments():
    """Head-of-line blocking guard: the fragment window SQL must exclude
    fragments already referenced by memory_consolidation_sources, otherwise
    LIMIT+ASC keeps returning covered old fragments forever and new ones
    are silently starved (production finding 2026-12-06)."""
    conn = FakeConn()  # no fragments → run completes with an empty plan
    result = await mlj.consolidate_into_summary_table(conn, now=NOW)
    assert result["errors"] == []
    fragment_query = next(
        query for query, _ in conn.executed if "UNION ALL" in query
    )
    assert "NOT EXISTS" in fragment_query
    assert "memory_consolidation_sources" in fragment_query
    # both columns matched → uses idx_consolidation_sources_original
    assert "cs.source_table = fragments.source_table" in fragment_query
    assert "cs.source_id = fragments.id" in fragment_query


@pytest.mark.asyncio
async def test_consolidate_fragments_match_pure_planning():
    """The DB read path feeds the same pure plan as memory_lifecycle."""
    rows = [decision_row(1), decision_row(2)]
    conn = FakeConn(fragment_rows=rows)
    await mlj.consolidate_into_summary_table(conn, now=NOW)
    fragments = [
        normalize_fragment({key: row[key] for key in row.keys()}, source_table="memory_items")
        for row in rows
    ]
    plan = plan_consolidation(fragments, min_fragments=2)
    assert list(plan.groups) == ["DECISION_LOG"]


# ---------------------------------------------------------------------------
# back-tracing from the G1 store
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_trace_consolidated_summary_back_trace_and_missing():
    conn = FakeConn(
        summary_row={
            "id": SUMMARY_ID,
            "owner_entity_id": OWNER,
            "target": "DECISION_LOG",
            "domain": "life.family",
            "title": "t",
            "summary": "s",
            "verification": "OBSERVED",
            "confidence": "0.900",
            "fingerprint": "consol-x",
            "generated_at": NOW.isoformat(),
            "source_pointers": [],
            "fragment_count": 2,
        },
        source_rows=[
            {"ordinal": 0, "source_table": "memory_items", "source_id": FRAGMENT_ID_1,
             "source_label": "a", "source_recorded_at": None},
            {"ordinal": 1, "source_table": "memory_items", "source_id": FRAGMENT_ID_2,
             "source_label": "b", "source_recorded_at": None},
        ],
        original_lookup={
            ("memory_items", FRAGMENT_ID_1): {
                "id": FRAGMENT_ID_1, "title": "原文", "recorded_at": None,
            },
        },
    )
    result = await mlj.trace_consolidated_summary(conn, SUMMARY_ID)
    assert result is not None
    assert result["complete"] is False
    assert len(result["originals_found"]) == 1
    assert [m["source_id"] for m in result["missing"]] == [FRAGMENT_ID_2]

    # unknown summary → None
    empty = FakeConn()
    missing_id = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
    assert await mlj.trace_consolidated_summary(empty, missing_id) is None


# ---------------------------------------------------------------------------
# L5 self knowledge
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_self_knowledge_record_retire_and_validation():
    conn = FakeConn()
    entry_id = await mlj.record_self_knowledge(
        conn,
        entry_type="TOOL",
        subject_key="web_search",
        title="外部抓取工具",
        body="可用；权限变更需人工批准",
        version_semantic="1.0.0",
    )
    assert entry_id == SUMMARY_ID
    assert "SELF_KNOWLEDGE_RECORD" in conn.audit_actions()

    with pytest.raises(ValueError):
        await mlj.record_self_knowledge(
            conn, entry_type="WIZARD", subject_key="k", title="t", body="b"
        )
    with pytest.raises(ValueError):
        await mlj.record_self_knowledge(
            conn, entry_type="TOOL", subject_key="k", title="t", body="b", status="GONE"
        )

    assert await mlj.retire_self_knowledge(conn, SUMMARY_ID, status="RETIRED") is True
    assert "SELF_KNOWLEDGE_RETIRE" in conn.audit_actions()
    retire_sql = next(q for q in conn.statements() if "UPDATE self_knowledge_entries" in q)
    assert "DELETE FROM" not in retire_sql.upper()  # retire keeps the row (§6)

    with pytest.raises(ValueError):
        await mlj.retire_self_knowledge(conn, SUMMARY_ID, status="ACTIVE2")


# ---------------------------------------------------------------------------
# restart recovery + schedule seeding
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_recover_stale_lifecycle_jobs_audits_without_state_rewrite():
    conn = FakeConn(
        stale_jobs=[
            {"id": "job-1", "job_type": "MEMORY_CONSOLIDATION", "attempts": 2,
             "lease_owner": "w-old", "lease_until": None},
            {"id": "job-2", "job_type": "MEMORY_MAINTENANCE", "attempts": 1,
             "lease_owner": "w-old", "lease_until": None},
        ]
    )
    recovered = await mlj.recover_stale_lifecycle_jobs(conn)
    assert [job["id"] for job in recovered] == ["job-1", "job-2"]
    assert conn.audit_actions().count("MEMORY_LIFECYCLE_JOB_RECOVERED") == 2
    # recovery is audit + automatic requeue; no UPDATE of job state here
    assert not any(q.strip().upper().startswith("UPDATE") for q in conn.statements())


@pytest.mark.asyncio
async def test_seed_lifecycle_schedules_idempotent_and_job_typed():
    conn = FakeConn()
    seeded = await mlj.seed_lifecycle_schedules(conn, now=NOW)
    assert seeded == [
        "memory-consolidation",
        "memory-maintenance",
        "memory-event-drain",
    ]

    inserts = [args for query, args in conn.executed if "INSERT INTO schedules" in query]
    assert len(inserts) == 3
    payloads = [json.loads(args[4]) for args in inserts]
    assert payloads == [
        {"job_type": "MEMORY_CONSOLIDATION"},
        {"job_type": "MEMORY_MAINTENANCE"},
        {"job_type": "MEMORY_EVENT_DRAIN"},
    ]
    recurrences = [json.loads(args[2]) for args in inserts]
    assert recurrences[0]["rule"] == "FREQ=MINUTELY;INTERVAL=15"
    assert recurrences[1]["rule"] == "FREQ=HOURLY;INTERVAL=6"
    assert recurrences[2]["rule"] == "FREQ=MINUTELY;INTERVAL=1"
    schedule_sql = next(q for q in conn.statements() if "INSERT INTO schedules" in q)
    assert "'OBSERVED'" in schedule_sql  # passes the enqueue verification filter
    assert conn.audit_actions().count("MEMORY_LIFECYCLE_SCHEDULE_SEEDED") == 3

    # second run: all names exist → existence checks happen, nothing seeded
    conn.existing_schedules.update(
        {"memory-consolidation", "memory-maintenance", "memory-event-drain"}
    )
    inserts_before = sum(
        1 for q in conn.statements() if "INSERT INTO schedules" in q
    )
    assert await mlj.seed_lifecycle_schedules(conn, now=NOW) == []
    inserts_after = sum(
        1 for q in conn.statements() if "INSERT INTO schedules" in q
    )
    assert inserts_after == inserts_before == 3


# ---------------------------------------------------------------------------
# worker loop + handlers (monkeypatched platform pieces, no DB)
# ---------------------------------------------------------------------------


class _Stop(BaseException):
    pass


class StubDatabase:
    def __init__(self, conn):
        self.conn = conn

    @asynccontextmanager
    async def connection(self):
        yield self.conn


@pytest.mark.asyncio
async def test_worker_claims_only_lifecycle_types_and_audits_success(monkeypatch):
    calls = {"claims": 0}
    job = ClaimedJob(
        id=UUID("cccccccc-cccc-cccc-cccc-cccccccccccc"),
        job_type="MEMORY_CONSOLIDATION",
        payload={"min_fragments": 2},
        attempts=1,
        max_attempts=5,
        lease_owner="w1",
    )

    async def fake_claim(worker_id, allowed_job_types=None):
        calls["claims"] += 1
        calls["allowed"] = allowed_job_types
        if calls["claims"] == 1:
            return job
        raise _Stop

    completed = []

    async def fake_complete(claimed, result_ref=None):
        completed.append((claimed.job_type, result_ref))

    handled = []

    async def fake_handler(payload):
        handled.append(payload)
        return "ref-1"

    audits = []

    async def fake_audit(job_arg, outcome, *, result_ref=None, error=None):
        audits.append((outcome, result_ref))

    monkeypatch.setattr(mlj, "claim_next_job", fake_claim)
    monkeypatch.setattr(mlj, "complete_job", fake_complete)
    monkeypatch.setattr(mlj, "LIFECYCLE_JOB_HANDLERS", {"MEMORY_CONSOLIDATION": fake_handler})
    monkeypatch.setattr(mlj, "_audit_job_outcome", fake_audit)

    with pytest.raises(_Stop):
        await mlj.run_lifecycle_worker("w1")

    assert calls["allowed"] == list(mlj.LIFECYCLE_JOB_TYPES)  # scoped claim
    assert handled == [{"min_fragments": 2}]
    assert completed == [("MEMORY_CONSOLIDATION", "ref-1")]
    assert audits == [("SUCCEEDED", "ref-1")]


@pytest.mark.asyncio
async def test_worker_failure_path_audits_and_delegates_to_fail_job(monkeypatch):
    job = ClaimedJob(
        id=UUID("dddddddd-dddd-dddd-dddd-dddddddddddd"),
        job_type="MEMORY_MAINTENANCE",
        payload={},
        attempts=1,
        max_attempts=5,
        lease_owner="w1",
    )
    claims = {"n": 0}

    async def fake_claim(worker_id, allowed_job_types=None):
        claims["n"] += 1
        return job

    failures = []

    async def recording_fail(claimed, error):
        failures.append((claimed.job_type, type(error).__name__))
        raise _Stop  # propagate to end the loop after recording

    async def fake_handler(payload):
        raise RuntimeError("patrol exploded")

    audits = []

    async def fake_audit(job_arg, outcome, *, result_ref=None, error=None):
        audits.append(outcome)

    monkeypatch.setattr(mlj, "claim_next_job", fake_claim)
    monkeypatch.setattr(mlj, "fail_job", recording_fail)
    monkeypatch.setattr(mlj, "LIFECYCLE_JOB_HANDLERS", {"MEMORY_MAINTENANCE": fake_handler})
    monkeypatch.setattr(mlj, "_audit_job_outcome", fake_audit)

    with pytest.raises(_Stop):
        await mlj.run_lifecycle_worker("w1")

    assert failures == [("MEMORY_MAINTENANCE", "RuntimeError")]
    assert audits == ["FAILED"]


@pytest.mark.asyncio
async def test_handlers_run_against_stubbed_database(monkeypatch):
    conn = FakeConn(fragment_rows=[decision_row(1), decision_row(2)])
    monkeypatch.setattr(mlj, "database", StubDatabase(conn))

    result_ref = await mlj.handle_memory_consolidation({"min_fragments": 2})
    payload = json.loads(result_ref)
    assert len(payload["summaries_created"]) == 1
    assert "MEMORY_CONSOLIDATE" in conn.audit_actions()

    maintenance_ref = await mlj.handle_memory_maintenance({})
    maintenance_payload = json.loads(maintenance_ref)
    # empty DB patrol: only the explicit BACKUP gap finding (no backup source)
    assert maintenance_payload["counts_by_category"] == {"BACKUP": 1}
    assert "MEMORY_MAINTENANCE" in conn.audit_actions()