import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC_PATH = ROOT / "seed/life_history/memory_retrieval_recall_engine.json"


def load_doc():
    return json.loads(DOC_PATH.read_text(encoding="utf-8"))


def test_retrieval_scope_and_authority_sources_are_explicit():
    doc = load_doc()
    assert doc["scope"]["stage"] == "PRE_PRIMARY"
    assert doc["authority_and_sources"]["canonical_authority"].endswith("canonical_fact_registry.json")
    assert doc["authority_and_sources"]["event_identity_authority"].endswith("temporal_event_orchestration_graph.json")


def test_pipeline_has_ordered_access_control_before_candidate_recall():
    pipeline = load_doc()["retrieval_pipeline"]
    names = [step["name"] for step in pipeline]
    assert names.index("ACCESS_AND_VISIBILITY_FILTER") < names.index("MULTI_CHANNEL_CANDIDATE_RECALL")
    assert names[-1] == "AUDIT_AND_FEEDBACK"


def test_query_intents_cover_event_people_time_sources_and_conflicts():
    intents = set(load_doc()["query_model"]["query_intents"])
    assert {"PERSON_LOOKUP", "EVENT_RECALL", "TIME_WINDOW_RECALL", "PARALLEL_EVENT_RECALL", "SOURCE_PROVENANCE", "CONFLICT_REVIEW", "OPEN_MEMORY_GAPS"} <= intents


def test_time_unknown_is_retrievable_but_not_falsely_ordered():
    rules = " ".join(load_doc()["query_model"]["time_resolution"]["rules"])
    assert "时间未知记录仍可" in rules
    assert "不得编入确定时间顺序" in rules


def test_index_entries_preserve_provenance_visibility_and_verification():
    fields = set(load_doc()["index_model"]["index_entry_fields"])
    assert {"source_evidence_refs", "knowledge_holders", "acquisition_channels", "verification_status", "conflict_status", "visibility"} <= fields


def test_index_is_reference_oriented_not_a_second_fact_store():
    rules = " ".join(load_doc()["index_model"]["indexing_rules"])
    assert "不复制事实正文作为第二事实源" in rules


def test_same_event_is_deduplicated_across_domain_indexes():
    rules = " ".join(load_doc()["index_model"]["indexing_rules"])
    assert "共享event_id并在结果去重" in rules


def test_relevance_rank_is_separate_from_evidence_trust():
    model = load_doc()["ranking_model"]
    assert "相关性分数只决定检索顺序" in model["separation_rule"]
    assert "可信度维度只描述证据强弱" in model["separation_rule"]


def test_graph_expansion_is_bounded_and_edge_families_stay_distinct():
    model = load_doc()["graph_expansion_policy"]
    assert model["default_depth"] == 1
    assert model["max_depth"] >= model["default_depth"]
    assert {"OVERLAPS", "CAUSES", "PARTICIPANT", "KINSHIP"} <= set(model["edge_families"])


def test_causal_queries_do_not_infer_causation_from_temporal_order():
    rules = " ".join(load_doc()["query_model"]["intent_resolution_rules"])
    assert "没有已确认因果证据" in rules


def test_first_person_recall_requires_subject_knowledge_and_allowed_origin():
    rules = " ".join(load_doc()["viewpoint_and_response_contract"]["rules"])
    assert "SUBJECT_FIRST_PERSON_MEMORY仅允许SUBJECT持有" in rules
    assert "第三方讲述必须另标" in rules


def test_project_retrieved_information_cannot_be_rendered_as_personal_memory():
    rules = " ".join(load_doc()["viewpoint_and_response_contract"]["rules"])
    assert "不得使用‘我记得/我经历过’" in rules


def test_context_compression_preserves_evidence_and_uncertainty_markers():
    rules = " ".join(load_doc()["context_budget_policy"]["compression_rules"])
    assert "不删除证据ID" in rules
    assert "冲突标记" in rules


def test_incremental_updates_append_evidence_before_authorized_canonical_changes():
    model = load_doc()["incremental_update_contract"]
    assert model["pipeline"][0] == "append_immutable_evidence"
    assert "update_canonical_registry_if_authorized" in model["pipeline"]
    assert any("不自动成为已确认事实" in rule for rule in model["rules"])


def test_retrieval_audit_records_exclusions_and_selected_memory_cards():
    fields = set(load_doc()["retrieval_audit_model"]["fields"])
    assert {"candidate_count", "excluded_count_by_reason", "selected_memory_card_ids", "omitted_card_ids", "viewpoint"} <= fields


def test_empty_runtime_state_does_not_claim_deployed_or_generate_memories():
    state = load_doc()["empty_state"]
    assert state["indexed_records"] == 0
    assert state["memory_cards"] == 0
    assert state["status"] == "CONTRACT_ONLY_NOT_CONNECTED_TO_RUNTIME"
