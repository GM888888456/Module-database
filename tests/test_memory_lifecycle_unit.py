"""Unit tests for amo_data.memory_lifecycle — pure logic, no database.

Covers the three mobilization mandates:

1. consolidation keeps source pointers and never deletes/overwrites originals;
2. conflicting facts coexist inside a conflict group (no silent overwrite);
3. maintenance findings are classified and the human-approval boundary holds.

A small FakeConn (in-memory stand-in for asyncpg) is used only to assert the
SQL-level invariants of consolidate()/maintain(); no real database is needed.
"""

import json
from datetime import datetime, timedelta, timezone

import pytest

from amo_data.memory_lifecycle import (
    CONSOLIDATION_TARGETS,
    MEMORY_LAYERS,
    MaintenanceFinding,
    SourcePointer,
    annotate_expiry,
    build_maintenance_report,
    build_summary,
    check_broken_links,
    check_duplicate_documents,
    check_embedding_failures,
    check_index_lag,
    check_low_confidence,
    check_near_duplicate_documents,
    check_stale_projects,
    check_system_health,
    check_unsourced_assertions,
    check_version_staleness,
    conflict_group_id,
    consolidate,
    describe_layers,
    finding_requires_human_approval,
    group_conflicting_facts,
    layer_for_table,
    lowest_verification,
    maintain,
    normalize_fragment,
    plan_consolidation,
    register_conflict,
    request_human_approval,
    resolve_conflict,
    target_hint_for,
    trace_source_chain,
)
from amo_data.memory_lifecycle import _persist_report

NOW = datetime(2026, 12, 6, 3, 37, tzinfo=timezone.utc)
OWNER = "22222222-2222-2222-2222-222222222222"
PRINCIPAL = "33333333-3333-3333-3333-333333333333"


# ---------------------------------------------------------------------------
# helpers / fake connection
# ---------------------------------------------------------------------------


class FakeRecord:
    def __init__(self, data: dict):
        self._data = dict(data)

    def keys(self):
        return self._data.keys()

    def __getitem__(self, key):
        return self._data[key]


class FakeConn:
    """Minimal asyncpg-shaped stand-in; records every executed statement."""

    def __init__(self, fragment_rows=(), marker_rows=(), fail=False):
        self.fragment_rows = list(fragment_rows)
        self.marker_rows = list(marker_rows)
        self.executed: list[tuple[str, tuple]] = []
        self.fail = fail

    async def fetch(self, query, *args):
        if self.fail:
            raise RuntimeError("boom")
        if "UNION ALL" in query:
            return [FakeRecord(row) for row in self.fragment_rows]
        if "source_ref" in query and "WHERE source_type" in query:
            return [FakeRecord({"source_ref": raw}) for raw in self.marker_rows]
        return []

    async def fetchrow(self, query, *args):
        if self.fail:
            raise RuntimeError("boom")
        self.executed.append((query, args))
        if "knowledge_conflicts" in query:
            return {"id": "99999999-9999-9999-9999-999999999999"}
        if "audit_events" in query:
            return {"id": 7}
        return None

    async def fetchval(self, query, *args):
        if self.fail:
            raise RuntimeError("boom")
        return 0

    async def execute(self, query, *args):
        if self.fail:
            raise RuntimeError("boom")
        self.executed.append((query, args))
        return "UPDATE 1" if query.strip().upper().startswith("UPDATE") else "INSERT 0 1"


def memory_item_row(suffix: int, *, memory_type="DECISION", title=None, **overrides):
    row = {
        "source_table": "memory_items",
        "id": f"11111111-1111-1111-1111-{suffix:012d}",
        "owner_entity_id": OWNER,
        "domain": "life.family",
        "title": title or f"家庭决定 {suffix}",
        "body": f"决定正文 {suffix}",
        "recorded_at": f"2026-12-0{suffix}T08:00:00+00:00",
        "confidence": "0.900",
        "verification": "OBSERVED",
        "visibility": "PRIVATE",
        "partition": "GROWTH",
        "source_type": "PLUGIN_EVENT",
        "source_ref": "src-ref",
        "memory_type": memory_type,
    }
    row.update(overrides)
    return row


