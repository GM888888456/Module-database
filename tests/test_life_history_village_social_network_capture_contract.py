import json
from pathlib import Path

ROOT = Path(__file__).parents[1]
LIFE = ROOT / "seed" / "life_history"


def load():
    return json.loads((LIFE / "village_social_network_capture.json").read_text(encoding="utf-8"))


def test_social_relation_types_are_not_collapsed():
    data = load()
    types = {item["type"] for item in data["relation_types"]}
    assert {"SAME_VILLAGE", "NEIGHBOR", "BIOLOGICAL_KINSHIP", "PLAYMATE", "CAREGIVER", "HOUSEHOLD_MEMBER"} <= types
    rules = data["relationship_record_contract"]["rules"]
    assert any("同村不等于邻居、亲戚、朋友或玩伴" in rule for rule in rules)


def test_unknown_slots_do_not_create_people_or_edges():
    data = load()
    graph = data["current_confirmed_graph"]
    assert graph["person_entities"] == []
    assert graph["relationship_edges"] == []
    assert graph["interaction_events"] == []
    assert all(item["status"] == "UNKNOWN" for item in data["unresolved_capture_slots"])


def test_relationship_edges_require_two_resolved_people_and_evidence():
    data = load()
    rules = data["relationship_record_contract"]["rules"]
    assert any("两端必须是已解析人物实体" in rule for rule in rules)
    assert "evidence_refs" in data["relationship_record_contract"]["required"]


def test_event_time_recorded_time_and_causality_are_separate():
    data = load()
    contract = data["interaction_event_contract"]
    assert "event_time" in contract["required"]
    assert "recorded_time" in contract["required"]
    assert "causal_links" in contract["required"]
    assert "parallel_event_group" in contract["required"]
    assert any("时间先后不等于因果" in rule for rule in contract["rules"])


def test_evidence_channels_distinguish_subject_and_project_knowledge():
    data = load()
    evidence = data["evidence_contract"]
    assert {"SUBJECT", "PROJECT"} == set(evidence["knowledge_holder"])
    assert {"FRIEND_TOLD", "FAMILY_TOLD", "WEB_SEARCH", "READING", "USER_SUPPLIED_ACCOUNT"} <= set(evidence["acquisition_channels"])
    assert "UNKNOWN" in evidence["subject_witness_roles"]
    assert any("不能写成SUBJECT本人知道或亲历" in rule for rule in evidence["rules"])


def test_unknown_is_not_absence_and_local_culture_is_not_personal_memory():
    data = load()
    rules = data["integrity_rules"]
    assert any("UNKNOWN、ABSENT_CONFIRMED" in rule for rule in rules)
    assert any("不得按地域、民族、姓氏、村庄习俗推断" in rule for rule in rules)
