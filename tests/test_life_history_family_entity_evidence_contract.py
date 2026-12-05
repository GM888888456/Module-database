import json
from pathlib import Path

ROOT = Path(__file__).parents[1]
LIFE = ROOT / "seed" / "life_history"


def load():
    return json.loads((LIFE / "shen_xinmo_family_network.json").read_text(encoding="utf-8"))


def test_family_entities_only_contain_identity_resolved_people():
    data = load()
    entities = data["entity_registry_contract"]["person_entities"]
    ids = {item["entity_id"] for item in entities}
    assert len(ids) == len(entities)
    assert {item["canonical_name"] for item in entities} == {"沈心沫", "墨辞烟"}
    assert all(item["entity_status"] == "CONFIRMED" for item in entities)
    assert not any(item["canonical_name"] is None for item in entities)
    assert len(data["entity_registry_contract"]["unresolved_person_slots"]) >= 10


def test_family_evidence_keeps_project_knowledge_separate_from_subject_memory():
    data = load()
    evidence = data["evidence_registry_contract"]["evidence_records"]
    assert len({item["evidence_id"] for item in evidence}) == len(evidence)
    assert all(item["knowledge_holder"] == "PROJECT" for item in evidence)
    assert all(item["acquisition_channel"] == "USER_SUPPLIED_ACCOUNT" for item in evidence)
    assert all(item["subject_witness_role"] == "UNKNOWN" for item in evidence)
    assert "SELF_RECOLLECTION" in data["evidence_registry_contract"]["acquisition_channels"]


def test_adult_spouse_edge_is_not_projected_into_pre_primary_childhood():
    data = load()
    edges = data["relationship_instance_registry"]["records"]
    assert len(edges) == 1
    edge = edges[0]
    assert edge["relation_type"] == "SPOUSE"
    assert edge["valid_time"]["age_year"] == 25
    assert edge["stage_projection"] == "AGE_25_ONLY"
    pre = data["pre_primary_family_capture"]
    assert pre["childhood_person_entities"] == []
    assert pre["childhood_relationship_edges"] == []


def test_family_relationship_edges_require_resolved_endpoints_and_evidence():
    data = load()
    entities = {item["entity_id"] for item in data["entity_registry_contract"]["person_entities"]}
    for edge in data["relationship_instance_registry"]["records"]:
        assert edge["from_entity"] in entities
        assert edge["to_entity"] in entities
        assert edge["evidence_refs"]
        assert all(ref in {e["evidence_id"] for e in data["evidence_registry_contract"]["evidence_records"]}
                   for ref in edge["evidence_refs"])
        assert edge["valid_time"] is not None
        assert edge["recorded_time"] is not None


def test_family_event_ledger_preserves_project_knowledge_and_subject_viewpoint():
    ledger = json.loads((LIFE / "family_interaction_event_ledger_model.json").read_text(encoding="utf-8"))
    schema = ledger["event_schema"]
    required = set(schema["required_fields"])
    assert {"knowledge_holder", "acquisition_channel", "informant_or_source",
            "original_witness", "subject_witness_role", "learned_at"} <= required
    assert set(schema["knowledge_holder_values"]) == {"SUBJECT", "PROJECT"}
    for event in ledger["known_event_records"]:
        assert event["knowledge_holder"] == "PROJECT"
        assert event["acquisition_channel"] == "USER_SUPPLIED_ACCOUNT"
        assert event["informant_or_source"]
        assert event["original_witness"] == "UNKNOWN"
        assert event["subject_witness_role"] == "UNKNOWN"
        assert event["learned_at"] == "2026-12-05"
        assert event["recorded_at"] == "2026-12-05"
        assert event["source_person_ref"] is None

def test_direct_contact_links_only_reference_events_with_person_as_participant():
    contacts = json.loads((LIFE / "family_member_contact_familiarity_ledger.json").read_text(encoding="utf-8"))
    events = json.loads((LIFE / "family_interaction_event_ledger_model.json").read_text(encoding="utf-8"))
    event_by_id = {item["event_id"]: item for item in events["known_event_records"]}

    for profile in contacts["member_contact_profiles"]:
        for event_ref in profile["linked_event_refs"]:
            assert event_ref in event_by_id
            assert profile["person_ref"] in event_by_id[event_ref]["participant_person_refs"]

    for person_ref in (
        "PERSON-SHEN-XINMO-MATERNAL-GRANDFATHER",
        "PERSON-SHEN-XINMO-MATERNAL-GRANDMOTHER",
    ):
        profile = next(item for item in contacts["member_contact_profiles"] if item["person_ref"] == person_ref)
        assert profile["linked_event_refs"] == ["FAM-EVT-003"]
        assert profile["linked_fact_refs"] == ["FAM-FACT-008"]