def timeline_row(suffix: int, **overrides):
    row = memory_item_row(suffix, memory_type=None, title=f"时间线事件 {suffix}")
    row["source_table"] = "timeline_events"
    row.pop("memory_type")
    row.update(overrides)
    return row


def fact_row(fact_id: str, subject: str, predicate: str, object_value, **extra):
    row = {
        "id": fact_id,
        "subject_id": subject,
        "predicate": predicate,
        "domain": "life.family",
        "object_value": object_value,
    }
    row.update(extra)
    return row


def fragment(suffix: int, **overrides):
    data = memory_item_row(suffix, **overrides)
    return normalize_fragment(data, source_table="memory_items")


# ---------------------------------------------------------------------------
# normalization & targeting
# ---------------------------------------------------------------------------


def test_normalize_fragment_accepts_both_episodic_shapes():
    items = normalize_fragment(memory_item_row(1), source_table="memory_items")
    assert items.source_table == "memory_items"
    assert items.body == "决定正文 1"

    timeline = normalize_fragment(timeline_row(2), source_table="timeline_events")
    assert timeline.source_table == "timeline_events"
    assert timeline.body == "决定正文 2"

    with pytest.raises(ValueError):
        normalize_fragment({"id": "x"}, source_table="facts")


def test_target_hint_for_defaults():
    assert target_hint_for(fragment(1, memory_type="DECISION", title="搬家决定")) == "DECISION_LOG"
    assert target_hint_for(fragment(2, memory_type="TIMELINE", title="事件记录")) == "TIMELINE"
    assert (
        target_hint_for(fragment(3, memory_type="EXPERIENCE", title="经验教训"))
        == "EXPERIENCE_MANUAL"
    )
    assert (
        target_hint_for(fragment(4, memory_type="UNRELATED", title="随手笔记"))
        == "USER_LONG_TERM_MEMORY"
    )
    # timeline_events rows default to the TIMELINE target
    timeline = normalize_fragment(timeline_row(5), source_table="timeline_events")
    assert target_hint_for(timeline) == "TIMELINE"


# ---------------------------------------------------------------------------
# §2.3 consolidation: source pointers preserved, originals never deleted
# ---------------------------------------------------------------------------


def test_plan_consolidation_groups_targets_and_keeps_singletons_raw():
    fragments = [
        fragment(1, memory_type="DECISION", title="搬家决定"),
        fragment(2, memory_type="DECISION", title="搬家决定二"),
        fragment(3, memory_type="UNRELATED", title="随手笔记"),  # singleton → stays episodic
    ]
    plan = plan_consolidation(fragments, min_fragments=2)
    assert list(plan.groups) == ["DECISION_LOG"]
    assert len(plan.groups["DECISION_LOG"]) == 2
    assert len(plan.singletons) == 1
    assert plan.singletons[0].source_id == fragments[2].source_id


def test_build_summary_preserves_full_source_pointer_chain():
    fragments = [fragment(2), fragment(1)]  # deliberately out of order
    summary = build_summary("DECISION_LOG", fragments, generated_at=NOW)

    pointers = summary.source_pointers
    # every contributing fragment keeps a pointer, ordered by recorded time
    assert [p.source_id for p in pointers] == [fragments[1].source_id, fragments[0].source_id]
    assert summary.source_document_ids == (fragments[1].source_id, fragments[0].source_id)
    assert all(p.source_table == "memory_items" for p in pointers)
    # the rendered body itself carries the pointer chain for back-tracing
    for pointer in pointers:
        assert f"[{pointer.source_table}:{pointer.source_id}]" in summary.body
    assert summary.event_start == "2026-12-01T08:00:00+00:00"
    assert summary.event_end == "2026-12-02T08:00:00+00:00"


