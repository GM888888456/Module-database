import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC_PATH = ROOT / "seed/life_history/temporal_event_orchestration_graph.json"


def load_doc():
    return json.loads(DOC_PATH.read_text(encoding="utf-8"))


def test_graph_scope_matches_pre_primary_birth_to_sixth_birthday_window():
    doc = load_doc()
    assert doc["scope"]["start"] == "2001-05-20"
    assert doc["scope"]["end"] == "2007-05-19"
    assert len(doc["temporal_model"]["age_year_windows"]) == 6


def test_time_precision_supports_fine_and_unknown_granularity():
    precision = set(load_doc()["temporal_model"]["precision_levels"])
    assert {"EXACT_DATETIME", "DATE", "MONTH", "SEASON", "YEAR", "AGE_YEAR", "RELATIVE_ORDER_ONLY", "UNKNOWN"} <= precision


def test_event_acquisition_and_recording_time_are_independent_axes():
    doc = load_doc()
    assert set(doc["temporal_model"]["required_time_axes"]) == {"event_time", "acquired_time", "recorded_time"}


def test_parallel_and_overlapping_events_are_supported_without_serialization():
    doc = load_doc()
    patterns = set(doc["concurrency_and_workflow_model"]["supported_patterns"])
    relations = set(doc["temporal_relation_graph"]["relation_types"])
    assert {"PARALLEL", "ALTERNATING", "NESTED", "MULTI_ACTOR_INDEPENDENT"} <= patterns
    assert {"OVERLAPS", "CONCURRENT_WITH"} <= relations
    assert any("不强制" in rule for rule in doc["design_principles"])


def test_nested_alternating_interrupted_and_resumed_events_are_distinct():
    doc = load_doc()
    relations = set(doc["temporal_relation_graph"]["relation_types"])
    assert {"DURING", "CONTAINS", "ALTERNATES_WITH", "INTERRUPTS", "RESUMES"} <= relations


def test_recurrence_patterns_preserve_frequency_and_exceptions():
    model = load_doc()["recurrence_and_routine_model"]
    assert {"frequency_expression", "valid_interval", "exceptions", "interruptions", "resumption_refs"} <= set(model["pattern_fields"])
    assert "单次行为推断" in " ".join(model["rules"])


def test_temporal_order_does_not_automatically_create_causal_edges():
    doc = load_doc()
    temporal = doc["temporal_relation_graph"]["relation_types"]
    causal = doc["causal_relation_graph"]["relation_types"]
    assert "BEFORE" in temporal and "CAUSES" not in temporal
    assert "CAUSES" in causal
    assert any("不构成因果" in rule or "不得自动生成CAUSES" in rule for rule in doc["temporal_relation_graph"]["constraints"])


def test_causal_edges_require_mechanism_evidence_and_alternatives():
    causal = load_doc()["causal_relation_graph"]
    assert {"proposed_mechanism", "evidence_refs", "alternative_explanations", "counter_evidence_refs"} <= set(causal["edge_fields"])


def test_subject_and_project_knowledge_and_multiple_sources_are_distinguished():
    evidence = load_doc()["evidence_and_knowledge_contract"]
    assert set(evidence["knowledge_holder"]) == {"SUBJECT", "PROJECT"}
    assert {"FRIEND_TOLD", "FAMILY_TOLD", "WEB_SEARCH", "SELF_RECOLLECTION", "INFERENCE"} <= set(evidence["acquisition_channels"])
    assert {"informant_or_source", "original_witness", "subject_witness_role"} <= set(evidence["evidence_fields"])


def test_multi_person_events_and_time_varying_roles_are_supported():
    participant = load_doc()["event_model"]["participant_model"]
    assert {"SUBJECT", "CAREGIVER", "OBSERVER", "INFORMANT", "UNKNOWN"} <= set(participant["roles"])
    assert "role_validity" in participant


def test_cross_domain_references_reuse_one_event_identity():
    contract = load_doc()["cross_domain_reference_contract"]
    assert "seed/life_history/interpersonal_interaction_episode_capture.json" in contract["allowed_refs"]
    assert any("禁止复制" in rule for rule in contract["rules"])


def test_empty_capture_slots_preserve_unknown_without_inventing_events():
    doc = load_doc()
    state = doc["current_verified_state"]
    slots = doc["capture_matrix"]["age_slots"]
    assert state["confirmed_event_count"] == 0
    assert state["event_nodes"] == []
    assert len(slots) == 6
    assert all(slot["status"] == "UNKNOWN" and slot["event_refs"] == [] for slot in slots)


def test_holiday_calendar_does_not_prove_personal_participation():
    policy = load_doc()["calendar_and_public_context"]["personal_participation_rule"]
    assert "不能证明沈心沫参加" in policy


def test_database_keeps_temporal_relations_out_of_the_causal_graph():
    migration = (ROOT / "migrations/037_separate_temporal_event_relations.sql").read_text(encoding="utf-8")
    assert "CREATE TABLE life_history_event_relations" in migration
    assert "PRECEDES" in migration and "OVERLAPS" in migration
    assert "temporal precedence graph cannot contain a directed cycle" in migration
    assert "causal event graph cannot contain a directed cycle" in migration
    causal_constraint = migration.split("ADD CONSTRAINT life_history_event_causality_relation_type_check", 1)[1]
    assert "'PRECEDES'" not in causal_constraint.split("));", 1)[0]
    assert "'OVERLAPS'" not in causal_constraint.split("));", 1)[0]
    assert "legacy_causality_id" in migration
    assert "legacy_metadata" in migration
