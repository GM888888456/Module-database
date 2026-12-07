"""Context Retrieval Engine —— 智慧体前置基础设施（模型无关）。

定位：模型思考之前的上下文准备层。模型/Embedder 均可替换，本模块自身不做任何
网络或模型调用；检索、合并、组装、来源标注全部是确定性纯逻辑 + 可注入存储。

五类表（migrations/065_context_retrieval_engine.sql）：
    messages               原始聊天（说话人/接收对象/时间）——原文层
    conversation_summaries 会话阶段摘要——模型生成层（source_message_ids 回指原文）
    memory_events          事件（054/057 已有，065 补全 conversation/topic/occurred_at 等）
    entity_relations       人物身份/关系/称呼（可从 entities+facts 提炼）
    memory_embeddings      语义向量（多态 target，target_kind 区分原文/摘要来源）

双检索与合并（§②）：
    时间检索：最近 20 轮（硬窗口）/ 最近一天 / 最近一周（:func:`window_since`）。
    语义检索：按当前消息向量在 memory_embeddings 余弦检索（:mod:`HashingEmbedder`
    为无模型兜底，可注入任意 Embedder）。
    合并（:func:`merge_retrieval`）：RRF 倒数排名融合 + 互证加分 + 关键词门槛——
    只有关键词相似（语义分低于门槛）且不在最近硬窗口内的条目被过滤，
    避免“词面相似、实际不相关”的历史进入上下文。

来源保留（§③）：
    每个 :class:`ContextItem` 携带 source_kind / source_table / source_id /
    生成者信息；:func:`ContextItem.provenance_tag` 输出人类可读标签；
    :func:`assemble_context` 将原文（RAW_MESSAGE）与模型摘要（MODEL_SUMMARY）
    分节渲染，摘要条目强制带“模型生成、非原文”前缀，绝不冒充聊天记录。

流程五步（§④，:class:`ContextRetrievalEngine`）：
    ① recognize_context  识别话题/人物/指代（规则式，无模型调用）
    ② retrieve           双检索（时间+语义）并合并
    ③ assemble_context   上下文组装器（按时间/说话人/接收对象/语义组织，token 预算）
    ④ build_model_payload 交模型（引擎只产出 payload，调用方发给任意模型）
    ⑤ plan_memory_update 记忆更新计划（新对话入库/摘要失效/事件入队/关系提炼/向量刷新）

纯逻辑函数不依赖数据库；Postgres 访问集中在文件尾部的 SQL 构造器与
:class:`PostgresContextStore`（conn 参数注入，便于单测与复用现有 asyncpg 池）。
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, Mapping, Protocol, Sequence

__all__ = [
    # 来源常量
    "SOURCE_RAW_MESSAGE",
    "SOURCE_MODEL_SUMMARY",
    "SOURCE_MEMORY_EVENT",
    "SOURCE_ENTITY_RELATION",
    "SOURCE_RETRIEVAL_DOCUMENT",
    "SOURCE_KNOWLEDGE_GRAPH",
    "SOURCE_KIND_LABELS",
    "MODEL_GENERATED_KINDS",
    # 事件类型（065 扩展的三类）
    "EVENT_MESSAGE_RECEIVED",
    "EVENT_CONVERSATION_SUMMARIZED",
    "EVENT_RELATION_EXTRACTED",
    # 时间窗口
    "WINDOW_LAST_TURNS",
    "WINDOW_LAST_DAY",
    "WINDOW_LAST_WEEK",
    "DEFAULT_RECENT_TURNS",
    "window_since",
    # 步骤①
    "PersonHint",
    "RecognizedContext",
    "recognize_context",
    # 检索与合并
    "ContextItem",
    "MergeConfig",
    "RRF_K",
    "merge_retrieval",
    "cosine_similarity",
    "Embedder",
    "HashingEmbedder",
    "EMBEDDING_DIMENSIONS",
    # 步骤③④
    "ContextSection",
    "ContextBundle",
    "assemble_context",
    "build_model_payload",
    "estimate_tokens",
    # 步骤⑤
    "MessageTurn",
    "SummaryRecord",
    "EventRecord",
    "RelationRecord",
    "EmbeddingRecord",
    "MemoryUpdatePlan",
    "plan_memory_update",
    # 引擎与存储
    "ContextStore",
    "InMemoryContextStore",
    "PostgresContextStore",
    "ContextRetrievalEngine",
    "EngineResult",
    # SQL 构造器（纯字符串，单测可断言）
    "SQL_INSERT_MESSAGE",
    "SQL_RECENT_MESSAGES",
    "SQL_MESSAGES_SINCE",
    "SQL_INSERT_SUMMARY",
    "SQL_INVALIDATE_SUMMARIES",
    "SQL_INSERT_EVENT",
    "SQL_INSERT_RELATION",
    "SQL_INSERT_EMBEDDING",
    "SQL_SEMANTIC_SEARCH",
    "SQL_FTS_MESSAGES",
]

# ---------------------------------------------------------------------------
# 来源常量（与 065 memory_embeddings.target_kind CHECK 一致）
# ---------------------------------------------------------------------------

SOURCE_RAW_MESSAGE = "RAW_MESSAGE"
SOURCE_MODEL_SUMMARY = "MODEL_SUMMARY"
SOURCE_MEMORY_EVENT = "MEMORY_EVENT"
SOURCE_ENTITY_RELATION = "ENTITY_RELATION"
SOURCE_RETRIEVAL_DOCUMENT = "RETRIEVAL_DOCUMENT"
#: 知识图谱交叉引用命中（066 迁移：顺着 related_*_ids 多跳带出的关联节点）。
SOURCE_KNOWLEDGE_GRAPH = "KNOWLEDGE_GRAPH"

#: 来源类别 → 中文标签（渲染/标签用）。
SOURCE_KIND_LABELS: dict[str, str] = {
    SOURCE_RAW_MESSAGE: "原文",
    SOURCE_MODEL_SUMMARY: "模型摘要",
    SOURCE_MEMORY_EVENT: "事件",
    SOURCE_ENTITY_RELATION: "人物关系",
    SOURCE_RETRIEVAL_DOCUMENT: "知识文档",
    SOURCE_KNOWLEDGE_GRAPH: "知识图谱关联",
}

#: 模型生成的来源类别：渲染时必须显式标注“非原文”。
MODEL_GENERATED_KINDS = frozenset({SOURCE_MODEL_SUMMARY})

# ---------------------------------------------------------------------------
# 事件类型（065 迁移扩展的三类，与 memory_events.ck_memory_events_event_type 对齐）
# ---------------------------------------------------------------------------

EVENT_MESSAGE_RECEIVED = "MessageReceived"
EVENT_CONVERSATION_SUMMARIZED = "ConversationSummarized"
EVENT_RELATION_EXTRACTED = "RelationExtracted"

# ---------------------------------------------------------------------------
# 时间检索窗口（§②：最近 20 轮 / 最近一天 / 最近一周）
# ---------------------------------------------------------------------------

WINDOW_LAST_TURNS = "last_turns"  # 按轮次（硬窗口， continuity 保底）
WINDOW_LAST_DAY = "last_day"
WINDOW_LAST_WEEK = "last_week"

DEFAULT_RECENT_TURNS = 20

#: 合并门槛：只有关键词相似（语义分 < 该值）且不在硬窗口内的条目被过滤。
DEFAULT_KEYWORD_GATE = 0.30
#: 硬窗口轮数：最近 N 轮无条件保留（对话连续性）。
DEFAULT_HARD_WINDOW_TURNS = DEFAULT_RECENT_TURNS


def window_since(
    window: str,
    *,
    now: datetime | None = None,
    recent_turns: int = DEFAULT_RECENT_TURNS,
) -> datetime | None:
    """窗口 → 起始时间（None 表示按轮次而非时间）。

    >>> window_since(WINDOW_LAST_DAY, now=datetime(2026, 12, 7, tzinfo=timezone.utc))
    datetime.datetime(2026, 12, 6, 0, 0, tzinfo=timezone.utc)  # doctest: +SKIP
    """
    now = now or datetime.now(timezone.utc)
    if window == WINDOW_LAST_TURNS:
        return None  # 轮次窗口由 store.recent_messages(limit=recent_turns) 处理
    if window == WINDOW_LAST_DAY:
        return now - timedelta(days=1)
    if window == WINDOW_LAST_WEEK:
        return now - timedelta(days=7)
    raise ValueError(f"unknown temporal window: {window!r}")


# ---------------------------------------------------------------------------
# 步骤①：识别话题/人物/指代（规则式、确定性、无模型调用）
# ---------------------------------------------------------------------------

_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]+")
_LATIN_WORD_RE = re.compile(r"[A-Za-z0-9_]+")

#: 指代词（与 memory_retrieval._ANAPHORA_MARKERS 同风格，独立维护保持模块自足）。
_ANAPHORA_MARKERS: tuple[str, ...] = (
    "他", "她", "它", "他们", "她们", "这个", "那个", "这位", "那位",
    "对方", "其人", "此人", "上面那位",
)

#: 话题提取停用词（中英混合； pronoun 亦被过滤，指代单独处理）。
_STOPWORDS: frozenset[str] = frozenset({
    "的", "了", "在", "是", "我", "你", "他", "她", "它", "我们", "你们", "他们",
    "这个", "那个", "这些", "那些", "一个", "什么", "怎么", "还有", "就是",
    "然后", "现在", "今天", "明天", "昨天", "可以", "没有", "不是", "这", "那",
    "吗", "呢", "吧", "啊", "哦", "嗯", "the", "a", "an", "is", "are", "was",
    "were", "be", "to", "of", "and", "in", "on", "at", "it", "this", "that",
    "for", "with", "you", "we", "they", "he", "she",
})


def tokenize(text: str) -> list[str]:
    """确定性分词：拉丁词 + CJK 单字与相邻二字组合（无 jieba 依赖，模型无关）。"""
    tokens: list[str] = []
    for match in _LATIN_WORD_RE.finditer(text):
        tokens.append(match.group(0).lower())
    for run in _CJK_RE.findall(text):
        if len(run) == 1:
            tokens.append(run)
        else:
            tokens.extend(run[i : i + 2] for i in range(len(run) - 1))
            if len(run) <= 4:
                tokens.extend(run)  # 短串补单字，提高召回
    return tokens


@dataclass(frozen=True)
class PersonHint:
    """已知人物提示（来自 entities/称呼表；引擎不查库，由调用方注入）。"""

    entity_id: str
    name: str
    aliases: tuple[str, ...] = ()


@dataclass(frozen=True)
class RecognizedContext:
    """步骤①产出。"""

    raw_text: str
    topics: tuple[str, ...]
    persons: tuple[PersonHint, ...]
    anaphora: tuple[str, ...]
    resolved_anaphora: tuple[str, ...]  # 指代 → 最近说话人/人物名（无法解析时为空串占位）
    recent_speaker: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "topics": list(self.topics),
            "persons": [
                {"entity_id": p.entity_id, "name": p.name} for p in self.persons
            ],
            "anaphora": list(self.anaphora),
            "resolved_anaphora": list(self.resolved_anaphora),
            "recent_speaker": self.recent_speaker,
        }


def _extract_persons(text: str, known_persons: Iterable[PersonHint]) -> list[PersonHint]:
    """按名字/别名匹配人物（长名优先；仅被“更长的已匹配名”包含时才算被覆盖）。"""
    found: list[PersonHint] = []
    seen_ids: set[str] = set()
    candidates: list[tuple[int, PersonHint, str]] = []
    for person in known_persons:
        for surface in (person.name, *person.aliases):
            if surface and surface in text:
                candidates.append((len(surface), person, surface))
    candidates.sort(key=lambda item: (-item[0], item[1].name))
    covered_spans: list[tuple[int, int]] = []
    for length, person, surface in candidates:
        if person.entity_id in seen_ids:
            continue
        start = text.find(surface)
        if start < 0:
            continue
        span = (start, start + length)
        # 仅当本匹配被某个“严格更长”的已匹配名包含时跳过（如“小虎”落在
        # “王小虎”内）；同长别名指向不同实体时各自保留（歧义人名如实呈现）。
        covered_by_longer = any(
            s <= span[0] and span[1] <= e and (e - s) > length
            for s, e in covered_spans
        )
        if covered_by_longer:
            continue
        covered_spans.append(span)
        seen_ids.add(person.entity_id)
        found.append(person)
    return found


def recognize_context(
    text: str,
    *,
    known_persons: Sequence[PersonHint] = (),
    recent_speakers: Sequence[str] = (),
    max_topics: int = 8,
) -> RecognizedContext:
    """步骤①：识别话题/人物/指代。

    - 话题：分词 → 去停用词 → 词频降序（同频按首现顺序），取前 ``max_topics``。
    - 人物：名字/别名子串匹配（长名优先）。
    - 指代：命中指代词后解析为最近说话人（无则空）；解析结果随附供②③使用。
    """
    freq: dict[str, int] = {}
    order: list[str] = []
    for token in tokenize(text):
        if token in _STOPWORDS:
            continue
        # 单字符 token 仅保留 CJK（拉丁单字符多为噪声）；停用词已滤。
        if len(token) < 2 and not _CJK_RE.fullmatch(token):
            continue
        if token not in freq:
            order.append(token)
        freq[token] = freq.get(token, 0) + 1
    topics = sorted(freq, key=lambda t: (-freq[t], order.index(t)))[:max_topics]

    persons = tuple(_extract_persons(text, known_persons))
    anaphora = tuple(m for m in _ANAPHORA_MARKERS if m in text)
    recent_speaker = recent_speakers[-1] if recent_speakers else ""
    resolved: list[str] = []
    for marker in anaphora:
        target = recent_speaker
        if not target and persons:
            target = persons[-1].name
        resolved.append(target)
    return RecognizedContext(
        raw_text=text,
        topics=tuple(topics),
        persons=persons,
        anaphora=anaphora,
        resolved_anaphora=tuple(resolved),
        recent_speaker=recent_speaker,
    )


# ---------------------------------------------------------------------------
# 检索条目与来源保留（§③）
# ---------------------------------------------------------------------------


def estimate_tokens(text: str) -> int:
    """粗略 token 估算：CJK 每字 1 token，其余每 4 字符 1 token（组装预算用）。"""
    if not text:
        return 0
    cjk = sum(len(match) for match in _CJK_RE.findall(text))
    rest = len(text) - cjk
    return cjk + max(1, rest // 4) if rest else cjk


@dataclass(frozen=True)
class ContextItem:
    """一条检索结果，携带完整来源信息（来源保留的最小单元）。

    provenance 约定：
    - ``source_kind`` 五类之一；``is_model_generated`` 为真时渲染必须带
      “模型生成、非原文”标记（摘要不得伪装成聊天记录）。
    - ``generated_by``/``generated_at``：模型摘要的生成者与生成时间。
    - ``source_table``/``source_id``：回指存储行（messages 原文 vs 摘要可区分）。
    """

    id: str
    source_kind: str
    source_table: str
    source_id: str
    title: str
    body: str
    occurred_at: datetime | None = None
    speaker: str = ""
    speaker_role: str = ""
    recipient: str = ""
    conversation_id: str = ""
    turn_index: int | None = None
    # 语义/时间检索信号（合并后填写）。
    relevance: float | None = None
    temporal_rank: int | None = None
    score: float = 0.0
    corroborated: bool = False
    # 来源保留字段。
    is_model_generated: bool = False
    generated_by: str = ""
    generated_at: datetime | None = None
    metadata: Mapping[str, Any] = field(default_factory=dict)

    @property
    def source_label(self) -> str:
        kind_label = SOURCE_KIND_LABELS.get(self.source_kind, self.source_kind)
        if self.is_model_generated:
            generator = self.generated_by or "unknown-model"
            stamp = (
                self.generated_at.strftime("%Y-%m-%d %H:%M")
                if self.generated_at
                else "时间未知"
            )
            return f"[{kind_label}|模型生成·非原文|{generator}|生成于 {stamp}]"
        who = self.speaker or "未知说话人"
        when = (
            self.occurred_at.strftime("%Y-%m-%d %H:%M")
            if self.occurred_at
            else "时间未知"
        )
        return f"[{kind_label}|{self.source_table}#{_short(self.source_id)}|{when}|{who}]"

    def provenance_tag(self) -> str:
        """人类可读来源标签（组装器与审计共用）。"""
        return self.source_label

    def render_line(self) -> str:
        """单行渲染：来源标签 + 内容。原文与摘要的标签天然不同。"""
        prefix = ""
        if self.title:
            prefix = f"{self.title}："
        return f"{self.source_label} {prefix}{self.body}"


def _short(value: str) -> str:
    return value[:8] if value else "?"


# ---------------------------------------------------------------------------
# 语义检索：Embedder 协议 + 无模型确定性兜底
# ---------------------------------------------------------------------------

EMBEDDING_DIMENSIONS = 512  # 与 026/065 存储层维度一致


class Embedder(Protocol):
    """可注入的向量模型接口（模型无关：本地哈希兜底或任意远端模型）。"""

    model_id: str
    dimensions: int

    def embed(self, texts: Sequence[str]) -> list[list[float]]:  # pragma: no cover
        ...


class HashingEmbedder:
    """确定性特征哈希 Embedder（512 维、L2 归一化）。

    无模型、无网络、可复现：同一文本恒得同一向量，语义相近（词面重叠）文本
    余弦相似度高。作为本地兜底与单测基准；生产可注入真实 Embedder 替换。
    """

    model_id = "hashing-512-fallback"
    dimensions = EMBEDDING_DIMENSIONS

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._embed_one(text) for text in texts]

    def _embed_one(self, text: str) -> list[float]:
        vector = [0.0] * self.dimensions
        for token in self._embed_tokens(text):
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            index = int.from_bytes(digest[:4], "big") % self.dimensions
            sign = 1.0 if digest[4] % 2 == 0 else -1.0
            vector[index] += sign
        norm = math.sqrt(sum(value * value for value in vector))
        if norm > 0:
            vector = [value / norm for value in vector]
        return vector

    @staticmethod
    def _embed_tokens(text: str) -> list[str]:
        """bigram + CJK 单字：单字补充提高短语文义召回（与话题分词解耦）。"""
        tokens = list(tokenize(text))
        for run in _CJK_RE.findall(text):
            tokens.extend(run)
        return tokens


def cosine_similarity(left: Sequence[float], right: Sequence[float]) -> float:
    if len(left) != len(right) or not left:
        raise ValueError("vectors must be same non-zero length")
    dot = sum(a * b for a, b in zip(left, right))
    left_norm = math.sqrt(sum(a * a for a in left))
    right_norm = math.sqrt(sum(b * b for b in right))
    if left_norm == 0 or right_norm == 0:
        return 0.0
    return dot / (left_norm * right_norm)


# ---------------------------------------------------------------------------
# 双检索合并（§②）：RRF + 互证 + 关键词门槛
# ---------------------------------------------------------------------------

RRF_K = 60  # 与 memory_retrieval.RRF_K 同一惯例


@dataclass(frozen=True)
class MergeConfig:
    """合并配置：权重、门槛、硬窗口。"""

    weight_temporal: float = 0.45
    weight_semantic: float = 0.45
    corroboration_bonus: float = 0.10  # 双路命中加分（最可信）
    keyword_gate: float = DEFAULT_KEYWORD_GATE  # 语义分低于此值视为“只关键词相似”
    hard_window_turns: int = DEFAULT_HARD_WINDOW_TURNS  # 最近 N 轮无条件保留
    max_items: int = 40


def merge_retrieval(
    temporal_items: Sequence[ContextItem],
    semantic_items: Sequence[ContextItem],
    *,
    config: MergeConfig | None = None,
) -> list[ContextItem]:
    """时间检索 × 语义检索合并（避免只关键词相似、实际不相关）。

    规则（全部确定性）：
    1. 以 ``(source_table, source_id)`` 为键合并两路结果并去重。
    2. 分数 = w_t·RRF(时间名次) + w_s·RRF(语义名次) + 互证加分（双路命中）。
    3. 过滤门槛（“只关键词相似”拦截）：
       - 时间名次在硬窗口（最近 N 轮）内 → 保留（对话连续性保底）；
       - 语义分 ≥ ``keyword_gate`` → 保留（语义相关）；
       - 其余（超出硬窗口且语义分低于门槛，含双路命中但语义分低的
         词面巧合）→ 丢弃；双路命中且保留者另加互证分。
    4. 按分数降序输出，同分按时间新近优先（确定性次序）。
    """
    config = config or MergeConfig()
    merged: dict[tuple[str, str], dict[str, Any]] = {}

    def slot(item: ContextItem) -> dict[str, Any]:
        key = (item.source_table, item.source_id)
        entry = merged.get(key)
        if entry is None:
            entry = {
                "item": item,
                "temporal_rank": None,
                "semantic_rank": None,
                "relevance": item.relevance,
                "score": 0.0,
            }
            merged[key] = entry
        return entry

    for rank, item in enumerate(temporal_items, start=1):
        entry = slot(item)
        entry["temporal_rank"] = rank
        entry["item"] = _with_signals(item, temporal_rank=rank)
    for rank, item in enumerate(semantic_items, start=1):
        entry = slot(item)
        entry["semantic_rank"] = rank
        relevance = item.relevance if item.relevance is not None else 0.0
        entry["relevance"] = max(relevance, entry["relevance"] or 0.0)
        entry["item"] = _with_signals(
            item, semantic_rank=rank, relevance=entry["relevance"]
        )

    results: list[ContextItem] = []
    for entry in merged.values():
        item: ContextItem = entry["item"]
        t_rank = entry["temporal_rank"]
        s_rank = entry["semantic_rank"]
        relevance = entry["relevance"] or 0.0
        corroborated = t_rank is not None and s_rank is not None
        score = 0.0
        if t_rank is not None:
            score += config.weight_temporal / (RRF_K + t_rank)
        if s_rank is not None:
            score += config.weight_semantic / (RRF_K + s_rank)
        if corroborated:
            score += config.corroboration_bonus

        in_hard_window = (
            t_rank is not None and t_rank <= config.hard_window_turns
        )
        passes_gate = (
            s_rank is not None and relevance >= config.keyword_gate
        )
        if not (in_hard_window or passes_gate):
            continue  # 超出硬窗口且语义不相关（含词面巧合）→ 过滤
        results.append(
            _with_signals(
                item,
                relevance=relevance if s_rank is not None else item.relevance,
                temporal_rank=t_rank,
                score=round(score, 6),
                corroborated=corroborated,
            )
        )

    results.sort(key=lambda it: (-it.score, _sort_time(it), it.source_table, it.source_id))
    return results[: config.max_items]


def _with_signals(
    item: ContextItem,
    *,
    temporal_rank: int | None = None,
    semantic_rank: int | None = None,
    relevance: float | None = None,
    score: float | None = None,
    corroborated: bool | None = None,
) -> ContextItem:
    return ContextItem(
        id=item.id,
        source_kind=item.source_kind,
        source_table=item.source_table,
        source_id=item.source_id,
        title=item.title,
        body=item.body,
        occurred_at=item.occurred_at,
        speaker=item.speaker,
        speaker_role=item.speaker_role,
        recipient=item.recipient,
        conversation_id=item.conversation_id,
        turn_index=item.turn_index,
        relevance=relevance if relevance is not None else item.relevance,
        temporal_rank=temporal_rank if temporal_rank is not None else item.temporal_rank,
        score=score if score is not None else item.score,
        corroborated=corroborated if corroborated is not None else item.corroborated,
        is_model_generated=item.is_model_generated,
        generated_by=item.generated_by,
        generated_at=item.generated_at,
        metadata=item.metadata,
    )


def _sort_time(item: ContextItem) -> datetime:
    return item.occurred_at or datetime.min.replace(tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# 步骤③：上下文组装器（按时间/说话人/接收对象/语义组织 + 来源保留 + 预算）
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ContextSection:
    """一个上下文分节：同类来源聚在一起，节标题声明性质（原文/摘要/...）。"""

    kind: str
    title: str
    items: tuple[ContextItem, ...]
    note: str = ""

    @property
    def token_estimate(self) -> int:
        return sum(estimate_tokens(item.render_line()) for item in self.items)


#: 分节优先级：数值小者先保留（预算紧张时从大者开始裁剪）。
_SECTION_PRIORITY: dict[str, int] = {
    "persona": 0,
    "recent_raw": 1,
    "summaries": 2,
    "relations": 3,
    "events": 4,
    "semantic_evidence": 5,
    "knowledge_graph": 6,
}

_SECTION_TITLES: dict[str, str] = {
    "persona": "人设与规则",
    "recent_raw": "最近原始聊天记录（原文，非摘要）",
    "summaries": "会话阶段摘要（模型生成，非原文）",
    "relations": "人物关系与称呼",
    "events": "相关记忆事件",
    "semantic_evidence": "语义相关历史证据（按来源标注）",
    "knowledge_graph": "知识图谱关联（交叉引用带出的人物/事实/概念/抉择）",
}


@dataclass(frozen=True)
class ContextBundle:
    """组装结果：分节 + 渲染文本 + 来源清单（审计用）。"""

    sections: tuple[ContextSection, ...]
    rendered_text: str
    token_estimate: int
    item_count: int
    provenance_manifest: tuple[dict[str, Any], ...]

    def items_by_kind(self, source_kind: str) -> list[ContextItem]:
        return [
            item
            for section in self.sections
            for item in section.items
            if item.source_kind == source_kind
        ]


def assemble_context(
    items: Sequence[ContextItem],
    *,
    persona_block: str = "",
    budget_tokens: int = 2400,
    max_per_section: int = 12,
    now: datetime | None = None,
) -> ContextBundle:
    """步骤③：把合并后的检索结果组织成上下文包。

    组织维度：
    - 原文（RAW_MESSAGE）按时间升序（对话自然顺序），标注说话人/接收对象/轮次；
    - 模型摘要（MODEL_SUMMARY）单独成节，逐条带生成者与“非原文”标签；
    - 事件/关系按新近度排序；语义证据按合并分数排序；
    - token 预算：超限时按分节优先级从低到高裁剪（人设与最近原文最后被裁）。
    """
    del now  # 保留参数位，保证调用方可注入时间（当前渲染不依赖）
    raw_items = [i for i in items if i.source_kind == SOURCE_RAW_MESSAGE]
    summary_items = [i for i in items if i.source_kind == SOURCE_MODEL_SUMMARY]
    event_items = [i for i in items if i.source_kind == SOURCE_MEMORY_EVENT]
    relation_items = [i for i in items if i.source_kind == SOURCE_ENTITY_RELATION]
    # 知识图谱关联项（066）：保持多跳产出顺序（跳1 在前、跳2 在后），不重排。
    graph_items = [i for i in items if i.source_kind == SOURCE_KNOWLEDGE_GRAPH]
    other_items = [
        i for i in items if i.source_kind not in _SECTION_TITLES_KINDS
    ]

    raw_items.sort(key=lambda i: (i.occurred_at or datetime.min.replace(tzinfo=timezone.utc), i.turn_index if i.turn_index is not None else 0))
    summary_items.sort(key=lambda i: (i.generated_at or i.occurred_at or datetime.min.replace(tzinfo=timezone.utc)), reverse=True)
    event_items.sort(key=lambda i: (i.occurred_at or datetime.min.replace(tzinfo=timezone.utc)), reverse=True)
    relation_items.sort(key=lambda i: (i.occurred_at or datetime.min.replace(tzinfo=timezone.utc)), reverse=True)
    other_items.sort(key=lambda i: -i.score)

    sections: list[ContextSection] = []
    if persona_block.strip():
        sections.append(
            ContextSection(
                kind="persona",
                title=_SECTION_TITLES["persona"],
                items=(),
                note=persona_block.strip(),
            )
        )
    for kind, group in (
        ("recent_raw", raw_items),
        ("summaries", summary_items),
        ("relations", relation_items),
        ("events", event_items),
        ("semantic_evidence", other_items),
        ("knowledge_graph", graph_items),
    ):
        if not group:
            continue
        sections.append(
            ContextSection(
                kind=kind,
                title=_SECTION_TITLES[kind],
                items=tuple(group[:max_per_section]),
            )
        )

    # 预算裁剪：从优先级最低的分节开始整节剔除（节内已按 max_per_section 截断）。
    sections.sort(key=lambda s: _SECTION_PRIORITY.get(s.kind, 9))
    while sections and _total_tokens(sections) > budget_tokens:
        sections.pop()  # 优先级最低（列表尾）者先裁

    rendered = _render_sections(sections)
    manifest = tuple(
        {
            "source_kind": item.source_kind,
            "source_table": item.source_table,
            "source_id": item.source_id,
            "is_model_generated": item.is_model_generated,
            "generated_by": item.generated_by,
            "score": item.score,
            "corroborated": item.corroborated,
        }
        for section in sections
        for item in section.items
    )
    return ContextBundle(
        sections=tuple(sections),
        rendered_text=rendered,
        token_estimate=_total_tokens(sections),
        item_count=sum(len(s.items) for s in sections),
        provenance_manifest=manifest,
    )


_SECTION_TITLES_KINDS = {
    SOURCE_RAW_MESSAGE,
    SOURCE_MODEL_SUMMARY,
    SOURCE_MEMORY_EVENT,
    SOURCE_ENTITY_RELATION,
}


def _total_tokens(sections: Sequence[ContextSection]) -> int:
    total = 0
    for section in sections:
        total += section.token_estimate
        if section.note:
            total += estimate_tokens(section.note)
    return total


def _render_sections(sections: Sequence[ContextSection]) -> str:
    blocks: list[str] = []
    for section in sections:
        lines = [f"## {section.title}"]
        if section.note:
            lines.append(section.note)
        for item in section.items:
            lines.append(item.render_line())
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


# ---------------------------------------------------------------------------
# 步骤④：交模型（引擎只产出 payload；调用方发给任意模型——模型无关）
# ---------------------------------------------------------------------------


def build_model_payload(
    bundle: ContextBundle,
    *,
    current_message: str,
    system_prompt: str = "",
) -> list[dict[str, str]]:
    """组装 → messages payload。system 含人设/规则 + 上下文包；user 为当前消息。"""
    system_parts: list[str] = []
    if system_prompt.strip():
        system_parts.append(system_prompt.strip())
    if bundle.rendered_text.strip():
        system_parts.append(
            "以下是与当前对话相关的历史上下文（注意各节来源标注：原文 vs 模型摘要）：\n"
            + bundle.rendered_text
        )
    messages: list[dict[str, str]] = []
    if system_parts:
        messages.append({"role": "system", "content": "\n\n".join(system_parts)})
    messages.append({"role": "user", "content": current_message})
    return messages


# ---------------------------------------------------------------------------
# 步骤⑤：记忆更新（新对话入库 / 摘要失效更新 / 事件提取 / 关系提炼 / 向量刷新）
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MessageTurn:
    """一轮新对话（入库单元）。"""

    conversation_id: str
    turn_index: int
    content: str
    speaker: str = ""
    speaker_id: str | None = None
    speaker_role: str = "user"
    recipient: str = ""
    recipient_entity_id: str | None = None
    occurred_at: datetime | None = None
    id: str | None = None


@dataclass(frozen=True)
class SummaryRecord:
    id: str
    conversation_id: str
    summary: str
    stage: str = ""
    start_turn: int | None = None
    end_turn: int | None = None
    source_message_ids: tuple[str, ...] = ()
    generated_by: str = ""
    generator_kind: str = "MODEL"
    state: str = "ACTIVE"
    created_at: datetime | None = None


@dataclass(frozen=True)
class EventRecord:
    event_type: str
    dedup_key: str
    payload: Mapping[str, Any] = field(default_factory=dict)
    conversation_id: str = ""
    message_id: str | None = None
    topic: str = ""
    summary: str = ""
    importance: int = 50
    occurred_at: datetime | None = None
    id: str | None = None


@dataclass(frozen=True)
class RelationRecord:
    subject_entity_id: str
    relation_type: str
    appellation: str = ""
    identity_label: str = ""
    object_entity_id: str | None = None
    source_kind: str = "DIRECT"
    source_ref: str = ""
    confidence: float | None = None
    id: str | None = None


@dataclass(frozen=True)
class EmbeddingRecord:
    target_table: str
    target_id: str
    target_kind: str
    model_id: str
    vector: tuple[float, ...]
    text_hash: str
    dimensions: int = EMBEDDING_DIMENSIONS
    #: 指向 MemoryUpdatePlan.messages_to_store 的下标：target_id 为空
    #: （消息尚未入库、id 由存储分配）时，执行期用入库返回 id 解析。
    source_turn_index: int | None = None


@dataclass(frozen=True)
class MemoryUpdatePlan:
    """步骤⑤产出：本轮对话触发的全部记忆写入动作（引擎执行或交由调度器）。"""

    messages_to_store: tuple[MessageTurn, ...] = ()
    events_to_enqueue: tuple[EventRecord, ...] = ()
    summaries_to_invalidate: tuple[str, ...] = ()
    relations_to_extract: tuple[RelationRecord, ...] = ()
    embeddings_to_refresh: tuple[EmbeddingRecord, ...] = ()
    notes: tuple[str, ...] = ()

    @property
    def action_count(self) -> int:
        return (
            len(self.messages_to_store)
            + len(self.events_to_enqueue)
            + len(self.summaries_to_invalidate)
            + len(self.relations_to_extract)
            + len(self.embeddings_to_refresh)
        )


def plan_memory_update(
    turn: MessageTurn,
    *,
    recognized: RecognizedContext | None = None,
    active_summaries: Sequence[SummaryRecord] = (),
    embedder: Embedder | None = None,
    relation_hints: Sequence[RelationRecord] = (),
    now: datetime | None = None,
) -> MemoryUpdatePlan:
    """步骤⑤：为新对话生成记忆更新计划（纯函数，便于单测与审计）。

    - 原文入库：messages 追加（turn 本身）。
    - 事件入队：``MessageReceived``（dedup_key 幂等：conversation:turn）。
    - 摘要失效：ACTIVE 摘要必须覆盖最新轮次；新轮次到达后未覆盖它的摘要
      置 STALE（state 迁移而非删除），并排 ``ConversationSummarized`` 事件
      触发重算。
    - 关系提炼：识别到的人物 → ``RelationExtracted`` 事件 + 候选关系行
      （source_kind=DERIVED_FROM_ENTITIES_FACTS，待确认，不直接覆盖已确认事实）。
    - 向量刷新：为原文消息生成嵌入（有 Embedder 时），target_kind=RAW_MESSAGE，
      与摘要向量（MODEL_SUMMARY）严格分开。
    """
    now = now or datetime.now(timezone.utc)
    occurred_at = turn.occurred_at or now
    notes: list[str] = []

    events: list[EventRecord] = [
        EventRecord(
            event_type=EVENT_MESSAGE_RECEIVED,
            dedup_key=f"{turn.conversation_id}:turn:{turn.turn_index}",
            payload={"conversation_id": turn.conversation_id, "turn_index": turn.turn_index},
            conversation_id=turn.conversation_id,
            topic=",".join(recognized.topics[:3]) if recognized else "",
            summary=turn.content[:120],
            importance=50,
            occurred_at=occurred_at,
        )
    ]

    invalidated: list[str] = []
    for summary in active_summaries:
        if summary.conversation_id != turn.conversation_id:
            continue
        if summary.state != "ACTIVE":
            continue
        # 摘要须覆盖最新轮次（start≤turn≤end）；未覆盖 → 过期待重算。
        start_ok = summary.start_turn is None or turn.turn_index >= summary.start_turn
        end_ok = summary.end_turn is None or turn.turn_index <= summary.end_turn
        if not (start_ok and end_ok):
            invalidated.append(summary.id)
    if invalidated:
        notes.append(
            f"摘要失效：{len(invalidated)} 条 ACTIVE 摘要覆盖到第 {turn.turn_index} 轮，置 STALE 待重算"
        )
        events.append(
            EventRecord(
                event_type=EVENT_CONVERSATION_SUMMARIZED,
                dedup_key=(
                    f"{turn.conversation_id}:summary-stale:{turn.turn_index}"
                ),
                payload={
                    "conversation_id": turn.conversation_id,
                    "invalidated_summary_ids": invalidated,
                    "trigger_turn": turn.turn_index,
                },
                conversation_id=turn.conversation_id,
                topic="conversation_summary",
                summary=f"第 {turn.turn_index} 轮新对话使旧摘要失效，需重算",
                importance=60,
                occurred_at=occurred_at,
            )
        )

    relations: list[RelationRecord] = list(relation_hints)
    if recognized is not None and recognized.persons:
        for person in recognized.persons:
            relations.append(
                RelationRecord(
                    subject_entity_id=person.entity_id,
                    relation_type="mentioned_in_conversation",
                    appellation=person.name,
                    identity_label="",
                    source_kind="DERIVED_FROM_ENTITIES_FACTS",
                    source_ref=f"conversation:{turn.conversation_id}:turn:{turn.turn_index}",
                    confidence=0.4,
                )
            )
        events.append(
            EventRecord(
                event_type=EVENT_RELATION_EXTRACTED,
                dedup_key=(
                    f"{turn.conversation_id}:turn:{turn.turn_index}:relations"
                ),
                payload={
                    "persons": [
                        {"entity_id": p.entity_id, "name": p.name}
                        for p in recognized.persons
                    ]
                },
                conversation_id=turn.conversation_id,
                topic="entity_relations",
                summary=f"从第 {turn.turn_index} 轮提炼人物提及",
                importance=40,
                occurred_at=occurred_at,
            )
        )

    embeddings: list[EmbeddingRecord] = []
    if embedder is not None:
        vector = embedder.embed([turn.content])[0]
        embeddings.append(
            EmbeddingRecord(
                target_table="messages",
                target_id=turn.id or "",
                target_kind=SOURCE_RAW_MESSAGE,
                model_id=embedder.model_id,
                vector=tuple(vector),
                text_hash=hashlib.sha256(turn.content.encode("utf-8")).hexdigest(),
                dimensions=len(vector),
                # 本计划仅含本轮消息（下标 0）；id 未预分配时执行期解析。
                source_turn_index=0,
            )
        )
    elif embedder is None:
        notes.append("未注入 Embedder：跳过原文向量刷新（语义检索将依赖 FTS 兜底）")

    return MemoryUpdatePlan(
        messages_to_store=(turn,),
        events_to_enqueue=tuple(events),
        summaries_to_invalidate=tuple(invalidated),
        relations_to_extract=tuple(relations),
        embeddings_to_refresh=tuple(embeddings),
        notes=tuple(notes),
    )


async def execute_memory_update(
    store: "ContextStore",
    plan: MemoryUpdatePlan,
) -> dict[str, int]:
    """执行记忆更新计划（入库/事件/摘要失效/关系/向量），返回各类写入计数。

    向量目标解析：消息先入库拿到存储分配的 id，再回填
    ``EmbeddingRecord.target_id`` 为空的原文向量（source_turn_index 定位）。
    """
    counts = {
        "messages": 0,
        "events": 0,
        "summaries_invalidated": 0,
        "relations": 0,
        "embeddings": 0,
    }
    stored_message_ids: list[str] = []
    for turn in plan.messages_to_store:
        stored_id = await store.add_message(turn)
        stored_message_ids.append(stored_id)
        counts["messages"] += 1
    for event in plan.events_to_enqueue:
        await store.add_event(event)
        counts["events"] += 1
    for summary_id in plan.summaries_to_invalidate:
        await store.invalidate_summary(summary_id)
        counts["summaries_invalidated"] += 1
    for relation in plan.relations_to_extract:
        await store.add_relation(relation)
        counts["relations"] += 1
    for embedding in plan.embeddings_to_refresh:
        record = embedding
        if record.target_table == "messages" and not record.target_id:
            index = embedding.source_turn_index
            if index is None or index >= len(stored_message_ids):
                continue  # 目标无法解析：宁缺毋滥，不写悬空向量
            record = replace(record, target_id=stored_message_ids[index])
        await store.add_embedding(record)
        counts["embeddings"] += 1
    return counts


# ---------------------------------------------------------------------------
# 存储协议 + 内存实现（单测/离线）+ Postgres 实现
# ---------------------------------------------------------------------------


class ContextStore(Protocol):
    """上下文引擎存储协议（async）。引擎不依赖具体驱动，便于单测与替换。"""

    async def recent_messages(
        self, conversation_id: str, limit: int
    ) -> list[MessageTurn]: ...

    async def messages_since(
        self, since: datetime, conversation_id: str | None = None, limit: int = 200
    ) -> list[MessageTurn]: ...

    async def semantic_search(
        self,
        vector: Sequence[float],
        *,
        kinds: Sequence[str] = (SOURCE_RAW_MESSAGE, SOURCE_MODEL_SUMMARY),
        limit: int = 10,
        since: datetime | None = None,
    ) -> list[ContextItem]: ...

    async def active_summaries(
        self, conversation_id: str
    ) -> list[SummaryRecord]: ...

    async def add_message(self, turn: MessageTurn) -> str: ...

    async def add_summary(self, record: SummaryRecord) -> str: ...

    async def invalidate_summary(self, summary_id: str) -> None: ...

    async def add_event(self, event: EventRecord) -> str: ...

    async def add_relation(self, relation: RelationRecord) -> str: ...

    async def add_embedding(self, record: EmbeddingRecord) -> None: ...

    async def cross_reference_hop(
        self, terms: Sequence[str], *, limit: int = 12
    ) -> list[ContextItem]:
        """知识图谱多跳（066）：按词命中知识块/概念，顺着 related_*_ids
        带出关联的人物/事实/概念/抉择节点。实现方可返回空列表。"""
        ...


class InMemoryContextStore:
    """内存存储：单测与离线开发用；语义检索用余弦相似度真算。"""

    def __init__(self) -> None:
        self.messages: list[MessageTurn] = []
        self.summaries: list[SummaryRecord] = []
        self.events: list[EventRecord] = []
        self.relations: list[RelationRecord] = []
        self.embeddings: list[EmbeddingRecord] = []
        self._counter = 0

    def _next_id(self, prefix: str) -> str:
        self._counter += 1
        return f"{prefix}-{self._counter:06d}"

    async def recent_messages(
        self, conversation_id: str, limit: int
    ) -> list[MessageTurn]:
        scoped = [
            m for m in self.messages if m.conversation_id == conversation_id
        ]
        scoped.sort(key=lambda m: m.turn_index, reverse=True)
        return list(scoped[:limit])

    async def messages_since(
        self, since: datetime, conversation_id: str | None = None, limit: int = 200
    ) -> list[MessageTurn]:
        scoped = [
            m
            for m in self.messages
            if (m.occurred_at or datetime.min.replace(tzinfo=timezone.utc)) >= since
            and (conversation_id is None or m.conversation_id == conversation_id)
        ]
        scoped.sort(key=lambda m: m.occurred_at or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
        return list(scoped[:limit])

    async def semantic_search(
        self,
        vector: Sequence[float],
        *,
        kinds: Sequence[str] = (SOURCE_RAW_MESSAGE, SOURCE_MODEL_SUMMARY),
        limit: int = 10,
        since: datetime | None = None,
    ) -> list[ContextItem]:
        scored: list[tuple[float, ContextItem]] = []
        for record in self.embeddings:
            if record.target_kind not in kinds:
                continue
            if len(record.vector) != len(vector):
                continue
            similarity = cosine_similarity(record.vector, vector)
            item = self._item_for(record, relevance=similarity)
            if item is None:
                continue
            if since is not None and (
                item.occurred_at is None or item.occurred_at < since
            ):
                continue
            scored.append((similarity, item))
        scored.sort(key=lambda pair: (-pair[0], pair[1].source_id))
        return [
            _with_signals(item, relevance=round(score, 6))
            for score, item in scored[:limit]
        ]

    def _item_for(
        self, record: EmbeddingRecord, *, relevance: float | None
    ) -> ContextItem | None:
        if record.target_table == "messages":
            for turn in self.messages:
                if turn.id == record.target_id:
                    return message_to_item(turn, relevance=relevance)
        elif record.target_table == "conversation_summaries":
            for summary in self.summaries:
                if summary.id == record.target_id:
                    return summary_to_item(summary, relevance=relevance)
        return None

    async def active_summaries(self, conversation_id: str) -> list[SummaryRecord]:
        return [
            s for s in self.summaries
            if s.conversation_id == conversation_id and s.state == "ACTIVE"
        ]

    async def add_message(self, turn: MessageTurn) -> str:
        message_id = turn.id or self._next_id("msg")
        self.messages.append(
            MessageTurn(
                conversation_id=turn.conversation_id,
                turn_index=turn.turn_index,
                content=turn.content,
                speaker=turn.speaker,
                speaker_id=turn.speaker_id,
                speaker_role=turn.speaker_role,
                recipient=turn.recipient,
                recipient_entity_id=turn.recipient_entity_id,
                occurred_at=turn.occurred_at,
                id=message_id,
            )
        )
        return message_id

    async def add_summary(self, record: SummaryRecord) -> str:
        summary_id = record.id or self._next_id("sum")
        self.summaries.append(
            SummaryRecord(
                id=summary_id,
                conversation_id=record.conversation_id,
                summary=record.summary,
                stage=record.stage,
                start_turn=record.start_turn,
                end_turn=record.end_turn,
                source_message_ids=record.source_message_ids,
                generated_by=record.generated_by,
                generator_kind=record.generator_kind,
                state=record.state,
                created_at=record.created_at,
            )
        )
        return summary_id

    async def invalidate_summary(self, summary_id: str) -> None:
        for index, summary in enumerate(self.summaries):
            if summary.id == summary_id:
                self.summaries[index] = SummaryRecord(
                    id=summary.id,
                    conversation_id=summary.conversation_id,
                    summary=summary.summary,
                    stage=summary.stage,
                    start_turn=summary.start_turn,
                    end_turn=summary.end_turn,
                    source_message_ids=summary.source_message_ids,
                    generated_by=summary.generated_by,
                    generator_kind=summary.generator_kind,
                    state="STALE",
                    created_at=summary.created_at,
                )

    async def add_event(self, event: EventRecord) -> str:
        event_id = event.id or self._next_id("evt")
        self.events.append(event)
        return event_id

    async def add_relation(self, relation: RelationRecord) -> str:
        relation_id = relation.id or self._next_id("rel")
        self.relations.append(relation)
        return relation_id

    async def add_embedding(self, record: EmbeddingRecord) -> None:
        self.embeddings.append(record)

    async def cross_reference_hop(
        self, terms: Sequence[str], *, limit: int = 12
    ) -> list[ContextItem]:
        """内存存储无知识图谱表，返回空（多跳贯通由 PostgresContextStore 实现）。"""
        del terms, limit
        return []


def message_to_item(
    turn: MessageTurn, *, relevance: float | None = None
) -> ContextItem:
    """原文消息 → ContextItem（source_kind=RAW_MESSAGE，原文来源标注）。"""
    return ContextItem(
        id=turn.id or f"msg:{turn.conversation_id}:{turn.turn_index}",
        source_kind=SOURCE_RAW_MESSAGE,
        source_table="messages",
        source_id=turn.id or "",
        title="",
        body=turn.content,
        occurred_at=turn.occurred_at,
        speaker=turn.speaker,
        speaker_role=turn.speaker_role,
        recipient=turn.recipient,
        conversation_id=turn.conversation_id,
        turn_index=turn.turn_index,
        relevance=relevance,
        is_model_generated=False,
    )


def summary_to_item(
    record: SummaryRecord, *, relevance: float | None = None
) -> ContextItem:
    """会话摘要 → ContextItem（source_kind=MODEL_SUMMARY，强制模型生成标注）。"""
    return ContextItem(
        id=record.id,
        source_kind=SOURCE_MODEL_SUMMARY,
        source_table="conversation_summaries",
        source_id=record.id,
        title=record.stage or "会话摘要",
        body=record.summary,
        occurred_at=record.created_at,
        conversation_id=record.conversation_id,
        relevance=relevance,
        is_model_generated=True,
        generated_by=record.generated_by,
        generated_at=record.created_at,
        metadata={"source_message_ids": list(record.source_message_ids)},
    )


# ---------------------------------------------------------------------------
# Postgres 存储（SQL 构造器为纯字符串，可单测；conn 注入 asyncpg 连接）
# ---------------------------------------------------------------------------

SQL_INSERT_MESSAGE = """
INSERT INTO messages (
    conversation_id, turn_index, speaker_id, speaker_name, speaker_role,
    recipient, recipient_entity_id, content, content_type, zh_tokens,
    token_count, metadata, occurred_at
) VALUES (
    $1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12::jsonb, $13
)
ON CONFLICT (conversation_id, turn_index) DO NOTHING
RETURNING id
"""

SQL_RECENT_MESSAGES = """
SELECT id, conversation_id, turn_index, speaker_id, speaker_name, speaker_role,
       recipient, recipient_entity_id, content, content_type, token_count,
       metadata, occurred_at