def test_build_summary_never_promotes_trust():
    confident = fragment(1, confidence="0.950", verification="CONFIRMED_BY_USER")
    shaky = fragment(2, confidence="0.300", verification="UNCONFIRMED")
    summary = build_summary("USER_LONG_TERM_MEMORY", [confident, shaky], generated_at=NOW)
    assert summary.confidence == 0.3  # minimum, not maximum
    assert summary.verification == "UNCONFIRMED"  # weakest fragment wins

    disputed = fragment(3, verification="DISPUTED")
    tainted = build_summary("DECISION_LOG", [confident, disputed], generated_at=NOW)
    assert tainted.verification == "DISPUTED"

    unknown_confidence = fragment(4, confidence=None)
    assert build_summary(
        "DECISION_LOG", [confident, unknown_confidence], generated_at=NOW
    ).confidence is None


def test_build_summary_rejects_bad_input_and_is_deterministic():
    with pytest.raises(ValueError):
        build_summary("NOT_A_TARGET", [fragment(1)])
    with pytest.raises(ValueError):
        build_summary("DECISION_LOG", [])
    a = build_summary("DECISION_LOG", [fragment(1), fragment(2)], generated_at=NOW)
    b = build_summary("DECISION_LOG", [fragment(2), fragment(1)], generated_at=NOW)
    assert a.fingerprint == b.fingerprint
    assert a.fingerprint.startswith("consol-")


def test_trace_source_chain_reports_missing_originals():
    summary = build_summary("DECISION_LOG", [fragment(1), fragment(2)], generated_at=NOW)
    complete = trace_source_chain(summary)
    assert complete.complete and not complete.broken_links
    assert len(complete.originals) == 2

    resolver = lambda pointer: (  # noqa: E731
        {"id": pointer.source_id} if pointer.source_id.endswith("1") else None
    )
    broken = trace_source_chain(summary, resolver=resolver)
    assert broken.broken_links and not broken.complete
    assert [p.source_id for p in broken.missing] == [fragments_id(summary, 2)]


def fragments_id(summary, suffix: int) -> str:
    return f"11111111-1111-1111-1111-{suffix:012d}"


def test_lowest_verification_ranking():
    assert lowest_verification(["CONFIRMED_BY_USER", "OBSERVED"]) == "OBSERVED"
    assert lowest_verification(["DISPUTED", "CONFIRMED_BY_ADMIN"]) == "DISPUTED"
    assert lowest_verification([]) == "UNCONFIRMED"
    assert lowest_verification(["CONFIRMED_BY_USER"]) == "CONFIRMED_BY_USER"


# ---------------------------------------------------------------------------
# consolidate() against a fake connection: INSERT-only, idempotent
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_consolidate_only_inserts_summaries_and_never_touches_originals():
    conn = FakeConn(
        fragment_rows=[
            memory_item_row(1, memory_type="DECISION"),
            memory_item_row(2, memory_type="DECISION"),
            timeline_row(3),
            timeline_row(4),
            memory_item_row(5, memory_type="UNRELATED", title="随手笔记"),  # singleton
        ]
    )
    result = await consolidate(conn, now=NOW, min_fragments=2)

    assert result.fragments_seen == 5
    assert result.singleton_fragments == 1
    assert {s.target for s in result.summaries_created} == {"DECISION_LOG", "TIMELINE"}
    assert not result.errors

    statements = [query for query, _ in conn.executed]
    assert statements, "expected summary inserts"
    # §6: agents may not delete raw evidence — consolidation is INSERT-only.
    assert all("UPDATE" not in q.upper() and "DELETE" not in q.upper() for q in statements)
    assert all("INSERT INTO memory_items" in q for q in statements)

    # inserted summaries embed the pointer chain in source_ref (arg index 15)
    for _, args in conn.executed:
        payload = json.loads(args[15])
        assert payload["source_type"] == "CONSOLIDATION"
        assert payload["source_pointers"]
        assert all(
            p["source_table"] in {"memory_items", "timeline_events"}
            for p in payload["source_pointers"]
        )


