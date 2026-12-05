"""B09 contract: interests timeline + daily habit timeline capture structure.

验收口径：
- 兴趣标签不等于真实经历：确认项必须引用有效 fact_id/EXP，未确认项全部 UNKNOWN。
- 单次行为不推断长期习惯；重复观察才构成习惯。
- 技能水平必须有实例或明确确认。
- 不得出现新造姓名/日期；测试只读种子文件，不依赖数据库。
"""

import json
import re
from pathlib import Path

ROOT = Path(__file__).parents[1]
LIFE = ROOT / "seed" / "life_history"

INTEREST_FILE = LIFE / "interests" / "interest_timeline.json"
HABIT_FILE = LIFE / "daily_life" / "habit_timeline.json"

FOUR_STATES = {"PREFERENCE", "ONE_TIME_TRIAL", "ONGOING_INTEREST", "SKILL_PROGRESSION"}
ALLOWED_PERSON_NAMES = {"沈心沫", "墨辞烟"}
NAME_KEYS = {"name", "names", "participant", "participants", "person", "people",
             "favorite_people", "related_people"}
DATE_PATTERN = re.compile(r"\d{4}\s*[-/年]\s*\d{1,2}\s*[-/月]\s*\d{1,2}|\d{4}-\d{2}")


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def fact_ids():
    return {f["fact_id"] for f in load(LIFE / "canonical_fact_registry.json")["facts"]}


def event_ids():
    return {e["event_id"] for e in load(LIFE / "shen_xinmo_experience_ledger.json")["events"]}


def anchor_ids():
    return {a["id"] for a in load(LIFE / "shen_xinmo_life_texture.json")["confirmed_anchors"]}


def walk_strings(node, key=None):
    if isinstance(node, dict):
        for k, v in node.items():
            yield from walk_strings(v, k)
    elif isinstance(node, list):
        for item in node:
            yield from walk_strings(item, key)
    elif isinstance(node, str):
        yield key, node


def name_values(node):
    out = []
    if isinstance(node, dict):
        for k, v in node.items():
            if k in NAME_KEYS:
                if isinstance(v, str):
                    out.append(v)
                elif isinstance(v, list):
                    out.extend(x for x in v if isinstance(x, str))
            else:
                out.extend(name_values(v))
    elif isinstance(node, list):
        for item in node:
            out.extend(name_values(item))
    return out


def test_interest_file_exists_and_has_four_state_model():
    data = load(INTEREST_FILE)
    assert data["record_kind"] == "INTEREST_AND_SKILL_TIMELINE_CAPTURE"
    assert data["subject"] == "沈心沫"
    model = data["four_state_model"]
    assert set(model["states"]) == FOUR_STATES
    assert set(model["definitions"].keys()) == FOUR_STATES
    assert any("兴趣标签不等于真实经历" in rule for rule in model["rules"])
    assert any("技能水平必须有实例或明确确认" in rule for rule in model["rules"])


def test_confirmed_entries_reference_valid_fact_and_event_ids():
    data = load(INTEREST_FILE)
    facts, events, anchors = fact_ids(), event_ids(), anchor_ids()
    entries = data["confirmed_entries"]
    assert len(entries) >= 4, "已确认兴趣/技能条目过少，疑似漏映射"
    for entry in entries:
        assert entry["fact_refs"], f"{entry['entry_id']} 缺少 fact 引用"
        assert all(ref in facts for ref in entry["fact_refs"]), \
            f"{entry['entry_id']} 引用了无效 fact_id: {entry['fact_refs']}"
        assert entry["event_refs"], f"{entry['entry_id']} 缺少 EXP 引用"
        assert all(ref in events for ref in entry["event_refs"]), \
            f"{entry['entry_id']} 引用了无效 EXP 编号: {entry['event_refs']}"
        assert all(ref in anchors for ref in entry.get("anchor_refs", [])), \
            f"{entry['entry_id']} 引用了无效锚点: {entry.get('anchor_refs')}"


def test_confirmed_entries_have_source_verification_and_evidence():
    data = load(INTEREST_FILE)
    for entry in data["confirmed_entries"]:
        assert entry["verification"] == "USER_CONFIRMED"
        assert entry["source_ref"].startswith("conversation:")
        assert entry["evidence_instances"], f"{entry['entry_id']} 缺少证据实例"
        assert entry["time_slot"]["precision"] in {"EXACT_DATE", "YEAR", "STAGE", "UNKNOWN"}