FROM messages
WHERE conversation_id = $1
ORDER BY turn_index DESC, occurred_at DESC
LIMIT $2
"""

SQL_MESSAGES_SINCE = """
SELECT id, conversation_id, turn_index, speaker_id, speaker_name, speaker_role,
       recipient, recipient_entity_id, content, content_type, token_count,
       metadata, occurred_at
FROM messages
WHERE occurred_at >= $1
  AND ($2::text IS NULL OR conversation_id = $2)
ORDER BY occurred_at DESC
LIMIT $3
"""

SQL_INSERT_SUMMARY = """
INSERT INTO conversation_summaries (
    conversation_id, stage, summary, start_turn, end_turn, window_start,
    window_end, source_message_ids, source_count, generated_by, generator_kind,
    state, partition, visibility
) VALUES (
    $1, $2, $3, $4, $5, $6, $7, $8::uuid[], $9, $10, $11, $12, $13, $14
)
RETURNING id
"""

SQL_INVALIDATE_SUMMARIES = """
UPDATE conversation_summaries
SET state = 'STALE', updated_at = now()
WHERE conversation_id = $1
  AND state = 'ACTIVE'
  AND deleted_at IS NULL
  AND (
        (end_turn IS NOT NULL AND end_turn < $2)
        OR (start_turn IS NOT NULL AND start_turn > $2)
  )