@pytest.mark.asyncio
async def test_consolidate_is_idempotent_for_covered_fragment_sets():
    rows = [memory_item_row(1, memory_type="DECISION"), memory_item_row(2, memory_type="DECISION")]
    conn = FakeConn(fragment_rows=rows)
    first = await consolidate(conn, now=NOW, min_fragments=2)
    assert len(first.summaries_created) == 1

    summary = first.summaries_created[0]
    marker = json.dumps(
        {"source_pointers": [p.to_dict() for p in summary.source_pointers]},
        ensure_ascii=False,
    )
    conn.marker_rows.append(marker)
    second = await consolidate(conn, now=NOW, min_fragments=2)
    # covered fragments are now excluded *before* planning (head-of-line
    # blocking guard), so no group forms at all and nothing is inserted
    assert second.summaries_created == ()
    assert second.singleton_fragments == 0
    # only the first run inserted
    assert len(conn.executed) == 1


@pytest.mark.asyncio
async def test_consolidate_excludes_covered_fragments_frees_window_for_new_ones():
    """Head-of-line blocking guard: covered fragments must not occupy the
    whole LIMIT window; uncovered fragments need a chance to consolidate."""
    covered = [memory_item_row(1, memory_type="DECISION"), memory_item_row(2, memory_type="DECISION")]
    marker = json.dumps(
        {"source_pointers": [
            {"source_table": "memory_items", "source_id": row["id"]} for row in covered
        ]},
        ensure_ascii=False,
    )
    # window holds 2 covered fragments + 3 new ones
    rows = covered + [
        memory_item_row(3, memory_type="DECISION"),
        memory_item_row(4, memory_type="DECISION"),
        memory_item_row(5, memory_type="DECISION"),
    ]
    conn = FakeConn(fragment_rows=rows, marker_rows=[marker])
    result = await consolidate(conn, now=NOW, min_fragments=2)
    # the 3 uncovered fragments form a fresh summary without the covered ones
    assert len(result.summaries_created) == 1
    new_ids = set(result.summaries_created[0].source_document_ids)
    assert new_ids == {row["id"] for row in rows[2:]}
    assert result.singleton_fragments == 0

    # all-covered window → nothing planned, nothing inserted
    conn2 = FakeConn(fragment_rows=covered, marker_rows=[marker])
    result2 = await consolidate(conn2, now=NOW, min_fragments=2)
    assert result2.summaries_created == ()
    assert result2.fragments_seen == 2


# ---------------------------------------------------------------------------
# §2.4 maintenance: classification + human approval boundary
# ---------------------------------------------------------------------------


def test_duplicate_and_near_duplicate_detection():
    docs = [
        {"id": "a", "content_hash": "h1", "title": "猫的生活习惯", "body": "猫喜欢白天睡觉"},
        {"id": "b", "content_hash": "h1", "title": "猫的生活习惯 副本", "body": "猫喜欢白天睡觉"},
        {"id": "c", "content_hash": "h2", "title": "猫的生活习惯", "body": "猫喜欢白天睡觉"},
        {"id": "d", "content_hash": "h3", "title": "数据库迁移指南", "body": "完全不相干的内容"},
    ]
    duplicates = check_duplicate_documents(docs)
    assert len(duplicates) == 1
    assert duplicates[0].category == "DUPLICATE_DOCUMENT"
    assert duplicates[0].requires_human_approval  # merge/delete needs approval

    near = check_near_duplicate_documents([docs[0], docs[2], docs[3]], threshold=0.5)
    assert near and all(f.category == "NEAR_DUPLICATE" for f in near)
    assert near[0].subject_id == "a" and near[0].requires_human_approval
    assert not any(f.subject_id == "d" for f in near)


def test_unsourced_and_low_confidence_findings():
    unsourced = check_unsourced_assertions(
        [
            {"id": "f1", "source_ref": None, "source_type": ""},
            {"id": "f2", "source_ref": "doc:1", "source_type": "USER"},
        ]
    )
    assert [f.subject_id for f in unsourced] == ["f1"]
    assert unsourced[0].category == "UNSOURCED_ASSERTION"

    low = check_low_confidence(
        [{"id": "f1", "confidence": "0.200"}, {"id": "f2", "confidence": "0.900"}],
        threshold=0.5,
    )
    assert [f.subject_id for f in low] == ["f1"]


