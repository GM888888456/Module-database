"""seed_liberal_arts 播种脚本单测（纯逻辑 + FakeConn，不连数据库）。

覆盖：canon→traits 映射（五科、INTEREST 域白名单、GROWTH/SLOW_DRIFT、
her_view/associations/feeling 进 value、日语 ability/phrases 保留、source_ref 锚点）、
确定性 trait_id、SQL 级幂等（ON CONFLICT DO NOTHING、重跑 0 插入）、dry-run 计划、
快照导出。
"""

import importlib.util
import json
import sys
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
_SRC = ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))


def _load_seed_module():
    path = ROOT / "tools" / "seed_liberal_arts.py"
    spec = importlib.util.spec_from_file_location("seed_liberal_arts", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


SP = _load_seed_module()

SUBJECT = "沈心沫"
CANON = json.loads(
    (ROOT / "seed" / "life_history" / "shen_xinmo_liberal_arts.json").read_text(encoding="utf-8")
)


class FakeConn:
    """记录 execute 调用的假连接（仿 asyncpg 接口）。

    existing_keys 模拟「已播种过」：命中 UNIQUE 冲突时返回 INSERT 0 0，
    用于验证幂等（重跑 0 插入）。
    """

    def __init__(self, existing_keys=()) -> None:
        self.calls: list[tuple[str, tuple]] = []
        self.existing = set(existing_keys)

    async def execute(self, sql: str, *args) -> str:
        self.calls.append((sql, args))
        # seed_traits 的参数顺序：id, subject, domain, key, version, ...
        key = args[3]
        if key in self.existing:
            return "INSERT 0 0"
        self.existing.add(key)
        return "INSERT 0 1"


# ---------------------------------------------------------------------------
# canon → traits 映射
# ---------------------------------------------------------------------------
def test_maps_five_subjects_into_allowed_growth_slowdrift_traits():
    records = SP.build_trait_records(SUBJECT)
    assert len(records) == 5  # history/geography/biology/chinese/japanese
    for record in records:
        assert record.domain in SP.ALLOWED_DOMAINS  # 056 CHECK 白名单
        assert record.domain == "INTEREST"
        assert record.partition == "GROWTH"          # seed 声明的分区
        assert record.mutability == "SLOW_DRIFT"     # 允许随经历缓慢漂移
        assert record.key.startswith(SP.TRAIT_KEY_PREFIX)
        assert record.source_ref.startswith("seed/life_history/shen_xinmo_liberal_arts.json#")
        assert record.contexts == ["KNOWLEDGE_QA"]
        assert record.verification == CANON.get("verification") == "USER_CONFIRMED"
        assert record.value  # 非空特征值


def test_every_subject_carries_her_view_associations_feeling():
    """「不是答复机器」的内容本体：每科必须带她自己的观点/联想/感受。"""
    records = {r.key: r for r in SP.build_trait_records(SUBJECT)}
    assert set(records) == {
        "knowledge_history", "knowledge_geography", "knowledge_biology",
        "knowledge_chinese", "knowledge_japanese",
    }
    for key, record in records.items():
        value = record.value
        canon_entry = CANON["subjects"][key.removeprefix("knowledge_")]
        assert value.get("her_view") == canon_entry["her_view"]
        assert value.get("associations") == canon_entry["associations"]
        assert value.get("feeling") == canon_entry["feeling"]
        assert value.get("level") == canon_entry["level"]
        assert value.get("grounded") == canon_entry["grounded"]
        assert value.get("subject_key") == key.removeprefix("knowledge_")


def test_japanese_trait_carries_ability_and_phrases():
    records = {r.key: r for r in SP.build_trait_records(SUBJECT)}
    jp = records["knowledge_japanese"].value
    assert jp["ability"] == CANON["subjects"]["japanese"]["ability"]
    phrases = jp["phrases"]
    assert phrases and all({"jp", "meaning", "usage"} <= set(p) for p in phrases)
    jp_texts = {p["jp"] for p in phrases}
    assert {"そだね", "まじで", "なるほど"} <= jp_texts  # 偶尔用的词在 trait 里


def test_trait_ids_deterministic_for_idempotency():
    first = SP.build_trait_records(SUBJECT)
    second = SP.build_trait_records(SUBJECT)
    assert [r.trait_id for r in first] == [r.trait_id for r in second]
    for record in first:
        # uuid5 可反解校验：同 subject::key::version 必同 id。
        assert record.trait_id == str(
            uuid.uuid5(uuid.NAMESPACE_URL, f"amo-persona::{SUBJECT}::{record.key}::v1")
        )


# ---------------------------------------------------------------------------
# SQL 级幂等
# ---------------------------------------------------------------------------
def test_seed_sql_uses_on_conflict_do_nothing():
    import asyncio

    conn = FakeConn()
    records = SP.build_trait_records(SUBJECT)
    summary = asyncio.run(SP.seed_all(conn, SUBJECT, records))
    assert summary["traits_inserted"] == 5
    assert summary["traits_already_present"] == 0
    for sql, args in conn.calls:
        assert "INSERT INTO persona_traits" in sql
        assert "ON CONFLICT (subject_id, trait_key, version) DO NOTHING" in sql
        assert len(args) == 14  # seed_traits 全列参数


def test_rerun_inserts_zero_and_does_not_overwrite():
    import asyncio

    records = SP.build_trait_records(SUBJECT)
    # 第一遍全插入；第二遍同 key 已存在 → 0 插入（DO NOTHING 不覆盖）。
    conn = FakeConn()
    first = asyncio.run(SP.seed_all(conn, SUBJECT, records))
    assert first["traits_inserted"] == 5
    second = asyncio.run(SP.seed_all(conn, SUBJECT, records))
    assert second["traits_inserted"] == 0
    assert second["traits_already_present"] == 5
    # 预置「已播种」场景同样 0 插入。
    conn2 = FakeConn(existing_keys={r.key for r in records})
    third = asyncio.run(SP.seed_all(conn2, SUBJECT, records))
    assert third["traits_inserted"] == 0


def test_seed_all_touches_only_persona_traits():
    """不碰 emotion_states / physical_states / expression_styles（那是 seed_persona 的事）。"""
    import asyncio

    conn = FakeConn()
    asyncio.run(SP.seed_all(conn, SUBJECT, SP.build_trait_records(SUBJECT)))
    tables = {sql.split("INTO")[1].split()[0] for sql, _ in conn.calls if "INTO" in sql}
    assert tables == {"persona_traits"}


# ---------------------------------------------------------------------------
# dry-run 计划与快照导出
# ---------------------------------------------------------------------------
def test_dry_run_plan_reports_shape_without_db():
    summary = SP.plan(SUBJECT)
    assert summary["subject_id"] == SUBJECT
    assert summary["trait_count"] == 5
    assert summary["domains"] == {"INTEREST": 5}
    assert summary["partitions"] == ["GROWTH"]
    assert summary["mutabilities"] == ["SLOW_DRIFT"]
    assert summary["trait_keys"] == [
        "knowledge_history", "knowledge_geography", "knowledge_biology",
        "knowledge_chinese", "knowledge_japanese",
    ]


def test_export_snapshot_roundtrips_canon(tmp_path):
    out = tmp_path / "liberal_arts_profile.json"
    result = SP.export_snapshot(ROOT / "seed" / "life_history", out)
    assert result["exported"] == str(out)
    assert set(result["subjects"]) == set(SP.SUBJECT_ORDER)
    snapshot = json.loads(out.read_text(encoding="utf-8"))
    assert snapshot["record_kind"] == "LIBERAL_ARTS_KNOWLEDGE_PROFILE"
    assert snapshot["subjects"]["japanese"]["phrases"]