"""Unit tests for amo_data.episodic_memory — pure logic, no database.

Covers the V4-3 mandates (用户 v4.0 §6/§7):

1. 过程阶段模型：idea->…->next_decision 九阶段、各阶段时间戳＋真实时间消耗；
2. epistemic 标记：USER_STATED/SOURCE_VERIFIED/DERIVED/INFERRED/UNKNOWN，
   模型生成细节强制降级、绝不当真实经历；
3. 不确定性/矛盾并存：同 aspect 不同取值共享 conflict_group，均保留不覆盖；
4. 回溯原文：证据指针链完整可回溯，原文缺失标注 broken_links；
5. 与 Agent5 lifecycle / Agent3 events 的接口形态（FragmentEvent / payload /
   memory_items 行）。

A small FakeConn (in-memory stand-in for asyncpg) is used only to assert the
SQL-level shape of persist_episode(); no real database is needed.
"""

import asyncio
import json
from datetime import datetime, timezone
from uuid import UUID

import pytest

from amo_data.episodic_memory import (
    DEFAULT_DOMAIN,
    EPISODE_ASPECTS,
    EPISODE_MEMORY_TYPE,
    EPISODE_SOURCE_TYPE,
    EPISTEMIC_RANK,
    EPISTEMIC_STATUSES,
    EPISTEMIC_TO_VERIFICATION,
    PIPELINE_EPISTEMIC_TO_STORE,
    PROCESS_STAGES,
    Episode,
    EpisodeDetail,
    StageRecord,
    build_stage,
    detail_is_firsthand,
    enforce_epistemic_status,
    episode_conflicts,
    fetch_episode_sources,
    parse_timestamp,
    persist_episode,
    persist_episode_idempotent,
    record_episode,
    render_episode,
    trace_episode_sources,
    unreliable_details,
    weakest_epistemic,
)

OWNER = "22222222-2222-2222-2222-222222222222"
POINTER = {"source_table": "memory_items", "source_id": "11111111-1111-1111-1111-111111111111"}


# ---------------------------------------------------------------------------
# helpers / fake connection
# ---------------------------------------------------------------------------


class FakeRecord:
    def __init__(self, data: dict):
        self._data = dict(data)

    def keys(self):
        return self._data.keys()

    def __getitem__(self, key):
        return self._data[key]


class FakeConn:
    """Minimal asyncpg-shaped stand-in; records every executed statement."""

    def __init__(self, fetchrow_result=None):
        self.fetchrow_result = fetchrow_result
        self.calls: list[tuple[str, tuple]] = []

    async def fetchrow(self, sql, *params):
        self.calls.append((sql, params))
        if callable(self.fetchrow_result):
            return self.fetchrow_result(sql, params)
        return self.fetchrow_result


def coffee_episode(**overrides):
    """一段完整的去咖啡店经历（v4.0 §6 的样例场景）。"""
    kwargs = dict(
        title="周末去咖啡店",
        owner_entity_id=OWNER,
        domain="daily_life",
        why="想找个安静地方看书",
        pre_state={"value": "在家休息，有点无聊", "epistemic_status": "USER_STATED"},
        choice="选了公司附近的那家 % Arabica",
        duration={"value": "大概坐了二十分钟", "uncertain": True},
        actions="点了手冲，看了半小时书",
        feeling={"value": "比预期安静，但座位有点硬", "epistemic_status": "USER_STATED"},
        worth_revisiting="值得再去，但不常去",
        future_influence="以后想看书优先选有软座的店",
        stages=[
            {"stage": "idea", "started_at": "2026-12-05T08:00:00+00:00",
             "ended_at": "2026-12-05T08:10:00+00:00", "epistemic_status": "USER_STATED"},
            {"stage": "intention", "started_at": "2026-12-05T08:10:00+00:00",
             "ended_at": "2026-12-05T08:12:00+00:00", "epistemic_status": "USER_STATED"},
            {"stage": "plan", "started_at": "2026-12-05T08:12:00+00:00",
             "ended_at": "2026-12-05T08:15:00+00:00", "epistemic_status": "USER_STATED"},
            {"stage": "prepare", "started_at": "2026-12-05T08:15:00+00:00",
             "ended_at": "2026-12-05T08:40:00+00:00", "epistemic_status": "USER_STATED"},
            {"stage": "act", "started_at": "2026-12-05T08:40:00+00:00",
             "ended_at": "2026-12-05T09:40:00+00:00", "epistemic_status": "USER_STATED"},
            {"stage": "feedback", "started_at": "2026-12-05T09:00:00+00:00",
             "ended_at": "2026-12-05T09:05:00+00:00", "epistemic_status": "USER_STATED"},
            {"stage": "result", "started_at": "2026-12-05T09:40:00+00:00",
             "ended_at": "2026-12-05T09:41:00+00:00", "epistemic_status": "USER_STATED"},
            {"stage": "feeling", "started_at": "2026-12-05T09:41:00+00:00",
             "ended_at": "2026-12-05T09:45:00+00:00", "epistemic_status": "USER_STATED"},
            {"stage": "next_decision", "started_at": "2026-12-05T09:45:00+00:00",
             "ended_at": "2026-12-05T09:46:00+00:00", "epistemic_status": "USER_STATED"},
        ],
        source_pointers=[dict(POINTER, label="用户口述原文")],
        recorded_at="2026-12-05T10:00:00+00:00",
    )
    kwargs.update(overrides)
    return record_episode(**kwargs)


