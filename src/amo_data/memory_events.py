"""Amo 主动记忆事件管线（ACTIVE_MEMORY_ARCHITECTURE.md §2.1/§2.2/§3/§6）。

本模块实现运行组件 ``memory_event_ingestor`` / ``memory_extractor`` /
``memory_policy_gate`` 以及调度器所需的队列部分：

* :class:`MemoryEventIngestor` —— 统一事件入口，按 ``dedup_key`` 幂等消费
  （at-least-once：崩溃后由租约恢复重放，不丢事件、不重复入库）；
* :func:`extract_candidates` —— 规则式结构化提取候选记忆（稳定事实/偏好/
  决策/经验/时间线/待确认），带 confidence、epistemic_status 与来源绑定；
* :func:`policy_gate` —— 授权/敏感性/隔离/去重门，返回
  allow / needs_confirmation / reject；低置信度进待确认区，绝不标记
  confirmed（是否覆盖已确认事实由存储层依据 epistemic_status 把关）；
* 任务状态机 ``queued -> running -> succeeded / failed / retry / dead_letter``，
  指数退避（:func:`backoff_seconds`）、死信、可重放（:meth:`MemoryEventIngestor.replay_event`）；
* 队列持久化：``memory_events`` 表即队列，调度器重启后由
  :meth:`MemoryEventIngestor.recover_stale_events` 恢复滞留任务（§6）。

与 054/057/065 迁移的契约（event_type 十四类、task_state 六态、dedup_key 唯一）对应
常量 :data:`EVENT_TYPES` / :data:`TASK_STATES`。期望表结构（列名若与 054/057
定稿不一致，仅需调整本文件 SQL 常量）::

    CREATE TABLE memory_events (
        id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        event_type      text NOT NULL,      -- CHECK IN 十四类事件（057/065 扩展）
        task_state      text NOT NULL DEFAULT 'queued',  -- CHECK IN 六态
        dedup_key       text NOT NULL UNIQUE,
        source          text NOT NULL,
        payload         jsonb NOT NULL DEFAULT '{}'::jsonb,
        owner_entity_id uuid,
        entity_ids      uuid[] NOT NULL DEFAULT '{}',
        attempts        integer NOT NULL DEFAULT 0,
        max_attempts    integer NOT NULL DEFAULT 5,
        available_at    timestamptz NOT NULL DEFAULT now(),
        lease_owner     text,
        lease_until     timestamptz,
        last_error      text,
        created_at      timestamptz NOT NULL DEFAULT now(),
        updated_at      timestamptz NOT NULL DEFAULT now()
    );
    CREATE INDEX IF NOT EXISTS idx_memory_events_queue
        ON memory_events (task_state, available_at);

调度器/路由用法::

    from amo_data.memory_events import (
        ingest_event, drain_events, recover_stale_events, replay_event,
    )

    await recover_stale_events()            # 重启后恢复 running 滞留事件
    await ingest_event(
        "ConversationTurn", "chat", payload,
        owner_entity_id=owner, entity_ids=(entity,), dedup_key="conv:42",
    )
    await drain_events(handle_event, worker_id="memory-worker-1")

    async def handle_event(event):          # 提取 + 策略门 + 交给记忆写入层
        for candidate in extract_candidates(event.payload, event_type=event.event_type,
                                            source=event.source):
            decision = policy_gate(candidate)
            ...  # allow -> 事实/文档存储；needs_confirmation -> 待确认区；reject -> 审计
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

import asyncpg

from amo_data.config import get_settings
from amo_data.db import database

# ---------------------------------------------------------------------------
# 契约常量（与 054 迁移对齐）
# ---------------------------------------------------------------------------

EVENT_TYPES: frozenset[str] = frozenset({
    "ConversationTurn",
    "TaskCompleted",
    "DecisionMade",
    "UserCorrection",
    "FileChanged",
    "AgentHandoff",
    "IncidentResolved",
    # 深化捕获（057 迁移扩 CHECK）：插件侧路由产生的四类语义事件。
    "InterestExpressed",
    "ScheduleMentioned",
    "EmotionTriggered",
    "PromiseMade",
    # 上下文检索引擎（065 迁移扩 CHECK）：记忆更新三步产出。
    # 与 src/amo_data/context_retrieval.py 的
    # EVENT_MESSAGE_RECEIVED / EVENT_CONVERSATION_SUMMARIZED /
    # EVENT_RELATION_EXTRACTED 常量一一对应。
    "MessageReceived",
    "ConversationSummarized",
    "RelationExtracted",
})

TASK_STATES: tuple[str, ...] = (
    "queued",
    "running",
    "retry",
    "succeeded",
    "failed",
    "dead_letter",
)

#: 允许的重放来源（§6：死信/失败可重放；succeeded 为终态）。
REPLAYABLE_STATES: frozenset[str] = frozenset({"failed", "dead_letter"})

# 候选记忆类型（§2.2：稳定事实/偏好/决策/经验/时间线/待确认）。
MEMORY_TYPES: tuple[str, ...] = (
    "stable_fact",
    "preference",
    "decision",
    "experience",
    "timeline",
    "unconfirmed",
)

# 敏感性级别。
SENSITIVITY_NORMAL = "normal"
SENSITIVITY_SENSITIVE = "sensitive"
SENSITIVITY_RESTRICTED = "restricted"

# 置信度阈值：低于该值进入待确认区，不写入已确认记忆（§2.2）。
CONFIDENCE_THRESHOLD = 0.7
#: confidence >= 该值且非待确认时，epistemic_status 记为 observed（直接陈述）。
OBSERVED_CONFIDENCE = 0.8

# 策略门结论（§3 memory_policy_gate）。
GATE_ALLOW = "allow"
GATE_NEEDS_CONFIRMATION = "needs_confirmation"
GATE_REJECT = "reject"

# 候选词汇 -> 054 存储层 CHECK 值映射（供写入层转换；候选级词汇是管线内部形态）。
EPISTEMIC_STATUS_TO_STORE: dict[str, str] = {
    "observed": "USER_STATED",
    "inferred": "INFERRED",
    "unconfirmed": "UNKNOWN",
}
SENSITIVITY_TO_STORE: dict[str, str] = {
    "normal": "NORMAL",
    "sensitive": "SENSITIVE",
    "restricted": "RESTRICTED",
}


class MemoryEventError(RuntimeError):
    """事件管线基础异常。"""


class PermanentEventError(MemoryEventError):
    """永久性错误：无重试价值，直接判 failed（不占用重试预算）。"""


class MemoryEventConflictError(MemoryEventError):
    """dedup_key 被不同 event_type 复用（幂等键冲突）。"""


class MemoryEventNotFoundError(MemoryEventError):
    """目标事件不存在。"""


class EventStateConflict(MemoryEventError):
    """非法状态机迁移，或 CAS 更新时状态已被并发修改。"""


class EventLeaseLost(MemoryEventError):
    """租约已被其他 worker 接管。"""


# ---------------------------------------------------------------------------
# 纯逻辑：状态机 / 退避
# ---------------------------------------------------------------------------

_ALLOWED_TRANSITIONS: dict[str, frozenset[str]] = {
    "queued": frozenset({"running"}),
    "retry": frozenset({"running"}),
    "running": frozenset({"succeeded", "failed", "retry", "dead_letter"}),
    "failed": frozenset({"queued"}),
    "dead_letter": frozenset({"queued"}),
    "succeeded": frozenset(),
}


def can_transition(from_state: str, to_state: str) -> bool:
    """状态机是否允许该迁移（§6 任务状态）。"""
    return to_state in _ALLOWED_TRANSITIONS.get(from_state, frozenset())


def backoff_seconds(
    attempts: int,
    *,
    base_seconds: float = 2.0,
    factor: float = 2.0,
    max_seconds: float = 3600.0,
    exponent_cap: int = 12,
) -> float:
    """指数退避：``min(max_seconds, base * factor ** (min(attempts, cap) - 1))``。

    attempts=1 -> 2s，2 -> 4s，…，12 及以上封顶 3600s（与 jobs.py 的
    ``min(3600, 2 ** min(attempts, 10))`` 同族，参数化便于测试与调优）。
    """
    exponent = min(max(int(attempts), 1), exponent_cap)
    return min(max_seconds, base_seconds * factor ** (exponent - 1))


def resolve_failure_state(
    attempts: int,
    max_attempts: int,
    error: BaseException | None = None,
) -> str:
    """失败分诊：永久错误 -> failed；重试耗尽 -> dead_letter；否则 retry。"""
    if isinstance(error, PermanentEventError):
        return "failed"
    if attempts >= max_attempts:
        return "dead_letter"
    return "retry"


def _infer_next_state(
    current: str,
    error: BaseException | None,
    attempts: int,
    max_attempts: int,
) -> str:
    """``advance(event_id)`` 不带目标态时的一步推断。"""
    if current in ("queued", "retry"):
        return "running"
    if current == "running":
        if error is None:
            return "succeeded"
        return resolve_failure_state(attempts, max_attempts, error)
    raise EventStateConflict(
        f"no automatic transition from {current!r}; use replay_event() for failed/dead_letter events"
    )


# ---------------------------------------------------------------------------
# 纯逻辑：候选记忆提取（§2.2 memory_extractor）
# ---------------------------------------------------------------------------

_TEXT_KEYS: frozenset[str] = frozenset({
    "text", "content", "message", "summary", "note", "notes", "title",
    "description", "details", "decision", "resolution", "reason", "error",
    "body", "excerpt", "utterance", "answer", "question", "comment", "remark",
})
_MAX_TEXT_DEPTH = 4
_MAX_BODY_CHARS = 600

_UNCERTAINTY_MARKERS: tuple[str, ...] = (
    "可能", "也许", "大概", "或许", "不确定", "听说", "似乎", "估计", "应该是",
    "probably", "maybe", "might", "perhaps", "unclear", "not sure", "apparently",
)
_DECISION_MARKERS: tuple[str, ...] = (
    "决定", "决策", "拍板", "决议", "定下来", "采用", "选定", "同意", "批准",
    "答应", "承诺", "保证", "发誓", "说好了",
    "decided", "decision", "approve", "approved", "chose", "settled on",
    "promise", "commit to", "guarantee",
)
_PREFERENCE_MARKERS: tuple[str, ...] = (
    "喜欢", "不喜欢", "偏好", "讨厌", "习惯", "更愿意",
    "爱好", "感兴趣", "迷上", "最爱", "常去", "爱喝", "爱吃",
    "prefer", "prefers", "preferred", "like", "dislike", "favorite",
    "favourite", "hate", "enjoy", "love",
)
_STABLE_FACT_MARKERS: tuple[str, ...] = (
    "总是", "一直", "从来", "从不", "始终", "永远", "长期",
    "always", "never", "constantly", "forever",
)
_EXPERIENCE_MARKERS: tuple[str, ...] = (
    "经验", "教训", "解决办法", "解决方案", "原因", "修复", "解决", "故障",
    "排障", "lesson", "root cause", "fixed", "workaround", "incident",
    "troubleshoot",
)
_TIMELINE_MARKERS: tuple[str, ...] = (
    "时间线", "之前", "上次", "去年", "今年", "明年", "昨天", "明天",
    "周末", "待会", "一会儿", "回头", "之后去",
    "timeline", "previously", "last time", "earlier", "plan to", "scheduled",
)
_DATE_RE = re.compile(r"\d{4}年|\d{1,2}月\d{1,2}日|\d{4}-\d{2}-\d{2}|\d{4}/\d{2}")

_RESTRICTED_MARKERS: tuple[str, ...] = (
    "密码", "口令", "私钥", "验证码", "cvv",
    "password", "api_key", "apikey", "api key", "secret", "private key",
    "access key", "access_key", "bearer",
)
_SENSITIVE_MARKERS: tuple[str, ...] = (
    "身份证", "银行卡", "信用卡", "社保", "公积金", "病历", "诊断", "住院",
    "手术", "薪资", "工资", "月薪", "年收入", "手机号", "电话号码", "住址", "护照",
)

_BASE_CONFIDENCE: dict[str, float] = {
    "decision": 0.80,
    "preference": 0.75,
    "stable_fact": 0.70,
    "experience": 0.70,
    "timeline": 0.65,
    "unconfirmed": 0.40,
}

_EVENT_CONFIDENCE_BOOST: dict[str, float] = {
    "UserCorrection": 0.15,   # 用户明确纠正：高可信
    "InterestExpressed": 0.10,  # 明确说出兴趣/偏好
    "PromiseMade": 0.10,       # 明确承诺
    "DecisionMade": 0.10,
    "IncidentResolved": 0.10,
    "TaskCompleted": 0.05,
    "FileChanged": 0.05,
    "ScheduleMentioned": 0.05,  # 未来安排：中等可信（计划会变）
    "EmotionTriggered": 0.0,    # 情绪触发：情景记录，记忆写入保守
    "AgentHandoff": 0.0,
    "ConversationTurn": 0.0,
}

#: 事件类型 → 兜底候选类型：该类型事件即使文本没命中任何标记，
#: 事件类型本身就携带意图（路由信号），按此类型出候选。
_EVENT_TYPE_FALLBACK_MEMORY_TYPE: dict[str, str] = {
    "InterestExpressed": "preference",
    "PromiseMade": "decision",
    "ScheduleMentioned": "timeline",
}
_UNCERTAINTY_PENALTY = 0.30


@dataclass(frozen=True)
class MemoryCandidate:
    """结构化候选记忆（写入前形态，尚未进入任何记忆存储）。"""

    memory_type: str
    title: str
    body: str
    confidence: float
    epistemic_status: str  # observed / inferred / unconfirmed；自动提取绝不产出 confirmed
    sensitivity: str       # normal / sensitive / restricted
    content_hash: str      # sha256(f"{memory_type}\n{body}")，供去重/合并
    source: dict[str, Any]  # 来源绑定：event_type/source/dedup_key/excerpt/payload_keys
    owner_entity_id: Any
    entity_ids: tuple[Any, ...]
    matched_markers: tuple[str, ...]


@dataclass(frozen=True)
class GateDecision:
    """策略门结论：allow / needs_confirmation / reject（§3）。"""

    action: str
    reasons: tuple[str, ...]


def _marker_hit(text: str, marker: str) -> bool:
    if marker.isascii():
        return re.search(rf"\b{re.escape(marker)}\b", text.lower()) is not None
    return marker in text or marker in text.lower()


def _matched_markers(text: str, markers: tuple[str, ...]) -> list[str]:
    return [marker for marker in markers if _marker_hit(text, marker)]


def _collect_text(payload: Any, depth: int = 0) -> list[str]:
    """从任意嵌套 payload 中收集可扫描文本（已知文本键 + 递归容器）。"""
    if depth > _MAX_TEXT_DEPTH:
        return []
    if isinstance(payload, str):
        return [payload]
    if isinstance(payload, dict):
        parts: list[str] = []
        for key, value in payload.items():
            if isinstance(value, str) and str(key) in _TEXT_KEYS:
                parts.append(value)
            elif isinstance(value, (dict, list)):
                parts.extend(_collect_text(value, depth + 1))
        return parts
    if isinstance(payload, list):
        parts = []
        for item in payload:
            parts.extend(_collect_text(item, depth + 1))
        return parts
    return []


def detect_sensitivity(text: str, *, payload: dict[str, Any] | None = None) -> str:
    """敏感性检测（§2.2 写入前检测）：凭据 -> restricted，个人敏感信息 -> sensitive。"""
    lowered = text.lower()
    level = SENSITIVITY_NORMAL
    if any(marker in lowered for marker in _RESTRICTED_MARKERS):
        level = SENSITIVITY_RESTRICTED
    elif any(marker in text or marker in lowered for marker in _SENSITIVE_MARKERS):
        level = SENSITIVITY_SENSITIVE
    if payload is not None:
        declared = str(payload.get("sensitivity") or "").lower()
        if declared == "restricted" or payload.get("restricted") is True:
            return SENSITIVITY_RESTRICTED
        if declared == "sensitive" and level == SENSITIVITY_NORMAL:
            level = SENSITIVITY_SENSITIVE
    return level


def extract_candidates(
    payload: dict[str, Any],
    *,
    event_type: str | None = None,
    source: str | None = None,
    dedup_key: str | None = None,
    owner_entity_id: Any = None,
    entity_ids: Any = (),
) -> list[MemoryCandidate]:
    """从事件 payload 自动识别候选记忆（§2.2，规则式、无模型调用）。

    每个候选带 confidence / epistemic_status / sensitivity / content_hash 与
    来源绑定（source 字典回指 event_type、source、dedup_key 与原文摘录）。
    低置信度（< :data:`CONFIDENCE_THRESHOLD`）候选被归为 ``unconfirmed``、
    epistemic_status 置为 ``unconfirmed``——由 :func:`policy_gate` 送入待确认区，
    不覆盖已确认事实。来源绑定参数缺省时尝试从 payload 的 ``event_type`` /
    ``source`` / ``dedup_key`` 键读取。
    """
    if not isinstance(payload, dict):
        raise TypeError("payload must be a dict")

    texts = _collect_text(payload)
    if not texts:
        return []

    bound_event_type = event_type or payload.get("event_type")
    if not isinstance(bound_event_type, str):
        bound_event_type = None
    bound_source = source or payload.get("source")
    bound_dedup_key = dedup_key or payload.get("dedup_key")
    bound_owner = owner_entity_id if owner_entity_id is not None else payload.get("owner_entity_id")
    bound_entities = tuple(entity_ids) if entity_ids else tuple(payload.get("entity_ids") or ())

    blob = re.sub(r"\s+", " ", "\n".join(texts)).strip()
    if len(blob) > _MAX_BODY_CHARS:
        blob = blob[:_MAX_BODY_CHARS].rstrip() + "…"
    has_date = _DATE_RE.search(blob) is not None
    uncertain = bool(_matched_markers(blob, _UNCERTAINTY_MARKERS))
    boost = _EVENT_CONFIDENCE_BOOST.get(bound_event_type or "", 0.0)

    groups: list[tuple[str, tuple[str, ...]]] = []
    for memory_type, markers in (
        ("decision", _DECISION_MARKERS),
        ("preference", _PREFERENCE_MARKERS),
        ("stable_fact", _STABLE_FACT_MARKERS),
        ("experience", _EXPERIENCE_MARKERS),
    ):
        hits = _matched_markers(blob, markers)
        if hits:
            groups.append((memory_type, tuple(hits[:6])))
    timeline_hits = _matched_markers(blob, _TIMELINE_MARKERS)
    if has_date or timeline_hits:
        groups.append(("timeline", tuple(timeline_hits[:6]) or ("date_pattern",)))
    # 事件类型兜底：InterestExpressed/PromiseMade/ScheduleMentioned 即使文本
    # 未命中标记，类型本身就是路由信号（路由更准：不依赖标记覆盖率）。
    fallback_type = _EVENT_TYPE_FALLBACK_MEMORY_TYPE.get(bound_event_type or "")
    if fallback_type and fallback_type not in {memory_type for memory_type, _ in groups}:
        groups.append((fallback_type, ("event_type_signal",)))
    if uncertain and not groups:
        groups.append(("unconfirmed", tuple(_matched_markers(blob, _UNCERTAINTY_MARKERS)[:6])))

    sensitivity = detect_sensitivity(blob, payload=payload)
    candidates: list[MemoryCandidate] = []
    for memory_type, matched in groups:
        confidence = _BASE_CONFIDENCE[memory_type] + boost
        if memory_type == "timeline" and has_date:
            confidence += 0.10  # 显式日期提升时间线候选可信度
        if uncertain:
            confidence -= _UNCERTAINTY_PENALTY
        confidence = round(max(0.05, min(0.95, confidence)), 2)

        if confidence < CONFIDENCE_THRESHOLD:
            final_type = "unconfirmed"
            epistemic = "unconfirmed"
        else:
            final_type = memory_type
            epistemic = "observed" if confidence >= OBSERVED_CONFIDENCE else "inferred"

        candidates.append(MemoryCandidate(
            memory_type=final_type,
            title=blob[:48] + ("…" if len(blob) > 48 else ""),
            body=blob,
            confidence=confidence,
            epistemic_status=epistemic,
            sensitivity=sensitivity,
            content_hash=hashlib.sha256(f"{final_type}\n{blob}".encode("utf-8")).hexdigest(),
            source={
                "event_type": bound_event_type,
                "source": bound_source,
                "dedup_key": bound_dedup_key,
                "excerpt": blob[:160],
                "payload_keys": sorted(str(key) for key in payload.keys())[:8],
            },
            owner_entity_id=bound_owner,
            entity_ids=bound_entities,
            matched_markers=matched,
        ))
    return candidates


def policy_gate(
    candidate: MemoryCandidate,
    *,
    known_hashes: frozenset[str] = frozenset(),
    authorized_owners: Any = None,
    allow_restricted: bool = False,
) -> GateDecision:
    """授权/敏感性/隔离/去重检查（§2.2、§3 memory_policy_gate）。

    结论优先级 reject > needs_confirmation > allow：

    * reject：内容重复（known_hashes 命中，调用方应合并而非静默丢弃）、
      restricted 敏感级（须人工批准通道）、owner 不在授权范围（隔离）；
    * needs_confirmation：低置信度、epistemic_status=unconfirmed、
      sensitive 敏感级——一律进待确认区，不得写入已确认记忆；
    * allow：以上皆非。

    ``authorized_owners`` 为 None 时跳过 owner 隔离检查；``known_hashes``
    由调用方从既有记忆登记（建议直接复用 :attr:`MemoryCandidate.content_hash`）。
    """
    reject_reasons: list[str] = []
    confirmation_reasons: list[str] = []

    if candidate.content_hash in known_hashes:
        reject_reasons.append("duplicate_content")
    if candidate.sensitivity == SENSITIVITY_RESTRICTED and not allow_restricted:
        reject_reasons.append("restricted_sensitivity_requires_human_approval")
    if authorized_owners is not None and candidate.owner_entity_id is not None:
        allowed = {str(owner) for owner in authorized_owners}
        if str(candidate.owner_entity_id) not in allowed:
            reject_reasons.append("owner_not_in_authorized_scope")

    if candidate.confidence < CONFIDENCE_THRESHOLD:
        confirmation_reasons.append("low_confidence")
    if candidate.epistemic_status == "unconfirmed":
        confirmation_reasons.append("unconfirmed_epistemic_status")
    if candidate.sensitivity == SENSITIVITY_SENSITIVE:
        confirmation_reasons.append("sensitive_content_requires_review")

    if reject_reasons:
        return GateDecision(GATE_REJECT, tuple(reject_reasons))
    if confirmation_reasons:
        return GateDecision(GATE_NEEDS_CONFIRMATION, tuple(confirmation_reasons))
    return GateDecision(GATE_ALLOW, ())


# ---------------------------------------------------------------------------
# 队列持久化 + 状态机 + 幂等消费（asyncpg）
# ---------------------------------------------------------------------------

_INSERT_SQL = """
INSERT INTO memory_events(
    event_type, task_state, dedup_key, source, payload, owner_entity_id, entity_ids
) VALUES ($1, 'queued', $2, $3, $4::jsonb, $5, $6::uuid[])
ON CONFLICT (dedup_key) DO NOTHING
RETURNING id, task_state
"""

_SELECT_EXISTING_SQL = (
    "SELECT id, event_type, task_state FROM memory_events WHERE dedup_key = $1"
)

_CLAIM_CANDIDATE_SQL = """
SELECT id
FROM memory_events
WHERE task_state IN ('queued', 'retry')
  AND available_at <= now()
