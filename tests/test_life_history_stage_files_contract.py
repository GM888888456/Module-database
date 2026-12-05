# -*- coding: utf-8 -*-
"""0–25岁分阶段人生记忆文件（B02–B07）的结构契约。

这些文件是阶段投影：只把已确认事实放入有证据支持的时间位置；
未知保持 UNKNOWN，不发明人物、日期、事件或场景。
"""
import json
from pathlib import Path

ROOT = Path(__file__).parents[1]
LIFE = ROOT / "seed/life_history"
STAGES = LIFE / "stages"

SUBJECT = "沈心沫"

# 阶段文件 → (record_kind, 期望槽位数, 必须引用的 canonical fact ids)
EXPECTED = {
    "primary.json": ("PRIMARY_TERM_LIFE_HISTORY", 12, {"FACT-EXP-012"}),
    "middle.json": ("MIDDLE_TERM_LIFE_HISTORY", 6, {"FACT-EXP-003", "FACT-EXP-013"}),
    "high.json": ("HIGH_TERM_LIFE_HISTORY", 6, {"FACT-EXP-014"}),
    "university.json": ("UNIVERSITY_MONTH_LIFE_HISTORY", 48, {"FACT-EXP-004"}),
    "age_23_24.json": ("AGE_23_24_YEAR_LIFE_HISTORY", 2, set()),
    "age_25_daily.json": ("AGE25_DAILY_LIFE_HISTORY", 1, {"FACT-EXP-008"}),
}

REGISTRY_FACTS = {
    fact["fact_id"]
    for fact in json.loads((LIFE / "canonical_fact_registry.json").read_text(encoding="utf-8"))["facts"]
}

LEDGER_EVENTS = {
    event["event_id"]
    for event in json.loads((LIFE / "shen_xinmo_experience_ledger.json").read_text(encoding="utf-8"))["events"]
}

TIMELINE_SLOTS = {
    slot["slot_id"]
    for slot in json.loads((LIFE / "shen_xinmo_timeline_0_25.json").read_text(encoding="utf-8"))["slots"]
}


def _load(name):
    return json.loads((STAGES / name).read_text(encoding="utf-8"))


def test_stage_files_cover_expected_record_kinds_and_slots():
    for name, (kind, slot_count, _) in EXPECTED.items():
        data = _load(name)
        assert data["subject"] == SUBJECT
        assert data["record_kind"] == kind
        assert data["coverage"]["period_count"] == slot_count
        assert len(data["periods"]) == slot_count


def test_stage_period_ids_match_timeline_slots():
    for name, (_, _, _) in EXPECTED.items():
        data = _load(name)
        for period in data["periods"]:
            assert period["slot_ref"] in TIMELINE_SLOTS, f"{name}: {period['slot_ref']}"
            assert period.get("note"), f"{name}: period {period['period_id']} 缺少说明"


def test_stage_anchors_reference_only_canonical_facts_and_ledger_events():
    for name, (_, _, expected_facts) in EXPECTED.items():
        data = _load(name)
        referenced = set()
        for anchor in data.get("confirmed_context_anchors", []):
            assert anchor["verification"] == "USER_CONFIRMED"
            assert anchor["source_ref"]
            fact_ref = anchor.get("canonical_fact_ref")
            if fact_ref:
                assert fact_ref in REGISTRY_FACTS, f"{name}: {fact_ref}"
                referenced.add(fact_ref)
            for event_id in anchor.get("experience_event_ids", []):
                assert event_id in LEDGER_EVENTS, f"{name}: {event_id}"
        if expected_facts:
            assert referenced == expected_facts, f"{name}: {sorted(referenced)}"


def test_stage_unassigned_anchors_keep_confirmed_facts_out_of_periods():
    for name, (_, _, _) in EXPECTED.items():
        data = _load(name)
        for anchor in data.get("unassigned_childhood_anchors", []):
            assert anchor["canonical_fact_ref"] in REGISTRY_FACTS
            assert anchor["source_event_id"] in LEDGER_EVENTS
            assert anchor["status"].startswith("CONFIRMED")
            assert anchor.get("period_assignment", "").endswith(("ONLY", "CONTEXT", "TRANSITION", "BACKGROUND"))


def test_stage_completeness_never_claims_unknown_as_memory():
    for name, (_, _, _) in EXPECTED.items():
        data = _load(name)
        completeness = data["completeness"]
        assert completeness["personal_scene_memories"] == 0
        assert completeness["unknown_period_slots"] == completeness["period_slots"]
        assert "UNKNOWN" in completeness["note"] or "未知" in completeness["note"]


def test_stage_integrity_rules_forbid_fabrication():
    for name, (_, _, _) in EXPECTED.items():
        data = _load(name)
        rules = " ".join(data["integrity_rules"])
        assert "UNKNOWN" in rules or "未知" in rules
        assert "不虚构" in rules or "不得" in rules or "不编造" in rules


def test_stage_files_declare_handoff_contract():
    for name, (_, _, _) in EXPECTED.items():
        data = _load(name)
        assert data["handoff_contract_ref"] == "seed/life_history/b00_b01_handoff_contract.json"


def test_age25_daily_window_is_196_days_and_all_unknown():
    data = _load("age_25_daily.json")
    index = data["daily_capture_index"]
    assert index["window_start"] == "2026-05-20"
    assert index["window_end"] == "2026-12-01"
    assert index["day_count"] == 196
    assert index["status"] == "ALL_UNKNOWN"
    assert data["completeness"]["daily_capture_days"] == 196


def test_composite_summary_is_not_counted_as_independent_event():
    data = _load("age_25_daily.json")
    anchor = data["confirmed_context_anchors"][0]
    assert set(anchor["experience_event_ids"]) == {"EXP-008", "EXP-015", "EXP-016"}
    assert "EXP-008 是合并摘要" in " ".join(data["integrity_rules"])