# ---------------------------------------------------------------------------
# 1. 过程阶段模型
# ---------------------------------------------------------------------------


def test_process_stages_canonical_order():
    assert PROCESS_STAGES == (
        "idea", "intention", "plan", "prepare", "act",
        "feedback", "result", "feeling", "next_decision",
    )


def test_build_stage_rejects_unknown_stage():
    with pytest.raises(ValueError, match="unknown process stage"):
        build_stage("sleep")


def test_build_stage_rejects_unknown_epistemic_status():
    with pytest.raises(ValueError, match="unknown epistemic_status"):
        build_stage("act", epistemic_status="CONFIRMED")


def test_missing_stages_are_allowed_and_reported():
    episode = record_episode(
        title="随手记录",
        stages=[{"stage": "idea"}, {"stage": "act"}],
    )
    assert episode.missing_stages == ("intention", "plan", "prepare", "feedback",
                                      "result", "feeling", "next_decision")
    # 未覆盖阶段只标注，不补造记录
    assert len(episode.stages) == 2


def test_full_journey_keeps_every_aspect_and_stage():
    episode = coffee_episode()
    # 八个 aspect 齐全（v4.0 §6：why/pre_state/choice/duration/actions/feeling/
    # worth_revisiting/future_influence）
    for aspect in EPISODE_ASPECTS:
        assert episode.detail(aspect) is not None, aspect
    assert len(episode.ordered_stages) == 9
    assert [s.stage for s in episode.ordered_stages] == list(PROCESS_STAGES)
    assert episode.is_firsthand is True


# ---------------------------------------------------------------------------
# 2. 时间消耗
# ---------------------------------------------------------------------------


def test_stage_duration_computed_from_timestamps():
    stage = build_stage(
        "act",
        started_at="2026-12-05T09:00:00+00:00",
        ended_at="2026-12-05T09:45:00+00:00",
        epistemic_status="USER_STATED",
    )
    assert stage.duration_seconds == 2700.0
    assert stage.duration_known is True
    assert stage.duration_is_estimate is False
    # 默认 UNKNOWN：来源未确认的耗时按估计对待（不确定 allowed，但不冒充真实）
    unknown = build_stage(
        "act",
        started_at="2026-12-05T09:00:00+00:00",
        ended_at="2026-12-05T09:45:00+00:00",
    )
    assert unknown.duration_is_estimate is True


def test_explicit_duration_wins_and_conflict_is_flagged_not_fixed():
    stage = build_stage(
        "act",
        started_at="2026-12-05T09:00:00+00:00",
        ended_at="2026-12-05T09:45:00+00:00",
        duration_seconds=1200,  # 自报 20 分钟，与时间戳推算 45 分钟矛盾
    )
    assert stage.duration_seconds == 1200.0  # 保留显式值，不静默改写
    assert stage.duration_conflict is True    # 矛盾并存标注


