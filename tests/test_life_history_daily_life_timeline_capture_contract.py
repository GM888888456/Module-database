import json
from pathlib import Path

ROOT = Path(__file__).parents[1]
LIFE = ROOT / "seed" / "life_history"


def load(name):
    return json.loads((LIFE / name).read_text(encoding="utf-8"))


def test_daily_life_capture_covers_core_lived_experience_domains():
    data = load("daily_life_timeline_capture.json")
    domains = {item["domain"] for item in data["domain_catalog"]}
    assert {
        "FOOD_AND_DRINK", "SLEEP_AND_REST", "LANGUAGE_AND_COMMUNICATION",
        "FAMILY_INTERACTION", "PLAY_AND_TOYS", "READING_AND_STORIES",
        "FESTIVALS_AND_RITUALS", "TRAVEL_AND_VISITS", "HOUSEHOLD_CONTRIBUTION",
        "PERSONAL_SPACE_AND_BELONGINGS", "SEASONS_WEATHER_AND_ENVIRONMENT",
        "MOVEMENT_AND_OUTDOOR_ACTIVITY", "CARE_AND_HEALTH",
        "EARLY_LEARNING_AND_CURIOSITY", "MEDIA_AND_SENSORY_EXPOSURE",
        "ROUTINES_AND_TRANSITIONS",
    } <= domains


def test_single_events_habits_stage_patterns_and_conditions_are_distinct():
    data = load("daily_life_timeline_capture.json")
    kinds = {item["kind"] for item in data["record_kinds"]}
    assert {"SINGLE_EVENT", "RECURRING_HABIT", "LIFE_STAGE_PATTERN", "TRANSITION", "CONDITION"} <= kinds
    contract = data["time_model"]
    assert {"frequency", "valid_from", "valid_to", "exceptions"} <= set(contract["recurrence_fields"])
    assert any("单次行为升级为习惯" in rule for rule in contract["rules"])


def test_event_time_acquisition_time_and_record_time_are_separate():
    data = load("daily_life_timeline_capture.json")
    required = data["record_contract"]["required"]
    assert {"event_time", "recorded_time", "acquired_time"} <= set(required)
    assert "UNKNOWN" in data["time_model"]["precision_levels"]


def test_subject_and_project_knowledge_and_witness_roles_are_separate():
    data = load("daily_life_timeline_capture.json")
    contract = data["record_contract"]
    assert set(contract["knowledge_holder_values"]) == {"SUBJECT", "PROJECT"}
    assert {"PARTICIPANT", "DIRECT_WITNESS", "INDIRECTLY_INFORMED", "NOT_INVOLVED", "UNKNOWN"} <= set(contract["witness_role_values"])
    assert any("不能写成主体本人知道" in rule for rule in contract["rules"])


def test_unknown_and_conflicting_evidence_are_preserved_without_fabrication():
    data = load("daily_life_timeline_capture.json")
    assert data["current_confirmed_records"] == []
    assert data["unresolved_capture_status"]["all_domains_default"] == "UNKNOWN"
    assert "DISPUTED" in data["record_contract"]["status_values"]
    assert any("未知不等于没有" in rule for rule in data["record_contract"]["rules"])


def test_local_culture_and_family_background_cannot_become_personal_memories():
    data = load("daily_life_timeline_capture.json")
    rules = data["integrity_rules"]
    assert any("一般生活方式写成沈心沫的个人经历" in rule for rule in rules)
    assert any("家庭经济背景推导" in rule for rule in rules)


def test_parallel_events_and_causality_are_independent():
    data = load("daily_life_timeline_capture.json")
    links = data["relation_and_event_links"]
    assert "parallel_event_group" in links
    assert "causal_links" in links
    assert "BEFORE" in links["temporal_links"]
    assert any("时间先后、同时发生、相关性和因果" in rule for rule in links["causal_links"].values())


def test_daily_life_scope_matches_pre_primary_and_village_capture():
    data = load("daily_life_timeline_capture.json")
    stage = load("stages/pre_primary.json")
    village = load("village_social_network_capture.json")
    assert data["scope"]["start"] == stage["periods"][0]["time"]["start"] == village["scope"]["start"]
    assert data["scope"]["end"] == stage["periods"][-1]["time"]["end"] == village["scope"]["end"]
    assert data["scope"]["stage"] == "PRE_PRIMARY"
    assert data["scope"]["capture_matrix_ref"] == "seed/life_history/stages/pre_primary_capture_matrix.json"
