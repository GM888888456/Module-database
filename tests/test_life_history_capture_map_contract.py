import json
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).parents[1]
LIFE = ROOT / "seed/life_history"


def test_capture_map_covers_all_81_macro_slots_in_expected_life_stages():
    timeline = json.loads((LIFE / "shen_xinmo_timeline_0_25.json").read_text(encoding="utf-8"))
    capture = json.loads((LIFE / "shen_xinmo_life_history_capture_map.json").read_text(encoding="utf-8"))
    indexed = {slot_id for stage in capture["stage_specs"] for slot_id in stage["slot_ids"]}
    actual = {slot["slot_id"] for slot in timeline["slots"]}
    assert len(actual) == 81
    assert indexed == actual
    assert sum(stage["expected_slot_count"] for stage in capture["stage_specs"]) == 81
    assert len(capture["track_capture_catalog"]) == 9
    assert set(capture["track_capture_catalog"]) == set(timeline["life_tracks"])


def test_capture_map_has_stage_specific_questions_and_unknown_policy():
    capture = json.loads((LIFE / "shen_xinmo_life_history_capture_map.json").read_text(encoding="utf-8"))
    expected = {
        "PRE_PRIMARY": 6, "PRIMARY": 12, "MIDDLE": 6, "HIGH": 6,
        "UNIVERSITY": 48, "EARLY_ADULT_23_24": 2, "AGE_25": 1,
    }
    assert {x["stage"]: x["expected_slot_count"] for x in capture["stage_specs"]} == expected
    for stage in capture["stage_specs"]:
        assert stage["focus"]
        assert "UNKNOWN" in stage["unknown_policy"]
    for track in capture["track_capture_catalog"].values():
        assert track["fields"] and track["questions"]


def test_age_25_has_one_explicit_daily_capture_slot_for_every_day_to_cutoff():
    capture = json.loads((LIFE / "shen_xinmo_life_history_capture_map.json").read_text(encoding="utf-8"))
    daily = capture["age_25_daily_capture"]
    start = date.fromisoformat(daily["coverage_start"])
    end = date.fromisoformat(daily["coverage_end"])
    expected = (end - start).days + 1
    assert expected == daily["day_count"] == len(daily["dates"]) == 196
    assert daily["dates"][0]["calendar_date"] == "2026-05-20"
    assert daily["dates"][-1]["calendar_date"] == "2026-12-01"
    assert all(x["status"] == "UNKNOWN" and not x["event_ids"] for x in daily["dates"])
    assert all((start + timedelta(days=i)).isoformat() == x["calendar_date"] for i, x in enumerate(daily["dates"]))


def test_capture_contract_separates_event_time_knowledge_time_and_recollection_time():
    capture = json.loads((LIFE / "shen_xinmo_life_history_capture_map.json").read_text(encoding="utf-8"))
    assert set(capture["event_capture_contract"]["time_fields"]) == {
        "occurred_time", "learned_at", "recalled_at", "recorded_at"
    }
    assert "参与、见证、转述和受影响是不同角色" in capture["person_capture_contract"]["rules"]
    assert "不能为了故事感补写天气、对话、服饰、食物和心理活动" in capture["memory_scene_contract"]["rules"]

def test_bootstrap_projects_capture_prompts_as_proposed_retrieval_templates_not_facts():
    bootstrap = (ROOT / "src/amo_data/bootstrap_life_history.py").read_text(encoding="utf-8")
    assert "async def _bootstrap_capture_map_documents(" in bootstrap
    assert 'source_type="LIFE_HISTORY_CAPTURE_TEMPLATE"' in bootstrap
    assert 'verification="PROPOSED"' in bootstrap
    assert 'partition="GROWTH"' in bootstrap
    assert "purpose" in bootstrap and "retrieval_prompt_only_not_a_personal_fact" in bootstrap
    assert "uuid5(NAMESPACE_URL, stable_key)" in bootstrap
    assert 'created["capture_templates"] = await _bootstrap_capture_map_documents' in bootstrap
    assert "shen_xinmo_life_history_capture_map.json" in bootstrap
    assert "capture_map_seed" in bootstrap

def test_public_context_catalog_contains_only_read_sources_and_personal_inference_limits():
    data = json.loads((LIFE / "shen_xinmo_public_context_sources.json").read_text(encoding="utf-8"))
    assert data["subject"] == "沈心沫"
    assert len(data["sources"]) == 4
    for source in data["sources"]:
        assert source["url"].startswith("https://")
        assert source["acquisition_channel"] == "WEB_SEARCH"
        assert source["claims"] and source["limitations"]
        assert source["perspective"] == "PUBLIC_INFORMATION"
        assert any(any(token in limitation for token in ("不能", "不得", "不等于", "待核实", "未确认")) for limitation in source["limitations"])


def test_bootstrap_indexes_public_sources_as_context_not_personal_events():
    bootstrap = (ROOT / "src/amo_data/bootstrap_life_history.py").read_text(encoding="utf-8")
    assert "async def _bootstrap_public_context_sources(" in bootstrap
    assert 'source_type="PUBLIC_CONTEXT_SOURCE"' in bootstrap
    assert 'verification="OBSERVED"' in bootstrap
    assert "PUBLIC_INSTITUTIONAL_CONTEXT_NOT_SUBJECT_PERSONAL_EXPERIENCE" in bootstrap
    assert '"no_personal_inference": True' in bootstrap
    assert "shen_xinmo_public_context_sources.json" in bootstrap
    assert 'source_counts = await _bootstrap_public_context_sources' in bootstrap
    assert 'created["public_context_sources"] += source_counts[2]' in bootstrap

def test_public_context_sources_are_normalized_with_web_acquisition_and_not_personal_event_links():
    bootstrap = (ROOT / "src/amo_data/bootstrap_life_history.py").read_text(encoding="utf-8")
    helper_start = bootstrap.index("async def _bootstrap_public_context_sources(")
    helper_end = bootstrap.index("async def bootstrap_life_history(", helper_start)
    helper = bootstrap[helper_start:helper_end]
    assert "INSERT INTO life_history_knowledge_sources" in helper
    assert "INSERT INTO life_history_memory_acquisitions" in helper
    assert "'WEB_SEARCH','PUBLIC_INFORMATION'" in helper
    assert "'OBSERVED'" in helper
    assert "PUBLIC_INSTITUTIONAL_CONTEXT_NOT_SUBJECT_PERSONAL_EXPERIENCE" in helper
    assert "no_personal_inference" in helper
    assert "INSERT INTO timeline_events" not in helper
    assert "return created_sources, created_acquisitions, created_documents" in helper
