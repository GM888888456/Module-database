import json
from pathlib import Path

ROOT = Path(__file__).parents[1]
LIFE = ROOT / "seed/life_history"


def load(name):
    return json.loads((LIFE / name).read_text(encoding="utf-8"))


def test_family_event_sources_map_to_canonical_experience_records_without_double_counting():
    family = load("family_interaction_event_ledger_model.json")
    dedup = load("event_dedup_map.json")
    expected = {
        "FAM-EVT-001": ["EXP-019", "EXP-020"],
        "FAM-EVT-002": ["EXP-022"],
        "FAM-EVT-003": ["EXP-023"],
        "FAM-EVT-004": ["EXP-021"],
    }
    mappings = {x["source_event_id"]: x for x in dedup["cross_model_source_mappings"]}
    assert {key: value["canonical_experience_event_refs"] for key, value in mappings.items()} == expected
    records = {x["event_id"]: x for x in family["known_event_records"]}
    assert all(records[key]["canonical_experience_event_refs"] == refs for key, refs in expected.items())
    assert mappings["FAM-EVT-001"]["mapping_type"] == "SPLIT_COMPOSITE_SOURCE"
    assert "不作为第三条独立经历计数" in mappings["FAM-EVT-001"]["counting_rule"]


def test_banquet_is_childhood_confirmed_but_not_assigned_to_age_zero_to_five():
    ledger = load("shen_xinmo_experience_ledger.json")
    event = next(x for x in ledger["events"] if x["event_id"] == "EXP-021")
    family = load("family_interaction_event_ledger_model.json")
    source = next(x for x in family["known_event_records"] if x["event_id"] == "FAM-EVT-004")
    registry = load("canonical_fact_registry.json")
    fact = next(x for x in registry["facts"] if x["fact_id"] == "FACT-FAMILY-BANQUETS-001")
    stage = load("stages/pre_primary.json")
    matrix = load("stages/pre_primary_capture_matrix.json")
    timeline = load("shen_xinmo_timeline_0_25.json")
    anchor = next(x for x in timeline["confirmed_anchors"] if x["anchor_id"] == "FACT-FAMILY-BANQUETS-001")

    assert event["life_stage"] == "UNKNOWN"
    assert event["time"]["precision"] == "UNKNOWN"
    assert event["time"]["start"] is None and event["time"]["end"] is None
    assert "童年" in event["time"]["human_time_label"]
    assert "0–5岁" not in event["summary"]
    assert event["source_seed_ref"].endswith("family_interaction_event_ledger_model.json#FAM-EVT-004")
    assert source["time_precision"] == "UNKNOWN"
    assert source["participant_person_refs"] == ["PERSON-SHEN-XINMO"]
    assert fact["life_stage"] == "UNKNOWN"
    assert fact["time"]["precision"] == "UNKNOWN"
    assert fact["source_seed_ref"] == event["source_seed_ref"]
    assert all(x["anchor_id"] != "FACT-FAMILY-BANQUETS-001" for x in stage["confirmed_context_anchors"])
    assert all(x["source_event_id"] != "EXP-021" for x in stage["unassigned_childhood_anchors"])
    assert all(x["source_event_id"] != "EXP-021" for x in matrix["shared_unassigned_anchors"])
    assert anchor["period_assignment"] == "CHILDHOOD_UNDATED_AGE_RANGE_UNCONFIRMED"


def test_canonical_fact_registry_tracks_exact_current_ledger_blob():
    import hashlib

    ledger_bytes = (LIFE / "shen_xinmo_experience_ledger.json").read_bytes()
    git_blob = b"blob " + str(len(ledger_bytes)).encode("ascii") + bytes([0]) + ledger_bytes
    expected = hashlib.sha1(git_blob).hexdigest()
    registry = load("canonical_fact_registry.json")
    assert registry["source_ledger_blob_sha"] == expected


def test_cross_model_source_aliases_are_preserved_on_canonical_facts():
    registry = load("canonical_fact_registry.json")
    facts = {x["source_event_id"]: x for x in registry["facts"] if x["source_event_id"]}
    assert facts["EXP-019"]["source_alias_refs"] == ["FAM-EVT-001"]
    assert facts["EXP-020"]["source_alias_refs"] == ["FAM-EVT-001"]
    assert facts["EXP-022"]["source_alias_refs"] == ["FAM-EVT-002"]
    assert facts["EXP-023"]["source_alias_refs"] == ["FAM-EVT-003"]
    assert facts["EXP-021"]["source_alias_refs"] == ["FAM-EVT-004"]



def test_family_visit_roles_and_maternal_grandparent_contact_links_are_explicit():
    family = load("family_interaction_event_ledger_model.json")
    contact = load("family_member_contact_familiarity_ledger.json")
    events = {x["event_id"]: x for x in family["known_event_records"]}
    expected_targets = [
        "PERSON-SHEN-XINMO-MATERNAL-GRANDFATHER",
        "PERSON-SHEN-XINMO-MATERNAL-GRANDMOTHER",
    ]
    assert events["FAM-EVT-001"]["visit_target_person_refs"] == expected_targets
    assert events["FAM-EVT-002"]["visit_target_person_refs"] == expected_targets
    assert events["FAM-EVT-003"]["visitor_person_refs"] == expected_targets
    assert events["FAM-EVT-003"]["recipient_person_refs"] == ["PERSON-SHEN-XINMO"]
    assert events["FAM-EVT-004"]["host_identity_status"] == "UNKNOWN_NO_HOST_PERSON_NODE_CREATED"
    for person_id in expected_targets:
        profile = next(x for x in contact["member_contact_profiles"] if x["person_ref"] == person_id)
        assert profile["linked_event_refs"] == ["FAM-EVT-001", "FAM-EVT-002", "FAM-EVT-003"]
        assert profile["familiarity_level"] == "UNKNOWN"