RETURNING id
"""
# 语义与 plan_memory_update 一致：ACTIVE 摘要必须覆盖最新轮次
# （start ≤ turn ≤ end）；新轮次落在覆盖范围之外 → 置 STALE 待重算。

SQL_INSERT_EVENT = """
INSERT INTO memory_events (
    event_type, source, dedup_key, owner_entity_id, entity_ids, payload,
    occurred_at, conversation_id, message_id, topic, summary, importance,
    available_at
) VALUES (
    $1, $2, $3, $4, $5::uuid[], $6::jsonb, $7, $8, $9, $10, $11, $12, now()
)
ON CONFLICT (dedup_key) DO NOTHING
RETURNING id
"""

SQL_INSERT_RELATION = """
INSERT INTO entity_relations (
    subject_entity_id, object_entity_id, relation_type, relation_label,
    appellation, identity_label, directionality, status, source_kind,
    source_relation_id, source_ref, confidence, verification
) VALUES (
    $1, $2, $3, $4, $5, $6, 'DIRECTED', 'ACTIVE', $7, $8, $9, $10, 'UNCONFIRMED'
)
RETURNING id
"""

SQL_INSERT_EMBEDDING = """
INSERT INTO memory_embeddings (
    target_table, target_id, target_kind, model_id, dimensions, embedding,
    text_hash, source_ref
) VALUES (
    $1, $2, $3, $4, $5, $6::vector, $7, $8
)
ON CONFLICT (target_table, target_id, model_id) DO UPDATE
SET embedding = EXCLUDED.embedding,
    text_hash = EXCLUDED.text_hash,
    created_at = now()
