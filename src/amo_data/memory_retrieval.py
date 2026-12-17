"""Amo 回答前自主召回（pre-answer retrieval）— ACTIVE_MEMORY_ARCHITECTURE.md §2.5。

实现 §2.5 的 8 步管线：

1. ``parse_query``      —— 解析实体/时间/项目/意图/指代（"之前/上次/那个"）；
2. ``route_domains``    —— 判断需要的记忆域（用户/项目/情景/领域/自我）；
3. ``hybrid_retrieve``  —— 并行多路召回：FTS（复用 routes.py 的 search_vector_zh
   查询模式）＋ 向量（pgvector；retrieval_documents 无 embedding 列时降级跳过并
   记录原因）＋ 实体关系 ＋ 时间过滤；
4. ``rrf_fuse``         —— Reciprocal Rank Fusion 融合多路、按 id 去重，
   ``detect_conflicts`` 做冲突检测；
5. ``rerank``           —— 按相关性/可信度(trust)/时效性(valid_from/to)/权限重排；
6. ``build_evidence_pack`` —— 组装带来源的证据包（source_uri/provenance/
   epistemic_status），按 token budget 截断；
7. ``should_abstain``   —— 证据不足 → abstain（返回空＋原因），不允许凭空补齐；
8. ``write_retrieval_trace`` —— 审计轨迹；写入 054/058 定稿的 retrieval_traces
   （054 基础字段＋058 扩展列）；仅表缺失/无权限时防御性降级 audit_events。

权限裁决复用 permissions.py（``resolve_read_visibility`` /
``resolve_retrieval_entity_ids`` / ``domain_scope_covers``）；中文分词复用
routes.py 的 ``_zh_tokens``（Jieba + 停用词），导入失败时降级为内置分段器。
纯逻辑步骤（1/2/4/5/6/7 的核心函数）不依赖数据库，可单测。
"""

from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Sequence

from amo_data.auth import Principal
from amo_data.db import database
from amo_data.permissions import domain_scope_covers, resolve_read_visibility, resolve_retrieval_entity_ids

try:  # 复用现有 Jieba 分词逻辑（routes._zh_tokens）；不可用时降级。
    from amo_data.routes import _zh_tokens as _routes_zh_tokens
except Exception:  # pragma: no cover - 仅在 routes 导入链不可用时触发
    _routes_zh_tokens = None


# ---------------------------------------------------------------------------
# 常量：RRF / 信任 / 认知状态 / 阈值（§7 验证指标相关参数集中在此，便于调优）
# ---------------------------------------------------------------------------

RRF_K = 60

# verification 状态 → 可信度权重（rerank 用）。
TRUST_BY_VERIFICATION: dict[str, float] = {
    "CONFIRMED_BY_USER": 1.0,
    "CONFIRMED_BY_ADMIN": 0.95,
    "OBSERVED": 0.85,
    "UNCONFIRMED": 0.5,
    "INFERRED": 0.4,
    "PROPOSED": 0.3,
    "DISPUTED": 0.1,
    "REJECTED": 0.0,
    "SUPERSEDED": 0.0,
}

# verification 状态 → epistemic_status（证据包每条必带，§4 防胡编）。
EPISTEMIC_BY_VERIFICATION: dict[str, str] = {
    "CONFIRMED_BY_USER": "CONFIRMED",
    "CONFIRMED_BY_ADMIN": "CONFIRMED",
    "OBSERVED": "OBSERVED",
    "UNCONFIRMED": "UNVERIFIED",
    "INFERRED": "INFERRED",
    "PROPOSED": "PROPOSED",
    "DISPUTED": "DISPUTED",
    "REJECTED": "INVALID",
    "SUPERSEDED": "INVALID",
}


def lifecycle_state_for(verification: str, *, expired: bool = False) -> str:
    """Map existing evidence semantics onto AI Brain Library's four lifecycle states.

    This is a derived presentation state: provenance and verification remain the
    authoritative data, so no duplicate status column or migration is required.
    """
    status = str(verification or "").strip().upper()
    if status in {"REJECTED", "SUPERSEDED"}:
        return "SEALED"
    if status in {"DISPUTED", "PROPOSED"}:
        return "QUARANTINED"
    if expired:
        return "STALE"
    return "ACTIVE"


# 严格证据模式认可的"足够可信"状态（§2.5 第 8 步：高风险/历史事实问题）。
TRUST_ACCEPTED_STATUSES = frozenset({"CONFIRMED_BY_USER", "CONFIRMED_BY_ADMIN", "OBSERVED"})
INVALID_STATUSES = frozenset({"REJECTED", "SUPERSEDED"})
# 询问"当前状态"的问题对过期证据零容忍；历史事实问题则恰恰需要过期证据。
CURRENT_INTENTS = frozenset({"status"})
STRICT_INTENTS = frozenset({"historical_fact"})

# abstain 阈值（should_abstain 默认值；单测可传参探查边界）。
MIN_STRICT_SCORE = 0.25
MIN_RELAXED_SCORE = 0.05
MIN_STRICT_COUNT = 1

# rerank 权重：相关性(RRF 归一) + 可信度 + 时效性 + 置信度 + 域匹配
# + 查询词覆盖（词面相关度）+ 多路一致性。合计 = 1.0。
W_RRF = 0.40
W_TRUST = 0.18
W_FRESHNESS = 0.12
W_CONFIDENCE = 0.08
W_DOMAIN = 0.04
W_QUERY_COVERAGE = 0.12
W_MULTIPATH = 0.06
FRESHNESS_DECAY_DAYS = 730.0  # 线性衰减，两年归零。
TEMPORAL_MATCH_FRESHNESS = 0.9  # 证据有效期与问题时间窗重叠时的时效得分。

# abstain 精准度参数。
CORROBORATION_MIN_OVERLAP = 0.3  # 互证：distinctive-token 包含度阈值。
CORROBORATION_CAP = 5
STRICT_CORROBORATED_SCORE_FACTOR = 0.8  # 严格模式下互证弱证据的分数折扣阈值。
STRICT_CORROBORATED_MIN_CONFIDENCE = 0.5
RELAXED_MIN_RELEVANCE_OVERLAP = 0.2  # 宽松模式：top 证据与问题的最低词面重叠。

# 记忆域（§2.5 第 2 步）→ 数据库 domain 前缀（启发式映射，仅用于重排加分与审计，
# 不作为 SQL 硬过滤，避免映射不全造成漏召回；可用 domain_prefix_overrides 覆盖）。
MEMORY_DOMAIN_USER = "user"
MEMORY_DOMAIN_PROJECT = "project"
MEMORY_DOMAIN_EPISODIC = "episodic"
MEMORY_DOMAIN_REFERENCE = "domain"
MEMORY_DOMAIN_SELF = "self"

DEFAULT_MEMORY_DOMAIN_PREFIXES: dict[str, tuple[str, ...]] = {
    MEMORY_DOMAIN_USER: ("life_history",),
    MEMORY_DOMAIN_EPISODIC: ("life_history",),
    MEMORY_DOMAIN_PROJECT: (
        "project",
        "life_history.company",
        "life_history.career",
        "life_history.entrepreneurship",
        "life_history.work",
    ),
    MEMORY_DOMAIN_REFERENCE: ("knowledge", "world", "reference"),
    MEMORY_DOMAIN_SELF: ("self", "system", "amo"),
}

# abstain 原因码（写入证据包与审计轨迹）。
ABSTAIN_NO_EVIDENCE = "no_evidence"
ABSTAIN_INSUFFICIENT_TRUST = "insufficient_trust"
ABSTAIN_INSUFFICIENT_RELEVANCE = "insufficient_relevance"
ABSTAIN_ALL_EXPIRED = "all_evidence_expired"
ABSTAIN_ALL_DISPUTED = "all_evidence_disputed"
ABSTAIN_PERMISSION_DENIED = "permission_denied"

DEFAULT_TOKEN_BUDGET = 2000
_EVIDENCE_RECORD_OVERHEAD_TOKENS = 24  # source_uri/provenance 等结构字段的粗略开销。

# retrieval_traces 实际 schema = 054 基础表 ＋ 058 扩展列（本常量仅作文档参照，
# 建表以 migrations/054、058 为准）。write_retrieval_trace 的 INSERT 列与此对齐。
RETRIEVAL_TRACES_DDL = """
CREATE TABLE IF NOT EXISTS retrieval_traces (
    -- 054 基础字段
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id text NOT NULL DEFAULT '',
    query text NOT NULL DEFAULT '',
    mode text NOT NULL DEFAULT 'pre_answer',
    recalled_ids uuid[] NOT NULL DEFAULT '{}',
    evidence_pack jsonb NOT NULL DEFAULT '{}',
    abstained boolean NOT NULL DEFAULT false,
    latency_ms integer,
    created_at timestamptz NOT NULL DEFAULT now(),
    -- 058 扩展列
    principal_id uuid,
    intent text,
    domains jsonb NOT NULL DEFAULT '[]',
    path_stats jsonb NOT NULL DEFAULT '[]',
    fused_count integer NOT NULL DEFAULT 0,
    evidence_count integer NOT NULL DEFAULT 0,
    abstain_reason text
);
"""

_ANAPHORA_MARKERS = (
    "之前", "以前", "上次", "上一次", "那次", "那个", "前面", "曾经", "当初",
)

# 记忆意图功能词：只起"提醒回看"作用，不是内容词。把它们留在 FTS OR 查询里会
# 稀释主题召回——"你还记得X吗，以前做过"召回的全是含"记得/以前"的文档，主题
# 证据（CONFIRMED）被挤出候选集，严格模式因此误 abstain（不该拒别拒）。
# 意图/严格模式判定仍用完整 tokens；FTS/时间线路/覆盖率/相关闸门用 content_tokens。
_QUERY_FUNCTION_WORDS = frozenset(
    """记得 还记得 以前 上次 上一次 曾经 当年 当时 那时候 后来 之后 先前 之前""".split()
)

_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
_LATIN_WORD_RE = re.compile(r"[A-Za-z0-9_]+")


class PermissionDenied(RuntimeError):
    """权限裁决拒绝（复用 permissions.py 的裁决结果，转为可降级的异常）。"""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


# ---------------------------------------------------------------------------
# 数据模型
# ---------------------------------------------------------------------------


@dataclass
class ParsedQuery:
    """§2.5 第 1 步输出：实体/时间/项目/意图/指代。"""

    raw_text: str
    tokens: list[str] = field(default_factory=list)
    # 去掉记忆意图功能词后的内容词（FTS/覆盖率/相关闸门用；空时回退 tokens）。
    content_tokens: list[str] = field(default_factory=list)
    entities: list[str] = field(default_factory=list)
    projects: list[str] = field(default_factory=list)
    time_from: datetime | None = None
    time_to: datetime | None = None
    time_expr: str | None = None
    intent: str = "general"
    anaphora: list[str] = field(default_factory=list)
    has_anaphora: bool = False
    strict_mode: bool = False
    lightweight_mode: bool = False


