"""B08 契约测试：三代家庭图与贾村社会网络。

验收口径：姓名和关系有来源；血缘、姻亲、邻里分开；讲述者与亲历者分开；
未知成员不推断不存在。测试只读种子文件，不依赖数据库。
"""
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
LIFE = ROOT / "seed" / "life_history"
FAMILY_DIR = LIFE / "family"

DIMENSIONS = {"LINEAGE", "AFFINAL", "CARE", "CO_RESIDENCE", "CONTACT", "EMOTION"}
PERSON_ID_RE = re.compile(r"^FAM-PER-\d{3}$")
SLOT_ID_RE = re.compile(r"^FAM-SLOT-[A-Z0-9-]+$")
FACT_ID_RE = re.compile(r"^FACT-(EXP|CONTEXT|FAMILY-[A-Z-]+)-\d{3}$")
CONFIRMED_NAMES = {"沈心沫", "墨辞烟"}
SUBJECT_WITNESS_ROLES = {
    "PARTICIPANT", "DIRECT_WITNESS", "INDIRECTLY_INFORMED", "NOT_INVOLVED", "UNKNOWN",
}


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def family_graph():
    return load_json(FAMILY_DIR / "family_graph.json")


@pytest.fixture(scope="module")
def village_network():
    return load_json(FAMILY_DIR / "village_network.json")


@pytest.fixture(scope="module")
def family_network():
    return load_json(LIFE / "shen_xinmo_family_network.json")


@pytest.fixture(scope="module")
def canonical_registry():
    return load_json(LIFE / "canonical_fact_registry.json")


def collect_fact_refs(node):
    """递归收集文件中所有形如 FACT-* 的字符串引用。"""
    found = set()
    if isinstance(node, dict):
        for value in node.values():
            found |= collect_fact_refs(value)
    elif isinstance(node, list):
        for item in node:
            found |= collect_fact_refs(item)
    elif isinstance(node, str) and FACT_ID_RE.match(node):
        found.add(node)
    return found


def all_nodes(family_graph):
    return family_graph["person_nodes"] + family_graph["slot_nodes"]


# ---------------------------------------------------------------------------
# 人物节点：命名空间一致、不重复造人
# ---------------------------------------------------------------------------

def test_person_nodes_reuse_fam_per_namespace_without_new_people(family_graph, family_network):
    registered = {
        item["entity_id"]: item["canonical_name"]
        for item in family_network["entity_registry_contract"]["person_entities"]
    }
    persons = family_graph["person_nodes"]
    assert persons, "family_graph必须包含人物节点"
    for node in persons:
        assert node["kind"] == "PERSON"
        assert PERSON_ID_RE.match(node["node_id"]), f"人物节点ID违反FAM-PER-*命名空间: {node['node_id']}"
        assert node["node_id"] in registered, f"新造了注册表之外的人物: {node['node_id']}"
        assert node["canonical_name"] == registered[node["node_id"]]
    assert {node["node_id"] for node in persons} == set(registered)


def test_no_invented_names_outside_confirmed(family_graph):
    named = {
        node["canonical_name"]
        for node in all_nodes(family_graph)
        if node.get("canonical_name") is not None
    }
    assert named == CONFIRMED_NAMES, "出现已确认人物之外的姓名"
    for slot in family_graph["slot_nodes"]:
        assert slot["canonical_name"] is None, "槽位节点不得携带姓名"
        assert SLOT_ID_RE.match(slot["node_id"]), f"槽位ID违反FAM-SLOT-*命名空间: {slot['node_id']}"
        assert slot["kind"] == "SLOT"


def test_node_ids_unique_and_status_vocabulary(family_graph):
    ids = [node["node_id"] for node in all_nodes(family_graph)]
    assert len(ids) == len(set(ids)), "节点ID重复（重复造人）"
    allowed = {"CONFIRMED", "UNRESOLVED_SLOT", "UNKNOWN"}
    for node in all_nodes(family_graph):
        assert node["status"] in allowed
        if node["status"] == "CONFIRMED":
            assert node["existence_status"] == "CONFIRMED"
            assert node["name_status"] in {"USER_CONFIRMED", "CONFIRMED"}


# ---------------------------------------------------------------------------
# 未知不推断不存在
# ---------------------------------------------------------------------------