ORDER BY available_at ASC, created_at ASC
FOR UPDATE SKIP LOCKED
LIMIT 1
"""

_CLAIM_UPDATE_SQL = """
UPDATE memory_events
SET task_state = 'running',
    attempts = attempts + 1,
    lease_owner = $2,
    lease_until = now() + ($3::double precision * interval '1 second'),
    updated_at = now()
WHERE id = $1
RETURNING id, event_type, source, dedup_key, payload,
          owner_entity_id, entity_ids, attempts, max_attempts
"""

_SELECT_STATE_SQL = (
    "SELECT task_state, attempts, max_attempts FROM memory_events WHERE id = $1"
)

_STALE_RUNNING_SQL = """
SELECT id, attempts, max_attempts
FROM memory_events
WHERE task_state = 'running'
  AND (lease_until IS NULL OR lease_until < now() - ($1::double precision * interval '1 second'))
ORDER BY created_at ASC
"""


def _json_value(value: Any) -> Any:
    if isinstance(value, str):
        return json.loads(value)
    return value


def _as_uuid(value: Any) -> UUID | None:
    if value is None:
        return None
    return value if isinstance(value, UUID) else UUID(str(value))


@dataclass(frozen=True)
class IngestResult:
    """幂等入库结果：created=False 表示 dedup_key 命中既有事件（未重复写入）。"""

    event_id: UUID
    dedup_key: str
    created: bool
    task_state: str


@dataclass(frozen=True)
class ClaimedEvent:
    """worker 认领的事件（attempts 已含本次认领）。"""

    id: UUID
    event_type: str
    source: str
    dedup_key: str
    payload: dict[str, Any]
    owner_entity_id: UUID | None
    entity_ids: tuple[UUID, ...]
    attempts: int
    max_attempts: int
    lease_owner: str


EventHandler = Callable[[ClaimedEvent], Awaitable[Any]]
ConnectionFactory = Callable[[], AbstractAsyncContextManager[asyncpg.Connection]]


class MemoryEventIngestor:
    """事件管线核心：幂等入库、队列认领、状态推进、退避/死信/重放/恢复。

    ``connection_factory`` 默认使用全局 :data:`amo_data.db.database` 连接池；
    测试或事务内复用连接时可注入工厂，或在每个方法传 ``conn``。
    """

    def __init__(self, connection_factory: ConnectionFactory | None = None) -> None:
        self._connection_factory = connection_factory or database.connection

    @asynccontextmanager
    async def _connection(self, conn: asyncpg.Connection | None) -> AsyncIterator[asyncpg.Connection]:
        if conn is not None:
            yield conn
            return
        async with self._connection_factory() as acquired:
            yield acquired

    # -- 幂等消费（§2.1：事件先进入可靠队列表，不依赖单次上下文存活） -------

    async def ingest(
        self,
        event_type: str,
        source: str,
        payload: dict[str, Any],
        owner_entity_id: Any = None,
        entity_ids: Any = (),
        dedup_key: str | None = None,
        *,
        conn: asyncpg.Connection | None = None,
    ) -> IngestResult:
        """写入 memory_events（task_state='queued'），按 dedup_key 幂等。

        at-least-once：dedup_key 命中既有事件时返回既有 id（created=False），
        不重复入库；dedup_key 缺省时自动生成 ``auto:<uuid>``（此时无跨调用去重）。
        """
        if event_type not in EVENT_TYPES:
            raise ValueError(
                f"unknown event_type: {event_type!r}; expected one of {sorted(EVENT_TYPES)}"
            )
        if not isinstance(source, str) or not source.strip():
            raise ValueError("source must be a non-empty string identifying the producer")
        if not isinstance(payload, dict):
            raise TypeError("payload must be a dict (stored as jsonb)")

        dedup = str(dedup_key).strip() if dedup_key is not None else ""
        if not dedup:
            dedup = f"auto:{uuid4()}"
        owner = _as_uuid(owner_entity_id)
        entities = [
            entity if isinstance(entity, UUID) else UUID(str(entity))
            for entity in (entity_ids or ())
        ]

        async with self._connection(conn) as conn:
            row = await conn.fetchrow(
                _INSERT_SQL,
                event_type,
                dedup,
                source,
                json.dumps(payload, ensure_ascii=False),
                owner,
                entities,
            )
            if row is not None:
                return IngestResult(
                    event_id=row["id"], dedup_key=dedup, created=True, task_state=row["task_state"]
                )
            # dedup_key 冲突：幂等返回既有事件（不重复入库、不抛错给生产者）。
            existing = await conn.fetchrow(_SELECT_EXISTING_SQL, dedup)
            if existing is None:
                raise MemoryEventError(
                    "idempotent insert returned no row and no conflicting row was found"
                )
            if existing["event_type"] != event_type:
                raise MemoryEventConflictError(
                    f"dedup_key {dedup!r} already used by event_type "
                    f"{existing['event_type']!r}, cannot reuse for {event_type!r}"
                )
            return IngestResult(
                event_id=existing["id"],
                dedup_key=dedup,
                created=False,
                task_state=existing["task_state"],
            )

    # -- 队列认领（事件即队列：memory_events 表持久化，重启可恢复） ----------

    async def claim_next_event(
        self,
        worker_id: str,
        *,
        lease_seconds: float | None = None,
        conn: asyncpg.Connection | None = None,
    ) -> ClaimedEvent | None:
        """认领一个到期 queued/retry 事件：置 running、attempts+1、设租约。

        事务内 ``FOR UPDATE SKIP LOCKED``，多 worker 并发安全；队列为空返回 None。
        """
        lease = float(
            lease_seconds if lease_seconds is not None else get_settings().job_lease_seconds
        )
        async with self._connection(conn) as conn:
            async with conn.transaction():
                candidate = await conn.fetchrow(_CLAIM_CANDIDATE_SQL)
                if candidate is None:
                    return None
                row = await conn.fetchrow(
                    _CLAIM_UPDATE_SQL, candidate["id"], worker_id, lease
                )
                if row is None:
                    return None
                return ClaimedEvent(
                    id=row["id"],
                    event_type=row["event_type"],
                    source=row["source"],
                    dedup_key=row["dedup_key"],
                    payload=_json_value(row["payload"]),
                    owner_entity_id=row["owner_entity_id"],
                    entity_ids=tuple(row["entity_ids"] or ()),
                    attempts=row["attempts"],
                    max_attempts=row["max_attempts"],
                    lease_owner=worker_id,
                )

    # -- 状态机推进 + 指数退避 + 死信（§6） ----------------------------------

    async def advance(
        self,
        event_id: UUID,
        to_state: str | None = None,
        *,
        error: BaseException | None = None,
        lease_owner: str | None = None,
        retry_delay_seconds: float | None = None,
        reset_attempts: bool = False,
        conn: asyncpg.Connection | None = None,
    ) -> str:
        """推进任务状态：queued→running→succeeded/failed/retry/dead_letter。

        ``to_state`` 缺省时按当前状态与 ``error`` 推断下一步（running 无错误 ->
        succeeded；running 带错误 -> 按 :func:`resolve_failure_state` 分诊）。
        迁移合法性由 :func:`can_transition` 校验，UPDATE 以 ``task_state=当前态``
        做 CAS，并发修改时抛 :class:`EventStateConflict`。``lease_owner`` 给定时
        额外要求租约匹配（worker 路径防双写）。retry 态自动写入
        ``available_at = now() + 退避秒数``（默认指数退避）。
        """
        async with self._connection(conn) as conn:
            row = await conn.fetchrow(_SELECT_STATE_SQL, event_id)
            if row is None:
                raise MemoryEventNotFoundError(f"memory event {event_id} not found")
            current = row["task_state"]
            if to_state is None:
                to_state = _infer_next_state(current, error, row["attempts"], row["max_attempts"])
            elif not can_transition(current, to_state):
                raise EventStateConflict(f"illegal transition {current} -> {to_state}")
            if to_state not in TASK_STATES:
                raise EventStateConflict(f"unknown task_state: {to_state!r}")

            params: list[Any] = [event_id, to_state, current]
            assignments = ["task_state = $2", "updated_at = now()"]
            if to_state in ("succeeded", "failed", "dead_letter"):
                assignments += ["lease_owner = NULL", "lease_until = NULL"]
            if to_state == "retry":
                assignments += ["lease_owner = NULL", "lease_until = NULL"]
                delay = float(
                    retry_delay_seconds
                    if retry_delay_seconds is not None
                    else backoff_seconds(row["attempts"])
                )
                params.append(delay)
                assignments.append(
                    f"available_at = now() + (${len(params)}::double precision * interval '1 second')"
                )
            if reset_attempts:
                assignments += ["attempts = 0", "last_error = NULL"]
            if error is not None:
                params.append(f"{type(error).__name__}: {error}"[:2000])
                assignments.append(f"last_error = ${len(params)}")

            where = "WHERE id = $1 AND task_state = $3"
            if lease_owner is not None:
                params.append(lease_owner)
                where += f" AND lease_owner = ${len(params)}"

            sql = (
                f"UPDATE memory_events SET {', '.join(assignments)} "
                f"{where} RETURNING task_state"
            )
            updated = await conn.fetchrow(sql, *params)
            if updated is None:
                raise EventStateConflict(
                    f"event {event_id} changed concurrently (expected task_state={current!r})"
                )
            return updated["task_state"]

    async def complete_event(
        self,
        event_id: UUID,
        *,
        lease_owner: str | None = None,
        conn: asyncpg.Connection | None = None,
    ) -> str:
        """running -> succeeded（释放租约）。"""
        return await self.advance(event_id, "succeeded", lease_owner=lease_owner, conn=conn)

    async def fail_event(
        self,
        event_id: UUID,
        error: BaseException,
        *,
        lease_owner: str | None = None,
        conn: asyncpg.Connection | None = None,
    ) -> str:
        """running -> retry（指数退避）/ dead_letter（重试耗尽）/ failed（永久错误）。"""
        async with self._connection(conn) as conn:
            row = await conn.fetchrow(_SELECT_STATE_SQL, event_id)
            if row is None:
                raise MemoryEventNotFoundError(f"memory event {event_id} not found")
            target = resolve_failure_state(row["attempts"], row["max_attempts"], error)
            delay = backoff_seconds(row["attempts"]) if target == "retry" else None
            return await self.advance(
                event_id,
                target,
                error=error,
                lease_owner=lease_owner,
                retry_delay_seconds=delay,
                conn=conn,
            )

    async def replay_event(
        self,
        event_id: UUID,
        *,
        conn: asyncpg.Connection | None = None,
    ) -> str:
        """重放：failed/dead_letter -> queued 并清零 attempts（§6 可重放）。

        queued 幂等无操作；running/retry 在途与 succeeded 终态拒绝重放。
        """
        async with self._connection(conn) as conn:
            row = await conn.fetchrow(_SELECT_STATE_SQL, event_id)
            if row is None:
                raise MemoryEventNotFoundError(f"memory event {event_id} not found")
            current = row["task_state"]
            if current == "queued":
                return "queued"
            if current in ("running", "retry"):
                raise EventStateConflict(
                    f"event {event_id} is in flight ({current}); cannot replay"
                )
            if current == "succeeded":
                raise EventStateConflict(
                    f"event {event_id} succeeded; replay of terminal events is not allowed"
                )
            return await self.advance(event_id, "queued", reset_attempts=True, conn=conn)

    async def recover_stale_events(
        self,
        *,
        grace_seconds: float = 0.0,
        conn: asyncpg.Connection | None = None,
    ) -> int:
        """恢复滞留事件（§6：调度器重启后恢复）。

        running 但租约缺失/已过期的事件：attempts 耗尽 -> dead_letter，
        否则 -> retry（带退避）。返回恢复条数。
        """
        async with self._connection(conn) as conn:
            rows = await conn.fetch(_STALE_RUNNING_SQL, float(grace_seconds))
            recovered = 0
            for row in rows:
                target = (
                    "dead_letter" if row["attempts"] >= row["max_attempts"] else "retry"
                )
                await self.advance(
                    row["id"],
                    target,
                    error=MemoryEventError("worker lease expired before completion"),
                    conn=conn,
                )
                recovered += 1
            return recovered

    async def drain_events(
        self,
        handler: EventHandler,
        *,
        worker_id: str,
        batch_size: int = 25,
        lease_seconds: float | None = None,
        conn: asyncpg.Connection | None = None,
    ) -> int:
        """认领并处理直到队列空或达到 batch_size（调度器周期调用）。

        handler 异常分诊：``PermanentEventError`` -> failed；其他异常 ->
        retry/dead_letter（指数退避）；租约丢失则跳过（由持锁 worker 或恢复
        流程负责）。返回本次处理条数。
        """
        processed = 0
        claimed = 0
        while claimed < batch_size:
            event = await self.claim_next_event(
                worker_id, lease_seconds=lease_seconds, conn=conn
            )
            if event is None:
                break
            claimed += 1
            try:
                await handler(event)
            except EventLeaseLost:
                continue
            except Exception as error:  # noqa: BLE001 - 任何处理失败都走重试/死信分诊
                await self._record_failure_quietly(event.id, error, worker_id, conn)
                processed += 1
                continue
            try:
                await self.complete_event(event.id, lease_owner=worker_id, conn=conn)
            except EventLeaseLost:
                pass
            processed += 1
        return processed

    async def _record_failure_quietly(
        self,
        event_id: UUID,
        error: BaseException,
        worker_id: str,
        conn: asyncpg.Connection | None,
    ) -> None:
        try:
            await self.fail_event(event_id, error, lease_owner=worker_id, conn=conn)
        except (EventLeaseLost, EventStateConflict):
            # 租约被接管或状态已被并发修改：本 worker 放弃，避免双写。
            pass


# ---------------------------------------------------------------------------
# 模块级异步接口（供 scheduler / 路由直接调用）
# ---------------------------------------------------------------------------

_default_ingestor: MemoryEventIngestor | None = None


def get_default_ingestor() -> MemoryEventIngestor:
    """惰性单例，使用全局数据库连接池。"""
    global _default_ingestor
    if _default_ingestor is None:
        _default_ingestor = MemoryEventIngestor()
    return _default_ingestor


async def ingest_event(
    event_type: str,
    source: str,
    payload: dict[str, Any],
    owner_entity_id: Any = None,
    entity_ids: Any = (),
    dedup_key: str | None = None,
    *,
    conn: asyncpg.Connection | None = None,
) -> IngestResult:
    """幂等写入事件（等价 :meth:`MemoryEventIngestor.ingest`）。"""
    return await get_default_ingestor().ingest(
        event_type, source, payload, owner_entity_id, entity_ids, dedup_key, conn=conn
    )


async def claim_next_event(
    worker_id: str,
    *,
    lease_seconds: float | None = None,
    conn: asyncpg.Connection | None = None,
) -> ClaimedEvent | None:
    return await get_default_ingestor().claim_next_event(
        worker_id, lease_seconds=lease_seconds, conn=conn
    )


async def advance_event(
    event_id: UUID,
    to_state: str | None = None,
    *,
    error: BaseException | None = None,
    lease_owner: str | None = None,
    retry_delay_seconds: float | None = None,
    conn: asyncpg.Connection | None = None,
) -> str:
    return await get_default_ingestor().advance(
        event_id,
        to_state,
        error=error,
        lease_owner=lease_owner,
        retry_delay_seconds=retry_delay_seconds,
        conn=conn,
    )


async def complete_event(
    event_id: UUID,
    *,
    lease_owner: str | None = None,
    conn: asyncpg.Connection | None = None,
) -> str:
    return await get_default_ingestor().complete_event(
        event_id, lease_owner=lease_owner, conn=conn
    )


async def fail_event(
    event_id: UUID,
    error: BaseException,
    *,
    lease_owner: str | None = None,
    conn: asyncpg.Connection | None = None,
) -> str:
    return await get_default_ingestor().fail_event(
        event_id, error, lease_owner=lease_owner, conn=conn
    )


async def replay_event(event_id: UUID, *, conn: asyncpg.Connection | None = None) -> str:
    return await get_default_ingestor().replay_event(event_id, conn=conn)


async def recover_stale_events(
    *, grace_seconds: float = 0.0, conn: asyncpg.Connection | None = None
) -> int:
    return await get_default_ingestor().recover_stale_events(
        grace_seconds=grace_seconds, conn=conn
    )


async def drain_events(
    handler: EventHandler,
    *,
    worker_id: str,
    batch_size: int = 25,
    lease_seconds: float | None = None,
    conn: asyncpg.Connection | None = None,
) -> int:
    return await get_default_ingestor().drain_events(
        handler,
        worker_id=worker_id,
        batch_size=batch_size,
        lease_seconds=lease_seconds,
        conn=conn,
    )


__all__ = [
    "EVENT_TYPES",
    "TASK_STATES",
    "REPLAYABLE_STATES",
    "MEMORY_TYPES",
    "CONFIDENCE_THRESHOLD",
    "GATE_ALLOW",
    "GATE_NEEDS_CONFIRMATION",
    "GATE_REJECT",
    "MemoryEventError",
    "PermanentEventError",
    "MemoryEventConflictError",
    "MemoryEventNotFoundError",
    "EventStateConflict",
    "EventLeaseLost",
    "MemoryCandidate",
    "GateDecision",
    "IngestResult",
    "ClaimedEvent",
    "MemoryEventIngestor",
    "can_transition",
    "backoff_seconds",
    "resolve_failure_state",
    "detect_sensitivity",
    "extract_candidates",
    "policy_gate",
    "get_default_ingestor",
    "ingest_event",
    "claim_next_event",
    "advance_event",
    "complete_event",
    "fail_event",
    "replay_event",
    "recover_stale_events",
    "drain_events",
]