import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).parents[1]
LIFE = ROOT / "seed/life_history"


def test_canonical_registry_preserves_all_source_records_and_provenance():
    ledger = json.loads((LIFE / "shen_xinmo_experience_ledger.json").read_text(encoding="utf-8"))
    registry = json.loads((LIFE / "canonical_fact_registry.json").read_text(encoding="utf-8"))
    source_ids = {event["event_id"] for event in ledger["events"]}
    facts = registry["facts"]
    event_facts = [fact for fact in facts if fact["source_event_id"] is not None]
    context_facts = [fact for fact in facts if fact["source_event_id"] is None]
    assert len(facts) == 26
    assert len(event_facts) == len(source_ids) == 23
    assert len(context_facts) == 3
    assert {fact["source_event_id"] for fact in event_facts} == source_ids
    for fact in event_facts:
        source = next(event for event in ledger["events"] if event["event_id"] == fact["source_event_id"])
        assert fact["source_ref"] == source["source_ref"]
        assert fact["source_seed_ref"] == source["source_seed_ref"]
        assert fact["verification"] == source["verification"]
        assert fact["time"] == source["time"]
        assert fact["fact_id"].startswith("FACT-")
    assert {fact["fact_id"] for fact in context_facts} == {
        "FACT-CONTEXT-001", "FACT-CONTEXT-002", "FACT-CONTEXT-003"
    }
    assert all(fact["knowledge_holder"] == "PROJECT" for fact in context_facts)


def test_registry_separates_events_attributes_stages_and_composites():
    registry = json.loads((LIFE / "canonical_fact_registry.json").read_text(encoding="utf-8"))
    facts = {fact["source_event_id"]: fact for fact in registry["facts"]}
    assert facts["EXP-010"]["classification"] == "EVENT"
    assert facts["EXP-005"]["classification"] == "LONGITUDINAL_ATTRIBUTE"
    assert facts["EXP-012"]["classification"] == "LIFE_STAGE"
    assert facts["EXP-001"]["classification"] == "RELATIONSHIP"
    assert facts["EXP-006"]["classification"] == "PROJECT_ORGANIZATION"
    assert facts["EXP-008"]["canonicality"] == "NON_CANONICAL_COMPOSITE"
    assert facts["EXP-015"]["time"]["start"] is None


def test_dedup_map_does_not_double_count_return_and_marriage_summary():
    mapping = json.loads((LIFE / "event_dedup_map.json").read_text(encoding="utf-8"))
    group = next(item for item in mapping["groups"] if item["group_id"] == "DG-001-RETURN-MARRIAGE")
    assert group["summary_event_id"] == "EXP-008"
    assert group["canonical_event_ids"] == ["EXP-015", "EXP-016"]
    assert "不作为第三个独立事件" in group["counting_rule"]


def test_related_school_and_relationship_records_are_not_falsely_merged():
    mapping = json.loads((LIFE / "event_dedup_map.json").read_text(encoding="utf-8"))
    groups = {item["group_id"]: item for item in mapping["groups"]}
    assert groups["DG-002-EDUCATION-DIVERGENCE"]["relation"] == "RELATED_NOT_DUPLICATE"
    assert groups["DG-004-RELATIONSHIP-READING"]["relation"] == "RELATED_NOT_DUPLICATE"
    assert groups["DG-005-ORG-PRODUCT"]["relation"] == "ORG_PRODUCT_LINK_NOT_DUPLICATE"


def test_unknown_dates_and_user_supplied_provenance_are_preserved():
    registry = json.loads((LIFE / "canonical_fact_registry.json").read_text(encoding="utf-8"))
    for fact in registry["facts"]:
        if fact["time"]["precision"] == "UNKNOWN":
            assert fact["time"]["start"] is None
            assert fact["time"]["end"] is None
        assert fact["source_ref"]
        assert fact["verification"] == "USER_CONFIRMED"
    assert any("第一人称回忆" in rule for rule in registry["integrity_rules"])


def test_registry_is_pinned_to_exact_git_blob_of_experience_ledger():
    ledger_bytes = (LIFE / "shen_xinmo_experience_ledger.json").read_bytes()
    git_blob = b"blob " + str(len(ledger_bytes)).encode("ascii") + b"\0" + ledger_bytes
    expected = hashlib.sha1(git_blob).hexdigest()
    registry = json.loads((LIFE / "canonical_fact_registry.json").read_text(encoding="utf-8"))
    assert registry["source_ledger_blob_sha"] == expected
    for fact in registry["facts"]:
        assert fact["knowledge_holder"] == "PROJECT"
        assert fact["acquisition_context"] == "PROJECT_INGESTION"