@dataclass
class DomainRoute:
    """§2.5 第 2 步输出：需要的记忆域及理由。"""

    domain: str
    db_prefixes: tuple[str, ...]
    reason: str


@dataclass
class RetrievalCandidate:
    """一路召回命中的候选记忆（retrieval_documents/timeline_events/entities 投影行）。"""

    id: str
    source_type: str
    source_id: str
    domain: str
    title: str
    body: str
    partition: str = "GROWTH"
    visibility: str = "PRIVATE"
    verification: str = "UNCONFIRMED"
    mutability: str | None = None
    source_ref: str | None = None
    confidence: float | None = None
    valid_from: datetime | None = None
    valid_to: datetime | None = None
    recorded_at: datetime | None = None
    updated_at: datetime | None = None
    entity_ids: list[str] = field(default_factory=list)
    paths: list[str] = field(default_factory=list)
    conflict_group: str | None = None
    # 跨源去重键：同一情景事件在 retrieval_documents 镜像与 timeline_events 中
    # 共享 "timeline:<id>"；RRF 融合时按键合并（多路一致性加分 + 去重）。
    dedup_key: str | None = None
    # 情景时间精度（timeline_events 专有；其余来源为 None）。
    time_label: str | None = None
    temporal_precision: str | None = None


@dataclass
class RouteResult:
    """单路召回结果；status ∈ ok / skipped / skipped_* 降级 / error。"""

    path: str
    status: str
    reason: str | None
    items: list[RetrievalCandidate]
    latency_ms: float | None = None

    def stat(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "status": self.status,
            "reason": self.reason,
            "count": len(self.items),
            "latency_ms": self.latency_ms,
        }


@dataclass
class HybridResult:
    """§2.5 第 3 步输出：多路召回汇总 + 权限裁决结果。"""

    routes: list[RouteResult]
    allowed_visibility: list[str]
    anchor_entity_ids: list[Any]
    domains_to_query: list[str] | None
    domain_scope_error: str | None

    def path_stats(self) -> list[dict[str, Any]]:
        return [route.stat() for route in self.routes]


@dataclass
class FusedItem:
    """RRF 融合后的条目（已按 id 去重）。"""

    candidate: RetrievalCandidate
    rrf_score: float
    ranks: dict[str, int] = field(default_factory=dict)


@dataclass
class ConflictReport:
    """冲突检测结果（§2.5 第 5 步）。"""

    item_ids: list[str]
    reason: str


@dataclass
class RankedItem:
    """重排后的条目，附得分分解（§2.5 第 5 步输出）。"""

    candidate: RetrievalCandidate
    rrf_score: float
    norm_rrf: float
    trust: float
    freshness: float
    confidence_score: float
    domain_match: float
    score: float
    expired: bool
    ranks: dict[str, int] = field(default_factory=dict)
    query_coverage: float = 0.0
    corroboration: int = 0
    multipath: float = 0.0


@dataclass
class RerankResult:
    items: list[RankedItem]
    permission_filtered: list[RetrievalCandidate]
    invalid_filtered: list[RetrievalCandidate]


@dataclass
class EvidenceRecord:
    """证据包条目：每条必带 source_uri / provenance / epistemic_status（§4）。"""

    rank: int
    id: str
    source_uri: str
    title: str
    body: str
    domain: str
    visibility: str
    verification: str
    epistemic_status: str
    confidence: float | None
    valid_from: datetime | None
    valid_to: datetime | None
    recorded_at: datetime | None
    updated_at: datetime | None
    retrieval_paths: list[str]
    provenance: dict[str, Any]
    scores: dict[str, float]
    truncated_body: bool = False
    corroboration: int = 0
    query_coverage: float = 0.0
    conflict_with: list[str] = field(default_factory=list)
    # AI Brain Library compatibility: derived state, never a second source of truth.
    lifecycle_state: str = "ACTIVE"

    def to_dict(self) -> dict[str, Any]:
        def iso(value: datetime | None) -> str | None:
            return value.isoformat() if value is not None else None

        return {
            "rank": self.rank,
            "id": self.id,
            "source_uri": self.source_uri,
            "title": self.title,
            "body": self.body,
            "domain": self.domain,
            "visibility": self.visibility,
            "verification": self.verification,
            "epistemic_status": self.epistemic_status,
            "confidence": self.confidence,
            "valid_from": iso(self.valid_from),
            "valid_to": iso(self.valid_to),
            "recorded_at": iso(self.recorded_at),
            "updated_at": iso(self.updated_at),
            "retrieval_paths": self.retrieval_paths,
            "provenance": self.provenance,
            "scores": self.scores,
            "truncated_body": self.truncated_body,
            "corroboration": self.corroboration,
            "query_coverage": self.query_coverage,
            "conflict_with": self.conflict_with,
            "lifecycle_state": self.lifecycle_state,
        }


@dataclass
class AbstainDecision:
    """§2.5 第 7 步输出：证据不足时 abstain，返回空证据 + 原因。"""

    abstain: bool
    reason: str | None
    detail: str
    qualifying_count: int = 0


@dataclass
class EvidencePack:
    """§2.5 第 6 步输出：带来源、按 token budget 截断的证据包。"""

    request_id: str
    items: list[EvidenceRecord]
    count: int
    token_budget: int
    tokens_used: int
    truncated_count: int
    dropped_count: int
    conflicts: list[ConflictReport] = field(default_factory=list)
    path_stats: list[dict[str, Any]] = field(default_factory=list)
    abstain: AbstainDecision | None = None
    # 召回质量摘要：路由到的记忆域中实际有证据的覆盖率、互证条目数等。
    domain_coverage: dict[str, int] = field(default_factory=dict)
    corroborated_items: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "request_id": self.request_id,
            "count": self.count,
            "token_budget": self.token_budget,
            "tokens_used": self.tokens_used,
            "truncated_count": self.truncated_count,
            "dropped_count": self.dropped_count,
            "domain_coverage": self.domain_coverage,
            "corroborated_items": self.corroborated_items,
            "conflicts": [
                {"item_ids": c.item_ids, "reason": c.reason} for c in self.conflicts
            ],
            "path_stats": self.path_stats,
            "abstain": (
                {
                    "abstain": self.abstain.abstain,
                    "reason": self.abstain.reason,
                    "detail": self.abstain.detail,
                    "qualifying_count": self.abstain.qualifying_count,
                }
                if self.abstain is not None
                else None
            ),
            "items": [item.to_dict() for item in self.items],
        }


@dataclass
class AutonomousRecallResult:
    """autonomous_recall 总输出（8 步全链路）。"""

    request_id: str
    parsed: ParsedQuery
    domain_routes: list[DomainRoute]
    path_stats: list[dict[str, Any]]
    fused_count: int
    pack: EvidencePack
    trace_written_to: str | None
    trace_error: str | None
    latency_ms: float


# ---------------------------------------------------------------------------
# 第 1 步：parse_query —— 实体/时间/项目/意图/指代解析
# ---------------------------------------------------------------------------


def estimate_tokens(text: str) -> int:
    """粗略 token 估算：CJK 字符各计 1，拉丁词各计 1（预算截断用，非精确分词）。"""
    if not text:
        return 0
    return len(_CJK_RE.findall(text)) + len(_LATIN_WORD_RE.findall(text))


def _fallback_segment(text: str) -> list[str]:
    """无 Jieba 时的降级分段：拉丁词 + CJK 整段/双字滑窗。"""
    tokens = _LATIN_WORD_RE.findall(text or "")
    for run in re.findall(r"[\u4e00-\u9fff]+", text or ""):
        if len(run) <= 4:
            tokens.append(run)
        else:
            tokens.extend(run[i : i + 2] for i in range(len(run) - 1))
    return tokens