def test_unknown_slots_do_not_claim_absence(family_graph):
    for slot in family_graph["slot_nodes"]:
        if slot["status"] == "UNKNOWN":
            assert slot["existence_status"] == "UNKNOWN", (
                f"UNKNOWN槽位{slot['node_id']}的存在性被改写成非UNKNOWN"
            )
    # 已确认的“不存在”只允许出现在resolved_absences且必须挂fact引用
    for absence in family_graph["resolved_absences"]:
        assert absence["resolution"] in {"ABSENT_CONFIRMED", "NOT_APPLICABLE"}
        assert absence["fact_refs"], "已确认缺席必须引用canonical fact"


def test_three_generation_structure_slots_present(family_graph):
    generations = {node["generation"] for node in all_nodes(family_graph)}
    assert {"G0_SUBJECT", "G1_PARENTS", "G2_GRANDPARENTS", "G3_COLLATERAL"} <= generations
    roles = {node["slot_role"] for node in family_graph["slot_nodes"]}
    for required in (
        "FATHER", "MOTHER",
        "PATERNAL_GRANDFATHER", "PATERNAL_GRANDMOTHER",
        "MATERNAL_GRANDFATHER", "MATERNAL_GRANDMOTHER",
        "SPOUSE_PARENTS",
        "PATERNAL_COUSINS", "MATERNAL_COUSINS",
    ):
        assert required in roles, f"缺少三代结构槽位: {required}"
    # 堂亲/表亲分槽，姻亲与血缘分开
    assert "SPOUSE_PARENTS" in roles and "PATERNAL_COUSINS" in roles and "MATERNAL_COUSINS" in roles


# ---------------------------------------------------------------------------
# 边分维度、端点已解析、来源齐全
# ---------------------------------------------------------------------------

def test_edges_have_single_dimension_and_resolved_endpoints(family_graph):
    persons = {node["node_id"] for node in family_graph["person_nodes"]}
    edges = family_graph["relationship_edges"]
    assert edges, "至少应保留已确认的配偶边"
    for edge in edges:
        assert edge["dimension"] in DIMENSIONS, f"边{edge['edge_id']}维度非法"
        assert edge["from_entity"] in persons and edge["to_entity"] in persons, (
            f"边{edge['edge_id']}端点不是已解析人物实体"
        )
        assert edge["direction"] in {"SYMMETRIC", "DIRECTED"}
        assert edge["valid_time"] and edge["recorded_time"]


def test_dimensions_are_not_inferred_from_each_other(family_graph):
    # 血缘/姻亲边不得携带照料、同住、联系、情感语义；照料/联系事实只允许出现在
    # 槽位级上下文（未解析端点）中，不得升级为实体边。
    for edge in family_graph["relationship_edges"]:
        if edge["dimension"] in {"LINEAGE", "AFFINAL"}:
            assert edge["relation_type"] in {"SPOUSE", "BIOLOGICAL_PARENT", "SIBLING",
                                              "PATERNAL_GRANDPARENT", "MATERNAL_GRANDPARENT"}
    for ctx in family_graph["slot_level_fact_contexts"]:
        assert ctx["dimension"] in DIMENSIONS
        for slot_ref in ctx["slot_refs"]:
            assert slot_ref.startswith("FAM-SLOT-"), "槽位级上下文只能挂槽位，不得挂人物边"
        assert ctx["fact_refs"], "槽位级事实上下文必须引用canonical fact"


def test_edges_and_contexts_carry_full_provenance(family_graph):
    required_edge = {
        "edge_id", "from_entity", "to_entity", "direction", "relation_type", "dimension",
        "valid_time", "recorded_time", "fact_refs", "verification",
        "knowledge_holder", "acquisition_channel", "informant_or_source",
        "subject_witness_role", "visibility",
    }
    for edge in family_graph["relationship_edges"]:
        assert required_edge <= set(edge), f"边{edge['edge_id']}来源字段缺失"
        assert edge["fact_refs"] or edge.get("evidence_refs"), "边必须至少有一条fact或证据引用"
    required_node = {
        "node_id", "status", "source_refs", "fact_refs", "verification",
        "knowledge_holder", "acquisition_channel", "subject_witness_role", "visibility",
    }
    for node in all_nodes(family_graph):
        assert required_node <= set(node), f"节点{node['node_id']}来源字段缺失"
        assert node["source_refs"], f"节点{node['node_id']}缺少来源引用"
    for ctx in family_graph["slot_level_fact_contexts"] + family_graph["household_context_facts"]:
        for field in ("fact_refs", "knowledge_holder", "acquisition_channel",
                      "informant_or_source", "subject_witness_role", "verification"):
            assert field in ctx and ctx[field] is not None


