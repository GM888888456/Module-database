import json
from pathlib import Path

ROOT = Path(__file__).parents[1]


def test_family_network_keeps_three_generation_slots_unknown_without_inventing_relatives():
    data = json.loads((ROOT / "seed/life_history/shen_xinmo_family_network.json").read_text())
    assert data["confirmed_context"]["family_background"] == "普通家庭"
    assert data["confirmed_context"]["only_child"] is True
    assert len(data["generations"]) == 4
    names = [slot["name"] for generation in data["generations"] for slot in generation["slots"]]
    assert names.count("沈心沫") == 1
    assert all(name is None for name in names if name != "沈心沫")
    roles = [slot["role"] for generation in data["generations"] for slot in generation["slots"]]
    assert "PATERNAL_AUNTS_UNCLES" in roles
    assert "MATERNAL_AUNTS_UNCLES" in roles
    assert len(roles) == len(set(roles))
    assert "VILLAGE_KIN" in data["relationship_edge_contract"]["relation_types"]
    assert any("堂亲与表亲必须区分" in rule for rule in data["relationship_edge_contract"]["rules"])


def test_school_network_has_correct_granularity_and_unknown_people():
    data = json.loads((ROOT / "seed/life_history/shen_xinmo_school_network.json").read_text())
    assert [(x["school"], x["precision"], x["period_count"]) for x in data["confirmed_sequence"]] == [
        ("梅子小学", "TERM", 12),
        ("复兴中学", "TERM", 6),
        ("铜仁一中", "TERM", 6),
        ("御茶水女子大学", "MONTH", 48),
    ]
    assert "班主任与任课老师姓名" in data["current_known_gaps"]
    assert any("闺蜜是具体关系角色" in rule for rule in data["no_fabrication_rules"])