"""

SQL_SEMANTIC_SEARCH = """
SELECT target_table, target_id, target_kind,
       1 - (embedding <=> $1::vector) AS score
FROM memory_embeddings
WHERE target_kind = ANY($2::text[])
  AND ($3::timestamptz IS NULL OR created_at >= $3)
ORDER BY embedding <=> $1::vector
LIMIT $4
"""

SQL_FTS_MESSAGES = """
SELECT id, conversation_id, turn_index, speaker_id, speaker_name, speaker_role,
       recipient, recipient_entity_id, content, content_type, token_count,
       metadata, occurred_at
FROM messages
WHERE search_vector @@ plainto_tsquery('simple', $1)
   OR (zh_tokens IS NOT NULL
       AND search_vector_zh @@ plainto_tsquery('simple', $2))
ORDER BY occurred_at DESC
LIMIT $3
"""

# ---------------------------------------------------------------------------
# 知识图谱多跳（066 交叉引用列）：锚点匹配 + 引用解析 SQL 构造器
# ---------------------------------------------------------------------------

#: 锚点①：知识块按内容/节标题 ILIKE 命中任一检索词（$1=text[]，$2=limit）。
SQL_KG_MATCH_CHUNKS = """
SELECT id, document_id, section_title, left(content, 160) AS snippet,
       related_entity_ids, related_fact_ids,
       related_concept_ids, related_decision_ids