def test_version_staleness_and_expiry_annotation():
    stale = check_version_staleness(
        [
            {"id": "f1", "valid_to": datetime(2020, 1, 1, tzinfo=timezone.utc)},
            {"id": "f2", "valid_to": None},
            {"id": "f3", "valid_to": datetime(2030, 1, 1, tzinfo=timezone.utc)},
        ],
        now=NOW,
    )
    assert [f.subject_id for f in stale] == ["f1"]
    assert stale[0].category == "VERSION_STALE"

    annotation = annotate_expiry({"id": "f1", "valid_to": "2020-01-01T00:00:00+00:00"}, now=NOW)
    assert annotation.expired
    assert "不删除" in annotation.recommended_action or "原行保留" in annotation.recommended_action
    fresh = annotate_expiry({"id": "f2", "valid_to": "2030-01-01T00:00:00+00:00"}, now=NOW)
    assert not fresh.expired


def test_broken_links_are_critical():
    pointers = [
        SourcePointer(
            source_table="memory_items", source_id="11111111-1111-1111-1111-000000000001"
        ),
        SourcePointer(
            source_table="memory_items", source_id="11111111-1111-1111-1111-000000000002"
        ),
    ]
    findings = check_broken_links(pointers, existing_ids={"11111111-1111-1111-1111-000000000001"})
    assert len(findings) == 1
    assert findings[0].category == "BROKEN_LINK"
    assert findings[0].severity == "CRITICAL"


def test_index_and_embedding_checks():
    now = NOW
    findings = check_index_lag(
        [
            {"id": "doc-1", "indexed_at": None},
            {"id": "doc-2", "indexed_at": now - timedelta(seconds=600)},
            {"id": "doc-3", "indexed_at": now - timedelta(seconds=5)},
        ],
        now=now,
        max_lag_seconds=120,
    )
    categories = {f.category for f in findings}
    assert categories == {"UNINDEXED", "INDEX_LAG"}

    failures = check_embedding_failures(
        [
            {"id": "e1", "embedding_status": "FAILED", "last_error": "timeout"},
            {"id": "e2", "embedding_status": "DONE"},
        ]
    )
    assert [f.subject_id for f in failures] == ["e1"]
    assert failures[0].category == "EMBEDDING_FAILURE"


def test_stale_projects_flagged():
    old = NOW - timedelta(days=90)
    findings = check_stale_projects(
        [
            {"id": "u1", "status": "ACTIVE", "last_activity_at": old},
            {"id": "u2", "status": "ACTIVE", "last_activity_at": NOW},
            {"id": "u3", "status": "DISSOLVED", "last_activity_at": old},
        ],
        now=NOW,
        stale_days=30,
    )
    assert [f.subject_id for f in findings] == ["u1"]


def test_system_health_classification():
    findings = check_system_health(
        {
            "storage": [
                {"partition": "GROWTH", "limit_bytes": 700_000_000, "used_bytes": 600_000_000},
                {"partition": "FOUNDATION", "limit_bytes": 300_000_000, "used_bytes": 100},
            ],
            "queue": {"queued": 12, "stuck_queued": 3},
            "jobs": {"failed_24h": 0, "dead_letter_24h": 2},
            "backup": None,
        }
    )
    by_category: dict[str, list[str]] = {}
    for finding in findings:
        by_category.setdefault(finding.category, []).append(finding.severity)
    assert by_category["STORAGE"] == ["WARN"]  # 98.6% ≥ 85%
    assert by_category["QUEUE"] == ["WARN"]
    assert by_category["TASK_FAILURE"] == ["CRITICAL"]  # dead letters
    assert by_category["BACKUP"] == ["INFO"]  # missing backup source → explicit gap


