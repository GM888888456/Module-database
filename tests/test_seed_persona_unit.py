"""seed_persona 播种脚本单测（纯逻辑 + FakeConn，不连数据库）。

覆盖：canon→traits 映射（域白名单/SOCIAL 重映射/FOUNDATION+IMMUTABLE/source_ref）、
确定性 trait_id、SQL 级幂等（ON CONFLICT DO NOTHING、状态表不覆盖）、默认状态值、
dry-run 计划。
"""

import importlib.util
import json
import re
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
_SRC = ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))


def _load_seed_module():
    path = ROOT / "tools" / "seed_persona.py"
    spec = importlib.util.spec_from_file_location("seed_persona", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


SP = _load_seed_module()

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
SUBJECT = "沈心沫"


class FakeConn:
    """记录 execute 调用的假连接（仿 asyncpg 接口）。"""

    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple]] = []

    async def execute(self, sql: str, *args) -> str:
        self.calls.append((sql, args))
        # seed_traits 依据 ON CONFLICT 判定插入数；此处总是报告插入成功。
        return "INSERT 0 1"


# ---------------------------------------------------------------------------
# canon → traits 映射
# ---------------------------------------------------------------------------
def test_canon_maps_into_allowedFOUNDATION_immutable_traits():
    records = SP.build_trait_records(SUBJECT)
    assert len(records) == 17  # 15 人格 + 1 兴趣 + 1 关系
    for record in records:
        assert record.domain in SP.ALLOWED_DOMAINS  # 056 CHECK 白名单
        assert record.partition == "FOUNDATION"
        assert record.mutability == "IMMUTABLE"
        assert record.source_ref.startswith("seed/life_history/")
        assert record.value  # 非空特征值
    # canon SOCIAL 域重映射为 BOUNDARY（056 白名单无 SOCIAL）。
    social = next(r for r in records if r.key == "public_distance_and_courtesy")
    assert social.domain == "BOUNDARY"
    assert not any(r.domain == "SOCIAL" for r in records)
    # 人格 canon 的全部条目（现 15 条）保留。
    canon = json.loads((ROOT / "seed/life_history/shen_xinmo_personality.json").read_text())
    canon_keys = {t["key"] for t in canon["traits"]}
    assert canon_keys <= {r.key for r in records}


def test_interest_and_relationship_traits_carry_canon_status():
    records = {r.key: r for r in SP.build_trait_records(SUBJECT)}
    interest = records["interest_and_skill_domains"]
    assert interest.domain == "INTEREST"
    assert "note" in interest.value  # UNKNOWN 占位≠确认兴趣的声明
    inventory = interest.value["inventory"]
    assert inventory and all("status" in item for item in inventory)

    rel = records["core_relationship"]
    assert rel.domain == "RELATIONSHIP"
    assert rel.verification == "CONFIRMED_BY_USER"
    names = [p["canonical_name"] for p in rel.value["participants"]]
    assert names == ["沈心沫", "墨辞烟"]
    assert rel.value["canonical_summary"]


def test_trait_ids_are_deterministic_uuids_and_unique():
    from amo_data.persona_state import canonical_trait_id

    first = SP.build_trait_records(SUBJECT)
    second = SP.build_trait_records(SUBJECT)
    assert [r.trait_id for r in first] == [r.trait_id for r in second]  # 重跑同值
    ids = [r.trait_id for r in first]
    assert len(set(ids)) == len(ids)
    for trait_id in ids:
        uuid.UUID(trait_id)  # 合法 uuid（056 id 列为 uuid）
    # 与 persona_state.canonical_trait_id 同派生式：canon 装载与播种脚本 id 一致。
    for record in first:
        assert record.trait_id == canonical_trait_id(record.subject_id, record.key, record.version)
    keys = [(r.subject_id, r.key, r.version) for r in first]
    assert len(set(keys)) == len(keys)  # UNIQUE(subject_id, trait_key, version) 无冲突