FROM knowledge_document_chunks
WHERE EXISTS (
    SELECT 1 FROM unnest($1::text[]) AS t(term)
    WHERE content ILIKE '%' || t.term || '%'
       OR COALESCE(section_title, '') ILIKE '%' || t.term || '%'
)
ORDER BY document_id, chunk_index
LIMIT $2
"""

#: 锚点②：概念节点按标题/别名/键命中（$1=text[]，$2=limit）。
SQL_KG_MATCH_CONCEPTS = """
SELECT id, domain, subject, title, left(definition, 160) AS snippet,
       related_concept_ids, related_entity_ids,
       related_fact_ids, related_decision_ids
FROM knowledge_concepts
WHERE EXISTS (
    SELECT 1 FROM unnest($1::text[]) AS t(term)
    WHERE title ILIKE '%' || t.term || '%'
       OR concept_key ILIKE '%' || t.term || '%'
       OR EXISTS (
           SELECT 1 FROM unnest(aliases) AS a(alias)
           WHERE a.alias ILIKE '%' || t.term || '%'
       )
)
LIMIT $2
"""

#: 锚点③：知识文档按标题命中（$1=text[]，$2=limit）。
SQL_KG_MATCH_DOCUMENTS = """
SELECT id, title, related_entity_ids, related_fact_ids,
       related_concept_ids, related_decision_ids