def test_negative_duration_rejected():
    with pytest.raises(ValueError, match="negative duration"):
        build_stage("act", duration_seconds=-5)


def test_end_before_start_flagged_not_corrected():
    stage = build_stage(
        "act",
        started_at="2026-12-05T09:45:00+00:00",
        ended_at="2026-12-05T09:00:00+00:00",
    )
    assert stage.time_anomaly == "end_before_start"
    assert stage.started_at == "2026-12-05T09:45:00+00:00"  # 原始值保留
    assert stage.ended_at == "2026-12-05T09:00:00+00:00"


def test_unknown_time_is_allowed_and_duration_stays_none():
    stage = build_stage("prepare")
    assert stage.duration_seconds is None
    assert stage.duration_known is False
    assert stage.has_timestamps is False


def test_inferred_duration_is_marked_as_estimate():
    stated = build_stage("act", duration_seconds=60, epistemic_status="USER_STATED")
    guessed = build_stage("act", duration_seconds=60, epistemic_status="INFERRED")
    assert stated.duration_is_estimate is False
    assert guessed.duration_is_estimate is True


def test_episode_span_sum_and_coverage():
    episode = coffee_episode()
    # 08:00 -> 09:46 全程跨度
    assert episode.span_seconds == (9 * 3600 + 46 * 60) - (8 * 3600)
    known = [s for s in episode.stages if s.duration_seconds is not None]
    assert episode.stage_duration_sum == pytest.approx(sum(s.duration_seconds for s in known))
    assert episode.duration_coverage == 1.0
    # 一个耗时都没有 -> None，不假装 0
    empty = record_episode(title="无时间", stages=[{"stage": "idea"}])
    assert empty.span_seconds is None
    assert empty.stage_duration_sum is None
    assert empty.duration_coverage == 0.0


def test_causality_violation_flagged_at_episode_level():
    episode = record_episode(
        title="顺序异常",
        stages=[
            {"stage": "idea", "started_at": "2026-12-05T10:00:00+00:00"},
            {"stage": "act", "started_at": "2026-12-05T09:00:00+00:00"},
        ],
    )
    anomalies = episode.time_anomalies()
    assert any("causality" in item and "act" in item and "idea" in item for item in anomalies)


# ---------------------------------------------------------------------------
# 3. epistemic 标记 / 不确定性 / 模型生成边界
# ---------------------------------------------------------------------------


def test_plain_string_detail_defaults_to_user_stated():
    episode = record_episode(title="t", why="想喝咖啡")
    detail = episode.detail("why")
    assert detail.epistemic_status == "USER_STATED"


def test_conservative_default_can_be_overridden():
    episode = record_episode(title="t", why="想喝咖啡", default_detail_status="UNKNOWN")
    assert episode.detail("why").epistemic_status == "UNKNOWN"
    assert episode.is_firsthand is False


def test_enforce_demotes_model_generated_status():
    assert enforce_epistemic_status("USER_STATED", model_generated=True) == "INFERRED"
    assert enforce_epistemic_status("SOURCE_VERIFIED", model_generated=True) == "INFERRED"
    assert enforce_epistemic_status("INFERRED", model_generated=True) == "INFERRED"
    assert enforce_epistemic_status("USER_STATED") == "USER_STATED"


def test_model_generated_detail_never_treated_as_real_experience():
    episode = record_episode(
        title="t",
        details=[{
            "aspect": "feeling",
            "value": "模型想象出来的愉快感受",
            "epistemic_status": "USER_STATED",  # 调用方误标
            "model_generated": True,
        }],
    )
    detail = episode.detail("feeling")
    assert detail.epistemic_status == "INFERRED"  # 构造时强制降级
    assert detail_is_firsthand(detail) is False
    assert detail in unreliable_details(episode)
    # 细节层面不可信，但整段仍有真实核心时 episode 可 firsthand
    assert episode.is_firsthand is False  # 本例只有这一条细节


def test_model_synthesized_episode_is_never_firsthand():
    episode = record_episode(
        title="模型重构的经历",
        why="用户确实说过想喝咖啡",
        model_synthesized=True,
    )
    assert episode.is_firsthand is False
    assert "模型重构" in render_episode(episode)
    # 整段模型重构时全部细节都列入不可信清单
    assert len(unreliable_details(episode)) == len(episode.details)


