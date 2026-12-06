"""事件桥接层：把真实消息/任务流接入主动记忆事件管线（§2.1 事件监听）。

``memory_events`` 提供 ingest/提取/门/状态机，本模块补上**生产者**与**审计**：

* 生产者：``emit_conversation_turn`` / ``emit_user_correction`` /
  ``emit_task_completed`` / ``emit_decision_made`` / ``emit_file_changed`` /
  ``emit_agent_handoff`` / ``emit_incident_resolved`` —— 插件或路由在对话轮次、
  任务完成、用户纠正、文件变更、交接、事件解决发生时调用，事件经
  :meth:`MemoryEventIngestor.ingest` 幂等写入 ``memory_events``（queued），
  并同步写 audit_events（EVENT_INGEST，含 dedup 命中标记）。
* 消费者：:meth:`EventBridge.process_claimed_event` 对已认领事件执行
  提取 → 策略门 → （可选）writer 写入钩子，并对**每个候选的每个门结论**
  写审计（写入/更新/冲突解决全覆盖，§6）。
* 调度器胶水：:meth:`EventBridge.make_drain_handler` 生成
  ``drain_events(handler=...)`` 可直接使用的 handler，进程内累积
  content_hash 去重集合，writer 错误升级为事件重试。

audit_events 动作词汇（resource_type / action / outcome / reason_code）：

============================  ==============  ============  ==========================  ==============================
场景                          action          resource_type outcome  reason_code        说明
============================  ==============  ============  ==========================  ==============================
事件入库（含幂等吸收）        EVENT_INGEST    MEMORY_EVENT  ALLOW                     metadata.dedup_hit 标记重复
候选门通过且 writer 已写入    CREATE          MEMORY        ALLOW                     resource_id=记忆 id
候选门通过但未写（无 writer） MEMORY_CANDIDATE MEMORY_EVENT  ALLOW                     路由检查模式
低置信度/待确认               MEMORY_CANDIDATE MEMORY_EVENT  DENY    needs_confirmation 进待确认区，不覆盖已确认
去重/冲突/隔离/敏感拒绝       MEMORY_CANDIDATE MEMORY_EVENT  DENY    <门 reason_code>  冲突解决审计
writer 异常                   MEMORY_CANDIDATE MEMORY_EVENT  ERROR   <异常类型名>      不中断其余候选
存储层就地更新/修订           REVISE          MEMORY        ALLOW                     经 audit_memory_write 辅助
============================  ==============  ============  ==========================  ==============================

writer 契约::

    async def writer(candidate: MemoryCandidate) -> str | None:
        # 写入/合并候选记忆，返回存储资源 id（如 memory id）；未写返回 None。
        # 就地更新（REVISE）语义由存储层自行审计（见 write_routes.py 约定），
        # 或调用 :meth:`EventBridge.audit_memory_write` 统一补记。

用法（路由/插件）::

    from amo_data.event_bridge import emit_conversation_turn

    await emit_conversation_turn(
        {"text": user_text, "role": "user"},
        owner_entity_id=owner, entity_ids=(entity,), dedup_key=f"turn:{turn_id}",
        principal_id=principal.id, request_id=request_id,
    )

用法（调度器 worker）::

    from amo_data.memory_events import drain_events
    from amo_data.event_bridge import get_default_bridge

    await drain_events(
        get_default_bridge().make_drain_handler(writer=write_candidate),
        worker_id="memory-worker-1",
    )
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import asyncpg

from amo_data.db import database
from amo_data.memory_events import (
    GATE_ALLOW,
    GATE_NEEDS_CONFIRMATION,
    GATE_REJECT,
    ClaimedEvent,
    GateDecision,
    MemoryCandidate,
    MemoryEventError,
    MemoryEventIngestor,
    EventHandler,
    extract_candidates,
    policy_gate,
)

#: writer 钩子：接收候选记忆，写入/合并后返回存储资源 id；未写返回 None。
CandidateWriter = Callable[[MemoryCandidate], Awaitable[str | None]]

DEFAULT_SOURCES: dict[str, str] = {
    "ConversationTurn": "conversation",
    "UserCorrection": "correction",
    "TaskCompleted": "task_runner",
    "DecisionMade": "decision",
    "FileChanged": "file_watcher",
    "AgentHandoff": "handoff",
    "IncidentResolved": "incident",
    "InterestExpressed": "interest",
    "ScheduleMentioned": "schedule",
    "EmotionTriggered": "emotion",
    "PromiseMade": "promise",
}


def _normalize_payload(payload: dict[str, Any] | str) -> dict[str, Any]:
    """生产者便捷：字符串 payload 包装为 ``{"text": ...}``；其余必须是 dict。"""
    if isinstance(payload, str):
        return {"text": payload}
    if not isinstance(payload, dict):
        raise TypeError("payload must be a dict or a str (wrapped as {'text': ...})")
    return payload


@dataclass(frozen=True)
class EmitResult:
    """事件生产结果（ingest 幂等语义见 :class:`amo_data.memory_events.IngestResult`）。"""

    event_id: UUID
    dedup_key: str
    created: bool
    task_state: str


@dataclass(frozen=True)
class CandidateOutcome:
    """单个候选的处理结果：门结论 + writer 返回 + 错误。"""

    candidate: MemoryCandidate
    decision: GateDecision
    resource_id: str | None
    error: str | None


@dataclass(frozen=True)
class ProcessResult:
    """一个事件的提取/门/写入汇总。

    ``errored > 0`` 时调用方（如 drain handler）应升级事件为重试/死信。
    """

    event_id: UUID
    outcomes: tuple[CandidateOutcome, ...]
    allowed: int
    held: int
    rejected: int
    errored: int


class EventBridge:
    """事件生产（emit）与消费处理（process）桥接，含 audit_events 全量审计。"""

    def __init__(self, ingestor: MemoryEventIngestor | None = None) -> None:
        self._ingestor = ingestor or MemoryEventIngestor()

    @property
    def ingestor(self) -> MemoryEventIngestor:
        return self._ingestor

    @asynccontextmanager
    async def _unit_of_work(
        self, conn: asyncpg.Connection | None
    ) -> AsyncIterator[asyncpg.Connection]:
        """注入连接时直接复用（加入调用方事务）；否则自取连接并包事务，
        保证 ingest 与其审计原子落库。"""
        if conn is not None:
            yield conn
            return
        async with database.connection() as acquired:
            async with acquired.transaction():
                yield acquired

    # -- 审计 ---------------------------------------------------------------

    async def _audit(
        self,
        conn: asyncpg.Connection,
        *,
        action: str,
        resource_type: str,
        resource_id: str | None,
        outcome: str,
        principal_id: UUID | None = None,
        reason_code: str | None = None,
        request_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        await conn.execute(
            """
            INSERT INTO audit_events
                (principal_id, action, resource_type, resource_id, outcome,
                 reason_code, request_id, metadata)
            VALUES ($1,$2,$3,$4,$5,$6,$7,$8::jsonb)
            """,
            principal_id, action, resource_type, resource_id, outcome,
            reason_code, request_id,
            json.dumps(metadata or {}, ensure_ascii=False),
        )

    async def audit_memory_write(
        self,
        action: str,
        resource_id: str,
        *,
        metadata: dict[str, Any] | None = None,
        principal_id: UUID | None = None,
        request_id: str | None = None,
        outcome: str = "ALLOW",
        reason_code: str | None = None,
        conn: asyncpg.Connection | None = None,
    ) -> None:
        """存储层写入/更新审计辅助（action 用既有词汇 CREATE/REVISE，
        resource_type='MEMORY'；对齐 write_routes.py 的审计约定）。"""
        async with self._unit_of_work(conn) as conn:
            await self._audit(
                conn,
                action=action,
                resource_type="MEMORY",
                resource_id=resource_id,
                outcome=outcome,
                principal_id=principal_id,
                reason_code=reason_code,
                request_id=request_id,
                metadata=metadata,
            )

    def _candidate_metadata(
        self,
        event: ClaimedEvent,
        candidate: MemoryCandidate,
        decision: GateDecision,
        error: str | None = None,
    ) -> dict[str, Any]:
        metadata: dict[str, Any] = {
            "event_id": str(event.id),
            "event_type": event.event_type,
            "dedup_key": event.dedup_key,
            "memory_type": candidate.memory_type,
            "confidence": candidate.confidence,
            "epistemic_status": candidate.epistemic_status,
            "sensitivity": candidate.sensitivity,
            "content_hash": candidate.content_hash,
            "gate_action": decision.action,
            "gate_reasons": list(decision.reasons),
            "source_binding": candidate.source,
        }
        if error is not None:
            metadata["write_error"] = error
        return metadata

    # -- 生产者：事件入库 + EVENT_INGEST 审计 ---------------------------------

    async def emit(
        self,
        event_type: str,
        payload: dict[str, Any] | str,
        *,
        source: str | None = None,
        owner_entity_id: Any = None,
        entity_ids: Any = (),
        dedup_key: str | None = None,
        principal_id: UUID | None = None,
        request_id: str | None = None,
        conn: asyncpg.Connection | None = None,
    ) -> EmitResult:
        """生产一条事件：幂等写入 memory_events（queued）并审计 EVENT_INGEST。

        ``dedup_key`` 缺省时由 ingest 生成 ``auto:<uuid>``（无跨调用去重）；
        需要 at-least-once 幂等的生产者必须自带稳定 dedup_key。
        """
        body = _normalize_payload(payload)
        bound_source = source or DEFAULT_SOURCES.get(event_type, "unknown")
        async with self._unit_of_work(conn) as conn:
            result = await self._ingestor.ingest(
                event_type,
                bound_source,
                body,
                owner_entity_id,
                entity_ids,
                dedup_key,
                conn=conn,
            )
            await self._audit(
                conn,
                action="EVENT_INGEST",
                resource_type="MEMORY_EVENT",
                resource_id=str(result.event_id),
                outcome="ALLOW",
                principal_id=principal_id,
                request_id=request_id,
                metadata={
                    "event_type": event_type,
                    "source": bound_source,
                    "dedup_key": result.dedup_key,
                    "dedup_hit": not result.created,
                    "task_state": result.task_state,
                    "owner_entity_id": str(owner_entity_id) if owner_entity_id else None,
                },
            )
            return EmitResult(
                event_id=result.event_id,
                dedup_key=result.dedup_key,
                created=result.created,
                task_state=result.task_state,
            )

    # -- 消费者：提取 → 门 → writer → 逐项审计 --------------------------------

    async def process_claimed_event(
        self,
        event: ClaimedEvent,
        *,
        writer: CandidateWriter | None = None,
        known_hashes: frozenset[str] = frozenset(),
        authorized_owners: Any = None,
        principal_id: UUID | None = None,
        request_id: str | None = None,
        conn: asyncpg.Connection | None = None,
    ) -> ProcessResult:
        """处理已认领事件：extract_candidates → policy_gate →（可选）writer，
        每个候选结论写一条 audit_events（写入/待确认/冲突拒绝/错误）。

        ``known_hashes`` 由调用方提供（跨事件去重集合，建议复用候选
        content_hash）；``authorized_owners`` 触发 owner 隔离检查。
        writer 异常不中断其余候选，记 ERROR 审计并在 ``ProcessResult.errored``
        中计数，由调用方决定是否重试该事件。
        """
        candidates = extract_candidates(
            event.payload,
            event_type=event.event_type,
            source=event.source,
            dedup_key=event.dedup_key,
            owner_entity_id=event.owner_entity_id,
            entity_ids=event.entity_ids,
        )
        # 溯源增强：事件行 id 写进候选来源绑定（writer 据此生成 source_ref，
        # 可从记忆行直接回指 memory_events 原始行）。
        for candidate in candidates:
            candidate.source["event_id"] = str(event.id)
        outcomes: list[CandidateOutcome] = []
        allowed = held = rejected = errored = 0

        async with self._unit_of_work(conn) as conn:
            for candidate in candidates:
                decision = policy_gate(
                    candidate,
                    known_hashes=known_hashes,
                    authorized_owners=authorized_owners,
                )
                resource_id: str | None = None
                error_text: str | None = None
                if decision.action == GATE_ALLOW and writer is not None:
                    try:
                        written = await writer(candidate)
                        resource_id = str(written) if written is not None else None
                    except Exception as error:  # noqa: BLE001 - 单候选失败不拖垮整事件
                        error_text = f"{type(error).__name__}: {error}"[:500]

                if decision.action == GATE_ALLOW and error_text is None:
                    if resource_id is not None:
                        # 候选已写入记忆存储：审计 CREATE/MEMORY（写入审计）。
                        audit_action, resource_type = "CREATE", "MEMORY"
                        audit_resource_id, outcome, reason_code = resource_id, "ALLOW", None
                        allowed += 1
                    else:
                        # 门通过但无 writer（路由检查模式）：只审计门结论。
                        audit_action, resource_type = "MEMORY_CANDIDATE", "MEMORY_EVENT"
                        audit_resource_id, outcome, reason_code = str(event.id), "ALLOW", None
                        allowed += 1
                elif error_text is not None:
                    audit_action, resource_type = "MEMORY_CANDIDATE", "MEMORY_EVENT"
                    audit_resource_id = str(event.id)
                    outcome, reason_code = "ERROR", error_text.split(":", 1)[0][:80]
                    errored += 1
                elif decision.action == GATE_NEEDS_CONFIRMATION:
                    audit_action, resource_type = "MEMORY_CANDIDATE", "MEMORY_EVENT"
                    audit_resource_id = str(event.id)
                    outcome, reason_code = "DENY", "needs_confirmation"
                    held += 1
                else:
                    # reject：去重/冲突解决、隔离、restricted 敏感拒绝均在此审计。
                    audit_action, resource_type = "MEMORY_CANDIDATE", "MEMORY_EVENT"
                    audit_resource_id = str(event.id)
                    outcome = "DENY"
                    reason_code = decision.reasons[0] if decision.reasons else GATE_REJECT
                    rejected += 1

                await self._audit(
                    conn,
                    action=audit_action,
                    resource_type=resource_type,
                    resource_id=audit_resource_id,
                    outcome=outcome,
                    principal_id=principal_id,
                    reason_code=reason_code,
                    request_id=request_id,
                    metadata=self._candidate_metadata(event, candidate, decision, error_text),
                )
                outcomes.append(
                    CandidateOutcome(
                        candidate=candidate,
                        decision=decision,
                        resource_id=resource_id,
                        error=error_text,
                    )
                )

        return ProcessResult(
            event_id=event.id,
            outcomes=tuple(outcomes),
            allowed=allowed,
            held=held,
            rejected=rejected,
            errored=errored,
        )

    # -- 调度器胶水 ------------------------------------------------------------

    def make_drain_handler(
        self,
        *,
        writer: CandidateWriter | None = None,
        authorized_owners: Any = None,
        principal_id: UUID | None = None,
        request_id: str | None = None,
        stats: dict[str, int] | None = None,
    ) -> EventHandler:
        """生成 ``drain_events(handler=...)`` 可用的 handler。

        进程内累积已允许候选的 content_hash（跨事件去重）；存在 ERROR
        候选时抛 :class:`MemoryEventError`，由管线分诊为 retry/dead_letter
        （at-least-once：重放时已写入候选依赖存储层去重合并）。

        ``stats`` 给定时按候选结论累计 ``allowed/held/rejected/errored``
        （调度器作业用它把计数放进 result_ref）。
        """
        seen_hashes: set[str] = set()

        async def handle(
            event: ClaimedEvent, *, conn: asyncpg.Connection | None = None
        ) -> ProcessResult:
            result = await self.process_claimed_event(
                event,
                writer=writer,
                known_hashes=frozenset(seen_hashes),
                authorized_owners=authorized_owners,
                principal_id=principal_id,
                request_id=request_id,
                conn=conn,
            )
            for outcome in result.outcomes:
                if outcome.decision.action == GATE_ALLOW and outcome.error is None:
                    seen_hashes.add(outcome.candidate.content_hash)
            if stats is not None:
                stats["allowed"] = stats.get("allowed", 0) + result.allowed
                stats["held"] = stats.get("held", 0) + result.held
                stats["rejected"] = stats.get("rejected", 0) + result.rejected
                stats["errored"] = stats.get("errored", 0) + result.errored
            if result.errored:
                raise MemoryEventError(
                    f"{result.errored} candidate write error(s) while processing event {event.id}"
                )
            return result

        return handle


# ---------------------------------------------------------------------------
# 模块级生产者接口（供插件/路由直接调用）
# ---------------------------------------------------------------------------

_default_bridge: EventBridge | None = None


def get_default_bridge() -> EventBridge:
    """惰性单例（使用全局数据库连接池）。"""
    global _default_bridge
    if _default_bridge is None:
        _default_bridge = EventBridge()
    return _default_bridge


def _emit_wrapper(event_type: str, default_source: str, func_name: str):
    """为 7 类契约事件生成统一签名的模块级生产者函数。"""

    async def emit(
        payload: dict[str, Any] | str,
        *,
        owner_entity_id: Any = None,
        entity_ids: Any = (),
        dedup_key: str | None = None,
        source: str | None = default_source,
        principal_id: UUID | None = None,
        request_id: str | None = None,
        conn: asyncpg.Connection | None = None,
    ) -> EmitResult:
        return await get_default_bridge().emit(
            event_type,
            payload,
            source=source,
            owner_entity_id=owner_entity_id,
            entity_ids=entity_ids,
            dedup_key=dedup_key,
            principal_id=principal_id,
            request_id=request_id,
            conn=conn,
        )

    emit.__name__ = func_name
    emit.__doc__ = f"生产一条 {event_type} 事件（幂等写入 memory_events 并审计）。"
    return emit


emit_conversation_turn = _emit_wrapper("ConversationTurn", "conversation", "emit_conversation_turn")
emit_user_correction = _emit_wrapper("UserCorrection", "correction", "emit_user_correction")
emit_task_completed = _emit_wrapper("TaskCompleted", "task_runner", "emit_task_completed")
emit_decision_made = _emit_wrapper("DecisionMade", "decision", "emit_decision_made")
emit_file_changed = _emit_wrapper("FileChanged", "file_watcher", "emit_file_changed")
emit_agent_handoff = _emit_wrapper("AgentHandoff", "handoff", "emit_agent_handoff")
emit_incident_resolved = _emit_wrapper("IncidentResolved", "incident", "emit_incident_resolved")
emit_interest_expressed = _emit_wrapper("InterestExpressed", "interest", "emit_interest_expressed")
emit_schedule_mentioned = _emit_wrapper("ScheduleMentioned", "schedule", "emit_schedule_mentioned")
emit_emotion_triggered = _emit_wrapper("EmotionTriggered", "emotion", "emit_emotion_triggered")
emit_promise_made = _emit_wrapper("PromiseMade", "promise", "emit_promise_made")


async def process_claimed_event(
    event: ClaimedEvent,
    *,
    writer: CandidateWriter | None = None,
    known_hashes: frozenset[str] = frozenset(),
    authorized_owners: Any = None,
    principal_id: UUID | None = None,
    request_id: str | None = None,
    conn: asyncpg.Connection | None = None,
) -> ProcessResult:
    """处理已认领事件（等价 :meth:`EventBridge.process_claimed_event`）。"""
    return await get_default_bridge().process_claimed_event(
        event,
        writer=writer,
        known_hashes=known_hashes,
        authorized_owners=authorized_owners,
        principal_id=principal_id,
        request_id=request_id,
        conn=conn,
    )


async def audit_memory_write(
    action: str,
    resource_id: str,
    *,
    metadata: dict[str, Any] | None = None,
    principal_id: UUID | None = None,
    request_id: str | None = None,
    outcome: str = "ALLOW",
    reason_code: str | None = None,
    conn: asyncpg.Connection | None = None,
) -> None:
    """存储层写入/更新审计辅助（CREATE/REVISE + MEMORY）。"""
    await get_default_bridge().audit_memory_write(
        action,
        resource_id,
        metadata=metadata,
        principal_id=principal_id,
        request_id=request_id,
        outcome=outcome,
        reason_code=reason_code,
        conn=conn,
    )


__all__ = [
    "DEFAULT_SOURCES",
    "CandidateWriter",
    "EmitResult",
    "CandidateOutcome",
    "ProcessResult",
    "EventBridge",
    "get_default_bridge",
    "emit_conversation_turn",
    "emit_user_correction",
    "emit_task_completed",
    "emit_decision_made",
    "emit_file_changed",
    "emit_agent_handoff",
    "emit_incident_resolved",
    "emit_interest_expressed",
    "emit_schedule_mentioned",
    "emit_emotion_triggered",
    "emit_promise_made",
    "process_claimed_event",
    "audit_memory_write",
]