def test_four_state_field_present_and_consistent():
    data = load(INTEREST_FILE)
    for entry in data["confirmed_entries"]:
        state = entry["interest_state"]
        assert state in FOUR_STATES | {"UNKNOWN"}, f"{entry['entry_id']} 四态字段非法: {state}"
        if state in {"ONGOING_INTEREST", "SKILL_PROGRESSION"}:
            assert entry["evidence_instances"], \
                f"{entry['entry_id']} 持续兴趣/技能进阶必须有可追溯实例"
            assert entry["fact_refs"], f"{entry['entry_id']} 必须引用规范事实"
        if state == "SKILL_PROGRESSION":
            assert entry.get("skill_level"), "技能进阶必须记录等级及其依据"
    # 职业/专业事实不得自动转换为兴趣或技能结论
    for entry in data["confirmed_entries"]:
        if entry["domain"] in {"COMPUTING", "ENTREPRENEURSHIP", "PRODUCT"}:
            assert entry["interest_state"] == "UNKNOWN", \
                f"{entry['entry_id']} 专业/职业事实被错误升级为兴趣结论"


def test_interest_capture_slots_are_all_unknown():
    data = load(INTEREST_FILE)
    slots = data["capture_slots"]
    assert len(slots) >= 15, "采集位过少"
    for slot in slots:
        assert slot["status"] == "UNKNOWN"
        assert slot["interest_state"] == "UNKNOWN"
        assert slot["records"] == []
        assert slot["capture_prompt"]
        assert slot["source_ref"].startswith("seed/")


def test_habit_file_is_all_unknown_capture_with_repeat_rules():
    data = load(HABIT_FILE)
    assert data["record_kind"] == "DAILY_HABIT_TIMELINE_CAPTURE"
    rules = data["habit_rules"]
    assert any("单次行为不推断长期习惯" in rule for rule in rules.values())
    assert any("重复观察才构成习惯" in rule for rule in rules.values())
    dims = data["habit_dimensions"]
    assert len(dims) >= 8
    domains = {d["domain"] for d in dims}
    assert {"SLEEP_AND_WAKE", "MEALS", "HOUSEKEEPING", "COMMUTE_AND_MOVEMENT",
            "ENTERTAINMENT_AND_DIGITAL"} <= domains
    for dim in dims:
        assert dim["status"] == "UNKNOWN"
        assert dim["records"] == []
        assert dim["capture_prompts"]
        assert dim["confirmation_threshold"]


def test_confirmed_background_is_context_only_with_valid_refs():
    data = load(HABIT_FILE)
    facts, events = fact_ids(), event_ids()
    contexts = data["confirmed_context"]
    assert len(contexts) >= 2
    facts_text = " ".join(c["fact"] for c in contexts)
    assert "祖父母" in facts_text and "佛山" in facts_text
    for ctx in contexts:
        assert ctx["use"] == "CONTEXT_ONLY"
        assert ctx["fact_id"] in facts, f"{ctx['context_id']} 引用无效 fact_id"
        assert ctx["event_ref"] in events, f"{ctx['context_id']} 引用无效 EXP 编号"
        assert "不" in ctx["note"] and ("习惯" in ctx["note"])


def test_no_fabricated_dates_outside_source_refs():
    for path in (INTEREST_FILE, HABIT_FILE):
        data = load(path)
        for key, value in walk_strings(data):
            if key == "source_ref" or value.startswith("conversation:"):
                continue
            assert not DATE_PATTERN.search(value), \
                f"{path.name} 出现疑似新造日期: {value!r} (字段 {key})"


def test_no_fabricated_person_names():
    registry = load(LIFE / "canonical_fact_registry.json")
    registry_names = set()
    for fact in registry["facts"]:
        registry_names.update(fact.get("participants", []))
    org_markers = ("公司", "集团", "大学", "学院", "学校")
    extra_names = {n for n in registry_names - ALLOWED_PERSON_NAMES
                   if not any(m in n for m in org_markers)}
    for path in (INTEREST_FILE, HABIT_FILE):
        data = load(path)
        for value in name_values(data):
            assert value in ALLOWED_PERSON_NAMES, \
                f"{path.name} 出现新造姓名: {value!r}"
        raw = path.read_text(encoding="utf-8")
        for name in extra_names:
            assert name not in raw, \
                f"{path.name} 引入了注册表之外的新造人名: {name}"