import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC_PATH = ROOT / "seed/life_history/unified_entity_identity_relationship_graph.json"


def load_doc():
    return json.loads(DOC_PATH.read_text(encoding="utf-8"))


def test_unified_graph_declares_existing_identity_authorities():
    doc = load_doc()
    assert doc["authority_model"]["person_identity_authority"].endswith("shen_xinmo_family_network.json")
    assert doc["authority_model"]["event_identity_authority"].endswith("temporal_event_orchestration_graph.json")


def test_existing_person_ids_are_reused_without_renumbering():
    doc = load_doc()
    assert doc["current_confirmed_entities"]["known_person_ids"] == ["FAM-PER-001", "FAM-PER-002"]
    assert "禁止无迁移计划地重编号" in " ".join(doc["integrity_rules"])


def test_entity_types_cover_people_places_groups_and_digital_identities():
    types = set(load_doc()["entity_model"]["entity_types"])
    assert {"PERSON", "PLACE", "HOUSEHOLD", "SCHOOL", "CLASS_GROUP", "ORGANIZATION", "DIGITAL_ACCOUNT"} <= types


def test_person_name_and_alias_are_not_entity_primary_keys():
    rules = " ".join(load_doc()["entity_model"]["rules"])
    assert "称谓不作为主键" in rules
    assert "同名不同人保持独立实体" in rules


def test_identity_resolution_requires_evidence_beyond_name_similarity():
    doc = load_doc()
    assert "相似度仅生成候选" in " ".join(doc["resolution_decision_model"]["rules"])
    assert len(doc["identity_resolution_pipeline"]) == 7


def test_identity_merge_and_split_are_auditable_and_reversible():
    model = load_doc()["resolution_decision_model"]
    assert {"MERGE", "SPLIT", "REOPEN"} <= set(model["decision_types"])
    assert "previous_decision_ref" in model["required_fields"]
    assert "redirect_to" in " ".join(load_doc()["entity_model"]["rules"])


def test_unknown_people_can_remain_local_anonymous_without_global_fabrication():
    rules = " ".join(load_doc()["entity_model"]["rules"])
    assert "匿名实体仅在事件或来源上下文中临时使用" in rules
    assert "不创建伪全局关系边" in " ".join(load_doc()["relationship_graph"]["rules"])


def test_alias_model_preserves_language_and_time_variants():
    model = load_doc()["name_and_alias_model"]
    assert {"NICKNAME", "JAPANESE_NAME", "ROMANIZATION", "KINSHIP_ADDRESS"} <= set(model["alias_types"])
    assert {"valid_time", "recorded_time", "source_evidence_refs"} <= set(model["fields"])


def test_place_hierarchy_does_not_prove_subject_visit():
    rules = " ".join(load_doc()["place_model"]["rules"])
    assert "地点层级关系不等于个人到访关系" in rules
    assert "只有事件参与证据才能证明主体到访" in rules


def test_relationship_edges_are_temporal_and_evidence_backed():
    graph = load_doc()["relationship_graph"]
    assert {"valid_time", "recorded_time", "evidence_refs"} <= set(graph["required_fields"])
    assert "关系边有开始/结束有效时间和记录时间" in " ".join(graph["rules"])


def test_multiple_relationships_can_coexist_without_forced_single_label():
    rules = " ".join(load_doc()["relationship_graph"]["rules"])
    assert "同一对人物可在同一时期拥有多种关系" in rules


def test_adult_relationships_are_not_projected_to_childhood():
    rules = " ".join(load_doc()["relationship_graph"]["rules"])
    assert "成年配偶/朋友/同事关系不得自动投影到童年" in rules


def test_role_history_supports_parallel_roles_and_time_ranges():
    model = load_doc()["role_history_model"]
    assert "同一人物可在同一时期并行拥有多个角色" in " ".join(model["rules"])
    assert {"valid_time", "recorded_time"} <= set(model["fields"])


def test_event_participation_is_separate_from_social_relationship():
    rules = " ".join(load_doc()["event_participation_model"]["rules"])
    assert "事件参与边与社会关系边独立" in rules
    assert "共同出席不自动成为朋友/亲属" in rules


def test_cross_domain_links_reference_entities_without_copying_facts():
    rules = " ".join(load_doc()["cross_domain_linking"]["rules"])
    assert "不在领域内另建人物主身份" in rules
    assert "不复制领域事实正文" in rules


def test_query_contract_supports_reverse_entity_and_timeline_queries():
    entries = set(load_doc()["query_contract"]["entry_points"])
    assert {"PERSON_TO_ALL_EVENTS", "EVENT_TO_ALL_PARTICIPANTS", "PLACE_TO_VISITS_AND_EVENTS", "RELATIONSHIP_HISTORY", "CROSS_DOMAIN_TIMELINE"} <= entries


def test_sensitive_location_and_third_party_data_have_access_controls():
    rules = " ".join(load_doc()["privacy_and_access"]["rules"])
    assert "精确住址" in rules
    assert "最小必要原则" in rules


def test_current_graph_state_does_not_claim_runtime_migration_or_new_memories():
    state = load_doc()["current_graph_state"]
    assert state["additional_confirmed_entities"] == 0
    assert state["confirmed_childhood_relationship_edges"] == 0
    assert state["status"] == "CONTRACT_CREATED_EXISTING_PERSON_IDS_REUSED_NO_NEW_PERSONAL_FACTS"
