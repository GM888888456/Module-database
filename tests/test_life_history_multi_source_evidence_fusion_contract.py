import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC_PATH = ROOT / "seed/life_history/multi_source_evidence_fusion.json"


def load_doc():
    return json.loads(DOC_PATH.read_text(encoding="utf-8"))


def test_scope_is_pre_primary_and_uses_birth_anniversary_boundaries():
    scope = load_doc()["scope"]
    assert scope["stage"] == "PRE_PRIMARY"
    assert scope["start"] == "2001-05-20"
    assert scope["end"] == "2007-05-19"


def test_evidence_sources_cover_personal_testimony_media_documents_and_web():
    types = set(load_doc()["evidence_record_model"]["source_types"])
    assert {"SUBJECT_RECOLLECTION", "FAMILY_ORAL_ACCOUNT", "FRIEND_ORAL_ACCOUNT", "PHOTO", "VIDEO", "LETTER_OR_DIARY", "SCHOOL_OR_OFFICIAL_DOCUMENT", "WEB_PAGE", "INFERENCE_NOTE"} <= types


def test_knowledge_holder_informant_and_original_witness_are_separate():
    model = load_doc()["evidence_record_model"]
    assert set(model["knowledge_holder"]) == {"SUBJECT", "PROJECT"}
    assert {"informant_id_or_label", "original_witness_id_or_label", "subject_witness_role"} <= set(model["immutable_evidence_fields"])


def test_source_lineage_prevents_copies_and_reposts_becoming_independent_evidence():
    model = load_doc()["source_lineage_and_independence"]
    assert {"INDEPENDENT_ORIGIN", "PARTIALLY_DEPENDENT", "DERIVED_FROM_SAME_SOURCE", "SAME_WITNESS_REPEAT", "UNKNOWN"} <= set(model["independence_levels"])
    assert any("共同上游" in rule for rule in model["rules"])


def test_atomic_claims_separate_time_people_location_action_and_subjective_experience():
    model = load_doc()["claim_model"]
    assert {"PERSON_IDENTITY", "PRESENCE_OR_PARTICIPATION", "OBSERVABLE_ACTION", "EVENT_TIME", "EVENT_LOCATION", "SUBJECTIVE_EXPERIENCE"} <= set(model["claim_types"])
    assert "一条主张只表达一个可独立验证" in model["claim_granularity"]


def test_event_matching_is_candidate_first_and_never_automatic():
    model = load_doc()["event_candidate_resolution"]
    assert {"POSSIBLE_MATCH", "SAME_EVENT_CONFIRMED", "DISTINCT_EVENTS_CONFIRMED", "INSUFFICIENT_INFORMATION"} <= set(model["statuses"])
    assert any("不足以自动合并" in rule for rule in model["decision_rules"])


def test_recurring_pattern_is_not_merged_with_a_single_instance():
    rules = " ".join(load_doc()["event_candidate_resolution"]["decision_rules"])
    assert "模式—实例关系" in rules


def test_conflicts_preserve_multiple_versions_and_source_scope():
    model = load_doc()["conflict_model"]
    assert {"TIME_CONFLICT", "IDENTITY_CONFLICT", "LOCATION_CONFLICT", "ACTION_CONFLICT", "CAUSAL_INTERPRETATION_CONFLICT"} <= set(model["conflict_types"])
    assert {"OPEN", "PARTIALLY_RESOLVED", "RESOLVED_WITH_SCOPE", "UNRESOLVED"} <= set(model["resolution_status"])
    assert any("各版本均保留" in rule for rule in model["rules"])


def test_confidence_is_multidimensional_not_a_fake_single_score():
    model = load_doc()["reconstruction_and_confidence"]
    assert {"source_proximity", "source_independence", "temporal_precision", "cross_source_agreement", "contradictory_evidence"} <= set(model["confidence_dimensions"])
    assert any("伪精确百分比" in rule for rule in model["rules"])


def test_reconstruction_output_keeps_unresolved_conflicting_and_inferred_details_separate():
    model = load_doc()["reconstruction_and_confidence"]
    assert {"confirmed_claim_refs", "supported_claim_refs", "unresolved_claim_refs", "conflict_refs", "inference_refs", "evidence_trace"} <= set(model["reconstruction_output_fields"])
    assert "INFERENCE" in " ".join(model["rules"])


def test_missing_records_are_not_negative_evidence():
    model = load_doc()["negative_evidence_policy"]
    assert {"absence_scope", "observation_window", "source_completeness", "alternative_explanations"} <= set(model["required_fields"])
    assert any("不是事件不存在" in rule for rule in model["rules"])


def test_cross_domain_contract_preserves_canonical_fact_and_event_authority():
    contract = load_doc()["cross_domain_contract"]
    assert "seed/life_history/canonical_fact_registry.json" in contract["refs"]
    assert "seed/life_history/temporal_event_orchestration_graph.json" in contract["refs"]
    assert any("唯一规范入口" in rule for rule in contract["rules"])


def test_empty_state_does_not_invent_evidence_claims_or_reconstructions():
    state = load_doc()["capture_status"]
    assert state["evidence_records"] == []
    assert state["atomic_claims"] == []
    assert state["event_candidates"] == []
    assert state["reconstructions"] == []
    assert state["confirmed_claim_count"] == 0
    assert state["status"] == "STRUCTURE_ONLY_NO_NEW_PERSONAL_EVIDENCE"


def test_privacy_and_unresolved_third_party_identity_are_protected():
    doc = load_doc()
    assert "最小必要记录" in doc["privacy_and_visibility"]["sensitive_data_rule"]
    assert "匿名槽" in doc["privacy_and_visibility"]["third_party_identity_rule"]