# ---------------------------------------------------------------------------
# 讲述者与亲历者分开
# ---------------------------------------------------------------------------

def test_narrator_separate_from_witness(family_graph):
    for item in (
        family_graph["person_nodes"] + family_graph["slot_nodes"]
        + family_graph["relationship_edges"] + family_graph["slot_level_fact_contexts"]
    ):
        assert "informant_or_source" in item, "讲述者/信息提供者字段缺失"
        assert item["subject_witness_role"] in SUBJECT_WITNESS_ROLES
        assert item["knowledge_holder"] in {"PROJECT", "SUBJECT"}
        # 当前全部来自用户提供设定：不得冒充主体本人回忆
        if item["knowledge_holder"] == "PROJECT":
            assert item["acquisition_channel"] in {"USER_SUPPLIED_ACCOUNT", "NOT_ACQUIRED"}


# ---------------------------------------------------------------------------
# canonical fact 引用有效
# ---------------------------------------------------------------------------

def test_all_fact_refs_exist_in_canonical_registry(family_graph, village_network, canonical_registry):
    known = {fact["fact_id"] for fact in canonical_registry["facts"]}
    for name, data in (("family_graph", family_graph), ("village_network", village_network)):
        refs = collect_fact_refs(data)
        assert refs, f"{name}应引用canonical fact"
        missing = refs - known
        assert not missing, f"{name}引用了不存在的fact_id: {sorted(missing)}"


def test_evidence_refs_exist_in_family_network(family_graph, family_network):
    known = {
        rec["evidence_id"]
        for rec in family_network["evidence_registry_contract"]["evidence_records"]
    }
    text = json.dumps(family_graph, ensure_ascii=False)
    used = set(re.findall(r"FAM-EVD-\d{3}", text))
    assert used, "family_graph应引用FAM-EVD-*证据编号"
    assert used <= known, f"引用了未注册证据: {sorted(used - known)}"


# ---------------------------------------------------------------------------
# village_network：地理只做结构、槽位全UNKNOWN、锚点唯一
# ---------------------------------------------------------------------------

def test_village_hierarchy_is_structure_only_without_coordinates(village_network):
    anchor = village_network["place_anchor"]
    levels = [item["level"] for item in anchor["hierarchy"]]
    assert levels == ["PROVINCE", "CITY", "COUNTY", "TOWN", "VILLAGE"]
    names = [item["name"] for item in anchor["hierarchy"]]
    assert names == ["贵州省", "铜仁市", "德江县", "复兴镇", "贾村村"]
    assert anchor["place_name"] == "".join(names)
    for item in anchor["hierarchy"]:
        assert item["status"] == "CONFIRMED"
        assert "FACT-EXP-011" in item["fact_refs"]
    assert anchor["coordinates_policy"] == "NOT_COLLECTED_NO_FABRICATED_COORDINATES"
    banned_keys = {"lat", "latitude", "lng", "longitude", "coordinates", "coords", "gps"}

    def walk(node):
        if isinstance(node, dict):
            for key, value in node.items():
                assert key.lower() not in banned_keys, f"出现坐标字段: {key}"
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(village_network)


def test_village_social_slots_all_unknown_with_provenance(village_network):
    slots = village_network["social_category_slots"]
    categories = {slot["category"] for slot in slots}
    for required in ("NEIGHBOR_HOUSEHOLDS", "CHILDHOOD_PLAYMATE_FAMILIES",
                     "KIN_HOUSEHOLDS_IN_VILLAGE", "VILLAGE_PUBLIC_SPACES"):
        assert required in categories, f"缺少社会类别槽位: {required}"
    for slot in slots:
        assert slot["status"] == "UNKNOWN", f"槽位{slot['slot_id']}不应预填为已确认"
        assert slot["person_refs"] == [], "村庄槽位不得预挂人物实体"
        assert slot["prompts"] and slot["rules"]
    # 活动锚点只引用已确认fact，不解析人物姓名
    for anchor in village_network["confirmed_activity_anchors"]:
        assert anchor["fact_refs"]
        assert anchor["person_resolution"] in {"UNKNOWN", "SLOT_ONLY"}


def test_village_anchor_matches_confirmed_hometown(village_network, family_network):
    hometown = family_network["confirmed_context"]["hometown"]
    assert village_network["place_anchor"]["place_name"] == hometown
    assert village_network["place_anchor"]["fact_refs"] == ["FACT-EXP-011"]
    assert village_network["place_anchor"]["verification"] == "USER_CONFIRMED"