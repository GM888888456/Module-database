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
    assert set(facts["EXP-019"]["source_alias_refs"]) == {"FAM-FACT-006", "FAM-EVT-001"}
    assert set(facts["EXP-020"]["source_alias_refs"]) == {"FAM-FACT-006", "FAM-EVT-001"}
    assert set(facts["EXP-022"]["source_alias_refs"]) == {"FAM-FACT-007", "FAM-EVT-002"}
    assert set(facts["EXP-023"]["source_alias_refs"]) == {"FAM-FACT-008", "FAM-EVT-003"}
    assert set(facts["EXP-021"]["source_alias_refs"]) == {"FAM-FACT-009", "FAM-EVT-004"}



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
    for person_id in expected_targets:
        assert person_id not in events["FAM-EVT-001"]["participant_person_refs"]
        assert person_id not in events["FAM-EVT-002"]["participant_person_refs"]
        assert person_id in events["FAM-EVT-003"]["participant_person_refs"]
    assert events["FAM-EVT-004"]["host_identity_status"] == "UNKNOWN_NO_HOST_PERSON_NODE_CREATED"
    for person_id in expected_targets:
        profile = next(x for x in contact["member_contact_profiles"] if x["person_ref"] == person_id)
        assert profile["linked_event_refs"] == ["FAM-EVT-003"]
        assert profile["familiarity_level"] == "UNKNOWN"



def test_family_fact_ids_resolve_to_canonical_facts_or_explicit_policy_scope():
    family = load("family_kinship_and_burial_memory_model.json")
    registry = load("canonical_fact_registry.json")
    mappings = {x["source_fact_id"]: x for x in family["cross_model_fact_mapping"]["mappings"]}
    by_id = {x["fact_id"]: x for x in registry["facts"]}
    expected = {
        "FAM-FACT-001": ["FACT-CONTEXT-003"],
        "FAM-FACT-004": ["FACT-FAMILY-CARE-001"],
        "FAM-FACT-005": ["FACT-FAMILY-WORK-001"],
        "FAM-FACT-006": ["FACT-FAMILY-NEWYEAR-RETURN-001", "FACT-FAMILY-NEWYEAR-VISITS-001"],
        "FAM-FACT-007": ["FACT-FAMILY-SUMMER-VISITS-001"],
        "FAM-FACT-008": ["FACT-FAMILY-MATERNAL-GP-VISITS-001"],
        "FAM-FACT-009": ["FACT-FAMILY-BANQUETS-001"],
    }
    for source_id, targets in expected.items():
        assert mappings[source_id]["canonical_fact_refs"] == targets
        assert all(target in by_id for target in targets)
    assert mappings["FAM-FACT-002"]["mapping_type"] == "KINSHIP_GRAPH_CANONICAL_ONLY"
    assert mappings["FAM-FACT-003"]["mapping_type"] == "KINSHIP_GRAPH_CANONICAL_ONLY"
    assert mappings["FAM-FACT-010"]["mapping_type"] == "MEMORY_SCOPE_POLICY_ONLY"
    assert mappings["FAM-FACT-011"]["mapping_type"] == "MEMORY_SCOPE_POLICY_ONLY"
    assert by_id["FACT-FAMILY-CARE-001"]["source_alias_refs"] == ["FAM-FACT-004"]
    assert by_id["FACT-FAMILY-WORK-001"]["source_alias_refs"] == ["FAM-FACT-005"]


def test_family_event_person_and_lineage_references_resolve():
    family = load("family_kinship_and_burial_memory_model.json")
    events = load("family_interaction_event_ledger_model.json")
    valid_people = {x["person_id"] for x in family["person_nodes"]}
    valid_people.add(family["subject_anchor"]["person_id"])
    valid_lineages = {x["lineage_id"] for x in family["lineage_models"].values()}
    for event in events["known_event_records"]:
        for field in ("participant_person_refs", "visit_target_person_refs", "visitor_person_refs", "recipient_person_refs", "host_person_refs"):
            assert set(event.get(field, [])) <= valid_people
        assert set(event.get("related_family_branch_refs", [])) <= valid_lineages



def test_contact_profiles_link_only_supported_family_fact_sources():
    family = load("family_kinship_and_burial_memory_model.json")
    contact = load("family_member_contact_familiarity_ledger.json")
    valid_fact_ids = {x["fact_id"] for x in family["known_facts"]["confirmed"]}
    for profile in contact["member_contact_profiles"]:
        assert set(profile.get("linked_fact_refs", [])) <= valid_fact_ids
    maternal = {
        "PERSON-SHEN-XINMO-MATERNAL-GRANDFATHER",
        "PERSON-SHEN-XINMO-MATERNAL-GRANDMOTHER",
    }
    for profile in contact["member_contact_profiles"]:
        if profile["person_ref"] in maternal:
            assert set(profile["linked_fact_refs"]) == {"FAM-FACT-008"}
            assert profile["familiarity_level"] == "UNKNOWN"
            assert profile["knows_face_status"] == "UNKNOWN"
            assert profile["contact_frequency"] == "UNKNOWN"



def test_undated_relationship_and_reading_memories_remain_outside_pre_primary():
    ledger = load("shen_xinmo_experience_ledger.json")
    stage = load("stages/pre_primary.json")
    matrix = load("stages/pre_primary_capture_matrix.json")
    handoff = load("b00_b01_handoff_contract.json")["current_handoff"]
    events = {x["event_id"]: x for x in ledger["events"]}
    for event_id in ("EXP-001", "EXP-002"):
        assert events[event_id]["life_stage"] == "UNKNOWN"
        assert events[event_id]["time"]["precision"] == "UNKNOWN"
        assert event_id not in {x["source_event_id"] for x in stage["unassigned_childhood_anchors"]}
        assert event_id not in {x["source_event_id"] for x in matrix["shared_unassigned_anchors"]}
        assert event_id in handoff["childhood_age_unknown_source_event_ids"]



def test_family_spouse_refs_match_edges_and_unconfirmed_core_pairs_stay_unknown():
    family = load("family_kinship_and_burial_memory_model.json")
    nodes = {x["person_id"]: x for x in family["person_nodes"]}
    spouse_edges = {
        (x["source_person_id"], x["target_person_id"])
        for x in family["person_relationship_edges"]
        if x["relation_type"] == "SPOUSE_OF"
    }
    for person in nodes.values():
        for spouse_id in person.get("spouse_refs", []):
            assert spouse_id in nodes
            assert (person["person_id"], spouse_id) in spouse_edges or (spouse_id, person["person_id"]) in spouse_edges
            assert person["person_id"] in nodes[spouse_id].get("spouse_refs", [])
    core = (
        "PERSON-SHEN-XINMO-FATHER",
        "PERSON-SHEN-XINMO-MOTHER",
        "PERSON-SHEN-XINMO-PATERNAL-GRANDFATHER",
        "PERSON-SHEN-XINMO-PATERNAL-GRANDMOTHER",
        "PERSON-SHEN-XINMO-MATERNAL-GRANDFATHER",
        "PERSON-SHEN-XINMO-MATERNAL-GRANDMOTHER",
    )
    for person_id in core:
        assert nodes[person_id]["spouse_refs"] == []
        assert nodes[person_id]["spouse_relationship_status"] == "UNKNOWN_NOT_EXPLICITLY_CONFIRMED"
    assert len(spouse_edges) == 12