def test_maintenance_report_classification_and_approval_flag():
    findings = [
        MaintenanceFinding(
            category="DUPLICATE_DOCUMENT", severity="WARN", subject_table="knowledge_documents",
            subject_id="a", detail="dup", recommendation="merge",
            requires_human_approval=True, approval_reason="合并/删除需人工批准",
        ),
        MaintenanceFinding(
            category="VERSION_STALE", severity="INFO", subject_table="facts",
            subject_id="f1", detail="stale", recommendation="annotate",
            requires_human_approval=False,
        ),
    ]
    report = build_maintenance_report(findings, generated_at=NOW, checks_run=("a", "b"))
    assert report.by_category() == {"DUPLICATE_DOCUMENT": 1, "VERSION_STALE": 1}
    assert report.counts_by_severity()["WARN"] == 1
    assert report.counts_by_severity()["INFO"] == 1
    assert report.requires_human_approval
    payload = report.to_dict()
    assert payload["checks_run"] == ["a", "b"]
    assert payload["findings"][0]["requires_human_approval"] is True


def test_human_approval_boundary_covers_spec_actions():
    spec_actions = ("DELETE", "OVERWRITE", "SENSITIVE_EXPANSION",
                    "EXTERNAL_FETCH_PERMISSION_CHANGE")
    for action in spec_actions:
        assert finding_requires_human_approval("FACT_CONFLICT", action)
    # annotation-only remediation stays automatic
    assert not finding_requires_human_approval("VERSION_STALE", "ANNOTATE")
    # categories with destructive remediation default to approval-required
    assert finding_requires_human_approval("DUPLICATE_DOCUMENT")
    assert finding_requires_human_approval("STALE_PROJECT")
    # an explicit non-destructive action stays automatic even for categories
    # whose default remediation is destructive
    assert not finding_requires_human_approval("LOW_CONFIDENCE", "QUARANTINE")
    assert not finding_requires_human_approval("QUEUE")


@pytest.mark.asyncio
async def test_maintain_isolates_crashing_checks():
    conn = FakeConn(fail=True)
    report = await maintain(conn, now=NOW, persist=False)
    assert len(report.checks_run) == 9
    assert all(f.category == "TASK_FAILURE" and f.severity == "CRITICAL" for f in report.findings)
    assert len(report.findings) == 9
    assert report.persistence_error is None


@pytest.mark.asyncio
async def test_persist_report_audits_approval_boundary():
    conn = FakeConn()
    report = build_maintenance_report(
        [
            MaintenanceFinding(
                category="DUPLICATE_DOCUMENT", severity="WARN", subject_table="knowledge_documents",
                subject_id="a", detail="dup", recommendation="merge",
                requires_human_approval=True, approval_reason="需人工批准",
            ),
            MaintenanceFinding(
                category="QUEUE", severity="INFO", subject_table="async_jobs",
                subject_id=None, detail="q", recommendation="watch",
            ),
        ],
        generated_at=NOW,
    )
    await _persist_report(conn, report)
    executed = conn.executed
    assert len(executed) == 2  # report row + approval-required finding row
    report_sql, report_args = executed[0]
    assert "audit_events" in report_sql and "MAINTENANCE_REPORT" in report_sql
    assert report_args[0] == "MEMORY_MAINTENANCE"
    approval_sql, approval_args = executed[1]
    assert "audit_events" in approval_sql and "'DENY'" in approval_sql
    assert approval_args[0] == "MEMORY_MAINTENANCE_APPROVAL_REQUIRED"


# ---------------------------------------------------------------------------
# conflict governance: coexistence + human confirmation flow
# ---------------------------------------------------------------------------


def test_conflicting_facts_coexist_in_one_group():
    facts = [
        fact_row("f1", "s1", "city", {"value": "北京"}),
        fact_row("f2", "s1", "city", {"value": "上海"}),
        fact_row("f3", "s2", "city", {"value": "北京"}),  # different subject → no conflict
    ]
    groups = group_conflicting_facts(facts)
    assert len(groups) == 1
    group = groups[0]
    assert set(group.member_ids) == {"f1", "f2"}  # both members coexist
    assert group.status == "OPEN"
    assert group.coexist is True
    assert group.group_id == conflict_group_id("s1", "city", ['{"value": "上海"}', '{"value": "北京"}'])

    # deterministic id regardless of input order
    reversed_groups = group_conflicting_facts(list(reversed(facts)))
    assert reversed_groups[0].group_id == group.group_id