def test_all_inferred_episode_not_firsthand():
    episode = record_episode(
        title="推断出来的经历",
        details=[
            {"aspect": "choice", "value": "某家店", "epistemic_status": "INFERRED"},
            {"aspect": "feeling", "value": "不错", "epistemic_status": "UNKNOWN"},
        ],
    )
    assert episode.is_firsthand is False
    assert len(unreliable_details(episode)) == 2


def test_derived_detail_without_pointer_is_unreliable():
    unsourced = EpisodeDetail(aspect="actions", value="派生内容", epistemic_status="DERIVED")
    sourced = EpisodeDetail(
        aspect="actions", value="派生内容", epistemic_status="DERIVED",
        source_pointer={"source_table": "timeline_events", "source_id": "x"},
    )
    assert detail_is_firsthand(unsourced) is False
    assert detail_is_firsthand(sourced) is True


def test_weakest_epistemic_ranking():
    assert weakest_epistemic([]) == "UNKNOWN"
    assert weakest_epistemic(["USER_STATED", "SOURCE_VERIFIED"]) in {
        "USER_STATED", "SOURCE_VERIFIED",
    }
    assert weakest_epistemic(["USER_STATED", "INFERRED"]) == "INFERRED"
    assert weakest_epistemic(["INFERRED", "UNKNOWN"]) == "UNKNOWN"
    assert max(EPISTEMIC_RANK, key=EPISTEMIC_RANK.get) in {"USER_STATED", "SOURCE_VERIFIED"}


def test_episode_verification_never_promoted_to_confirmed():
    mixed = coffee_episode(
        details=[{"aspect": "extra", "value": "猜的", "epistemic_status": "INFERRED"}],
    )
    assert mixed.verification == "INFERRED"  # 最弱环节拉低，绝不 CONFIRMED
    stated_only = coffee_episode()
    assert stated_only.verification == "OBSERVED"
    for label in EPISTEMIC_TO_VERIFICATION.values():
        assert not label.startswith("CONFIRMED")


# ---------------------------------------------------------------------------
# 4. 矛盾并存
# ---------------------------------------------------------------------------


def test_conflicting_details_coexist_in_one_group():
    episode = record_episode(
        title="矛盾的耗时",
        details=[
            {"aspect": "duration", "value": "二十分钟", "epistemic_status": "USER_STATED"},
            {"aspect": "duration", "value": "半小时", "epistemic_status": "INFERRED",
             "uncertain": True},
        ],
    )
    # 两个取值都保留，不被覆盖
    values = [d.value for d in episode.aspect_values("duration")]
    assert sorted(values) == sorted(["二十分钟", "半小时"])
    groups = episode_conflicts(episode)
    assert len(groups) == 1
    group = groups[0]
    assert group.predicate == "duration"
    assert len(group.member_ids) == 2
    assert group.coexist is True
    assigned = {d.conflict_group for d in episode.aspect_values("duration")}
    assert assigned == {group.group_id}  # 同组 id，并存标注


def test_redundant_same_value_is_not_a_conflict():
    episode = record_episode(
        title="重复",
        details=[
            {"aspect": "choice", "value": "同一颗星", "epistemic_status": "USER_STATED"},
            {"aspect": "choice", "value": "同一颗星", "epistemic_status": "USER_STATED"},
        ],
    )
    assert episode_conflicts(episode) == []
    assert episode.has_conflicts is False


def test_conflict_group_id_is_deterministic():
    # 同一 episode、同组取值、不同细节顺序 -> 组 id 相同（取值先排序）
    a = coffee_episode(title="t", episode_id="ep-fixed", details=[
        {"aspect": "choice", "value": "A"}, {"aspect": "choice", "value": "B"},
    ])
    b = coffee_episode(title="t", episode_id="ep-fixed", details=[
        {"aspect": "choice", "value": "B"}, {"aspect": "choice", "value": "A"},
    ])
    assert a.conflict_groups[0].group_id == b.conflict_groups[0].group_id
    # 不同 episode 的组 id 不同（subject_id 参与哈希）
    c = coffee_episode(title="t", episode_id="ep-other", details=[
        {"aspect": "choice", "value": "A"}, {"aspect": "choice", "value": "B"},
    ])
    assert c.conflict_groups[0].group_id != a.conflict_groups[0].group_id


