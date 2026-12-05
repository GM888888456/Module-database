import json
from pathlib import Path

ROOT = Path(__file__).parents[1]
LIFE = ROOT / "seed" / "life_history"


def read_json(path):
    return json.loads((LIFE / path).read_text(encoding="utf-8"))


def test_family_evidence_links_back_to_b00_canonical_facts_or_resolved_people():
    family = read_json("shen_xinmo_family_network.json")
    registry = read_json("canonical_fact_registry.json")
    canonical_ids = {item["fact_id"] for item in registry["facts"]}
    person_ids = {item["entity_id"] for item in family["entity_registry_contract"]["person_entities"]}
    for evidence in family["evidence_registry_contract"]["evidence_records"]:
        assert evidence["claim_ref"] in canonical_ids | person_ids


def test_pre_primary_family_evidence_refs_resolve_and_are_not_childhood_memories():
    family = read_json("shen_xinmo_family_network.json")
    evidence_ids = {item["evidence_id"] for item in family["evidence_registry_contract"]["evidence_records"]}
    pre = family["pre_primary_family_capture"]
    assert set(pre["evidence_refs"]) <= evidence_ids
    assert pre["childhood_person_entities"] == []
    assert pre["childhood_relationship_edges"] == []
    assert pre["identity_resolution_status"] == "NO_CONFIRMED_RELATIVES_NAMED_OR_RESOLVED"


def test_family_edge_is_scoped_to_age_25_and_has_resolved_evidence():
    family = read_json("shen_xinmo_family_network.json")
    people = {item["entity_id"] for item in family["entity_registry_contract"]["person_entities"]}
    evidence = {item["evidence_id"] for item in family["evidence_registry_contract"]["evidence_records"]}
    for edge in family["relationship_instance_registry"]["records"]:
        assert edge["from_entity"] in people and edge["to_entity"] in people
        assert set(edge["evidence_refs"]) <= evidence
        assert edge["stage_projection"] == "AGE_25_ONLY"