def test_redundant_facts_are_not_conflicts():
    facts = [
        fact_row("f1", "s1", "city", {"value": "北京"}),
        fact_row("f2", "s1", "city", {"value": "北京"}),
    ]
    assert group_conflicting_facts(facts) == []


def test_annotate_expiry_returns_patch_not_deletion():
    annotation = annotate_expiry({"id": "f1", "valid_to": "2020-01-01T00:00:00+00:00"}, now=NOW)
    assert annotation.expired
    assert annotation.valid_until == "2020-01-01T00:00:00+00:00"
    assert annotation.fact_id == "f1"


@pytest.mark.asyncio
async def test_register_and_resolve_conflict_flow():
    conn = FakeConn()
    conflict_id = await register_conflict(
        conn,
        subject_entity_id="s1",
        domain="life.family",
        predicate="city",
        record_refs=[{"fact_id": "f1"}, {"fact_id": "f2"}],
    )
    assert conflict_id == "99999999-9999-9999-9999-999999999999"

    # a conflict may be registered without a known subject entity
    ok_id = await register_conflict(
        conn, subject_entity_id=None, domain="d", predicate="p", record_refs=[]
    )
    assert ok_id == conflict_id
    # only statuses accepted by the DB check constraint
    with pytest.raises(ValueError):
        await register_conflict(
            conn, subject_entity_id=None, domain="d", predicate="p",
            record_refs=[], status="AUTO_RESOLVED",
        )

    # RESOLVED without a human resolver is rejected
    with pytest.raises(ValueError):
        await resolve_conflict(conn, conflict_id, resolution="采用北京", resolved_by="")
    with pytest.raises(ValueError):
        await resolve_conflict(conn, conflict_id, resolution="采用北京", resolved_by="not-a-uuid")

    ok = await resolve_conflict(conn, conflict_id, resolution="采用北京", resolved_by=PRINCIPAL)
    assert ok
    update_sql, args = conn.executed[-1]
    assert "UPDATE knowledge_conflicts" in update_sql
    assert args[1] == "RESOLVED"


@pytest.mark.asyncio
async def test_request_human_approval_records_audit_row():
    conn = FakeConn()
    finding = MaintenanceFinding(
        category="STORAGE", severity="CRITICAL", subject_table="knowledge_partition_usage",
        subject_id="GROWTH", detail="98%", recommendation="扩容",
        requires_human_approval=True, approval_reason="清理需人工批准",
    )
    audit_id = await request_human_approval(conn, finding)
    assert audit_id == "7"
    assert any("audit_events" in q for q, _ in conn.executed)


# ---------------------------------------------------------------------------
# §4 layering mapping
# ---------------------------------------------------------------------------


def test_layer_mapping_covers_l0_to_l5_with_metadata():
    levels = [layer.level for layer in MEMORY_LAYERS]
    assert levels == ["L0", "L1", "L2", "L3", "L4", "L5"]
    for layer in describe_layers():
        for key in ("scope", "owner", "acl", "provenance", "tables", "purpose"):
            assert key in layer
        assert layer["purpose"]


def test_layer_table_mapping():
    assert layer_for_table("memory_events").level == "L1"
    assert layer_for_table("memory_items").level == "L1"
    assert layer_for_table("timeline_events").level == "L1"
    assert layer_for_table("facts").level == "L2"
    assert layer_for_table("company_records").level == "L3"
    assert layer_for_table("knowledge_documents").level == "L4"
    assert layer_for_table("retrieval_documents").level == "L4"
    # operational tables are not memory layers
    assert layer_for_table("async_jobs") is None
    assert layer_for_table("audit_events") is None
    # L5 self memory is a documented gap (no table yet)
    self_layer = next(layer for layer in MEMORY_LAYERS if layer.level == "L5")
    assert self_layer.tables == ()


def test_consolidation_targets_match_spec_section_2_3():
    assert CONSOLIDATION_TARGETS == (
        "USER_LONG_TERM_MEMORY",
        "PROJECT_STATE_SNAPSHOT",
        "DECISION_LOG",
        "TIMELINE",
        "TOPIC_DOCUMENT",
        "EXPERIENCE_MANUAL",
    )