# ---------------------------------------------------------------------------
# 幂等：SQL 级 ON CONFLICT DO NOTHING，状态表不覆盖已演化状态
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_seed_sql_is_idempotent_and_never_overwrites():
    conn = FakeConn()
    records = SP.build_trait_records(SUBJECT)
    summary = await SP.seed_all(conn, SUBJECT, records, now=NOW)
    assert summary["traits_planned"] == 17
    assert summary["traits_inserted"] == 17
    first_run = list(conn.calls)

    conn2 = FakeConn()
    summary2 = await SP.seed_all(conn2, SUBJECT, records, now=NOW)
    assert summary2["traits_inserted"] == 17  # 假连接总是报告插入；真实库由 DO NOTHING 去重
    second_run = list(conn2.calls)

    # 两轮 SQL 完全一致（同参数、同语句）→ 重复执行无副作用。
    assert [sql for sql, _ in first_run] == [sql for sql, _ in second_run]
    assert [args for _, args in first_run] == [args for _, args in second_run]
    # 全部语句均为 INSERT … ON CONFLICT … DO NOTHING；无 UPDATE/DELETE。
    for sql, _args in first_run:
        assert sql.strip().upper().startswith("INSERT")
        assert "ON CONFLICT" in sql
        assert "DO NOTHING" in sql
        assert not re.search(r"\b(UPDATE|DELETE)\b", sql, re.IGNORECASE)
    # traits 去重键 = subject+key+version；状态表去重键 = subject（不覆盖演化状态）。
    trait_sqls = [sql for sql, _ in first_run if "persona_traits" in sql]
    assert len(trait_sqls) == 17
    assert all("(subject_id, trait_key, version)" in sql for sql in trait_sqls)
    state_sqls = [sql for sql, _ in first_run if "emotion_states" in sql
                  or "physical_states" in sql or "expression_styles" in sql]
    assert len(state_sqls) == 3
    assert all("ON CONFLICT (subject_id) DO NOTHING" in sql for sql in state_sqls)


@pytest.mark.asyncio
async def test_default_state_rows_are_neutral_calm():
    conn = FakeConn()
    await SP.seed_all(conn, SUBJECT, SP.build_trait_records(SUBJECT), now=NOW)
    emotion_sql, emotion_args = next(
        (sql, args) for sql, args in conn.calls if "INSERT INTO emotion_states" in sql
    )
    assert emotion_args[0] == SUBJECT
    assert "'calm'" in emotion_sql and emotion_args[2] == "平稳"  # calm / 平稳
    assert emotion_args[1] == 0.1  # BASE_INTENSITY
    assert emotion_args[3] == SP.SEED_SOURCE_REF
    assert emotion_args[5] == SP.INITIAL_CHANGED_BECAUSE
    effect = json.loads(emotion_args[6])
    assert effect["warmth"] == "中"  # calm 默认行为效应
    physical_args = next(args for sql, args in conn.calls if "INSERT INTO physical_states" in sql)
    assert physical_args == (SUBJECT, SP.SEED_SOURCE_REF)  # fatigue 0（SQL 内常量）
    expression_args = next(args for sql, args in conn.calls if "INSERT INTO expression_styles" in sql)
    # source_ref 留空：非空会被当作「手动设定优先」，压过情绪×关系自动适配。
    assert expression_args == (SUBJECT,)


# ---------------------------------------------------------------------------
# dry-run 计划（不连库）
# ---------------------------------------------------------------------------
def test_dry_run_plan_reports_counts_without_db():
    p = SP.plan(SUBJECT)
    assert p["subject_id"] == SUBJECT
    assert p["trait_count"] == 17
    assert p["domains"]["TEMPERAMENT"] == 3
    assert p["domains"]["VOICE"] == 4
    assert p["domains"]["INTEREST"] == 1
    assert p["domains"]["RELATIONSHIP"] >= 2  # canon 私有模式 + 核心关系
    assert p["domains"]["BOUNDARY"] == 1  # canon SOCIAL（公开距离）重映射；群聊隐私属 PRIVACY
    assert p["state_tables"] == ["emotion_states", "physical_states", "expression_styles"]
    assert "DO NOTHING" in p["idempotency"]


def test_cli_dry_run_exits_zero(capsys):
    assert SP.main(["--dry-run", "--subject", SUBJECT]) == 0
    out = capsys.readouterr().out
    assert json.loads(out)["trait_count"] == 17