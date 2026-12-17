from __future__ import annotations

from datetime import datetime, timezone

from amo_data.memory_retrieval import (
    EvidenceRecord,
    lifecycle_state_for,
    parse_query,
    route_domains,
)


def test_world_tree_verification_maps_to_library_lifecycle_states():
    assert lifecycle_state_for("CONFIRMED_BY_USER") == "ACTIVE"
    assert lifecycle_state_for("UNCONFIRMED") == "ACTIVE"
    assert lifecycle_state_for("DISPUTED") == "QUARANTINED"
    assert lifecycle_state_for("PROPOSED") == "QUARANTINED"
    assert lifecycle_state_for("REJECTED") == "SEALED"
    assert lifecycle_state_for("SUPERSEDED") == "SEALED"
    assert lifecycle_state_for("CONFIRMED_BY_ADMIN", expired=True) == "STALE"


def test_evidence_record_exports_lifecycle_state_for_the_reading_desk():
    now = datetime.now(timezone.utc)
    record = EvidenceRecord(
        rank=1,
        id="memory-1",
        source_uri="memory://source/1",
        title="历史事件",
        body="这是一条已过期但仍有历史价值的记忆。",
        domain="life_history.daily_life",
        visibility="PRIVATE",
        verification="OBSERVED",
        epistemic_status="OBSERVED",
        confidence=0.8,
        valid_from=None,
        valid_to=now,
        recorded_at=now,
        updated_at=now,
        retrieval_paths=["fts", "timeline"],
        provenance={"source_ref": "source-1"},
        scores={"total": 0.8},
        lifecycle_state="STALE",
    )
    payload = record.to_dict()
    assert payload["lifecycle_state"] == "STALE"
    assert payload["source_uri"] == "memory://source/1"
    assert payload["provenance"]["source_ref"] == "source-1"


def test_lingshu_router_always_keeps_user_baseline_and_adds_relevant_domains():
    parsed = parse_query("上个月我们在学校讨论的项目文档和部署问题")
    routes = route_domains(parsed)
    domains = {route.domain for route in routes}
    assert "user" in domains
    assert "episodic" in domains
    assert "project" in domains
    assert "reference" in domains