def test_reported_duration_vs_stage_time_conflict_coexists():
    # 用户口径"大概二十分钟"（不确定）与阶段时间戳推算的 60 分钟并存
    episode = coffee_episode()
    reported = episode.detail("duration")
    assert reported.uncertain is True
    # 阶段真实耗时合计 6660s（idea600+intention120+plan180+prepare1500+act3600
    # +feedback300+result60+feeling240+next_decision60），与用户口径"二十分钟"
    # 并存；整段跨度 6360s（08:00->09:46）。
    assert episode.stage_duration_sum == pytest.approx(6660.0)
    assert episode.span_seconds == pytest.approx(6360.0)
    assert episode.has_conflicts is False  # duration 只有一条细节，不算矛盾
    # 矛盾出现在"用户口径 vs 真实耗时"时，应通过 aspect 细节 + uncertain 表达，
    # 或显式给两条 duration 细节（上一组测试覆盖组语义）。


# ---------------------------------------------------------------------------
# 5. 回溯原文
# ---------------------------------------------------------------------------


def test_trace_without_resolver_returns_intact_chain():
    episode = coffee_episode()
    trace = trace_episode_sources(episode)
    assert trace.complete is True
    assert trace.broken_links is False
    assert len(trace.found) == 1
    assert trace.found[0]["source_id"] == POINTER["source_id"]


def test_trace_missing_original_is_broken_link():
    episode = coffee_episode(
        source_pointers=[dict(POINTER, source_id="aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")]
    )

    def resolver(pointer):
        if pointer.source_id == POINTER["source_id"]:
            return {"id": pointer.source_id, "title": "原文"}
        return None

    trace = trace_episode_sources(episode, resolver=resolver)
    assert trace.broken_links is True
    assert trace.complete is False
    assert len(trace.missing) == 1


