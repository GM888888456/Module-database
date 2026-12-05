import json
from pathlib import Path

ROOT = Path(__file__).parents[1]
LIFE = ROOT / "seed" / "life_history"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_village_capture_period_matches_pre_primary_stage():
    village = read_json(LIFE / "village_social_network_capture.json")
    stage = read_json(LIFE / "stages" / "pre_primary.json")
    periods = stage["periods"]
    assert village["scope"]["start"] == periods[0]["time"]["start"]
    assert village["scope"]["end"] == periods[-1]["time"]["end"]
    assert village["scope"]["stage"] == "PRE_PRIMARY"


def test_village_relation_type_ids_are_unique_and_retrievable():
    village = read_json(LIFE / "village_social_network_capture.json")
    relation_types = [item["type"] for item in village["relation_types"]]
    assert len(relation_types) == len(set(relation_types))
    for route in village["retrieval"]["route_by_question"].values():
        assert route


def test_social_capture_does_not_duplicate_family_identity_registry():
    village = read_json(LIFE / "village_social_network_capture.json")
    family = read_json(LIFE / "shen_xinmo_family_network.json")
    assert village["current_confirmed_graph"]["person_entities"] == []
    assert village["current_confirmed_graph"]["relationship_edges"] == []
    assert family["entity_registry_contract"]["person_entities"]
    assert "人物身份存在但姓名未知时" in " ".join(village["relationship_record_contract"]["rules"])


def test_no_unknown_social_slot_is_promoted_to_an_absence_claim():
    village = read_json(LIFE / "village_social_network_capture.json")
    slots = village["unresolved_capture_slots"]
    assert slots
    assert all(slot["status"] == "UNKNOWN" for slot in slots)
    assert "UNKNOWN、ABSENT_CONFIRMED、NOT_APPLICABLE、DISPUTED必须区分。" in village["integrity_rules"]
