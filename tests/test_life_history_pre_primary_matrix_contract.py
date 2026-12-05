import json
from pathlib import Path

ROOT = Path(__file__).parents[1]
LIFE = ROOT / "seed/life_history"


def test_pre_primary_capture_matrix_covers_six_years_and_114_cells():
    data = json.loads((LIFE / "stages/pre_primary_capture_matrix.json").read_text(encoding="utf-8"))
    assert data["coverage"]["period_count"] == 6
    assert data["coverage"]["domains"] == 19
    assert data["coverage"]["capture_cells"] == 114
    assert len(data["periods"]) == 6
    assert all(len(period["cells"]) == 19 for period in data["periods"])


def test_pre_primary_capture_cells_default_to_unknown_without_fake_facts():
    data = json.loads((LIFE / "stages/pre_primary_capture_matrix.json").read_text(encoding="utf-8"))
    for period in data["periods"]:
        for cell in period["cells"]:
            assert cell["status"] == "UNKNOWN"
            assert cell["time_precision"] == "UNKNOWN"
            assert cell["facts"] == []
            assert cell["source_refs"] == []
            assert all(dimension["status"] == "UNKNOWN" for dimension in cell["dimensions"])


def test_childhood_relationship_and_reading_remain_undated_outside_pre_primary():
    data = json.loads((LIFE / "stages/pre_primary_capture_matrix.json").read_text(encoding="utf-8"))
    stage = json.loads((LIFE / "stages/pre_primary.json").read_text(encoding="utf-8"))
    ledger = json.loads((LIFE / "shen_xinmo_experience_ledger.json").read_text(encoding="utf-8"))
    timeline = json.loads((LIFE / "shen_xinmo_timeline_0_25.json").read_text(encoding="utf-8"))
    anchors = {item["source_event_id"] for item in data["shared_unassigned_anchors"]}
    stage_anchors = {item["source_event_id"] for item in stage["unassigned_childhood_anchors"]}
    events = {item["event_id"]: item for item in ledger["events"]}
    timeline_anchors = {event_id: anchor for anchor in timeline["confirmed_anchors"] for event_id in anchor.get("experience_event_ids", [])}
    for event_id in ("EXP-001", "EXP-002"):
        assert event_id not in anchors and event_id not in stage_anchors
        assert events[event_id]["life_stage"] == "UNKNOWN"
        assert events[event_id]["time"]["precision"] == "UNKNOWN"
        assert timeline_anchors[event_id]["time"]["precision"] in {"CHILDHOOD_UNDATED", "CHILDHOOD_OR_GROWING_UP_UNDATED"}
    assert data["completeness"]["dated_childhood_anchors"] == 1


def test_capture_matrix_preserves_witness_and_privacy_boundaries():
    data = json.loads((LIFE / "stages/pre_primary_capture_matrix.json").read_text(encoding="utf-8"))
    roles = data["evidence_contract"]["narrator_roles"]
    assert "SELF_RECOLLECTION" in roles and "FAMILY_REPORTED" in roles
    assert any("不伪装成沈心沫自己的记忆" in rule for rule in data["evidence_contract"]["rules"])
    assert any("PRIVATE" in rule for rule in data["evidence_contract"]["rules"])


def test_pre_primary_evidence_contract_separates_holder_channel_and_witness():
    data = json.loads((LIFE / "stages/pre_primary_capture_matrix.json").read_text(encoding="utf-8"))
    contract = data["evidence_contract"]
    assert "knowledge_holder" in contract["required"]
    assert "acquisition_channel" in contract["required"]
    assert "subject_witness_role" in contract["required"]
    assert {"FRIEND_TOLD", "FAMILY_TOLD", "WEB_SEARCH", "READING", "INFERENCE"} <= set(contract["acquisition_channels"])
    assert {"SUBJECT", "PROJECT"} == set(contract["knowledge_holder"])
    assert all(not cell["evidence_records"] for period in data["periods"] for cell in period["cells"])
    assert all(not dimension["evidence_refs"] for period in data["periods"] for cell in period["cells"] for dimension in cell["dimensions"])


def test_pre_primary_matrix_has_720_prompts_and_no_false_personal_events():
    data = json.loads((LIFE / "stages/pre_primary_capture_matrix.json").read_text(encoding="utf-8"))
    assert sum(len(cell["dimensions"]) for period in data["periods"] for cell in period["cells"]) == 720
    assert data["completeness"]["confirmed_personal_scene_facts"] == 0
    assert data["completeness"]["unknown_cells"] == 114



def test_unassigned_pre_primary_context_anchors_resolve_to_canonical_facts():
    stage = json.loads((LIFE / "stages/pre_primary.json").read_text(encoding="utf-8"))
    matrix = json.loads((LIFE / "stages/pre_primary_capture_matrix.json").read_text(encoding="utf-8"))
    registry = json.loads((LIFE / "canonical_fact_registry.json").read_text(encoding="utf-8"))
    ledger = json.loads((LIFE / "shen_xinmo_experience_ledger.json").read_text(encoding="utf-8"))
    facts = {x["fact_id"]: x for x in registry["facts"]}
    events = {x["event_id"] for x in ledger["events"]}
    expected = {"EXP-017", "EXP-018", "EXP-019", "EXP-020", "EXP-022", "EXP-023"}
    for collection in (stage["unassigned_childhood_anchors"], matrix["shared_unassigned_anchors"]):
        assert {x["source_event_id"] for x in collection} == expected
        for item in collection:
            fact = facts[item["canonical_fact_ref"]]
            assert fact["source_event_id"] == item["source_event_id"]
            assert item["source_event_id"] in events
            assert item["period_assignment"] == "AGE_0_TO_5_CONTEXT_ONLY"
