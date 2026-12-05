import json
from pathlib import Path

ROOT = Path(__file__).parents[1]
LIFE = ROOT / "seed" / "life_history"


def load(path):
    return json.loads((LIFE / path).read_text(encoding="utf-8"))


def test_b00_b01_handoff_anchors_resolve_to_unique_canonical_facts():
    registry = load("canonical_fact_registry.json")
    stage = load("stages/pre_primary.json")
    contract = load("b00_b01_handoff_contract.json")
    ids = [fact["fact_id"] for fact in registry["facts"]]
    assert len(ids) == len(set(ids))
    for anchor in stage["confirmed_context_anchors"]:
        assert anchor["anchor_id"] in ids
        assert anchor["canonical_fact_ref"] == anchor["anchor_id"]
    assert contract["authority"]["source_of_truth"].endswith("canonical_fact_registry.json")


def test_b00_b01_context_sentence_is_split_into_atomic_facts():
    registry = load("canonical_fact_registry.json")
    by_id = {fact["fact_id"]: fact for fact in registry["facts"]}
    assert {"FACT-CONTEXT-001", "FACT-CONTEXT-002", "FACT-CONTEXT-003"} <= set(by_id)
    assert by_id["FACT-CONTEXT-001"]["title"] == "土家族"
    assert by_id["FACT-CONTEXT-002"]["title"] == "普通家庭"
    assert by_id["FACT-CONTEXT-003"]["title"] == "独生女"
    assert all(by_id[f]["source_event_id"] is None for f in (
        "FACT-CONTEXT-001", "FACT-CONTEXT-002", "FACT-CONTEXT-003"
    ))


def test_b00_b01_age_partition_and_unknowns_are_preserved():
    stage = load("stages/pre_primary.json")
    contract = load("b00_b01_handoff_contract.json")
    assert len(stage["periods"]) == 6
    assert stage["periods"][0]["known_event_refs"] == ["FACT-EXP-010"]
    assert contract["current_handoff"]["known_childhood_scene_memories"] == 0
    assert contract["current_handoff"]["unassigned_childhood_source_event_ids"] == ["EXP-001", "EXP-002", "EXP-017", "EXP-018", "EXP-019", "EXP-020", "EXP-021", "EXP-022", "EXP-023"]
    for period in stage["periods"]:
        assert all(track["status"] == "UNKNOWN" for track in period["tracks"])


def test_b00_b01_contract_preserves_provenance_and_no_backdating():
    contract = load("b00_b01_handoff_contract.json")
    rules = contract["projection_rules"]
    assert any("获知时间不能代替事件时间" in rule for rule in rules)
    assert any("knowledge_holder和acquisition_channel不可省略" in rule for rule in rules)
    assert any("不得为填满矩阵而制造" in rule for rule in rules)
    assert "DISPUTED" in " ".join(rules)