def test_source_pointers_auto_collected_and_deduped():
    pointer = {"source_table": "timeline_events", "source_id": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"}
    episode = record_episode(
        title="t",
        stages=[{"stage": "act", "source_pointer": dict(pointer, label="行动原文")}],
        details=[{"aspect": "feeling", "value": "好", "source_pointer": dict(pointer)}],
        source_pointers=[dict(pointer), dict(POINTER)],
    )
    keys = [(p.source_table, p.source_id) for p in episode.source_pointers]
    assert len(keys) == len(set(keys)) == 2  # 显式 + 内嵌指针去重合并
    assert ("timeline_events", "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb") in keys
    assert ("memory_items", "11111111-1111-1111-1111-111111111111") in keys


def test_render_episode_traces_back_to_original():
    episode = coffee_episode()
    text = render_episode(episode)
    # 摘要可回溯：指针 id、阶段时间戳、真实耗时、epistemic 标记都在渲染里
    assert POINTER["source_id"] in text
    assert "2026-12-05T08:40:00+00:00" in text
    assert "耗时" in text
    assert "USER_STATED" in text
    assert "想法产生" in text and "下一次决定" in text


def test_fetch_episode_sources_via_fake_conn():
    episode = coffee_episode()

    async def run():
        conn = FakeConn(fetchrow_result=FakeRecord(
            {"id": UUID(POINTER["source_id"]), "title": "原文", "body": "内容",
             "recorded_at": None}
        ))
        trace = await fetch_episode_sources(conn, episode)
        return trace, conn

    trace, conn = asyncio.run(run())
    assert trace.complete is True
    assert len(trace.found) == 1
    assert len(conn.calls) == 1
    assert "memory_items" in conn.calls[0][0]


# ---------------------------------------------------------------------------
# 6. 下游接口形态（Agent5 lifecycle / Agent3 events / memory_items 行）
# ---------------------------------------------------------------------------


def test_to_fragment_matches_lifecycle_fragment_shape():
    episode = coffee_episode()
    fragment = episode.to_fragment()
    assert fragment.source_table == "memory_items"
    assert fragment.source_id == episode.episode_id
    assert fragment.source_type == EPISODE_SOURCE_TYPE
    assert fragment.verification in {
        "CONFIRMED_BY_USER", "CONFIRMED_BY_ADMIN", "OBSERVED", "PROPOSED",
        "UNCONFIRMED", "INFERRED", "DISPUTED", "SUPERSEDED", "REJECTED",
    }
    assert fragment.body == render_episode(episode)


def test_to_event_payload_consumable_by_agent3():
    episode = coffee_episode()
    payload = episode.to_event_payload()
    # extract_candidates 扫描的文本键
    for key in ("title", "summary", "body"):
        assert isinstance(payload[key], str) and payload[key]
    assert payload["suggested_dedup_key"] == f"episode:{episode.episode_id}"
    assert payload["suggested_event_type"] in {"ConversationTurn", "TaskCompleted"}
    json.dumps(payload, ensure_ascii=False)  # 可进 jsonb


def test_pipeline_epistemic_mapping_aligned_with_agent3():
    # 与 Agent3 memory_events.EPISTEMIC_STATUS_TO_STORE 的契约（054 CHECK 值）
    assert PIPELINE_EPISTEMIC_TO_STORE["observed"] == "USER_STATED"
    assert PIPELINE_EPISTEMIC_TO_STORE["inferred"] == "INFERRED"
    assert PIPELINE_EPISTEMIC_TO_STORE["unconfirmed"] == "UNKNOWN"
    assert set(PIPELINE_EPISTEMIC_TO_STORE.values()) <= set(EPISTEMIC_STATUSES)

    asyncpg = pytest.importorskip("asyncpg", reason="Agent3 pipeline needs asyncpg")
    del asyncpg
    from amo_data.memory_events import EPISTEMIC_STATUS_TO_STORE

    for pipeline_status, store_status in EPISTEMIC_STATUS_TO_STORE.items():
        assert PIPELINE_EPISTEMIC_TO_STORE[pipeline_status] == store_status


def test_to_memory_item_row_shape_and_source_ref_roundtrip():
    episode = coffee_episode(
        details=[
            {"aspect": "duration", "value": "二十分钟", "epistemic_status": "USER_STATED"},
            {"aspect": "duration", "value": "半小时", "epistemic_status": "INFERRED"},
        ],
    )
    row = episode.to_memory_item_row()
    assert row["memory_type"] == EPISODE_MEMORY_TYPE
    assert row["source_type"] == EPISODE_SOURCE_TYPE
    assert row["domain"] == "daily_life"
    assert row["epistemic_status"] == episode.weakest_epistemic
    assert row["conflict_group"] is not None  # 有矛盾组时写 054 的 conflict_group 列
    assert row["epistemic_status"] in EPISTEMIC_STATUSES
    # source_ref 存完整经历，可回溯
    ref = json.loads(row["source_ref"])
    assert ref["episode_id"] == episode.episode_id
    assert ref["source_pointers"][0]["source_id"] == POINTER["source_id"]
    assert len(ref["stages"]) == 9
    restored = Episode.from_dict(ref)
    assert restored.episode_id == episode.episode_id
    assert len(restored.stages) == 9
    assert restored.details == episode.details


def test_row_defaults_domain_and_optional_fields():
    episode = record_episode(title="最小经历", why="随便走走")
    row = episode.to_memory_item_row()
    assert row["domain"] == DEFAULT_DOMAIN
    assert row["event_start"] is None
    assert row["event_end"] is None
    assert row["confidence"] is None  # 无细节置信度 -> 最低信任
    assert row["clarity"] == "UNKNOWN"


def test_persist_episode_inserts_one_row_and_returns_id():
    episode = coffee_episode(
        details=[
            {"aspect": "duration", "value": "二十分钟", "epistemic_status": "USER_STATED"},
            {"aspect": "duration", "value": "半小时", "epistemic_status": "INFERRED"},
        ],
    )
    assert episode.conflict_groups  # 前置：存在矛盾组，conflict_group 参数非空
    row_id = UUID(int=42)

    async def run():
        conn = FakeConn(fetchrow_result=FakeRecord({"id": row_id}))
        inserted = await persist_episode(conn, episode)
        return inserted, conn

    inserted, conn = asyncio.run(run())
    assert inserted == str(row_id)
    assert len(conn.calls) == 1
    sql, params = conn.calls[0]
    assert "INSERT INTO memory_items" in sql
    assert "EPISODE_RECORD" not in sql  # 值走参数，不内插
    # 参数顺序与 _INSERT_SQL 占位符一致：owner 在第 1 位
    assert str(params[0]) == OWNER
    assert params[16] == EPISODE_SOURCE_TYPE  # source_type 参数位
    assert params[18] == episode.weakest_epistemic  # epistemic_status 参数位（054 列）
    assert params[19] == episode.conflict_groups[0].group_id  # conflict_group 参数位


def test_persist_episode_binds_datetime_for_timestamptz_params():
    """asyncpg 对 $n::timestamptz 参数要求 datetime 对象（ISO 字符串会 DataError）。

    回归保护：E2E（真实 PostgreSQL）曾因此失败；FakeConn 不校验类型，
    故在此显式断言绑定参数类型。
    """
    episode = coffee_episode()  # 9 阶段均带时间戳

    async def run():
        conn = FakeConn(fetchrow_result=FakeRecord({"id": row_id}))
        inserted = await persist_episode(conn, episode)
        return inserted, conn

    row_id = UUID(int=7)
    inserted, conn = asyncio.run(run())
    params = conn.calls[0][1]
    assert inserted == str(row_id)
    assert isinstance(params[7], datetime)   # event_start
    assert isinstance(params[8], datetime)   # event_end
    # coffee_episode 带 recorded_at -> 绑定为 datetime（COALESCE 不再需要）
    assert isinstance(params[20], datetime)


def test_persist_idempotent_binds_datetime_params():
    episode = coffee_episode()

    class SeqConn:
        def __init__(self, results):
            self.results = list(results)
            self.calls = []

        async def fetchrow(self, sql, *params):
            self.calls.append((sql, params))
            return self.results.pop(0) if self.results else None

    conn = SeqConn([
        None,                                 # 预查：无既有行
        FakeRecord({"id": UUID(int=7)}),      # INSERT RETURNING
    ])
    result = asyncio.run(
        persist_episode_idempotent(conn, episode, idempotency_key="k1",
                                   request_hash="h1")
    )
    assert result.created is True
    insert_params = conn.calls[1][1]
    assert isinstance(insert_params[7], datetime)
    assert isinstance(insert_params[8], datetime)
    assert insert_params[21] == "k1"          # idempotency_key
    assert insert_params[22] == "h1"          # request_hash


def test_persist_episode_requires_owner():
    episode = record_episode(title="无主经历")

    async def run():
        conn = FakeConn()
        with pytest.raises(ValueError, match="owner_entity_id"):
            await persist_episode(conn, episode)

    asyncio.run(run())


def test_stage_and_detail_roundtrip_to_dict():
    stage = build_stage("act", started_at="2026-12-05T09:00:00+00:00",
                        duration_seconds=60, epistemic_status="USER_STATED",
                        source_pointer=dict(POINTER))
    restored = StageRecord.from_dict(stage.to_dict())
    assert restored == stage
    detail = EpisodeDetail(aspect="feeling", value="好", epistemic_status="USER_STATED",
                           confidence=0.9, uncertain=True)
    assert EpisodeDetail.from_dict(detail.to_dict()) == detail


def test_parse_timestamp_lenient():
    assert parse_timestamp(None) is None
    assert parse_timestamp("not-a-date") is None
    naive = parse_timestamp("2026-12-05T09:00:00")
    assert naive is not None and naive.tzinfo == timezone.utc
    zulu = parse_timestamp("2026-12-05T09:00:00Z")
    assert zulu == naive
    assert parse_timestamp(datetime(2026, 12, 5, 9, tzinfo=timezone.utc)) == zulu


def test_record_episode_rejects_empty_title():
    with pytest.raises(ValueError, match="title"):
        record_episode(title="  ")


def test_gaps_documented():
    from amo_data.episodic_memory import GAPS

    assert GAPS  # 已知缺口显式列出（阶段级检索/检索接线/模糊耗时等）