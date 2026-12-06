# -*- coding: utf-8 -*-
"""Context Retrieval Engine 纯逻辑单测（不依赖数据库）。

覆盖任务规格三组验收点 + 迁移/SQL 契约：
  ① 双检索：时间窗（最近 20 轮/一天/一周）+ 语义（向量余弦）+ 合并
     （RRF/互证/关键词门槛——“只关键词相似、实际不相关”被过滤）。
  ② 来源保留：messages 原文（RAW_MESSAGE）与模型摘要（MODEL_SUMMARY）
     分来源标注、分节渲染，摘要带“模型生成·非原文”标签与生成者。
  ③ 流程五步：识别 → 检索 → 组装 → 交模型 payload → 记忆更新计划/执行。
  ④ 065 迁移与 SQL 构造器契约（文件系统级，无需 PostgreSQL）。
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from amo_data.context_retrieval import (
    DEFAULT_KEYWORD_GATE,
    DEFAULT_RECENT_TURNS,
    EMBEDDING_DIMENSIONS,
    EVENT_CONVERSATION_SUMMARIZED,
    EVENT_MESSAGE_RECEIVED,
    EVENT_RELATION_EXTRACTED,
    RRF_K,
    SOURCE_MODEL_SUMMARY,
    SOURCE_RAW_MESSAGE,
    WINDOW_LAST_DAY,
    WINDOW_LAST_WEEK,
    ContextItem,
    ContextRetrievalEngine,
    EmbeddingRecord,
    HashingEmbedder,
    InMemoryContextStore,
    MergeConfig,
    MessageTurn,
    PersonHint,
    SQL_FTS_MESSAGES,
    SQL_INSERT_EMBEDDING,
    SQL_INSERT_EVENT,
    SQL_INSERT_MESSAGE,
    SQL_INVALIDATE_SUMMARIES,
    SQL_RECENT_MESSAGES,
    SQL_SEMANTIC_SEARCH,
    SummaryRecord,
    assemble_context,
    build_model_payload,
    cosine_similarity,
    estimate_tokens,
    execute_memory_update,
    merge_retrieval,
    message_to_item,
    plan_memory_update,
    recognize_context,
    summary_to_item,
    window_since,
)
from amo_data.memory_events import EVENT_TYPES as MEMORY_EVENT_TYPES

NOW = datetime(2026, 12, 7, 0, 0, 0, tzinfo=timezone.utc)
ROOT = Path(__file__).resolve().parents[1]


def make_turn(
    index: int,
    content: str,
    *,
    conversation_id: str = "conv-1",
    speaker: str = "沈心墨",
    minutes_ago: int = 0,
    turn_id: str | None = None,
) -> MessageTurn:
    return MessageTurn(
        conversation_id=conversation_id,
        turn_index=index,
        content=content,
        speaker=speaker,
        speaker_role="user",
        recipient="family-group",
        occurred_at=NOW - timedelta(minutes=minutes_ago),
        id=turn_id or f"msg-{index:04d}",
    )


def make_embedding_target(
    turn: MessageTurn, embedder: HashingEmbedder
) -> EmbeddingRecord:
    import hashlib

    vector = embedder.embed([turn.content])[0]
    return EmbeddingRecord(
        target_table="messages",
        target_id=turn.id or "",
        target_kind=SOURCE_RAW_MESSAGE,
        model_id=embedder.model_id,
        vector=tuple(vector),
        text_hash=hashlib.sha256(turn.content.encode("utf-8")).hexdigest(),
        dimensions=len(vector),
    )


# ---------------------------------------------------------------------------
# ① 双检索：时间窗
# ---------------------------------------------------------------------------


def test_window_since_presets():
    assert window_since("last_turns") is None  # 轮次窗口不走时间
    day = window_since(WINDOW_LAST_DAY, now=NOW)
    week = window_since(WINDOW_LAST_WEEK, now=NOW)
    assert day == NOW - timedelta(days=1)
    assert week == NOW - timedelta(days=7)
    with pytest.raises(ValueError):
        window_since("last_year")


def test_default_recent_turns_is_20():
    assert DEFAULT_RECENT_TURNS == 20
    assert MergeConfig().hard_window_turns == 20


@pytest.mark.asyncio
async def test_temporal_retrieval_returns_recent_20_turns_newest_first():
    store = InMemoryContextStore()
    for i in range(25):  # 25 轮，超出硬窗口 5 轮
        await store.add_message(make_turn(i, f"第{i}轮内容", minutes_ago=25 - i))
    recent = await store.recent_messages("conv-1", 20)
    assert len(recent) == 20
    assert [t.turn_index for t in recent] == list(range(24, 4, -1))  # 新→旧
    assert recent[0].turn_index == 24


@pytest.mark.asyncio
async def test_messages_since_time_window_filters_by_time():
    store = InMemoryContextStore()
    await store.add_message(make_turn(0, "一周前的消息", minutes_ago=8 * 24 * 60))
    await store.add_message(make_turn(1, "两天前的消息", minutes_ago=2 * 24 * 60))
    await store.add_message(make_turn(2, "一小时前的消息", minutes_ago=60))
    week_ago = await store.messages_since(NOW - timedelta(days=7))
    assert {t.turn_index for t in week_ago} == {1, 2}
    day_ago = await store.messages_since(NOW - timedelta(days=1))
    assert {t.turn_index for t in day_ago} == {2}


# ---------------------------------------------------------------------------
# ① 双检索：语义（确定性 Embedder + 余弦）
# ---------------------------------------------------------------------------


def test_hashing_embedder_deterministic_and_normalized():
    embedder = HashingEmbedder()
    assert embedder.dimensions == EMBEDDING_DIMENSIONS == 512
    first = embedder.embed(["周末一起去爬山吧"])[0]
    second = embedder.embed(["周末一起去爬山吧"])[0]
    assert first == second  # 确定性：同文本恒同向量
    norm = sum(v * v for v in first) ** 0.5
    assert abs(norm - 1.0) < 1e-9  # L2 归一化
    assert len(first) == 512


def test_cosine_similarity_semantic_neighborhood():
    embedder = HashingEmbedder()
    query = embedder.embed(["周末爬山计划"])[0]
    related = embedder.embed(["我们周末去爬山吧"])[0]
    unrelated = embedder.embed(["今天天气不错"])[0]
    assert cosine_similarity(query, related) > cosine_similarity(query, unrelated)
    assert cosine_similarity(query, related) > 0.3


@pytest.mark.asyncio
async def test_semantic_search_ranks_by_similarity_and_honors_kind_filter():
    store = InMemoryContextStore()
    embedder = HashingEmbedder()
    hiking = make_turn(0, "周末爬山计划要不要一起", minutes_ago=300)
    weather = make_turn(1, "今天天气不错", minutes_ago=200)
    for turn in (hiking, weather):
        await store.add_message(turn)
        await store.add_embedding(make_embedding_target(turn, embedder))
    query = embedder.embed(["周末去爬山"])[0]
    hits = await store.semantic_search(query, limit=5)
    assert hits
    assert hits[0].body.startswith("周末爬山")  # 语义相关排前
    assert hits[0].relevance >= hits[-1].relevance
    # target_kind 过滤：只查摘要类别时原文不出现（来源不混同）。
    summary_only = await store.semantic_search(
        query, kinds=(SOURCE_MODEL_SUMMARY,), limit=5
    )
    assert summary_only == []


# ---------------------------------------------------------------------------
# ① 双检索：合并（互证 + 关键词门槛）
# ---------------------------------------------------------------------------


def _item(key: str, body: str, *, relevance: float | None = None) -> ContextItem:
    return ContextItem(
        id=key,
        source_kind=SOURCE_RAW_MESSAGE,
        source_table="messages",
        source_id=key,
        title="",
        body=body,
        occurred_at=NOW,
        relevance=relevance,
    )


def test_merge_corroboration_bonus_and_ranking():
    temporal = [_item("a", "条目A"), _item("b", "条目B"), _item("c", "条目C")]
    semantic = [_item("b", "条目B", relevance=0.9), _item("d", "条目D", relevance=0.8)]
    merged = merge_retrieval(temporal, semantic, config=MergeConfig(hard_window_turns=1))
    by_id = {item.source_id: item for item in merged}
    # b 双路命中 → 互证加分，且分数最高（硬窗口=1 时仅 a 靠硬窗口保留）。
    assert by_id["b"].corroborated is True
    assert by_id["b"].score > by_id["a"].score
    assert by_id["d"].corroborated is False
    # RRF 分数结构：w_t/(K+rank_t) + w_s/(K+rank_s) + bonus
    cfg = MergeConfig(hard_window_turns=1)
    expected_b = (
        cfg.weight_temporal / (RRF_K + 2)
        + cfg.weight_semantic / (RRF_K + 1)
        + cfg.corroboration_bonus
    )
    assert by_id["b"].score == pytest.approx(round(expected_b, 6))


def test_merge_filters_keyword_only_irrelevant_items():
    """只关键词相似（语义分低于门槛）且不在硬窗口 → 过滤（双路命中也不例外）。"""
    # 时间路：硬窗口=2，第 3 名及以后超出硬窗口。
    temporal = [
        _item("recent-1", "最近消息一"),
        _item("recent-2", "最近消息二"),
        _item("old-3", "很久以前的消息"),
    ]
    # 语义路：old-3 仅词面沾边（低语义分，虽双路命中仍被拦），irrelevant 更不该进。
    semantic = [
        _item("old-3", "很久以前的消息", relevance=0.12),
        _item("irrelevant", "词面巧合", relevance=0.05),
    ]
    merged = merge_retrieval(
        temporal, semantic,
        config=MergeConfig(hard_window_turns=2, keyword_gate=DEFAULT_KEYWORD_GATE),
    )
    ids = {item.source_id for item in merged}
    assert "recent-1" in ids and "recent-2" in ids  # 硬窗口保留
    assert "old-3" not in ids  # 超出硬窗口 + 语义分 0.12 < 0.30 → 过滤
    assert "irrelevant" not in ids  # 只关键词相似、实际不相关 → 过滤


def test_merge_keeps_semantic_hit_above_gate_outside_hard_window():
    temporal = [_item(f"t{i}", f"近期{i}") for i in range(30)]
    semantic = [_item("far-but-relevant", "很久前但语义高度相关", relevance=0.85)]
    merged = merge_retrieval(
        temporal, semantic, config=MergeConfig(hard_window_turns=20)
    )
    ids = {item.source_id for item in merged}
    assert "far-but-relevant" in ids  # 语义分过门槛 → 保留
    assert len(ids) == 21  # 硬窗口 20 + 语义 1


def test_merge_deduplicates_same_record_across_paths():
    temporal = [_item("same", "同一条记录")]
    semantic = [_item("same", "同一条记录", relevance=0.7)]
    merged = merge_retrieval(temporal, semantic)
    assert len(merged) == 1
    assert merged[0].corroborated is True


# ---------------------------------------------------------------------------
# ② 来源保留：原文 vs 模型摘要
# ---------------------------------------------------------------------------


def test_raw_message_item_is_marked_as_original():
    turn = make_turn(7, "我下周去上海", speaker="沈心墨")
    item = message_to_item(turn)
    assert item.source_kind == SOURCE_RAW_MESSAGE
    assert item.is_model_generated is False
    assert item.source_table == "messages"
    tag = item.provenance_tag()
    assert "原文" in tag
    assert "沈心墨" in tag
    assert "模型" not in tag


def test_summary_item_is_marked_as_model_generated_not_original():
    summary = SummaryRecord(
        id="sum-1",
        conversation_id="conv-1",
        summary="用户计划下周去上海出差。",
        stage="出差规划",
        start_turn=0,
        end_turn=9,
        source_message_ids=("msg-0000", "msg-0001"),
        generated_by="qwen2.5-72b",
        state="ACTIVE",
        created_at=NOW,
    )
    item = summary_to_item(summary)
    assert item.source_kind == SOURCE_MODEL_SUMMARY
    assert item.is_model_generated is True
    assert item.source_table == "conversation_summaries"
    tag = item.provenance_tag()
    assert "模型摘要" in tag
    assert "模型生成" in tag and "非原文" in tag  # 摘要不得伪装成聊天记录
    assert "qwen2.5-72b" in tag
    assert item.metadata["source_message_ids"] == ["msg-0000", "msg-0001"]


def test_assemble_context_separates_raw_and_summary_sections():
    raw = message_to_item(make_turn(0, "原始聊天内容甲"))
    summary = summary_to_item(
        SummaryRecord(
            id="sum-1",
            conversation_id="conv-1",
            summary="模型总结的内容乙",
            generated_by="test-model",
            created_at=NOW,
        )
    )
    bundle = assemble_context([summary, raw], budget_tokens=2000)
    kinds = [section.kind for section in bundle.sections]
    assert "recent_raw" in kinds and "summaries" in kinds
    raw_section = next(s for s in bundle.sections if s.kind == "recent_raw")
    summary_section = next(s for s in bundle.sections if s.kind == "summaries")
    assert all(i.source_kind == SOURCE_RAW_MESSAGE for i in raw_section.items)
    assert all(i.is_model_generated for i in summary_section.items)
    # 渲染文本：摘要行带“非原文”标记，原文行不带；两节标题性质声明。
    rendered = bundle.rendered_text
    assert "最近原始聊天记录（原文，非摘要）" in rendered
    assert "会话阶段摘要（模型生成，非原文）" in rendered
    summary_lines = [
        line for line in rendered.splitlines() if "模型总结的内容乙" in line
    ]
    assert summary_lines and "非原文" in summary_lines[0]
    # 来源清单可审计：每条记录来源表/类别/是否模型生成。
    manifest_kinds = {
        (entry["source_table"], entry["is_model_generated"])
        for entry in bundle.provenance_manifest
    }
    assert ("messages", False) in manifest_kinds
    assert ("conversation_summaries", True) in manifest_kinds


def test_assemble_context_orders_raw_chronologically():
    turns = [
        make_turn(2, "第三条", minutes_ago=0),
        make_turn(0, "第一条", minutes_ago=30),
        make_turn(1, "第二条", minutes_ago=15),
    ]
    items = [message_to_item(t) for t in turns]
    bundle = assemble_context(list(reversed(items)), budget_tokens=2000)
    section = next(s for s in bundle.sections if s.kind == "recent_raw")
    bodies = [item.body for item in section.items]
    assert bodies == ["第一条", "第二条", "第三条"]  # 时间升序（对话自然顺序）


def test_assemble_context_budget_trims_lowest_priority_sections():
    items = [message_to_item(make_turn(i, f"消息内容{i}")) for i in range(60)]
    summary = summary_to_item(
        SummaryRecord(
            id="sum-1", conversation_id="conv-1",
            summary="摘要", generated_by="m", created_at=NOW,
        )
    )
    full = assemble_context(items + [summary], budget_tokens=100_000)
    assert {s.kind for s in full.sections} == {"recent_raw", "summaries"}
    # 原文节约 12 条（max_per_section），预算卡在“原文节保留、摘要节被裁”之间。
    raw_section_tokens = sum(
        estimate_tokens(item.render_line()) for item in items[:12]
    )
    tight = assemble_context(items + [summary], budget_tokens=raw_section_tokens + 1)
    assert [s.kind for s in tight.sections] == ["recent_raw"]  # 摘要节先被裁
    # 裁剪不破坏来源保留：留下的条目仍全部带来源标签。
    for item in [i for s in tight.sections for i in s.items]:
        assert item.provenance_tag()


def test_estimate_tokens_cjk_and_latin():
    assert estimate_tokens("") == 0
    assert estimate_tokens("你好世界") == 4  # CJK 每字 1
    assert estimate_tokens("hello") >= 1


# ---------------------------------------------------------------------------
# ③ 流程五步：① 识别
# ---------------------------------------------------------------------------


def test_recognize_topics_persons_anaphora():
    persons = [
        PersonHint(entity_id="e-1", name="沈心墨", aliases=("心墨", "阿墨")),
        PersonHint(entity_id="e-2", name="林知夏", aliases=("知夏",)),
    ]
    text = "心墨，知夏说她周末去爬山，他能一起去吗"
    recognized = recognize_context(
        text, known_persons=persons, recent_speakers=["用户A"]
    )
    # 人物：别名/全名匹配。
    assert {p.entity_id for p in recognized.persons} == {"e-1", "e-2"}
    # 指代：命中“他/她”，解析为最近说话人。
    assert "他" in recognized.anaphora and "她" in recognized.anaphora
    assert recognized.resolved_anaphora == ("用户A", "用户A")
    # 话题：去停用词后的实词。
    assert "爬山" in recognized.topics or "周末" in recognized.topics


def test_recognize_person_longest_alias_wins():
    persons = [
        PersonHint(entity_id="e-1", name="王小虎", aliases=("小虎",)),
        PersonHint(entity_id="e-2", name="小虎", aliases=()),
    ]
    recognized = recognize_context("小虎在吗", known_persons=persons)
    # “小虎”同时是 e-2 全名与 e-1 别名：两个都命中但各自独立（不误并为同一人）。
    assert {p.entity_id for p in recognized.persons} == {"e-1", "e-2"}


def test_recognize_resolves_anaphora_to_last_mentioned_person_without_recent_speaker():
    persons = [PersonHint(entity_id="e-1", name="林知夏")]
    recognized = recognize_context(
        "林知夏昨天说她想换工作，她打算什么时候说",
        known_persons=persons,
        recent_speakers=(),
    )
    assert recognized.resolved_anaphora[-1] == "林知夏"


# ---------------------------------------------------------------------------
# ③ 流程五步：④ 交模型 payload
# ---------------------------------------------------------------------------


def test_build_model_payload_shape():
    raw = message_to_item(make_turn(0, "原始内容"))
    bundle = assemble_context([raw], budget_tokens=2000)
    payload = build_model_payload(
        bundle, current_message="当前消息", system_prompt="你是阿墨。"
    )
    assert payload[0]["role"] == "system"
    assert "你是阿墨。" in payload[0]["content"]
    assert "原始内容" in payload[0]["content"]  # 上下文进 system
    assert payload[-1] == {"role": "user", "content": "当前消息"}
    # 引擎不调用模型：payload 是纯数据，角色集合封闭。
    assert {m["role"] for m in payload} <= {"system", "user", "assistant"}


# ---------------------------------------------------------------------------
# ③ 流程五步：⑤ 记忆更新
# ---------------------------------------------------------------------------


def test_plan_memory_update_full_actions():
    embedder = HashingEmbedder()
    turn = make_turn(10, "我和林知夏下周去上海出差", turn_id="msg-0010")
    persons = [PersonHint(entity_id="e-2", name="林知夏")]
    recognized = recognize_context(
        turn.content, known_persons=persons, recent_speakers=["沈心墨"]
    )
    active = [
        SummaryRecord(
            id="sum-old", conversation_id="conv-1", summary="旧摘要",
            start_turn=0, end_turn=9, generated_by="m1",
        ),
        SummaryRecord(
            id="sum-current", conversation_id="conv-1", summary="覆盖当前",
            start_turn=0, end_turn=10, generated_by="m1",
        ),
        SummaryRecord(
            id="sum-other-conv", conversation_id="conv-2", summary="别的会话",
            start_turn=0, end_turn=99, generated_by="m1",
        ),
    ]
    plan = plan_memory_update(
        turn, recognized=recognized, active_summaries=active, embedder=embedder
    )
    # 原文入库 + MessageReceived 事件（幂等 dedup_key）。
    assert plan.messages_to_store == (turn,)
    message_events = [
        e for e in plan.events_to_enqueue if e.event_type == EVENT_MESSAGE_RECEIVED
    ]
    assert len(message_events) == 1
    assert message_events[0].dedup_key == "conv-1:turn:10"
    # 摘要失效：未覆盖最新轮次（第 10 轮）的 ACTIVE 摘要置 STALE（软失效，
    # 不删除）；覆盖当前的摘要与别的会话不受影响；排 ConversationSummarized 事件。
    assert plan.summaries_to_invalidate == ("sum-old",)
    summary_events = [
        e for e in plan.events_to_enqueue
        if e.event_type == EVENT_CONVERSATION_SUMMARIZED
    ]
    assert len(summary_events) == 1
    assert summary_events[0].payload["invalidated_summary_ids"] == ["sum-old"]
    # 关系提炼：识别到的人物 → 候选关系（DERIVED 来源、低置信、不覆盖已确认）。
    assert any(
        r.subject_entity_id == "e-2"
        and r.source_kind == "DERIVED_FROM_ENTITIES_FACTS"
        for r in plan.relations_to_extract
    )
    assert any(
        e.event_type == EVENT_RELATION_EXTRACTED for e in plan.events_to_enqueue
    )
    # 向量刷新：原文向量 target_kind=RAW_MESSAGE（与摘要向量分开）。
    assert len(plan.embeddings_to_refresh) == 1
    emb = plan.embeddings_to_refresh[0]
    assert emb.target_table == "messages" and emb.target_id == "msg-0010"
    assert emb.target_kind == SOURCE_RAW_MESSAGE
    assert len(emb.vector) == 512


def test_plan_memory_update_without_embedder_skips_vectors():
    turn = make_turn(1, "没有向量的对话")
    plan = plan_memory_update(turn, recognized=None, active_summaries=())
    assert plan.embeddings_to_refresh == ()
    assert any("Embedder" in note for note in plan.notes)


@pytest.mark.asyncio
async def test_embedding_target_resolved_after_message_insert():
    """消息 id 未预分配（由存储分配）时，向量目标在执行期按入库 id 解析。"""
    store = InMemoryContextStore()
    embedder = HashingEmbedder()
    raw_turn = MessageTurn(
        conversation_id="conv-9", turn_index=9,
        content="没有预分配 id 的新对话", speaker="沈心墨", occurred_at=NOW,
    )
    assert raw_turn.id is None
    plan = plan_memory_update(
        raw_turn, recognized=None, active_summaries=(), embedder=embedder
    )
    assert len(plan.embeddings_to_refresh) == 1
    assert plan.embeddings_to_refresh[0].target_id == ""  # 待解析
    counts = await execute_memory_update(store, plan)
    assert counts["embeddings"] == 1
    stored = store.embeddings[0]
    assert stored.target_id == store.messages[0].id  # 解析为存储分配 id
    assert stored.target_kind == SOURCE_RAW_MESSAGE


@pytest.mark.asyncio
async def test_execute_memory_update_applies_to_store():
    store = InMemoryContextStore()
    old_summary_id = await store.add_summary(
        SummaryRecord(
            id="sum-old", conversation_id="conv-1", summary="旧摘要",
            start_turn=0, end_turn=5, generated_by="m1",
        )
    )
    turn = make_turn(6, "新对话内容", turn_id="msg-0006")
    plan = plan_memory_update(
        turn, recognized=None, active_summaries=await store.active_summaries("conv-1")
    )
    counts = await execute_memory_update(store, plan)
    assert counts["messages"] == 1
    assert counts["events"] >= 1
    assert counts["summaries_invalidated"] == 1
    # 摘要软失效：state=STALE 而非删除；active 列表不再包含它。
    stale = next(s for s in store.summaries if s.id == old_summary_id)
    assert stale.state == "STALE"
    assert await store.active_summaries("conv-1") == []
    # 事件入队：MessageReceived 幂等键在。
    assert any(
        e.event_type == EVENT_MESSAGE_RECEIVED and e.dedup_key == "conv-1:turn:6"
        for e in store.events
    )


@pytest.mark.asyncio
async def test_engine_event_types_match_memory_events_contract():
    """引擎写入的事件类型必须在 memory_events.EVENT_TYPES（065 迁移已扩 CHECK）。"""
    assert {EVENT_MESSAGE_RECEIVED, EVENT_CONVERSATION_SUMMARIZED, EVENT_RELATION_EXTRACTED} <= set(
        MEMORY_EVENT_TYPES
    )


# ---------------------------------------------------------------------------
# ③ 流程五步：引擎端到端（①→⑤，内存存储）
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_engine_run_full_pipeline_with_provenance():
    store = InMemoryContextStore()
    embedder = HashingEmbedder()
    persons = [PersonHint(entity_id="e-1", name="林知夏", aliases=("知夏",))]
    engine = ContextRetrievalEngine(
        store,
        embedder=embedder,
        merge_config=MergeConfig(keyword_gate=0.2),
        known_persons=persons,
    )

    # 历史：40 天前的爬山对话（超时间窗、超硬窗口，但有语义向量）+ 最近日常对话。
    old_hiking = make_turn(0, "周末一起去爬山吧", minutes_ago=40 * 24 * 60)
    await store.add_message(old_hiking)
    await store.add_embedding(make_embedding_target(old_hiking, embedder))
    summary = SummaryRecord(
        id="sum-1", conversation_id="conv-1",
        summary="用户与朋友计划周末爬山。", stage="周末计划",
        start_turn=0, end_turn=5, generated_by="qwen-test",
        created_at=NOW - timedelta(days=40),
    )
    await store.add_summary(summary)
    import hashlib

    summary_vector = embedder.embed([summary.summary])[0]
    await store.add_embedding(
        EmbeddingRecord(
            target_table="conversation_summaries",
            target_id=summary.id,
            target_kind=SOURCE_MODEL_SUMMARY,
            model_id=embedder.model_id,
            vector=tuple(summary_vector),
            text_hash=hashlib.sha256(summary.summary.encode("utf-8")).hexdigest(),
            dimensions=len(summary_vector),
        )
    )
    for i in range(1, 6):
        await store.add_message(
            make_turn(i, f"日常对话内容{i}", minutes_ago=(6 - i) * 5)
        )

    result = await engine.run(
        "知夏，周末爬山还去吗",
        conversation_id="conv-1",
        speaker="沈心墨",
        now=NOW,
    )
    # ① 识别：人物 + 话题。
    assert {p.name for p in result.recognized.persons} == {"林知夏"}
    # ② 双检索都有产出；合并后硬窗口内的最近轮次保留。
    assert result.temporal_count >= 5
    bodies = {item.body for item in result.merged_items}
    assert any("日常对话内容" in b for b in bodies)  # 硬窗口
    # ③ 组装：原文与摘要分节、来源标签齐全（EngineResult 级断言）。
    assert result.has_raw_evidence
    assert result.has_summary_evidence
    raw_items = [
        i for s in result.bundle.sections for i in s.items if not i.is_model_generated
    ]
    summary_items = [
        i for s in result.bundle.sections for i in s.items if i.is_model_generated
    ]
    assert raw_items and summary_items
    assert all("非原文" in i.provenance_tag() for i in summary_items)
    assert all("非原文" not in i.provenance_tag() for i in raw_items)
    # ④ payload：system 带上下文，user 为当前消息。
    assert result.model_payload[-1]["content"] == "知夏，周末爬山还去吗"
    assert "日常对话内容" in result.model_payload[0]["content"]


@pytest.mark.asyncio
async def test_engine_run_hard_window_excludes_stale_without_semantic_support():
    """超出最近 20 轮、且无语义支撑的历史不进入上下文（防无关历史稀释）。"""
    store = InMemoryContextStore()
    engine = ContextRetrievalEngine(store, embedder=None)  # 无向量 → 纯时间检索
    for i in range(30):
        await store.add_message(make_turn(i, f"第{i}轮消息", minutes_ago=(30 - i) * 10))
    result = await engine.run(
        "现在吃什么", conversation_id="conv-1", speaker="沈心墨", now=NOW
    )
    indexes = {item.turn_index for item in result.merged_items}
    assert max(indexes) == 29
    assert min(indexes) >= 10  # 只有最近 20 轮（turn 10..29）
    assert result.semantic_count == 0  # 无 Embedder：语义路为空


@pytest.mark.asyncio
async def test_engine_ingest_turn_end_to_end():
    store = InMemoryContextStore()
    embedder = HashingEmbedder()
    engine = ContextRetrievalEngine(store, embedder=embedder)
    await store.add_summary(
        SummaryRecord(
            id="sum-old", conversation_id="conv-1", summary="旧摘要",
            start_turn=0, end_turn=3, generated_by="m1",
        )
    )
    turn = make_turn(4, "林知夏说她想养猫", turn_id=None)
    counts = await engine.ingest_turn(turn)
    assert counts["messages"] == 1
    assert counts["summaries_invalidated"] == 1
    assert counts["embeddings"] == 1
    stored = await store.recent_messages("conv-1", 10)
    assert stored[0].turn_index == 4
    # 新原文向量入库后可被语义检索命中（target_kind=RAW_MESSAGE）。
    assert len(store.embeddings) == 1
    assert store.embeddings[0].target_kind == SOURCE_RAW_MESSAGE


# ---------------------------------------------------------------------------
# ④ 065 迁移与 SQL 构造器契约（文件系统级）
# ---------------------------------------------------------------------------


def test_migration_065_exists_and_is_canonical():
    path = ROOT / "migrations" / "065_context_retrieval_engine.sql"
    assert path.is_file()
    sql = path.read_text(encoding="utf-8")
    # 五类表：四个新建 + memory_events 补全。
    for table in (
        "CREATE TABLE IF NOT EXISTS messages",
        "CREATE TABLE IF NOT EXISTS conversation_summaries",
        "CREATE TABLE IF NOT EXISTS entity_relations",
        "CREATE TABLE IF NOT EXISTS memory_embeddings",
    ):
        assert table in sql
    assert "ALTER TABLE memory_events" in sql
    for column in ("occurred_at", "conversation_id", "message_id", "topic", "summary", "importance"):
        assert f"ADD COLUMN IF NOT EXISTS {column}" in sql


def test_migration_065_messages_schema_contract():
    sql = (ROOT / "migrations" / "065_context_retrieval_engine.sql").read_text(
        encoding="utf-8"
    )
    messages_section = sql.split("CREATE TABLE IF NOT EXISTS messages")[1].split(
        "CREATE TABLE IF NOT EXISTS conversation_summaries"
    )[0]
    # 原始聊天三要素：说话人/接收对象/时间。
    assert "speaker_id" in messages_section and "speaker_name" in messages_section
    assert "recipient" in messages_section and "recipient_entity_id" in messages_section
    assert "occurred_at" in messages_section
    # 原文层幂等与 FTS 双通道（与 001/053 同构）。
    assert "UNIQUE (conversation_id, turn_index)" in messages_section
    assert "search_vector" in messages_section and "zh_tokens" in messages_section
    assert "idx_messages_conversation_turn" in sql
    assert "idx_messages_occurred_at" in sql


def test_migration_065_summary_and_relation_provenance_contract():
    sql = (ROOT / "migrations" / "065_context_retrieval_engine.sql").read_text(
        encoding="utf-8"
    )
    # 摘要：来源回指 + 生成者 + 失效状态（来源保留的存储层证据）。
    assert "source_message_ids uuid[]" in sql
    assert "generated_by text NOT NULL" in sql
    assert "generator_kind" in sql
    assert "'STALE'" in sql and "'SUPERSEDED'" in sql
    # 人物关系：称呼/身份 + 提炼来源 + 回指 relationships。
    assert "appellation text NOT NULL" in sql
    assert "identity_label text NOT NULL" in sql
    assert "DERIVED_FROM_ENTITIES_FACTS" in sql
    assert "source_relation_id uuid REFERENCES relationships(id)" in sql


def test_migration_065_embeddings_and_event_type_expansion():
    sql = (ROOT / "migrations" / "065_context_retrieval_engine.sql").read_text(
        encoding="utf-8"
    )
    # 向量表：多态 target + 来源类别 + 512 维（与 026 本地模型一致）。
    assert "target_table text NOT NULL" in sql
    assert "target_kind text NOT NULL" in sql
    assert "'RAW_MESSAGE'" in sql and "'MODEL_SUMMARY'" in sql
    assert "vector(512)" in sql
    assert "UNIQUE (target_table, target_id, model_id)" in sql
    assert "hnsw" in sql
    # 事件类型扩展沿用 057 幂等模式，新增三类。
    assert "pg_constraint" in sql and "DROP CONSTRAINT" in sql
    for event_type in (
        "'MessageReceived'", "'ConversationSummarized'", "'RelationExtracted'"
    ):
        assert event_type in sql
    # 存量行 occurred_at 回填（幂等）。
    assert "UPDATE memory_events SET occurred_at = created_at WHERE occurred_at IS NULL" in sql


def test_sql_builders_match_migration_shape():
    assert "ON CONFLICT (conversation_id, turn_index) DO NOTHING" in SQL_INSERT_MESSAGE
    assert "ORDER BY turn_index DESC" in SQL_RECENT_MESSAGES
    assert "<=> " in SQL_SEMANTIC_SEARCH  # pgvector 余弦距离
    assert "target_kind = ANY" in SQL_SEMANTIC_SEARCH
    assert "dedup_key" in SQL_INSERT_EVENT and "ON CONFLICT (dedup_key)" in SQL_INSERT_EVENT
    assert "SET state = 'STALE'" in SQL_INVALIDATE_SUMMARIES
    # 批量失效谓词与 plan_memory_update 语义一致（新轮次超出覆盖范围 → STALE）。
    assert "end_turn < $2" in SQL_INVALIDATE_SUMMARIES
    assert "start_turn > $2" in SQL_INVALIDATE_SUMMARIES
    assert "plainto_tsquery" in SQL_FTS_MESSAGES
    assert "embedding" in SQL_INSERT_EMBEDDING and "::vector" in SQL_INSERT_EMBEDDING


def test_module_is_standalone_and_model_agnostic():
    """前置基础设施约束：模块只依赖标准库，不 import 模型 SDK/其他业务模块。"""
    source = (ROOT / "src" / "amo_data" / "context_retrieval.py").read_text(
        encoding="utf-8"
    )
    imported = re.findall(
        r"^\s*(?:import|from)\s+([A-Za-z_][\w.]*)", source, flags=re.MULTILINE
    )
    assert imported, "应有标准库 import"
    allowed = {
        "__future__", "hashlib", "json", "math", "re", "dataclasses",
        "datetime", "typing", "uuid",
    }
    for module in imported:
        assert module.split(".")[0] in allowed, f"模块依赖超出标准库: {module}"
    # 无模型 SDK / 网络 / 数据库驱动的直接 import（asyncpg 仅出现在注释中）。
    for forbidden in ("openai", "httpx", "requests", "sentence_transformers", "asyncpg"):
        assert f"import {forbidden}" not in source, f"引擎不应直接 import {forbidden}"