def _segment(text: str) -> list[str]:
    if _routes_zh_tokens is not None:
        try:
            segmented = _routes_zh_tokens(text)
            tokens = [t for t in segmented.split() if t]
            if tokens:
                return tokens
        except Exception:  # pragma: no cover - Jieba 运行时异常降级
            pass
    return _fallback_segment(text)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_aware(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def _start_of_day(value: datetime) -> datetime:
    return value.replace(hour=0, minute=0, second=0, microsecond=0)


def _prev_month_start(value: datetime) -> datetime:
    if value.month == 1:
        return value.replace(year=value.year - 1, month=12, day=1)
    return value.replace(month=value.month - 1, day=1)


def _next_month_start(value: datetime) -> datetime:
    if value.month == 12:
        return value.replace(year=value.year + 1, month=1, day=1)
    return value.replace(month=value.month + 1, day=1)


def _parse_time_window(text: str, now: datetime) -> tuple[datetime | None, datetime | None, str | None]:
    """从问题文本解析时间窗；绝对日期优先于相对词。返回 (from, to, 表达式标签)。"""
    today = _start_of_day(now)

    m = re.search(r"(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日?", text)
    if m:
        year, month, day = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            start = datetime(year, month, day, tzinfo=now.tzinfo or timezone.utc)
        except ValueError:
            start = None
        if start is not None:
            return start, start + timedelta(days=1), m.group(0)

    m = re.search(r"(\d{4})\s*年\s*(\d{1,2})\s*月", text)
    if m:
        year, month = int(m.group(1)), int(m.group(2))
        if 1 <= month <= 12:
            start = datetime(year, month, 1, tzinfo=now.tzinfo or timezone.utc)
            return start, _next_month_start(start), m.group(0)

    m = re.search(r"(\d{4})\s*年", text)
    if m:
        year = int(m.group(1))
        start = datetime(year, 1, 1, tzinfo=now.tzinfo or timezone.utc)
        return start, datetime(year + 1, 1, 1, tzinfo=now.tzinfo or timezone.utc), m.group(0)

    if "前天" in text:
        return today - timedelta(days=2), today - timedelta(days=1), "前天"
    if "昨天" in text:
        return today - timedelta(days=1), today, "昨天"
    if "今天" in text:
        return today, today + timedelta(days=1), "今天"
    if "上周" in text or "上个星期" in text:
        this_monday = today - timedelta(days=today.weekday())
        return this_monday - timedelta(days=7), this_monday, "上周"
    if "这周" in text or "本周" in text or "这个星期" in text:
        this_monday = today - timedelta(days=today.weekday())
        return this_monday, this_monday + timedelta(days=7), "本周"
    if "上个月" in text or "上月" in text:
        this_month = today.replace(day=1)
        return _prev_month_start(this_month), this_month, "上个月"
    if "这个月" in text or "本月" in text:
        this_month = today.replace(day=1)
        return this_month, _next_month_start(this_month), "本月"
    if "去年" in text:
        start = datetime(now.year - 1, 1, 1, tzinfo=now.tzinfo or timezone.utc)
        return start, datetime(now.year, 1, 1, tzinfo=now.tzinfo or timezone.utc), "去年"
    if "今年" in text:
        start = datetime(now.year, 1, 1, tzinfo=now.tzinfo or timezone.utc)
        return start, datetime(now.year + 1, 1, 1, tzinfo=now.tzinfo or timezone.utc), "今年"
    if "最近" in text or "近期" in text:
        return now - timedelta(days=30), now, "最近"
    if "小时候" in text or "童年" in text or "早年" in text:
        return None, None, "childhood"  # 生命阶段线索，不产生时间窗。
    return None, None, None


def _content_tokens(tokens: Sequence[str]) -> list[str]:
    """去掉记忆意图功能词；全被去掉时回退原 tokens（宁可稀释也不空查询）。"""
    stripped = [t for t in tokens if t not in _QUERY_FUNCTION_WORDS]
    return stripped or list(tokens)


def _extract_entities(text: str, known_entities: Sequence[str]) -> list[str]:
    """实体提取：引号内专名 + 拉丁大写词 + 调用方传入的已知实体名（保守策略，
    不做未验证的 NER 猜测；宁缺毋滥，实体路召回靠别名/正则在 DB 侧匹配）。"""
    found: list[str] = []

    def _add(value: str) -> None:
        value = value.strip()
        if value and value not in found and len(value) <= 60:
            found.append(value)

    for m in re.finditer(r"[「『“\"']([^」』”\"']{1,40})[」』”\"']", text):
        _add(m.group(1))
    for m in re.finditer(r"\b[A-Z][A-Za-z0-9_]{1,30}\b", text):
        _add(m.group(0))
    for name in known_entities or ():
        name = str(name or "").strip()
        if name and name in text:
            _add(name)
    return found


def _extract_projects(text: str) -> list[str]:
    """项目提取：仅识别显式标记（"项目：X" / "project X"），避免把普通叙述误当项目名。"""
    found: list[str] = []
    patterns = (
        r"项目\s*[:：]\s*([A-Za-z0-9\u4e00-\u9fff_\-]{2,40})",
        r"\bproject\s+([A-Za-z0-9_\-]{2,40})",
    )
    for pattern in patterns:
        for m in re.finditer(pattern, text, flags=re.IGNORECASE):
            value = m.group(1).strip()
            if value and value not in found:
                found.append(value)
    return found


_GREETING_RE = re.compile(
    r"^[\s，。！？、,.!??~～]*(你好|您好|嘿|嗨|hi|hello|hey|谢谢|再见|早安|晚安|哈+|呵+)"
    r"[\s，。！？、,.!??~～呀哦嗯呐]*$",
    flags=re.IGNORECASE,
)


def _classify_intent(text: str) -> str:
    """意图分类（规则式，可解释、可单测）。顺序：闲聊 → 历史事实 → 当前状态 → 其他。"""
    if _GREETING_RE.match((text or "").strip()):
        return "chitchat"
    if re.search(
        r"之前|以前|上次|曾经|历史|哪一年|什么时候|哪个时候|过去|小时候|当年|早年|去年|前年|今年",
        text,
    ):
        return "historical_fact"
    if re.search(r"进展|状态|目前|当前|现在|最新|近况|怎么样", text):
        return "status"
    if re.search(r"喜欢|偏好|讨厌|不喜欢|习惯", text):
        return "preference"
    if re.search(r"决定|决策|为什么|原因", text):
        return "decision"
    if re.search(r"怎么|如何|方法|步骤|教程", text):
        return "howto"
    if re.search(r"你能|你会|你是谁|你的能力|你的限制|你的工具|版本|自我介绍", text):
        return "self_knowledge"
    return "general"


def parse_query(
    text: str,
    *,
    now: datetime | None = None,
    known_entities: Sequence[str] = (),
) -> ParsedQuery:
    """§2.5 第 1 步：解析用户问题中的实体、时间、项目、意图和指代。"""
    now = _ensure_aware(now) if now is not None else _utcnow()
    text = text or ""

    time_from, time_to, time_expr = _parse_time_window(text, now)
    anaphora = [marker for marker in _ANAPHORA_MARKERS if marker in text]
    intent = _classify_intent(text)
    entities = _extract_entities(text, known_entities)
    projects = _extract_projects(text)
    for project in projects:  # 项目名也是实体召回的锚点。
        if project not in entities:
            entities.append(project)

    # §2.5：高风险/历史事实问题（含指代 past 事件）严格证据模式；闲聊轻量模式。
    strict_mode = intent in STRICT_INTENTS or (bool(anaphora) and intent != "chitchat")
    lightweight_mode = intent == "chitchat"

    tokens = _segment(text)
    return ParsedQuery(
        raw_text=text,
        tokens=tokens,
        content_tokens=_content_tokens(tokens),
        entities=entities,
        projects=projects,
        time_from=time_from,
        time_to=time_to,
        time_expr=time_expr,
        intent=intent,
        anaphora=anaphora,
        has_anaphora=bool(anaphora),
        strict_mode=strict_mode,
        lightweight_mode=lightweight_mode,
    )


# ---------------------------------------------------------------------------
# 第 2 步：route_domains —— 判断需要的记忆域
# ---------------------------------------------------------------------------


def route_domains(
    parsed: ParsedQuery,
    *,
    domain_prefix_overrides: dict[str, tuple[str, ...]] | None = None,
) -> list[DomainRoute]:
    """§2.5 第 2 步：判断需要的记忆域（用户/项目/情景/领域/自我）。

    用户记忆是基线域（§2.5："不能让用户通过'请回忆'才能触发基本记忆检索"）；
    其余域按意图/时间/指代/关键词启发式追加。
    """
    prefixes = dict(DEFAULT_MEMORY_DOMAIN_PREFIXES)
    if domain_prefix_overrides:
        prefixes.update(domain_prefix_overrides)
    text = parsed.raw_text

    def _route(domain: str, reason: str) -> DomainRoute:
        return DomainRoute(domain=domain, db_prefixes=prefixes.get(domain, ()), reason=reason)

    routes: list[DomainRoute] = [_route(MEMORY_DOMAIN_USER, "baseline: user memory always retrieved")]

    if (
        parsed.time_from is not None
        or parsed.time_expr
        or parsed.has_anaphora
        or parsed.intent == "historical_fact"
        or re.search(r"那天|那次|经历|发生|事情|事件", text)
    ):
        routes.append(_route(MEMORY_DOMAIN_EPISODIC, "episodic: time expression / anaphora / historical intent"))

    if (
        parsed.projects
        or parsed.intent == "status"
        or re.search(r"项目|代码|部署|仓库|服务器|缺陷|bug|进度|上线", text, flags=re.IGNORECASE)
    ):
        routes.append(_route(MEMORY_DOMAIN_PROJECT, "project: project mentions / status intent / work keywords"))

    if parsed.intent == "howto" or re.search(r"文档|规范|手册|知识|资料|说明书|指南", text):
        routes.append(_route(MEMORY_DOMAIN_REFERENCE, "reference: howto intent / document keywords"))

    if parsed.intent == "self_knowledge" or re.search(r"你能|你会|你是谁|能力|限制|自我介绍", text):
        routes.append(_route(MEMORY_DOMAIN_SELF, "self: self-knowledge intent / capability keywords"))

    return routes


def routed_db_prefixes(domain_routes: Sequence[DomainRoute]) -> list[str]:
    """汇总各记忆域建议的 DB domain 前缀（重排加分与审计用）。"""
    prefixes: list[str] = []
    for route in domain_routes:
        for prefix in route.db_prefixes:
            if prefix not in prefixes:
                prefixes.append(prefix)
    return prefixes


# ---------------------------------------------------------------------------
# 第 3 步：hybrid_retrieve —— 并行多路召回（FTS / 向量 / 实体关系 / 时间）
# ---------------------------------------------------------------------------

_DOC_COLUMNS = """d.id, d.source_type, d.source_id, d.domain, d.title, d.body,
               d.partition, d.visibility,
               coalesce(v.new_status, d.verification) AS verification,
               d.mutability, d.source_ref, d.confidence,
               d.valid_from, d.valid_to, d.recorded_at, d.updated_at, d.entity_ids"""

_VERIFICATION_JOIN = """LEFT JOIN LATERAL (
            SELECT new_status
            FROM record_verification_events e
            WHERE e.source_type = d.source_type AND e.source_id = d.source_id
            ORDER BY e.occurred_at DESC
            LIMIT 1
        ) v ON true"""

# 与 routes.py 相同的域过滤 SQL（父域覆盖点分子域）。{n} 由调用方 format 为参数号。
_DOMAIN_CONDITION = (
    "(d.domain = ANY($"
    "{n}"
    "::text[]) OR EXISTS ("
    "SELECT 1 FROM unnest($"
    "{n}"
    "::text[]) AS granted(domain_scope) "
    "WHERE left(d.domain, length(granted.domain_scope) + 1) = granted.domain_scope || '.'))"
)


def _resolve_visibility(principal: Principal, scope_type: str = "PRIVATE") -> list[str]:
    """复用 permissions.resolve_read_visibility 的裁决；HTTPException → PermissionDenied。"""
    try:
        return resolve_read_visibility(principal, None, scope_type=scope_type)
    except Exception as exc:  # HTTPException 或其他裁决异常统一降级。
        detail = getattr(exc, "detail", None) or str(exc)
        raise PermissionDenied(f"visibility:{detail}") from exc


def _resolve_anchor_entity_ids(
    scope_type: str, scope_entity_id: Any, entity_ids: Sequence[Any] | None = None
) -> list[Any]:
    """PRIVATE 以 owner 实体锚定；GROUP 只锚定群实体。"""
    try:
        return resolve_retrieval_entity_ids(scope_type, scope_entity_id, entity_ids)
    except Exception as exc:
        detail = getattr(exc, "detail", None) or str(exc)
        raise PermissionDenied(f"scope:{detail}") from exc


def _domains_for_principal(principal: Principal) -> tuple[list[str] | None, str | None]:
    """复用 routes.py 的域裁决：admin/all 不过滤；有域 scope 则查其并集；否则 403 语义。"""
    if "admin:*" in principal.scopes or "data:read:all" in principal.scopes:
        return None, None
    allowed_domains = {
        scope.removeprefix("data:read:domain:")
        for scope in principal.scopes
        if scope.startswith("data:read:domain:")
    }
    if not allowed_domains:
        raise PermissionDenied("read_domain_scope_required")
    return sorted(allowed_domains), None


def _row_to_candidate(row: Any, path: str) -> RetrievalCandidate:
    source_type = row["source_type"]
    source_id = str(row["source_id"])
    return RetrievalCandidate(
        id=str(row["id"]),
        source_type=source_type,
        source_id=source_id,
        domain=row["domain"],
        title=row["title"] or "",
        body=row["body"] or "",
        partition=row["partition"],
        visibility=row["visibility"],
        verification=row["verification"],
        mutability=row["mutability"],
        source_ref=row["source_ref"],
        confidence=float(row["confidence"]) if row["confidence"] is not None else None,
        valid_from=row["valid_from"],
        valid_to=row["valid_to"],
        recorded_at=row["recorded_at"],
        updated_at=row["updated_at"],
        entity_ids=[str(e) for e in (row["entity_ids"] or [])],
        paths=[path],
        # 情景事件镜像（retrieval_documents.LIFE_HISTORY_EVENT）与 timeline_events
        # 原件共享去重键：RRF 融合时合并为一条证据。
        dedup_key=f"timeline:{source_id}" if source_type == "LIFE_HISTORY_EVENT" else None,
    )


def _base_conditions(
    *,
    include_proposed: bool,
) -> tuple[list[str], list[Any]]:
    conditions = [
        "d.visibility = ANY($1::text[])",
        "coalesce(v.new_status, d.verification) NOT IN ('REJECTED','SUPERSEDED')",
    ]
    args: list[Any] = []
    if not include_proposed:
        conditions.append("coalesce(v.new_status, d.verification) <> 'PROPOSED'")
    return conditions, args


def _time_conditions(
    conditions: list[str],
    args: list[Any],
    *,
    time_from: datetime | None,
    time_to: datetime | None,
) -> None:
    """与 routes.py 相同的有效时间过滤语义（valid_from/valid_to 交叠）。"""
    if time_from is not None:
        conditions.append(f"(d.valid_to IS NULL OR d.valid_to >= ${len(args) + 1})")
        args.append(time_from)
    if time_to is not None:
        conditions.append(f"(d.valid_from IS NULL OR d.valid_from <= ${len(args) + 1})")
        args.append(time_to)


async def _fts_path(
    conn: Any,
    parsed: ParsedQuery,
    *,
    allowed_visibility: list[str],
    domains_to_query: list[str] | None,
    anchor_entity_ids: Sequence[Any],
    limit: int,
    include_proposed: bool,
) -> RouteResult:
    """FTS 路：复用 routes.py 的 search_vector + search_vector_zh OR 召回模式。
    查询词用 content_tokens（记忆意图功能词不稀释主题召回）。"""
    conditions: list[str] = ["d.visibility = ANY($1::text[])"]
    # 注意：visibility 列表必须作为单个数组参数（$1），不能 list() 展开。
    args: list[Any] = [allowed_visibility]
    segmented = " ".join(parsed.content_tokens or parsed.tokens)
    seg_or_query = segmented.replace(" ", " | ") if segmented else parsed.raw_text

    conditions.append(
        "(d.search_vector @@ plainto_tsquery('simple', $2)"
        " OR d.search_vector_zh @@ to_tsquery('simple', $3))"
    )
    args.extend([parsed.raw_text, seg_or_query])  # $2, $3

    _base_conds, _ = _base_conditions(include_proposed=include_proposed)
    conditions.extend(_base_conds[1:])  # PROPOSED 排除（$1 已存在）

    next_arg = 4
    if domains_to_query:
        conditions.append(_DOMAIN_CONDITION.format(n=next_arg))
        args.append(domains_to_query)
        next_arg += 1
    if anchor_entity_ids:
        conditions.append(f"d.entity_ids && ${next_arg}::uuid[]")
        args.append(list(anchor_entity_ids))
        next_arg += 1
    _time_conditions(
        conditions, args, time_from=parsed.time_from, time_to=parsed.time_to
    )

    next_arg = len(args) + 1  # 时间过滤可能已推进参数位，重新同步。
    args.append(limit)
    sql = f"""
        SELECT {_DOC_COLUMNS}
        FROM retrieval_documents d
        {_VERIFICATION_JOIN}
        WHERE {' AND '.join(conditions)}
        ORDER BY GREATEST(
                     ts_rank(d.search_vector, plainto_tsquery('simple', $2)),
                     ts_rank(d.search_vector_zh, to_tsquery('simple', $3))
                 ) DESC,
                 d.updated_at DESC
        LIMIT ${next_arg}
    """
    rows = await conn.fetch(sql, *args)
    return RouteResult("fts", "ok", None, [_row_to_candidate(row, "fts") for row in rows])


_EMBEDDING_COLUMN_CACHE: dict[str, bool] = {}


async def _retrieval_has_embedding_column(conn: Any) -> bool:
    """探测 retrieval_documents.embedding 列是否存在（pgvector 路的前置条件）。"""
    cached = _EMBEDDING_COLUMN_CACHE.get("retrieval_documents.embedding")
    if cached is not None:
        return cached
    exists = bool(
        await conn.fetchval(
            """
            SELECT EXISTS (
                SELECT 1 FROM information_schema.columns
                WHERE table_name = 'retrieval_documents' AND column_name = 'embedding'
            )
            """
        )
    )
    _EMBEDDING_COLUMN_CACHE["retrieval_documents.embedding"] = exists
    return exists


def _encode_query_vector(text: str) -> list[float] | None:
    """查询侧向量：仅当本地语义模型可用时生成；否则返回 None（向量路降级）。"""
    try:
        from amo_data.local_semantic import get_local_semantic_encoder

        encoder = get_local_semantic_encoder()
        return encoder.encode([text])[0]
    except Exception:
        return None


async def _vector_path(
    conn: Any,
    parsed: ParsedQuery,
    *,
    allowed_visibility: list[str],
    anchor_entity_ids: Sequence[Any] = (),
    domains_to_query: list[str] | None = None,
    limit: int,
    include_proposed: bool,
) -> RouteResult:
    """向量路（可降级）：无 embedding 列或无本地编码模型时 skip 并记录原因，
    不硬依赖不存在的列。"""
    if not await _retrieval_has_embedding_column(conn):
        return RouteResult("vector", "skipped", "embedding_column_absent", [])
    query_vector = _encode_query_vector(parsed.raw_text)
    if query_vector is None:
        return RouteResult("vector", "skipped", "query_embedding_unavailable", [])

    conditions = [
        "d.visibility = ANY($1::text[])",
        "coalesce(v.new_status, d.verification) NOT IN ('REJECTED','SUPERSEDED')",
        "d.embedding IS NOT NULL",
    ]
    if not include_proposed:
        conditions.append("coalesce(v.new_status, d.verification) <> 'PROPOSED'")
    args: list[Any] = [allowed_visibility, query_vector]
    if domains_to_query:
        conditions.append(_DOMAIN_CONDITION.format(n=len(args) + 1))
        args.append(domains_to_query)
    if anchor_entity_ids:
        conditions.append(f"d.entity_ids && ${len(args) + 1}::uuid[]")
        args.append(list(anchor_entity_ids))
    args.append(limit)
    sql = f"""
        SELECT {_DOC_COLUMNS}
        FROM retrieval_documents d
        {_VERIFICATION_JOIN}
        WHERE {' AND '.join(conditions)}
        ORDER BY d.embedding <=> $2::vector
        LIMIT ${len(args)}
    """
    rows = await conn.fetch(sql, *args)
    return RouteResult("vector", "ok", None, [_row_to_candidate(row, "vector") for row in rows])


async def _entity_path(
    conn: Any,
    parsed: ParsedQuery,
    *,
    allowed_visibility: list[str],
    anchor_entity_ids: Sequence[Any] = (),
    domains_to_query: list[str] | None = None,
    limit: int,
    include_proposed: bool,
) -> RouteResult:
    """实体关系路；有主体或域限制时跳过未实现完整过滤的实体发现路径。"""
    if anchor_entity_ids or domains_to_query is not None:
        return RouteResult("entity", "skipped", "entity_path_requires_scoped_entity_resolution", [])
    names = [name for name in (parsed.entities or ()) if name]
    if not names:
        return RouteResult("entity", "skipped", "no_entities_in_query", [])

    entity_rows = await conn.fetch(
        """
        SELECT id, entity_type, canonical_name, aliases, visibility, verification, confidence
        FROM entities
        WHERE (canonical_name = ANY($1::text[]) OR aliases && $1::text[]
               OR EXISTS (SELECT 1 FROM unnest($1::text[]) AS q(name)
                          WHERE similarity(canonical_name, q.name) >= 0.3))
          AND visibility = ANY($2::text[])
          AND verification NOT IN ('REJECTED','SUPERSEDED')
        LIMIT 50
        """,
        names,
        allowed_visibility,
    )
    if not entity_rows:
        return RouteResult("entity", "ok", "no_entity_match", [])
    entity_ids = [row["id"] for row in entity_rows]
    # 实体本身也是一种证据（L2 语义记忆）：「X 是谁/别名/类型」直接可答。
    entity_candidates = [
        RetrievalCandidate(
            id=f"entity:{row['id']}",
            source_type="ENTITY",
            source_id=str(row["id"]),
            domain="entities",
            title=str(row["canonical_name"] or ""),
            body="%s（%s）；别名：%s" % (
                row["canonical_name"],
                row["entity_type"],
                "、".join(row["aliases"] or []) or "无",
            ),
            visibility=row["visibility"],
            verification=row["verification"],
            confidence=float(row["confidence"]) if row["confidence"] is not None else None,
            paths=["entity"],
        )
        for row in entity_rows
    ]

    candidates: list[RetrievalCandidate] = []
    conditions: list[str] = [
        "d.visibility = ANY($1::text[])",
        "coalesce(v.new_status, d.verification) NOT IN ('REJECTED','SUPERSEDED')",
        "d.entity_ids && $2::uuid[]",
    ]
    args: list[Any] = [allowed_visibility, entity_ids]
    _base_conds, _ = _base_conditions(include_proposed=include_proposed)
    conditions.extend(_base_conds[1:])
    args.append(limit)
    doc_sql = f"""
        SELECT {_DOC_COLUMNS}
        FROM retrieval_documents d
        {_VERIFICATION_JOIN}
        WHERE {' AND '.join(conditions)}
        ORDER BY d.updated_at DESC
        LIMIT ${len(args)}
    """
    doc_rows = await conn.fetch(doc_sql, *args)
    candidates.extend(_row_to_candidate(row, "entity") for row in doc_rows)
    candidates.extend(entity_candidates)

    rel_rows = await conn.fetch(
        """
        SELECT r.id, r.relation_type, r.visibility, r.verification,
               r.valid_from, r.valid_to, r.recorded_at, r.attributes,
               f.canonical_name AS from_name, t.canonical_name AS to_name
        FROM relationships r
        JOIN entities f ON f.id = r.from_entity_id
        JOIN entities t ON t.id = r.to_entity_id
        WHERE (r.from_entity_id = ANY($1::uuid[]) OR r.to_entity_id = ANY($1::uuid[]))
          AND r.status = 'ACTIVE'
          AND r.visibility = ANY($2::text[])
        ORDER BY r.recorded_at DESC
        LIMIT $3
        """,
        entity_ids,
        allowed_visibility,
        limit,
    )
    for row in rel_rows:
        title = f"{row['from_name']} {row['relation_type']} {row['to_name']}"
        candidates.append(
            RetrievalCandidate(
                id=str(row["id"]),
                source_type="RELATIONSHIP",
                source_id=str(row["id"]),
                domain="entities",
                title=title,
                body=title,
                partition="GROWTH",
                visibility=row["visibility"],
                verification=row["verification"],
                confidence=None,
                valid_from=row["valid_from"],
                valid_to=row["valid_to"],
                recorded_at=row["recorded_at"],
                updated_at=row["recorded_at"],
                paths=["entity"],
            )
        )
    return RouteResult("entity", "ok", None, candidates[:limit])


async def _time_path(
    conn: Any,
    parsed: ParsedQuery,
    *,
    allowed_visibility: list[str],
    anchor_entity_ids: Sequence[Any] = (),
    domains_to_query: list[str] | None = None,
    limit: int,
    include_proposed: bool,
) -> RouteResult:
    """时间路：时间窗 + 词面弱匹配；owner/group 与域范围均须匹配。"""
    if parsed.time_from is None or parsed.time_to is None:
        return RouteResult("time", "skipped", "no_time_expression", [])

    tokens = (parsed.content_tokens or parsed.tokens)[:6]
    like_clauses = " OR ".join(
        f"(d.title ILIKE ${i + 2} OR d.body ILIKE ${i + 2})" for i in range(len(tokens))
    )
    conditions = [
        "d.visibility = ANY($1::text[])",
        "coalesce(v.new_status, d.verification) NOT IN ('REJECTED','SUPERSEDED')",
    ]
    if not include_proposed:
        conditions.append("coalesce(v.new_status, d.verification) <> 'PROPOSED'")
    if like_clauses:
        conditions.append(f"({like_clauses})")

    args: list[Any] = [allowed_visibility]
    args.extend(f"%{token}%" for token in tokens)
    if domains_to_query:
        conditions.append(_DOMAIN_CONDITION.format(n=len(args) + 1))
        args.append(domains_to_query)
    if anchor_entity_ids:
        conditions.append(f"d.entity_ids && ${len(args) + 1}::uuid[]")
        args.append(list(anchor_entity_ids))

    time_to_arg = len(args) + 1
    args.append(parsed.time_to)
    time_from_arg = len(args) + 1
    args.append(parsed.time_from)
    midpoint_arg = len(args) + 1
    args.append(parsed.time_from + (parsed.time_to - parsed.time_from) / 2)
    limit_arg = len(args) + 1
    args.append(limit)
    conditions.extend([
        f"(d.valid_from IS NULL OR d.valid_from <= ${time_to_arg})",
        f"(d.valid_to IS NULL OR d.valid_to >= ${time_from_arg})",
    ])
    sql = f"""
        SELECT {_DOC_COLUMNS}
        FROM retrieval_documents d
        {_VERIFICATION_JOIN}
        WHERE {' AND '.join(conditions)}
        ORDER BY abs(extract(epoch FROM (
                     coalesce(d.valid_from, d.recorded_at) - ${midpoint_arg}::timestamptz))) ASC,
                 d.updated_at DESC
        LIMIT ${limit_arg}
    """
    rows = await conn.fetch(sql, *args)
    return RouteResult("time", "ok", None, [_row_to_candidate(row, "time") for row in rows])


async def _timeline_path(
    conn: Any,
    parsed: ParsedQuery,
    *,
    allowed_visibility: list[str],
    anchor_entity_ids: Sequence[Any] = (),
    domains_to_query: list[str] | None = None,
    limit: int,
    include_proposed: bool,
) -> RouteResult:
    """情景时间线；owner/group 与域范围均须匹配。"""
    tokens = (parsed.content_tokens or parsed.tokens)[:6]
    if not tokens:
        return RouteResult("timeline", "skipped", "no_tokens", [])

    like_clauses = " OR ".join(
        f"(t.title ILIKE ${i + 2} OR t.narrative ILIKE ${i + 2})" for i in range(len(tokens))
    )
    conditions = [
        "t.visibility = ANY($1::text[])",
        "t.verification NOT IN ('REJECTED','SUPERSEDED')",
        f"({like_clauses})",
    ]
    args: list[Any] = [allowed_visibility]
    args.extend(f"%{token}%" for token in tokens)
    if domains_to_query:
        conditions.append(_DOMAIN_CONDITION.format(n=len(args) + 1).replace("d.domain", "t.domain"))
        args.append(domains_to_query)
    if anchor_entity_ids:
        conditions.append(f"t.participants && ${len(args) + 1}::uuid[]")
        args.append(list(anchor_entity_ids))
    next_arg = len(args) + 1
    if parsed.time_from is not None:
        conditions.append(f"(t.end_at IS NULL OR t.end_at >= ${next_arg})")
        args.append(parsed.time_from)
        next_arg += 1
    if parsed.time_to is not None:
        conditions.append(f"(t.start_at IS NULL OR t.start_at <= ${next_arg})")
        args.append(parsed.time_to)
        next_arg += 1
    if not include_proposed:
        conditions.append("t.verification <> 'PROPOSED'")

    if parsed.time_from is not None and parsed.time_to is not None:
        args.append(parsed.time_from + (parsed.time_to - parsed.time_from) / 2)
        order_by = (
            f"abs(extract(epoch FROM (coalesce(t.start_at, t.recorded_at) - ${next_arg}::timestamptz))) ASC, "
            "t.recorded_at DESC"
        )
        next_arg += 1
    else:
        order_by = "t.recorded_at DESC"
    args.append(limit)
    sql = f"""
        SELECT t.id, t.title, t.narrative, t.domain, t.visibility, t.verification,
               t.confidence, t.start_at, t.end_at, t.time_label, t."precision",
               t.clarity, t.source_ref, t.recorded_at, t.participants, t.partition
        FROM timeline_events t
        WHERE {' AND '.join(conditions)}
        ORDER BY {order_by}
        LIMIT ${next_arg}
    """
    rows = await conn.fetch(sql, *args)
    candidates = []
    for row in rows:
        candidates.append(
            RetrievalCandidate(
                id=str(row["id"]),
                source_type="TIMELINE_EVENT",
                source_id=str(row["id"]),
                domain=row["domain"],
                title=row["title"] or "",
                body=row["narrative"] or row["title"] or "",
                partition=row["partition"],
                visibility=row["visibility"],
                verification=row["verification"],
                confidence=float(row["confidence"]) if row["confidence"] is not None else None,
                valid_from=row["start_at"],
                valid_to=row["end_at"],
                recorded_at=row["recorded_at"],
                updated_at=row["recorded_at"],
                entity_ids=[str(p) for p in (row["participants"] or [])],
                paths=["timeline"],
                dedup_key=f"timeline:{row['id']}",
                time_label=row["time_label"],
                temporal_precision=row["precision"],
            )
        )
    return RouteResult("timeline", "ok", None, candidates)


async def hybrid_retrieve(
    parsed: ParsedQuery,
    principal: Principal,
    *,
    limit: int = 20,
    include_proposed: bool = False,
    scope_type: str = "PRIVATE",
    scope_entity_id: Any = None,
    entity_ids: Sequence[Any] | None = None,
    conn: Any = None,
) -> HybridResult:
    """§2.5 第 3 步：并行多路召回。任一路失败/降级不影响其他路（error/skipped 记录在案）。

    ``conn`` 可注入（测试/复用连接）；缺省从 ``database`` 连接池按路取连接并行执行。
    """
    allowed_visibility = _resolve_visibility(principal, scope_type)
    anchor_entity_ids = _resolve_anchor_entity_ids(scope_type, scope_entity_id, entity_ids)
    domains_to_query, domain_scope_error = _domains_for_principal(principal)

    # 注入单连接（如 /v1/memory/retrieve 路由复用同一连接）时，asyncpg 不允许
    # 并发查询（InterfaceError: another operation is in progress）——用锁串行化；
    # conn=None 时每路各自从连接池取连接，保持真并行。
    conn_lock = asyncio.Lock()

    async def _guarded(name: str, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> RouteResult:
        started = time.monotonic()
        try:
            if conn is not None:
                async with conn_lock:
                    result = await fn(conn, *args, **kwargs)
            else:
                async with database.connection() as fresh_conn:
                    result = await fn(fresh_conn, *args, **kwargs)
        except Exception as exc:  # 单路失败降级为 error，不拖垮整体召回。
            return RouteResult(
                name, "error", f"{type(exc).__name__}: {exc}", [],
                latency_ms=round((time.monotonic() - started) * 1000, 2),
            )
        result.latency_ms = round((time.monotonic() - started) * 1000, 2)
        return result

    routes = await asyncio.gather(
        _guarded(
            "fts", _fts_path, parsed,
            allowed_visibility=allowed_visibility,
            domains_to_query=domains_to_query,
            anchor_entity_ids=anchor_entity_ids,
            limit=limit,
            include_proposed=include_proposed,
        ),
        _guarded(
            "vector", _vector_path, parsed,
            allowed_visibility=allowed_visibility,
            anchor_entity_ids=anchor_entity_ids,
            domains_to_query=domains_to_query,
            limit=limit,
            include_proposed=include_proposed,
        ),
        _guarded(
            "entity", _entity_path, parsed,
            allowed_visibility=allowed_visibility,
            anchor_entity_ids=anchor_entity_ids,
            domains_to_query=domains_to_query,
            limit=limit,
            include_proposed=include_proposed,
        ),
        _guarded(
            "time", _time_path, parsed,
            allowed_visibility=allowed_visibility,
            anchor_entity_ids=anchor_entity_ids,
            domains_to_query=domains_to_query,
            limit=limit,
            include_proposed=include_proposed,
        ),
        _guarded(
            "timeline", _timeline_path, parsed,
            allowed_visibility=allowed_visibility,
            anchor_entity_ids=anchor_entity_ids,
            domains_to_query=domains_to_query,
            limit=limit,
            include_proposed=include_proposed,
        ),
    )
    return HybridResult(
        routes=list(routes),
        allowed_visibility=allowed_visibility,
        anchor_entity_ids=list(anchor_entity_ids),
        domains_to_query=domains_to_query,
        domain_scope_error=domain_scope_error,
    )


# ---------------------------------------------------------------------------
# 第 4 步：rrf_fuse —— 多路融合、去重、冲突检测
# ---------------------------------------------------------------------------


def _candidate_group_key(candidate: RetrievalCandidate) -> str:
    """RRF 融合分组键：dedup_key（跨源同一事件）优先，否则按候选 id。"""
    return candidate.dedup_key or f"id:{candidate.id}"


def _merge_candidate_fields(base: RetrievalCandidate, incoming: RetrievalCandidate) -> None:
    """同键候选合并：用后到者回填代表候选的空字段（如 timeline 的时间精度）。"""
    for field_name in (
        "valid_from", "valid_to", "confidence", "recorded_at", "updated_at",
        "time_label", "temporal_precision", "source_ref", "conflict_group", "mutability",
    ):
        if getattr(base, field_name, None) is None and getattr(incoming, field_name, None) is not None:
            setattr(base, field_name, getattr(incoming, field_name))
    for entity_id in incoming.entity_ids:
        if entity_id not in base.entity_ids:
            base.entity_ids.append(entity_id)


def rrf_fuse(
    rankings: Sequence[Any],
    *,
    k: int = RRF_K,
) -> list[FusedItem]:
    """Reciprocal Rank Fusion：score(d) = Σ_paths 1/(k + rank)。

    同 id 去重；同 ``dedup_key`` 的不同来源候选（如 retrieval_documents 镜像与
    timeline_events 原件）合并为一条——多路命中共用一个 RRF 分数（一致性加分），
    证据包不出现近重复。按分数降序、最优名次、分组键确定性排序。

    ``rankings`` 的每一项可以是 ``(path_name, candidates)`` 元组，或带
    ``.path``/``.items`` 属性的对象（如 RouteResult）。
    """
    group_scores: dict[str, float] = {}
    group_ranks: dict[str, dict[str, int]] = {}
    group_best_rank: dict[str, int] = {}
    representatives: dict[str, RetrievalCandidate] = {}

    for position, entry in enumerate(rankings):
        if isinstance(entry, tuple):
            path, items = entry
        else:
            path = getattr(entry, "path", None) or f"path_{position}"
            items = list(getattr(entry, "items", entry))
        for rank, candidate in enumerate(items, start=1):
            key = _candidate_group_key(candidate)
            group_scores[key] = group_scores.get(key, 0.0) + 1.0 / (k + rank)
            path_ranks = group_ranks.setdefault(key, {})
            path_name = str(path)
            if path_name not in path_ranks or rank < path_ranks[path_name]:
                path_ranks[path_name] = rank
            group_best_rank[key] = min(group_best_rank.get(key, rank), rank)
            representative = representatives.get(key)
            if representative is None:
                representatives[key] = candidate
            else:
                _merge_candidate_fields(representative, candidate)
                for extra_path in candidate.paths:
                    if extra_path not in representative.paths:
                        representative.paths.append(extra_path)

    fused = [
        FusedItem(
            candidate=representatives[key],
            rrf_score=group_scores[key],
            ranks=group_ranks[key],
        )
        for key in group_scores
    ]
    fused.sort(
        key=lambda item: (
            -item.rrf_score,
            group_best_rank[_candidate_group_key(item.candidate)],
            _candidate_group_key(item.candidate),
        )
    )
    return fused


def detect_conflicts(fused: Sequence[FusedItem]) -> list[ConflictReport]:
    """冲突检测（§2.5 第 5 步）：

    1. 显式 conflict_group 相同的多条 → 同组冲突；
    2. 同 domain+title 但正文不同 → 表述分歧；
    3. 共享实体但可信状态对立（CONFIRMED vs DISPUTED/REJECTED）→ 信任冲突。
    """
    reports: list[ConflictReport] = []

    groups: dict[str, list[str]] = {}
    title_bodies: dict[tuple[str, str], list[tuple[str, str]]] = {}
    entity_verifications: dict[str, list[tuple[str, str]]] = {}
    for item in fused:
        candidate = item.candidate
        if candidate.conflict_group:
            groups.setdefault(candidate.conflict_group, []).append(candidate.id)
        title_key = (candidate.domain, (candidate.title or "").strip().lower())
        title_bodies.setdefault(title_key, []).append((candidate.id, candidate.body))
        for entity_id in candidate.entity_ids:
            entity_verifications.setdefault(entity_id, []).append(
                (candidate.id, candidate.verification)
            )

    for group, ids in groups.items():
        if len(ids) > 1:
            reports.append(ConflictReport(item_ids=sorted(ids), reason="conflict_group"))

    for (_domain, _title), entries in title_bodies.items():
        bodies = {body for (_id, body) in entries}
        if len(entries) > 1 and len(bodies) > 1:
            reports.append(
                ConflictReport(item_ids=sorted(id_ for id_, _body in entries), reason="divergent_bodies_same_title")
            )

    for _entity_id, entries in entity_verifications.items():
        verifications = {verification for (_id, verification) in entries}
        confirmed = verifications & {"CONFIRMED_BY_USER", "CONFIRMED_BY_ADMIN"}
        disputed = verifications & {"DISPUTED", "REJECTED"}
        if confirmed and disputed:
            reports.append(
                ConflictReport(item_ids=sorted(id_ for id_, _v in entries), reason="trust_conflict_on_shared_entity")
            )

    return reports


# ---------------------------------------------------------------------------
# 第 5 步：rerank —— 相关性/可信度/时效性/权限重排
# ---------------------------------------------------------------------------


def _overlaps(
    valid_from: datetime | None,
    valid_to: datetime | None,
    window_from: datetime,
    window_to: datetime,
) -> bool:
    """证据有效期与问题时间窗是否交叠（无任何有效期信息时不算交叠）。"""
    if valid_from is None and valid_to is None:
        return False
    start = valid_from if valid_from is not None else datetime.min.replace(tzinfo=timezone.utc)
    end = valid_to if valid_to is not None else datetime.max.replace(tzinfo=timezone.utc)
    return start <= window_to and end >= window_from


def _freshness(
    candidate: RetrievalCandidate,
    *,
    now: datetime,
    intent: str,
    window: tuple[datetime, datetime] | None,
) -> float:
    """时效性得分：问题时间窗重叠 → 高分；当前状态问题遇过期 → 0；
    其余按 valid_from 线性衰减（两年归零），无时间信息给中性分。"""
    if window is not None and _overlaps(candidate.valid_from, candidate.valid_to, *window):
        return TEMPORAL_MATCH_FRESHNESS
    expired = candidate.valid_to is not None and candidate.valid_to < now
    if expired and intent in CURRENT_INTENTS:
        return 0.0
    anchor = candidate.valid_from or candidate.valid_to
    if anchor is None:
        return 0.5
    anchor = _ensure_aware(anchor)
    days = (now - anchor).total_seconds() / 86400.0
    if days < 0:  # 尚未到有效期的未来证据：中性。
        return 0.5
    return max(0.0, 1.0 - days / FRESHNESS_DECAY_DAYS)


def _candidate_token_set(candidate: RetrievalCandidate) -> set[str]:
    """互证/覆盖计算用的 distinctive-token 集合：CJK ≥2 字（滑窗二元）＋拉丁词。"""
    text = (candidate.title or "") + " " + (candidate.body or "")
    tokens: set[str] = set()
    for run in re.findall(r"[\u4e00-\u9fff]{2,}", text):
        if len(run) <= 3:
            tokens.add(run)
        else:
            tokens.update(run[i : i + 2] for i in range(len(run) - 1))
    tokens.update(word.lower() for word in _LATIN_WORD_RE.findall(text) if len(word) >= 2)
    return tokens


def _domains_related(domain_a: str, domain_b: str) -> bool:
    return domain_a == domain_b or domain_a.startswith(domain_b + ".") or domain_b.startswith(domain_a + ".")


def compute_corroboration(
    fused: Sequence[FusedItem],
    *,
    min_overlap: float = CORROBORATION_MIN_OVERLAP,
    cap: int = CORROBORATION_CAP,
) -> dict[str, int]:
    """互证计数：每条候选有多少条**独立来源**且能互证的证据（同域族、
    distinctive-token 包含度 ≥ min_overlap、source_id 不同、非无效状态）。
    用于 abstain 精准化：孤证弱证据仍拒答，多源互证的弱证据可作答。"""
    token_sets = {item.candidate.id: _candidate_token_set(item.candidate) for item in fused}
    result: dict[str, int] = {}
    for item in fused:
        candidate = item.candidate
        tokens_a = token_sets.get(candidate.id) or set()
        if not tokens_a:
            result[candidate.id] = 0
            continue
        supporting_sources: set[str] = set()
        for other in fused:
            other_candidate = other.candidate
            if other_candidate.id == candidate.id:
                continue
            if other_candidate.source_id == candidate.source_id:
                continue
            if other_candidate.verification in INVALID_STATUSES:
                continue
            if not _domains_related(candidate.domain, other_candidate.domain):
                continue
            tokens_b = token_sets.get(other_candidate.id) or set()
            if not tokens_b:
                continue
            overlap = len(tokens_a & tokens_b) / min(len(tokens_a), len(tokens_b))
            if overlap >= min_overlap:
                supporting_sources.add(other_candidate.source_id)
        result[candidate.id] = min(len(supporting_sources), cap)
    return result


def _query_coverage(candidate: RetrievalCandidate, query_tokens: Sequence[str]) -> float:
    """查询词覆盖率：问题 distinctive-token 中出现在证据标题/正文里的比例。"""
    if not query_tokens:
        return 0.0
    distinctive = [str(t) for t in query_tokens if len(str(t).strip()) >= 2]
    if not distinctive:
        return 0.0
    text = (candidate.title or "") + (candidate.body or "")
    hits = sum(1 for token in distinctive if token in text)
    return hits / len(distinctive)


def _top_evidence_relevant(ranked: RankedItem, query_tokens: Sequence[str], min_overlap: float) -> bool:
    """宽松模式相关性闸门：top 证据须 FTS 命中或与问题词面重叠达阈值。"""
    if "fts" in ranked.ranks:
        return True
    distinctive = [str(t) for t in query_tokens if len(str(t).strip()) >= 2]
    if not distinctive:
        return True  # 无 distinctive 查询词时不做词面闸门。
    text = (ranked.candidate.title or "") + (ranked.candidate.body or "")
    hits = sum(1 for token in distinctive if token in text)
    return hits / len(distinctive) >= min_overlap


def rerank(
    fused: Sequence[FusedItem],
    *,
    allowed_visibility: Sequence[str],
    now: datetime | None = None,
    intent: str = "general",
    window: tuple[datetime, datetime] | None = None,
    routed_prefixes: Sequence[str] = (),
    query_tokens: Sequence[str] = (),
    corroboration: dict[str, int] | None = None,
) -> RerankResult:
    """§2.5 第 5 步：按相关性/可信度/时效性/权限重排。

    权限硬过滤（allowed_visibility 之外 → permission_filtered，对应 §7
    "权限越权召回 = 0"）；REJECTED/SUPERSEDED → invalid_filtered。
    """
    now = _ensure_aware(now) if now is not None else _utcnow()
    allowed = set(allowed_visibility or ())
    corroboration = corroboration or {}
    items: list[RankedItem] = []
    permission_filtered: list[RetrievalCandidate] = []
    invalid_filtered: list[RetrievalCandidate] = []

    max_rrf = max((item.rrf_score for item in fused), default=0.0)
    for item in fused:
        candidate = item.candidate
        if candidate.verification in INVALID_STATUSES:
            invalid_filtered.append(candidate)
            continue
        if allowed and candidate.visibility not in allowed:
            permission_filtered.append(candidate)
            continue
        trust = TRUST_BY_VERIFICATION.get(candidate.verification, 0.3)
        freshness = _freshness(candidate, now=now, intent=intent, window=window)
        confidence_score = candidate.confidence if candidate.confidence is not None else 0.5
        norm_rrf = item.rrf_score / max_rrf if max_rrf > 0 else 0.0
        domain_match = 1.0 if any(
            domain_scope_covers(prefix, candidate.domain) for prefix in routed_prefixes
        ) else 0.0
        query_coverage = _query_coverage(candidate, query_tokens)
        multipath = min(1.0, len(set(candidate.paths)) / 2.0)
        score = (
            W_RRF * norm_rrf
            + W_TRUST * trust
            + W_FRESHNESS * freshness
            + W_CONFIDENCE * confidence_score
            + W_DOMAIN * domain_match
            + W_QUERY_COVERAGE * query_coverage
            + W_MULTIPATH * multipath
        )
        expired = candidate.valid_to is not None and _ensure_aware(candidate.valid_to) < now
        items.append(
            RankedItem(
                candidate=candidate,
                rrf_score=item.rrf_score,
                norm_rrf=norm_rrf,
                trust=trust,
                freshness=freshness,
                confidence_score=confidence_score,
                domain_match=domain_match,
                score=score,
                expired=expired,
                ranks=item.ranks,
                query_coverage=query_coverage,
                corroboration=int(corroboration.get(candidate.id, 0)),
                multipath=multipath,
            )
        )

    items.sort(
        key=lambda ranked: (
            -ranked.score,
            -(
                _ensure_aware(ranked.candidate.updated_at).timestamp()
                if ranked.candidate.updated_at is not None
                else 0.0
            ),
            ranked.candidate.id,
        )
    )
    return RerankResult(
        items=items,
        permission_filtered=permission_filtered,
        invalid_filtered=invalid_filtered,
    )


# ---------------------------------------------------------------------------
# 第 6 步：build_evidence_pack —— 带来源证据包 + token budget 截断
# ---------------------------------------------------------------------------


def build_evidence_pack(
    ranked_items: Sequence[RankedItem],
    *,
    token_budget: int,
    request_id: str,
    conflicts: Sequence[ConflictReport] = (),
    path_stats: Sequence[dict[str, Any]] = (),
    routed_prefixes: Sequence[str] = (),
) -> EvidencePack:
    """§2.5 第 6 步：组装带来源的证据包。每条含 source_uri/provenance/
    epistemic_status（§4 防胡编：无来源不进包）；按 token budget 截断，
    放不下的条目丢弃并计数，绝不凭空补齐。另附质量信号：互证计数、查询
    词覆盖率、冲突伙伴、路由域覆盖。"""
    # 冲突伙伴映射：每条证据标出与其冲突的其它证据 id（证据包完整性）。
    conflict_partners: dict[str, list[str]] = {}
    for report in conflicts:
        for item_id in report.item_ids:
            partners = [other for other in report.item_ids if other != item_id]
            if partners:
                conflict_partners.setdefault(item_id, []).extend(partners)

    records: list[EvidenceRecord] = []
    tokens_used = 0
    truncated_count = 0

    for rank, ranked in enumerate(ranked_items, start=1):
        candidate = ranked.candidate
        title_tokens = estimate_tokens(candidate.title)
        body_tokens = estimate_tokens(candidate.body)
        record_overhead = _EVIDENCE_RECORD_OVERHEAD_TOKENS
        item_tokens = title_tokens + body_tokens + record_overhead

        if tokens_used + item_tokens <= token_budget:
            body = candidate.body
            truncated = False
            used = item_tokens
        else:
            remaining = token_budget - tokens_used - title_tokens - record_overhead
            if remaining < 8:  # 剩余预算不足以放一条有意义的内容。
                break
            body = candidate.body[: max(0, remaining)]
            truncated = True
            used = title_tokens + estimate_tokens(body) + record_overhead
            truncated_count += 1

        source_uri = candidate.source_ref or f"amo-data://{candidate.source_type}/{candidate.source_id}"
        records.append(
            EvidenceRecord(
                rank=rank,
                id=candidate.id,
                source_uri=source_uri,
                title=candidate.title,
                body=body,
                domain=candidate.domain,
                visibility=candidate.visibility,
                verification=candidate.verification,
                epistemic_status=EPISTEMIC_BY_VERIFICATION.get(
                    candidate.verification, "UNVERIFIED"
                ),
                confidence=candidate.confidence,
                valid_from=candidate.valid_from,
                valid_to=candidate.valid_to,
                recorded_at=candidate.recorded_at,
                updated_at=candidate.updated_at,
                retrieval_paths=sorted(set(candidate.paths)),
                provenance={
                    "source_type": candidate.source_type,
                    "source_id": candidate.source_id,
                    "source_ref": candidate.source_ref,
                    "recorded_at": candidate.recorded_at.isoformat()
                    if candidate.recorded_at is not None
                    else None,
                    "updated_at": candidate.updated_at.isoformat()
                    if candidate.updated_at is not None
                    else None,
                    "retrieval_paths": sorted(set(candidate.paths)),
                    "rrf_score": round(ranked.rrf_score, 6),
                    "rank": rank,
                },
                scores={
                    "total": round(ranked.score, 6),
                    "rrf_norm": round(ranked.norm_rrf, 6),
                    "trust": round(ranked.trust, 6),
                    "freshness": round(ranked.freshness, 6),
                    "confidence": round(ranked.confidence_score, 6),
                    "domain_match": round(ranked.domain_match, 6),
                    "query_coverage": round(ranked.query_coverage, 6),
                    "multipath": round(ranked.multipath, 6),
                },
                truncated_body=truncated,
                corroboration=int(ranked.corroboration),
                query_coverage=round(ranked.query_coverage, 4),
                conflict_with=sorted(set(conflict_partners.get(candidate.id, []))),
                lifecycle_state=lifecycle_state_for(
                    candidate.verification, expired=ranked.expired
                ),
            )
        )
        tokens_used += used

    # 路由域覆盖：路由到的记忆域中实际有几条证据（召回质量信号）。
    domain_coverage: dict[str, int] = {}
    if routed_prefixes:
        for prefix in routed_prefixes:
            domain_coverage[prefix] = sum(
                1 for record in records if domain_scope_covers(prefix, record.domain)
            )

    return EvidencePack(
        request_id=request_id,
        items=records,
        count=len(records),
        token_budget=token_budget,
        tokens_used=tokens_used,
        truncated_count=truncated_count,
        dropped_count=len(ranked_items) - len(records),
        conflicts=list(conflicts),
        path_stats=list(path_stats),
        domain_coverage=domain_coverage,
        corroborated_items=sum(1 for record in records if record.corroboration >= 1),
    )


# ---------------------------------------------------------------------------
# 第 7 步：should_abstain —— 证据不足明确拒答，不允许凭空补齐
# ---------------------------------------------------------------------------


def should_abstain(
    ranked_items: Sequence[RankedItem],
    *,
    intent: str = "general",
    strict_mode: bool = False,
    lightweight_mode: bool = False,
    now: datetime | None = None,
    min_strict_score: float = MIN_STRICT_SCORE,
    min_relaxed_score: float = MIN_RELAXED_SCORE,
    accepted_statuses: frozenset[str] = TRUST_ACCEPTED_STATUSES,
    min_strict_count: int = MIN_STRICT_COUNT,
    query_tokens: Sequence[str] = (),
    min_relevance_overlap: float = RELAXED_MIN_RELEVANCE_OVERLAP,
) -> AbstainDecision:
    """§2.5 第 7 步 + §7 "无证据问题正确拒答率 ≥ 0.95"。

    - 无证据 → abstain(no_evidence)（闲聊轻量模式例外：基本寒暄不依赖记忆）；
    - 全部证据 DISPUTED → abstain(all_evidence_disputed)：有争议不站队；
    - 严格模式（历史事实/指代）：≥ min_strict_count 条"足够可信"（CONFIRMED/
      OBSERVED）且得分达标的证据；或 **互证弱证据**：≥2 条独立来源、互证、
      高置信的弱证据（孤证弱证据仍拒答）；
    - 当前状态问题全部证据过期 → abstain(all_evidence_expired)；
    - 宽松模式：top 得分 < min_relaxed_score → abstain(insufficient_relevance)；
      且 top 证据须与问题词面相关（FTS 命中或 token 重叠），防止时间/实体路
      弱命中"装相关"作答。
    """
    now = _ensure_aware(now) if now is not None else _utcnow()

    if not ranked_items:
        if lightweight_mode and intent != "historical_fact":
            return AbstainDecision(False, None, "lightweight mode: no memory evidence required", 0)
        return AbstainDecision(True, ABSTAIN_NO_EVIDENCE, "no evidence candidates survived retrieval", 0)

    if lightweight_mode:
        return AbstainDecision(False, None, "lightweight mode", len(ranked_items))

    live = [ranked for ranked in ranked_items if not ranked.expired]
    if not live:
        if intent in CURRENT_INTENTS:
            return AbstainDecision(
                True, ABSTAIN_ALL_EXPIRED, "all evidence expired for a current-status question", 0
            )
        # 历史事实问题的过期证据恰恰是答案本身，继续评估。
        live = list(ranked_items)

    # 精准拒答：全部有效证据处于争议状态时不作答（该拒必拒）。
    if all(ranked.candidate.verification == "DISPUTED" for ranked in live):
        return AbstainDecision(
            True, ABSTAIN_ALL_DISPUTED, "all evidence is disputed; refuse rather than take sides", 0
        )

    trusted = [ranked for ranked in live if ranked.candidate.verification in accepted_statuses]

    if strict_mode:
        qualifying = [ranked for ranked in trusted if ranked.score >= min_strict_score]
        if not qualifying:
            # 互证弱证据通道：独立来源互相印证、置信度足够的弱证据可作严格模式
            # 证据——避免语料以 UNCONFIRMED 为主时历史问题几乎全部拒答。
            corroborated = [
                ranked for ranked in live
                if ranked.candidate.verification not in INVALID_STATUSES
                and ranked.candidate.verification != "DISPUTED"
                and ranked.corroboration >= 1
                and ranked.score >= min_strict_score * STRICT_CORROBORATED_SCORE_FACTOR
                and (ranked.candidate.confidence or 0.0) >= STRICT_CORROBORATED_MIN_CONFIDENCE
            ]
            distinct_sources = {ranked.candidate.source_id for ranked in corroborated}
            if len(corroborated) >= min_strict_count and len(distinct_sources) >= min(min_strict_count + 1, 2):
                qualifying = corroborated
        if len(qualifying) < min_strict_count:
            if not trusted:
                return AbstainDecision(
                    True,
                    ABSTAIN_INSUFFICIENT_TRUST,
                    f"strict mode: no evidence with accepted trust status (have {len(live)} weak items)",
                    0,
                )
            return AbstainDecision(
                True,
                ABSTAIN_INSUFFICIENT_RELEVANCE,
                f"strict mode: {len(trusted)} trusted item(s) below score threshold {min_strict_score}",
                len(trusted),
            )
        return AbstainDecision(False, None, "", len(qualifying))

    top_ranked = max(live, key=lambda ranked: ranked.score)
    top_score = top_ranked.score
    if top_score < min_relaxed_score:
        return AbstainDecision(
            True,
            ABSTAIN_INSUFFICIENT_RELEVANCE,
            f"top score {top_score:.4f} below relaxed threshold {min_relaxed_score}",
            0,
        )
    # 精准拒答：top 证据须与问题词面相关（不该拒的别拒，该拒的别装相关）。
    if query_tokens and not _top_evidence_relevant(top_ranked, query_tokens, min_relevance_overlap):
        return AbstainDecision(
            True,
            ABSTAIN_INSUFFICIENT_RELEVANCE,
            "top evidence lacks lexical relevance to the query",
            0,
        )
    return AbstainDecision(False, None, "", len(live))


# ---------------------------------------------------------------------------
# 第 8 步：write_retrieval_trace —— 审计轨迹（retrieval_traces 或降级 audit_events）
# ---------------------------------------------------------------------------


def _is_missing_or_denied(exc: BaseException) -> bool:
    try:
        import asyncpg

        if isinstance(
            exc,
            (
                asyncpg.UndefinedTableError,
                asyncpg.UndefinedColumnError,
                asyncpg.InsufficientPrivilegeError,
            ),
        ):
            return True
    except ImportError:  # pragma: no cover
        pass
    text = str(exc).lower()
    return "retrieval_traces" in text or "does not exist" in text or "permission denied" in text


async def write_retrieval_trace(
    conn: Any,
    *,
    request_id: str,
    principal_id: Any,
    parsed: ParsedQuery,
    domain_routes: Sequence[DomainRoute],
    path_stats: Sequence[dict[str, Any]],
    fused_count: int,
    evidence_count: int,
    decision: AbstainDecision,
    latency_ms: float,
    pack: "EvidencePack | None" = None,
) -> str:
    """写审计轨迹，返回落地位置："retrieval_traces" 或降级 "audit_events"。

    列契约 = 054 基础表（request_id/query/mode/recalled_ids/evidence_pack/
    abstained/latency_ms）＋ 058 扩展列（principal_id/intent/domains/path_stats/
    fused_count/evidence_count/abstain_reason）。表不存在/无权限时才降级写
    audit_events（防御性；outcome 受 CHECK 约束：permission_denied → DENY，
    其余 → ALLOW；原因码走 reason_code）。
    """
    # recalled_ids：证据包里的 uuid 型来源 id（entity:/timeline: 前缀的合成 id 不入数组）。
    recalled_ids: list[Any] = []
    if pack is not None:
        for record in pack.items:
            try:
                recalled_ids.append(uuid.UUID(str(record.id)))
            except (TypeError, ValueError):
                continue
    metadata = {
        "query_text": parsed.raw_text,
        "intent": parsed.intent,
        "domains": [route.domain for route in domain_routes],
        "path_stats": list(path_stats),
        "fused_count": fused_count,
        "evidence_count": evidence_count,
        "abstained": decision.abstain,
        "abstain_reason": decision.reason,
        "latency_ms": round(latency_ms, 2),
    }
    try:
        await conn.execute(
            """
            INSERT INTO retrieval_traces (
                request_id, principal_id, query, mode, recalled_ids, evidence_pack,
                abstained, abstain_reason, fused_count, evidence_count,
                intent, domains, path_stats, latency_ms
            ) VALUES ($1, $2, $3, $4, $5::uuid[], $6::jsonb,
                      $7, $8, $9, $10, $11, $12::jsonb, $13::jsonb, $14)
            """,
            request_id,
            principal_id,
            parsed.raw_text,
            "autonomous_recall",
            recalled_ids,
            json.dumps(pack.to_dict(), ensure_ascii=False) if pack is not None else "{}",
            decision.abstain,
            decision.reason,
            fused_count,
            evidence_count,
            parsed.intent,
            json.dumps([route.domain for route in domain_routes], ensure_ascii=False),
            json.dumps(list(path_stats), ensure_ascii=False),
            int(latency_ms),
        )
        return "retrieval_traces"
    except Exception as exc:
        if not _is_missing_or_denied(exc):
            raise
        outcome = "DENY" if decision.reason == ABSTAIN_PERMISSION_DENIED else "ALLOW"
        fallback_metadata = dict(metadata)
        fallback_metadata["trace_table"] = "audit_events_fallback"
        await conn.execute(
            """
            INSERT INTO audit_events (
                principal_id, action, resource_type, resource_id,
                outcome, reason_code, request_id, metadata
            ) VALUES ($1, 'RETRIEVAL_TRACE', 'RECALL', $2, $3, $4, $5, $6::jsonb)
            """,
            principal_id,
            request_id,
            outcome,
            decision.reason,
            request_id,
            json.dumps(fallback_metadata, ensure_ascii=False),
        )
        return "audit_events"


# ---------------------------------------------------------------------------
# 编排：autonomous_recall —— 8 步全链路
# ---------------------------------------------------------------------------


async def autonomous_recall(
    query: str,
    principal: Principal,
    *,
    token_budget: int = DEFAULT_TOKEN_BUDGET,
    limit_per_path: int = 20,
    include_proposed: bool = False,
    known_entities: Sequence[str] = (),
    scope_type: str = "PRIVATE",
    scope_entity_id: Any = None,
    entity_ids: Sequence[Any] | None = None,
    now: datetime | None = None,
    conn: Any = None,
) -> AutonomousRecallResult:
    """§2.5 完整管线：每次回答默认执行；权限被拒/证据不足时返回空证据包 + 原因。"""
    started = time.monotonic()
    request_id = str(uuid.uuid4())
    now = _ensure_aware(now) if now is not None else _utcnow()

    parsed = parse_query(query, now=now, known_entities=known_entities)
    domain_routes = route_domains(parsed)
    prefixes = routed_db_prefixes(domain_routes)

    fused_items: list[FusedItem] = []
    path_stats: list[dict[str, Any]] = []
    conflicts: list[ConflictReport] = []
    pack_items: list[RankedItem] = []
    decision: AbstainDecision

    try:
        hybrid = await hybrid_retrieve(
            parsed,
            principal,
            limit=limit_per_path,
            include_proposed=include_proposed,
            scope_type=scope_type,
            scope_entity_id=scope_entity_id,
            entity_ids=entity_ids,
            conn=conn,
        )
        path_stats = hybrid.path_stats()
        ok_rankings = [(route.path, route.items) for route in hybrid.routes if route.status == "ok"]
        fused_items = rrf_fuse(ok_rankings)
        conflicts = detect_conflicts(fused_items)
        corroboration = compute_corroboration(fused_items)
        window = (
            (parsed.time_from, parsed.time_to)
            if parsed.time_from is not None and parsed.time_to is not None
            else None
        )
        reranked = rerank(
            fused_items,
            allowed_visibility=hybrid.allowed_visibility,
            now=now,
            intent=parsed.intent,
            window=window,
            routed_prefixes=prefixes,
            query_tokens=parsed.content_tokens or parsed.tokens,
            corroboration=corroboration,
        )
        decision = should_abstain(
            reranked.items,
            intent=parsed.intent,
            strict_mode=parsed.strict_mode,
            lightweight_mode=parsed.lightweight_mode,
            now=now,
            query_tokens=parsed.content_tokens or parsed.tokens,
        )
        if decision.abstain:
            # §2.5 第 8 步：证据不足 → 空证据包 + 原因，不允许凭空补齐。
            reranked.items = []
        pack_items = reranked.items
    except PermissionDenied as exc:
        decision = AbstainDecision(
            True, ABSTAIN_PERMISSION_DENIED, f"retrieval scope denied: {exc.reason}", 0
        )

    pack = build_evidence_pack(
        pack_items,
        token_budget=token_budget,
        request_id=request_id,
        conflicts=conflicts,
        path_stats=path_stats,
        routed_prefixes=prefixes,
    )
    pack.abstain = decision

    latency_ms = (time.monotonic() - started) * 1000
    trace_written_to: str | None = None
    trace_error: str | None = None
    try:
        if conn is not None:
            trace_written_to = await write_retrieval_trace(
                conn,
                request_id=request_id,
                principal_id=principal.id,
                parsed=parsed,
                domain_routes=domain_routes,
                path_stats=path_stats,
                fused_count=len(fused_items),
                evidence_count=pack.count,
                decision=decision,
                latency_ms=latency_ms,
                pack=pack,
            )
        else:
            async with database.connection() as trace_conn:
                trace_written_to = await write_retrieval_trace(
                    trace_conn,
                    request_id=request_id,
                    principal_id=principal.id,
                    parsed=parsed,
                    domain_routes=domain_routes,
                    path_stats=path_stats,
                    fused_count=len(fused_items),
                    evidence_count=pack.count,
                    decision=decision,
                    latency_ms=latency_ms,
                    pack=pack,
                )
    except Exception as exc:
        # 审计失败不阻断召回结果，但必须留痕。
        trace_error = f"{type(exc).__name__}: {exc}"

    return AutonomousRecallResult(
        request_id=request_id,
        parsed=parsed,
        domain_routes=domain_routes,
        path_stats=path_stats,
        fused_count=len(fused_items),
        pack=pack,
        trace_written_to=trace_written_to,
        trace_error=trace_error,
        latency_ms=round(latency_ms, 2),
    )


__all__ = [
    "ABSTAIN_ALL_DISPUTED",
    "ABSTAIN_ALL_EXPIRED",
    "ABSTAIN_INSUFFICIENT_RELEVANCE",
    "ABSTAIN_INSUFFICIENT_TRUST",
    "ABSTAIN_NO_EVIDENCE",
    "ABSTAIN_PERMISSION_DENIED",
    "AutonomousRecallResult",
    "AbstainDecision",
    "ConflictReport",
    "DEFAULT_MEMORY_DOMAIN_PREFIXES",
    "DomainRoute",
    "EvidencePack",
    "EvidenceRecord",
    "FusedItem",
    "HybridResult",
    "MEMORY_DOMAIN_EPISODIC",
    "MEMORY_DOMAIN_PROJECT",
    "MEMORY_DOMAIN_REFERENCE",
    "MEMORY_DOMAIN_SELF",
    "MEMORY_DOMAIN_USER",
    "ParsedQuery",
    "PermissionDenied",
    "RETRIEVAL_TRACES_DDL",
    "RRF_K",
    "RouteResult",
    "RerankResult",
    "RankedItem",
    "RetrievalCandidate",
    "TRUST_ACCEPTED_STATUSES",
    "build_evidence_pack",
    "compute_corroboration",
    "detect_conflicts",
    "estimate_tokens",
    "hybrid_retrieve",
    "parse_query",
    "rrf_fuse",
    "rerank",
    "route_domains",
    "routed_db_prefixes",
    "should_abstain",
    "write_retrieval_trace",
    "autonomous_recall",
]