FROM knowledge_documents
WHERE EXISTS (
    SELECT 1 FROM unnest($1::text[]) AS t(term)
    WHERE title ILIKE '%' || t.term || '%'
)
LIMIT $2
"""

#: 第二跳：概念节点顺 related_concept_ids 带出相邻概念（$1=uuid[]，$2=limit）。
SQL_KG_CONCEPT_NEIGHBORS = """
SELECT id, title, left(definition, 160) AS snippet,
       related_concept_ids, related_entity_ids,
       related_fact_ids, related_decision_ids
FROM knowledge_concepts
WHERE id = ANY($1::uuid[])
LIMIT $2
"""

#: 引用解析：实体/事实/概念/抉择事件各一条批量查询（$1=uuid[]）。
SQL_KG_RESOLVE_ENTITIES = """
SELECT id, canonical_name, entity_type
FROM entities
WHERE id = ANY($1::uuid[]) AND deleted_at IS NULL
"""

SQL_KG_RESOLVE_FACTS = """
SELECT id, predicate, left(object_value::text, 140) AS object_text
FROM facts
WHERE id = ANY($1::uuid[]) AND deleted_at IS NULL
"""

SQL_KG_RESOLVE_CONCEPTS = """
SELECT id, title, left(definition, 140) AS snippet
FROM knowledge_concepts
WHERE id = ANY($1::uuid[])
"""

SQL_KG_RESOLVE_DECISIONS = """
SELECT id, title, start_at
FROM timeline_events
WHERE id = ANY($1::uuid[])
"""

#: 交叉引用列 → (引用种类, 解析表)。hop 输出按此顺序组织。
_KG_REF_COLUMNS: tuple[tuple[str, str], ...] = (
    ("related_entity_ids", "entities"),
    ("related_fact_ids", "facts"),
    ("related_concept_ids", "concepts"),
    ("related_decision_ids", "decisions"),
)


def _balance_graph_items(items: list[ContextItem]) -> list[ContextItem]:
    """按（节点类型 × 跳数）轮转重排（截断前调用）。

    交叉引用批量回填后，单类引用（如事实）可能远超 limit 窗口，按
    entities→facts→concepts→decisions 的解析顺序直接截断会把后段类型/
    后跳节点全部挤掉；轮转保证每一类、每一跳在窗口内都有代表
    （同类型内 hop1 先于 hop2 交替），同类同跳保持原解析顺序。
    """
    buckets: dict[str, list[ContextItem]] = {}
    for item in items:
        meta = item.metadata or {}
        key = f"{meta.get('node_type', '')}|{meta.get('hop', 1)}"
        buckets.setdefault(key, []).append(item)
    types = ["entities", "facts", "concepts", "decisions"]
    hops = sorted(
        {key.split("|", 1)[1] for key in buckets},
        key=lambda h: (0, int(h)) if str(h).isdigit() else (1, 0),
    )
    keys = [f"{t}|{h}" for t in types for h in hops]
    keys += [key for key in buckets if key not in keys]
    out: list[ContextItem] = []
    while True:
        added = False
        for key in keys:
            bucket = buckets.get(key)
            if bucket:
                out.append(bucket.pop(0))
                added = True
        if not added:
            break
    return out


def _uuid_or_none(value: str | None) -> Any:
    import uuid as _uuid

    if not value:
        return None
    try:
        return _uuid.UUID(value)
    except (ValueError, AttributeError):
        return None


def _row_to_turn(row: Mapping[str, Any]) -> MessageTurn:
    return MessageTurn(
        id=str(row["id"]),
        conversation_id=row["conversation_id"],
        turn_index=row["turn_index"],
        content=row["content"],
        speaker=row.get("speaker_name") or "",
        speaker_id=str(row["speaker_id"]) if row.get("speaker_id") else None,
        speaker_role=row.get("speaker_role") or "user",
        recipient=row.get("recipient") or "",
        recipient_entity_id=(
            str(row["recipient_entity_id"])
            if row.get("recipient_entity_id")
            else None
        ),
        occurred_at=row.get("occurred_at"),
    )


class PostgresContextStore:
    """asyncpg 存储实现。conn 由调用方注入（复用现有 amo_data.db 池）。"""

    def __init__(self, conn: Any, *, embedder: Embedder | None = None) -> None:
        self.conn = conn
        self.embedder = embedder

    async def recent_messages(
        self, conversation_id: str, limit: int
    ) -> list[MessageTurn]:
        rows = await self.conn.fetch(SQL_RECENT_MESSAGES, conversation_id, limit)
        return [_row_to_turn(row) for row in rows]

    async def messages_since(
        self, since: datetime, conversation_id: str | None = None, limit: int = 200
    ) -> list[MessageTurn]:
        rows = await self.conn.fetch(SQL_MESSAGES_SINCE, since, conversation_id, limit)
        return [_row_to_turn(row) for row in rows]

    async def semantic_search(
        self,
        vector: Sequence[float],
        *,
        kinds: Sequence[str] = (SOURCE_RAW_MESSAGE, SOURCE_MODEL_SUMMARY),
        limit: int = 10,
        since: datetime | None = None,
    ) -> list[ContextItem]:
        if not vector:
            return []
        literal = "[" + ",".join(repr(float(value)) for value in vector) + "]"
        rows = await self.conn.fetch(
            SQL_SEMANTIC_SEARCH, literal, list(kinds), since, limit
        )
        items: list[ContextItem] = []
        for row in rows:
            item = await self._resolve_embedding_hit(
                row["target_table"], row["target_id"], row["target_kind"],
                float(row["score"]),
            )
            if item is not None:
                items.append(item)
        return items

    async def _resolve_embedding_hit(
        self, table: str, target_id: Any, kind: str, score: float
    ) -> ContextItem | None:
        target_id = str(target_id)
        if table == "messages":
            rows = await self.conn.fetch(
                "SELECT id, conversation_id, turn_index, speaker_id, speaker_name,"
                " speaker_role, recipient, recipient_entity_id, content,"
                " content_type, token_count, metadata, occurred_at"
                " FROM messages WHERE id = $1",
                _uuid_or_none(target_id),
            )
            if rows:
                return message_to_item(_row_to_turn(rows[0]), relevance=score)
        elif table == "conversation_summaries":
            rows = await self.conn.fetch(
                "SELECT id, conversation_id, summary, stage, start_turn, end_turn,"
                " source_message_ids, generated_by, generator_kind, state, created_at"
                " FROM conversation_summaries WHERE id = $1 AND deleted_at IS NULL",
                _uuid_or_none(target_id),
            )
            if rows:
                row = rows[0]
                return summary_to_item(
                    SummaryRecord(
                        id=str(row["id"]),
                        conversation_id=row["conversation_id"],
                        summary=row["summary"],
                        stage=row.get("stage") or "",
                        start_turn=row.get("start_turn"),
                        end_turn=row.get("end_turn"),
                        source_message_ids=tuple(
                            str(value) for value in (row.get("source_message_ids") or ())
                        ),
                        generated_by=row.get("generated_by") or "",
                        generator_kind=row.get("generator_kind") or "MODEL",
                        state=row.get("state") or "ACTIVE",
                        created_at=row.get("created_at"),
                    ),
                    relevance=score,
                )
        return None

    async def fts_messages(self, query: str, limit: int = 10) -> list[ContextItem]:
        """语义检索的关键词兜底（无向量命中时）：FTS 双通道，仅关键词、低权重。"""
        rows = await self.conn.fetch(
            SQL_FTS_MESSAGES, query, " ".join(tokenize(query)), limit
        )
        return [
            message_to_item(_row_to_turn(row), relevance=0.0)
            for row in rows
        ]

    async def active_summaries(self, conversation_id: str) -> list[SummaryRecord]:
        rows = await self.conn.fetch(
            "SELECT id, conversation_id, summary, stage, start_turn, end_turn,"
            " source_message_ids, generated_by, generator_kind, state, created_at"
            " FROM conversation_summaries"
            " WHERE conversation_id = $1 AND state = 'ACTIVE' AND deleted_at IS NULL"
            " ORDER BY created_at DESC",
            conversation_id,
        )
        return [
            SummaryRecord(
                id=str(row["id"]),
                conversation_id=row["conversation_id"],
                summary=row["summary"],
                stage=row.get("stage") or "",
                start_turn=row.get("start_turn"),
                end_turn=row.get("end_turn"),
                source_message_ids=tuple(
                    str(value) for value in (row.get("source_message_ids") or ())
                ),
                generated_by=row.get("generated_by") or "",
                generator_kind=row.get("generator_kind") or "MODEL",
                state=row.get("state") or "ACTIVE",
                created_at=row.get("created_at"),
            )
            for row in rows
        ]

    async def add_message(self, turn: MessageTurn) -> str:
        row = await self.conn.fetchrow(
            SQL_INSERT_MESSAGE,
            turn.conversation_id,
            turn.turn_index,
            _uuid_or_none(turn.speaker_id),
            turn.speaker,
            turn.speaker_role,
            turn.recipient,
            _uuid_or_none(turn.recipient_entity_id),
            turn.content,
            "text",
            " ".join(tokenize(turn.content)) or None,
            estimate_tokens(turn.content),
            json.dumps(
                {"speaker": turn.speaker, "recipient": turn.recipient},
                ensure_ascii=False,
            ),
            turn.occurred_at or datetime.now(timezone.utc),
        )
        return str(row["id"]) if row else (turn.id or "")

    async def add_summary(self, record: SummaryRecord) -> str:
        row = await self.conn.fetchrow(
            SQL_INSERT_SUMMARY,
            record.conversation_id,
            record.stage,
            record.summary,
            record.start_turn,
            record.end_turn,
            record.created_at,
            record.created_at,
            [_uuid_or_none(value) for value in record.source_message_ids],
            len(record.source_message_ids),
            record.generated_by,
            record.generator_kind,
            record.state,
            "GROWTH",
            "PRIVATE",
        )
        return str(row["id"]) if row else record.id

    async def invalidate_summary(self, summary_id: str) -> None:
        await self.conn.execute(
            "UPDATE conversation_summaries SET state = 'STALE', updated_at = now()"
            " WHERE id = $1 AND deleted_at IS NULL",
            _uuid_or_none(summary_id),
        )

    async def add_event(self, event: EventRecord) -> str:
        row = await self.conn.fetchrow(
            SQL_INSERT_EVENT,
            event.event_type,
            "context_retrieval_engine",
            event.dedup_key,
            None,
            [],
            json.dumps(dict(event.payload), ensure_ascii=False),
            event.occurred_at or datetime.now(timezone.utc),
            event.conversation_id or None,
            _uuid_or_none(event.message_id),
            event.topic or None,
            event.summary or None,
            event.importance,
        )
        return str(row["id"]) if row else (event.id or "")

    async def add_relation(self, relation: RelationRecord) -> str:
        row = await self.conn.fetchrow(
            SQL_INSERT_RELATION,
            _uuid_or_none(relation.subject_entity_id),
            _uuid_or_none(relation.object_entity_id),
            relation.relation_type,
            relation.identity_label,
            relation.appellation,
            relation.identity_label,
            relation.source_kind,
            _uuid_or_none(relation.source_ref)
            if _is_uuid(relation.source_ref)
            else None,
            relation.source_ref or None,
            relation.confidence,
        )
        return str(row["id"]) if row else (relation.id or "")

    async def add_embedding(self, record: EmbeddingRecord) -> None:
        literal = "[" + ",".join(repr(float(value)) for value in record.vector) + "]"
        await self.conn.execute(
            SQL_INSERT_EMBEDDING,
            record.target_table,
            _uuid_or_none(record.target_id),
            record.target_kind,
            record.model_id,
            record.dimensions,
            literal,
            record.text_hash,
            record.target_id,
        )

    # -- 知识图谱多跳（066 交叉引用列） ------------------------------------

    async def cross_reference_hop(
        self, terms: Sequence[str], *, limit: int = 12
    ) -> list[ContextItem]:
        """顺着交叉引用多跳（不止单表关键词）：

        跳0 锚点：检索词命中知识块/概念/文档（ILIKE，走 trgm/标题）。
        跳1 引用：命中行顺 related_entity/fact/concept/decision_ids 带出
              关联的人物/事实/概念/抉择节点（批量解析为可读标签）。
        跳2 概念图：概念节点的 related_concept_ids 再跟一跳（如 算法复杂度
              ↔ 离散数学 ↔ 她的抉择），带出邻居概念及其挂接节点。

        只查交叉引用列指向的行；引用悬空（指向未写入的行）时静默跳过。
        """
        clean_terms = [term.strip() for term in terms if term and term.strip()][:8]
        if not clean_terms or limit <= 0:
            return []

        chunk_rows = await self.conn.fetch(SQL_KG_MATCH_CHUNKS, clean_terms, 6)
        concept_rows = await self.conn.fetch(SQL_KG_MATCH_CONCEPTS, clean_terms, 6)
        doc_rows = await self.conn.fetch(SQL_KG_MATCH_DOCUMENTS, clean_terms, 4)

        refs: dict[str, set[str]] = {kind: set() for _, kind in _KG_REF_COLUMNS}
        anchors: dict[str, str] = {}

        def _collect(row: Mapping[str, Any], anchor: str) -> None:
            for column, kind in _KG_REF_COLUMNS:
                for value in row.get(column) or ():
                    node_id = str(value)
                    refs[kind].add(node_id)
                    anchors.setdefault(node_id, anchor)

        for row in chunk_rows:
            _collect(row, f"知识块·{row['section_title'] or row['snippet'][:30]}")
        for row in doc_rows:
            _collect(row, f"知识文档·{row['title']}")
        for row in concept_rows:
            _collect(row, f"概念·{row['title']}")

        items = await self._resolve_graph_refs(refs, anchors, limit, hop=1)

        # 跳2：命中概念 + 跳1 已引用的概念，顺 related_concept_ids 跟邻居。
        seed_concept_ids = {
            str(value) for row in concept_rows for value in (row["related_concept_ids"] or ())
        }
        seed_concept_ids |= refs["concepts"]
        if seed_concept_ids:
            neighbor_rows = await self.conn.fetch(
                SQL_KG_CONCEPT_NEIGHBORS, sorted(seed_concept_ids)[:20], 12
            )
            hop2_refs: dict[str, set[str]] = {kind: set() for kind in refs}
            hop2_anchors: dict[str, str] = {}
            for row in neighbor_rows:
                label = f"概念·{row['title']}"
                for column, kind in _KG_REF_COLUMNS:
                    for value in row.get(column) or ():
                        node_id = str(value)
                        if node_id not in refs[kind]:
                            hop2_refs[kind].add(node_id)
                            hop2_anchors.setdefault(node_id, label)
            items.extend(
                await self._resolve_graph_refs(hop2_refs, hop2_anchors, limit, hop=2)
            )
        return _balance_graph_items(items)[:limit]

    async def _resolve_graph_refs(
        self,
        refs: Mapping[str, set[str]],
        anchors: Mapping[str, str],
        limit: int,
        *,
        hop: int,
    ) -> list[ContextItem]:
        """把引用 id 批量解析为 ContextItem（source_kind=KNOWLEDGE_GRAPH）。"""
        items: list[ContextItem] = []
        if limit <= 0:
            return items

        def _anchor(node_id: str) -> str:
            return anchors.get(node_id, "")

        if refs["entities"]:
            rows = await self.conn.fetch(
                SQL_KG_RESOLVE_ENTITIES, sorted(refs["entities"])
            )
            for row in sorted(rows, key=lambda r: str(r["id"])):
                node_id = str(row["id"])
                items.append(
                    ContextItem(
                        id=f"kg:entity:{node_id}",
                        source_kind=SOURCE_KNOWLEDGE_GRAPH,
                        source_table="entities",
                        source_id=node_id,
                        title=row["canonical_name"],
                        body=(
                            f"人物/实体（{row['entity_type']}）｜交叉引用关联自："
                            f"{_anchor(node_id)}"
                        ),
                        metadata={
                            "hop": hop,
                            "via": "related_entity_ids",
                            "anchor": _anchor(node_id),
                            "node_type": "entity",
                        },
                    )
                )
        if refs["facts"]:
            rows = await self.conn.fetch(SQL_KG_RESOLVE_FACTS, sorted(refs["facts"]))
            for row in sorted(rows, key=lambda r: str(r["id"])):
                node_id = str(row["id"])
                items.append(
                    ContextItem(
                        id=f"kg:fact:{node_id}",
                        source_kind=SOURCE_KNOWLEDGE_GRAPH,
                        source_table="facts",
                        source_id=node_id,
                        title=row["predicate"],
                        body=(
                            f"事实｜{row['object_text']}｜交叉引用关联自："
                            f"{_anchor(node_id)}"
                        ),
                        metadata={
                            "hop": hop,
                            "via": "related_fact_ids",
                            "anchor": _anchor(node_id),
                            "node_type": "fact",
                        },
                    )
                )
        if refs["concepts"]:
            rows = await self.conn.fetch(
                SQL_KG_RESOLVE_CONCEPTS, sorted(refs["concepts"])
            )
            for row in sorted(rows, key=lambda r: str(r["id"])):
                node_id = str(row["id"])
                items.append(
                    ContextItem(
                        id=f"kg:concept:{node_id}",
                        source_kind=SOURCE_KNOWLEDGE_GRAPH,
                        source_table="knowledge_concepts",
                        source_id=node_id,
                        title=row["title"],
                        body=f"概念｜{row['snippet']}｜关联自：{_anchor(node_id)}",
                        metadata={
                            "hop": hop,
                            "via": "related_concept_ids",
                            "anchor": _anchor(node_id),
                            "node_type": "concept",
                        },
                    )
                )
        if refs["decisions"]:
            rows = await self.conn.fetch(
                SQL_KG_RESOLVE_DECISIONS, sorted(refs["decisions"])
            )
            for row in sorted(rows, key=lambda r: str(r["id"])):
                node_id = str(row["id"])
                items.append(
                    ContextItem(
                        id=f"kg:decision:{node_id}",
                        source_kind=SOURCE_KNOWLEDGE_GRAPH,
                        source_table="timeline_events",
                        source_id=node_id,
                        title=row["title"],
                        body=(
                            "抉择/转折事件｜交叉引用关联自："
                            f"{_anchor(node_id)}"
                        ),
                        occurred_at=row["start_at"],
                        metadata={
                            "hop": hop,
                            "via": "related_decision_ids",
                            "anchor": _anchor(node_id),
                            "node_type": "decision",
                        },
                    )
                )
        return _balance_graph_items(items)[:limit]


def _is_uuid(value: str) -> bool:
    import uuid as _uuid

    try:
        _uuid.UUID(value)
        return True
    except (ValueError, TypeError, AttributeError):
        return False


# ---------------------------------------------------------------------------
# 引擎门面：五步流程编排（步骤④只产出 payload，不调用模型）
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class EngineResult:
    """一次上下文准备的结果（步骤①-④产出 + 步骤⑤计划可选附带）。"""

    recognized: RecognizedContext
    merged_items: tuple[ContextItem, ...]
    bundle: ContextBundle
    model_payload: list[dict[str, str]]
    temporal_count: int = 0
    semantic_count: int = 0
    #: 知识图谱多跳带出的关联节点数（066 交叉引用；未实现多跳的存储为 0）。
    cross_ref_count: int = 0

    @property
    def has_raw_evidence(self) -> bool:
        return any(
            item.source_kind == SOURCE_RAW_MESSAGE
            for item in self.merged_items
        )

    @property
    def has_summary_evidence(self) -> bool:
        return any(
            item.source_kind == SOURCE_MODEL_SUMMARY
            for item in self.merged_items
        )


class ContextRetrievalEngine:
    """Context Retrieval Engine 门面（模型无关、存储可注入）。

    用法::

        engine = ContextRetrievalEngine(store, embedder=HashingEmbedder())
        result = await engine.run("他上周说的那个方案定了吗", conversation_id="c1",
                                  speaker="沈心墨")
        payload = result.model_payload   # 步骤④：交给任意模型
        counts = await engine.ingest_turn(turn)  # 步骤⑤：对话后记忆更新
    """

    def __init__(
        self,
        store: ContextStore,
        *,
        embedder: Embedder | None = None,
        merge_config: MergeConfig | None = None,
        recent_turns: int = DEFAULT_RECENT_TURNS,
        time_window: str = WINDOW_LAST_WEEK,
        budget_tokens: int = 2400,
        known_persons: Sequence[PersonHint] = (),
        system_prompt: str = "",
    ) -> None:
        self.store = store
        self.embedder = embedder
        self.merge_config = merge_config or MergeConfig(
            hard_window_turns=recent_turns
        )
        self.recent_turns = recent_turns
        self.time_window = time_window
        self.budget_tokens = budget_tokens
        self.known_persons = tuple(known_persons)
        self.system_prompt = system_prompt

    # -- 步骤①-④ ----------------------------------------------------------

    async def run(
        self,
        message: str,
        *,
        conversation_id: str,
        speaker: str = "",
        recipient: str = "",
        now: datetime | None = None,
    ) -> EngineResult:
        """步骤①识别 → ②双检索+合并 → ③组装 → ④产出模型 payload。"""
        now = now or datetime.now(timezone.utc)

        # ① 识别话题/人物/指代。
        recent = await self.store.recent_messages(conversation_id, self.recent_turns)
        recent_speakers = [m.speaker for m in reversed(recent) if m.speaker]
        recognized = recognize_context(
            message,
            known_persons=self.known_persons,
            recent_speakers=recent_speakers,
        )

        # ② 双检索：时间（最近 20 轮 + 时间窗）与语义（当前消息向量）。
        # store 返回按轮次倒序（新→旧）：名次 1 = 最新，硬窗口取前 N 名。
        temporal_items = [message_to_item(turn) for turn in recent]
        since = window_since(self.time_window, now=now)
        if since is not None:
            windowed = await self.store.messages_since(
                since, conversation_id=conversation_id
            )
            known_ids = {turn.id for turn in recent}
            for turn in windowed:
                if turn.id not in known_ids:
                    temporal_items.append(message_to_item(turn))

        semantic_items: list[ContextItem] = []
        if self.embedder is not None:
            query_vector = self.embedder.embed([message])[0]
            semantic_items = await self.store.semantic_search(
                query_vector, limit=self.merge_config.max_items
            )
        merged = merge_retrieval(
            temporal_items, semantic_items, config=self.merge_config
        )

        # ②b 知识图谱多跳（066 交叉引用）：以识别话题/人物/消息词为种子，
        # 顺 related_*_ids 带出关联的人物/事实/概念/抉择节点。存储未实现或
        # 出错时回退为原双检索结果，不影响既有检索契约。
        cross_ref_items: list[ContextItem] = []
        hop_fn = getattr(self.store, "cross_reference_hop", None)
        if hop_fn is not None:
            seed_terms = self._cross_reference_terms(message, recognized)
            if seed_terms:
                try:
                    cross_ref_items = await hop_fn(
                        seed_terms,
                        limit=max(6, self.merge_config.max_items // 2),
                    )
                except Exception:
                    cross_ref_items = []
        merged_items = list(merged) + cross_ref_items

        # ③ 组装（来源保留：原文/摘要分节）。
        bundle = assemble_context(
            merged_items, budget_tokens=self.budget_tokens
        )

        # ④ 交模型：产出 payload（引擎自身不调用模型）。
        payload = build_model_payload(
            bundle,
            current_message=message,
            system_prompt=self.system_prompt,
        )
        return EngineResult(
            recognized=recognized,
            merged_items=tuple(merged_items),
            bundle=bundle,
            model_payload=payload,
            temporal_count=len(temporal_items),
            semantic_count=len(semantic_items),
            cross_ref_count=len(cross_ref_items),
        )

    def _cross_reference_terms(
        self, message: str, recognized: RecognizedContext
    ) -> list[str]:
        """多跳种子词：识别话题 + 人物名 + 当前消息确定性分词（去重截断）。"""
        candidates: list[str] = list(recognized.topics)
        candidates.extend(person.name for person in recognized.persons)
        candidates.extend(tokenize(message))
        terms: list[str] = []
        for value in candidates:
            value = value.strip()
            if len(value) >= 2 and value not in terms:
                terms.append(value)
        return terms[:8]

    # -- 步骤⑤ -------------------------------------------------------------

    async def ingest_turn(
        self,
        turn: MessageTurn,
        *,
        recognized: RecognizedContext | None = None,
        relation_hints: Sequence[RelationRecord] = (),
    ) -> dict[str, int]:
        """步骤⑤：新对话入库 + 摘要失效 + 事件提取 + 关系提炼 + 向量刷新。"""
        if recognized is None:
            recognized = recognize_context(
                turn.content, known_persons=self.known_persons
            )
        active = await self.store.active_summaries(turn.conversation_id)
        plan = plan_memory_update(
            turn,
            recognized=recognized,
            active_summaries=active,
            embedder=self.embedder,
            relation_hints=relation_hints,
        )
        return await execute_memory_update(self.store, plan)