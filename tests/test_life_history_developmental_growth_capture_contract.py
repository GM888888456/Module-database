import json
from pathlib import Path

ROOT = Path(__file__).parents[1]
LIFE = ROOT / "seed" / "life_history"


def load(name):
    return json.loads((LIFE / name).read_text(encoding="utf-8"))


def test_development_domains_cover_language_cognition_motor_and_social_emotional_growth():
    data = load("developmental_growth_timeline_capture.json")
    domains = {item["domain"] for item in data["development_domains"]}
    assert {
        "LANGUAGE_DEVELOPMENT", "COGNITIVE_DEVELOPMENT", "MOTOR_DEVELOPMENT",
        "SOCIAL_DEVELOPMENT", "EMOTIONAL_DEVELOPMENT", "TEMPERAMENT_AND_BEHAVIOR",
        "AUTONOMY_AND_SELF_CARE", "LEARNING_AND_INTEREST",
        "MORAL_AND_RULE_UNDERSTANDING", "ATTACHMENT_AND_RELATIONSHIP_SKILLS",
    } <= domains


def test_growth_is_longitudinal_and_distinguishes_emergence_from_mastery():
    data = load("developmental_growth_timeline_capture.json")
    kinds = set(data["observation_model"]["record_types"])
    assert {"FIRST_OBSERVED_EMERGENCE", "REPEATED_DEMONSTRATION", "INDEPENDENT_MASTERY", "CONTEXT_DEPENDENT_PERFORMANCE", "REGRESSION_OR_LOSS"} <= kinds
    rules = data["observation_model"]["rules"]
    assert any("一次成功不能证明稳定掌握" in rule for rule in rules)
    assert any("提示、示范、协助" in rule for rule in rules)


def test_first_observed_time_is_not_claimed_as_true_onset():
    data = load("developmental_growth_timeline_capture.json")
    rules = data["temporal_model"]["rules"]
    assert any("首次观察时间不等于能力真正开始出现的时间" in rule for rule in rules)
    assert {"first_observed_at", "independent_mastery_at", "recorded_time", "acquired_time"} <= set(data["temporal_model"]["fields"])


def test_age_matrix_has_six_years_and_all_domains_unknown():
    data = load("developmental_growth_timeline_capture.json")
    periods = data["age_capture_matrix"]["age_periods"]
    assert len(periods) == 6
    assert [p["age_year"] for p in periods] == list(range(6))
    assert all(p["status"] == "UNKNOWN" for p in periods)
    assert all(slot["status"] == "UNKNOWN" for p in periods for slot in p["domain_slots"])


def test_teaching_and_causality_are_not_assumed():
    data = load("developmental_growth_timeline_capture.json")
    causal = data["learning_and_causality"]
    assert {"SUPPORTED", "PLAUSIBLE_UNCONFIRMED", "CORRELATION_ONLY", "UNKNOWN", "DISPUTED"} <= set(causal["causal_status_values"])
    assert any("不自动证明它导致" in rule for rule in causal["rules"])
    assert {"teacher_or_model_entity_ref", "teaching_method", "support_level"} <= set(causal["learning_event_fields"])


def test_subject_and_project_knowledge_are_separate():
    data = load("developmental_growth_timeline_capture.json")
    evidence = data["evidence_contract"]
    assert set(evidence["knowledge_holder"]) == {"SUBJECT", "PROJECT"}
    assert {"FRIEND_TOLD", "FAMILY_TOLD", "WEB_SEARCH", "DOCUMENT_REVIEW", "INFERENCE"} <= set(evidence["acquisition_channels"])
    assert "UNKNOWN" in evidence["witness_roles"]


def test_no_development_facts_are_fabricated_from_norms_or_adult_traits():
    data = load("developmental_growth_timeline_capture.json")
    assert data["current_confirmed_development_records"] == []
    assert data["unresolved_status"]["all_domains_default"] == "UNKNOWN"
    rules = data["integrity_rules"]
    assert any("年龄常模" in rule for rule in rules)
    assert any("成人时期性格或能力倒推" in rule for rule in rules)
    assert any("缺乏记录标记为能力缺失" in rule for rule in rules)


def test_development_scope_and_cross_domain_links_are_grounded():
    data = load("developmental_growth_timeline_capture.json")
    stage = load("stages/pre_primary.json")
    assert data["scope"]["start"] == stage["periods"][0]["time"]["start"]
    assert data["scope"]["end"] == stage["periods"][-1]["time"]["end"]
    assert data["scope"]["stage"] == "PRE_PRIMARY"
    assert data["scope"]["daily_life_ref"] == "seed/life_history/daily_life_timeline_capture.json"
    assert data["scope"]["family_network_ref"] == "seed/life_history/shen_xinmo_family_network.json"
