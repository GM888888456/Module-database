"""事件桥接层单元测试：事件生产 → ingest → 提取 → 门 → 审计 全链（假连接，无真实 DB）。

覆盖：7 类 emit 生产者、EVENT_INGEST 审计（含 dedup 命中）、process 全链
（CREATE 写入审计 / 待确认 / 冲突拒绝 / 隔离拒绝 / writer 错误）、
REVISE 审计辅助、drain handler 去重累积与错误升级。
"""

from __future__ import annotations

import json
from contextlib import asynccontextmanager
from uuid import UUID, uuid4

import pytest

from amo_data.event_bridge import (
    EmitResult,
    EventBridge,
    audit_memory_write,
    emit_agent_handoff,
    emit_conversation_turn,
    emit_decision_made,
    emit_file_changed,
    emit_incident_resolved,
    emit_task_completed,
    emit_user_correction,
    process_claimed_event,
)
from amo_data.memory_events import (
    EVENT_TYPES,
    ClaimedEvent,
    MemoryEventError,
    MemoryEventIngestor,
)

CONTRACT_EVENT_TYPES = {
    "ConversationTurn",
    "TaskCompleted",
    "DecisionMade",
    "UserCorrection",
    "FileChanged",
    "AgentHandoff",
    "IncidentResolved",
}


# ---------------------------------------------------------------------------
# 脚本化假 asyncpg 连接（与 test_memory_events_unit.py 同款，保持测试自包含）。
# ---------------------------------------------------------------------------


class _FakeTransaction:
    async def __aenter__(self) -> None:
        return None

    async def __aexit__(self, exc_type, exc, tb) -> bool:
        return False


class FakeConnection:
    def __init__(self, script: dict | None = None) -> None:
        self.script = dict(script or {})
        self.queries: list[tuple[str, tuple]] = []

    def _response(self, sql: str, args: tuple):
        for key, responder in self.script.items():
            if key in sql:
                return responder(sql, args) if callable(responder) else responder
        raise AssertionError(f"no scripted response for SQL: {sql!r} args={args!r}")

    async def fetchrow(self, sql, *args):
        self.queries.append((sql, args))
        return self._response(sql, args)

    async def fetch(self, sql, *args):
        self.queries.append((sql, args))
        resp = self._response(sql, args)
        return list(resp) if resp is not None else []

    async def execute(self, sql, *args):
        self.queries.append((sql, args))
        return "INSERT 0 1" if sql.strip().upper().startswith("INSERT") else "UPDATE 1"

    def transaction(self):
        return _FakeTransaction()

    def sql_texts(self) -> list[str]:
        return [sql for sql, _ in self.queries]


def audit_rows(conn: FakeConnection) -> list[tuple]:
    """audit_events INSERT 的参数元组列表。

    参数顺序：(principal_id, action, resource_type, resource_id, outcome,
    reason_code, request_id, metadata_json)
    """
    return [args for sql, args in conn.queries if "INSERT INTO audit_events" in sql]


def audit_meta(args: tuple) -> dict:
    return json.loads(args[7])


def claimed_event(
    payload: dict,
    *,
    event_id: UUID | None = None,
    event_type: str = "ConversationTurn",
    dedup_key: str = "k1",
) -> ClaimedEvent:
    return ClaimedEvent(
        id=event_id or uuid4(),
        event_type=event_type,
        source="chat",
        dedup_key=dedup_key,
        payload=payload,
        owner_entity_id=None,
        entity_ids=(),
        attempts=1,
        max_attempts=5,
        lease_owner="w1",
    )


# ---------------------------------------------------------------------------
# 生产者：emit → ingest + EVENT_INGEST 审计
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_emit_conversation_turn_ingests_and_audits():
    event_id = uuid4()
    conn = FakeConnection({
        "INSERT INTO memory_events": {"id": event_id, "task_state": "queued"},
    })
    result = await emit_conversation_turn(
        {"text": "我们决定采用方案B。"},
        owner_entity_id=uuid4(),
        dedup_key="conv:42",
        conn=conn,
    )
    assert isinstance(result, EmitResult)
    assert result.created and result.event_id == event_id
    assert result.task_state == "queued" and result.dedup_key == "conv:42"

    insert_args = conn.queries[0][1]
    assert insert_args[0] == "ConversationTurn"
    assert insert_args[1] == "conv:42"
    assert insert_args[2] == "conversation"  # 默认 source

    audits = audit_rows(conn)
    assert len(audits) == 1
    args = audits[0]
    assert args[1] == "EVENT_INGEST"
    assert args[2] == "MEMORY_EVENT"
    assert args[3] == str(event_id)
    assert args[4] == "ALLOW"
    meta = audit_meta(args)
    assert meta["event_type"] == "ConversationTurn"
    assert meta["dedup_key"] == "conv:42"
    assert meta["dedup_hit"] is False


@pytest.mark.asyncio
async def test_emit_dedup_hit_marks_audit_metadata():
    event_id = uuid4()
    conn = FakeConnection({
        "INSERT INTO memory_events": None,
        "WHERE dedup_key": {
            "id": event_id,
            "event_type": "ConversationTurn",
            "task_state": "queued",
        },
    })
    result = await emit_conversation_turn({"text": "重复消息"}, dedup_key="conv:42", conn=conn)
    assert not result.created
    assert result.event_id == event_id
    meta = audit_meta(audit_rows(conn)[0])
    assert meta["dedup_hit"] is True


@pytest.mark.asyncio
async def test_emit_string_payload_wrapped_as_text():
    conn = FakeConnection({
        "INSERT INTO memory_events": {"id": uuid4(), "task_state": "queued"},
    })
    await emit_user_correction("我不喜欢香菜", dedup_key="c1", conn=conn)
    insert_args = conn.queries[0][1]
    assert json.loads(insert_args[3]) == {"text": "我不喜欢香菜"}
    assert insert_args[0] == "UserCorrection"
    assert insert_args[2] == "correction"


@pytest.mark.asyncio
async def test_emit_validates_payload_type():
    conn = FakeConnection()
    with pytest.raises(TypeError):
        await emit_conversation_turn(42, conn=conn)  # type: ignore[arg-type]
    assert conn.queries == []  # 校验失败不触库


@pytest.mark.asyncio
async def test_all_seven_emits_cover_contract_event_types():
    conn = FakeConnection({
        "INSERT INTO memory_events": {"id": None, "task_state": "queued"},
    })
    # 每行返回独立 id，便于断言。
    ids = iter(uuid4() for _ in range(7))

    def insert_responder(sql, args):
        return {"id": next(ids), "task_state": "queued"}

    conn.script["INSERT INTO memory_events"] = insert_responder

    await emit_conversation_turn({"text": "a"}, conn=conn)
    await emit_user_correction({"text": "b"}, conn=conn)
    await emit_task_completed({"text": "c"}, conn=conn)
    await emit_decision_made({"text": "d"}, conn=conn)
    await emit_file_changed({"text": "e"}, conn=conn)
    await emit_agent_handoff({"text": "f"}, conn=conn)
    await emit_incident_resolved({"text": "g"}, conn=conn)

    inserts = [args for sql, args in conn.queries if "INSERT INTO memory_events" in sql]
    assert len(inserts) == 7
    emitted_types = {args[0] for args in inserts}
    # 054 七类生产者齐备；057 扩展类型由平台 emit_interest_expressed 等覆盖。
    assert emitted_types == CONTRACT_EVENT_TYPES
    assert emitted_types < set(EVENT_TYPES)
    sources = {args[2] for args in inserts}
    assert {"conversation", "correction", "task_runner", "decision",
            "file_watcher", "handoff", "incident"} <= sources
    assert len(audit_rows(conn)) == 7  # 每条事件一条 EVENT_INGEST 审计


# ---------------------------------------------------------------------------
# 消费者：提取 → 门 → writer → 审计 全链
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_full_chain_emit_claim_process_with_writer():
    """事件生产 → ingest → claim → 提取 → 门 → writer 写入 → CREATE 审计。"""
    event_id = uuid4()
    conn = FakeConnection({
        "INSERT INTO memory_events": {"id": event_id, "task_state": "queued"},
        "FOR UPDATE SKIP LOCKED": {"id": event_id},
        "attempts = attempts + 1": {
            "id": event_id,
            "event_type": "ConversationTurn",
            "source": "conversation",
            "dedup_key": "conv:42",
            "payload": {"text": "会议决定：采用方案B，下周一上线。"},
            "owner_entity_id": None,
            "entity_ids": [],
            "attempts": 1,
            "max_attempts": 5,
        },
    })

    @asynccontextmanager
    async def factory():
        yield conn

    ingestor = MemoryEventIngestor(connection_factory=factory)
    bridge = EventBridge(ingestor=ingestor)

    emitted = await bridge.emit(
        "ConversationTurn",
        {"text": "会议决定：采用方案B，下周一上线。"},
        source="conversation",
        dedup_key="conv:42",
        conn=conn,
    )
    assert emitted.created

    event = await ingestor.claim_next_event("w1", conn=conn)
    assert event is not None
    assert event.dedup_key == "conv:42"  # 来源绑定随认领传递

    written: list = []

    async def writer(candidate):
        written.append(candidate)
        return "mem-1"

    result = await bridge.process_claimed_event(event, writer=writer, conn=conn)
    assert result.event_id == event_id
    assert result.allowed == 1 and result.held == 0 and result.rejected == 0
    outcome = result.outcomes[0]
    assert outcome.candidate.memory_type == "decision"
    assert outcome.decision.action == "allow"
    assert outcome.resource_id == "mem-1"
    assert len(written) == 1
    # 来源绑定：候选回指事件与 dedup_key
    assert outcome.candidate.source["dedup_key"] == "conv:42"
    assert outcome.candidate.source["event_type"] == "ConversationTurn"

    audits = audit_rows(conn)
    assert len(audits) == 2  # EVENT_INGEST + CREATE
    create_audit = audits[1]
    assert create_audit[1] == "CREATE"
    assert create_audit[2] == "MEMORY"
    assert create_audit[3] == "mem-1"
    assert create_audit[4] == "ALLOW"
    meta = audit_meta(create_audit)
    assert meta["event_id"] == str(event_id)
    assert meta["content_hash"] == outcome.candidate.content_hash
    assert meta["epistemic_status"] == "observed"


@pytest.mark.asyncio
async def test_process_low_confidence_held_and_audited():
    conn = FakeConnection()
    event = claimed_event({"text": "他可能下周回来，也许吧，我不确定。"})
    result = await process_claimed_event(event, conn=conn)
    assert result.held == 1 and result.allowed == 0
    assert result.outcomes[0].candidate.memory_type == "unconfirmed"

    audits = audit_rows(conn)
    assert len(audits) == 1
    args = audits[0]
    assert args[1] == "MEMORY_CANDIDATE"
    assert args[2] == "MEMORY_EVENT"
    assert args[4] == "DENY"
    assert args[5] == "needs_confirmation"
    assert audit_meta(args)["gate_reasons"]


@pytest.mark.asyncio
async def test_process_duplicate_rejected_and_conflict_audited():
    conn = FakeConnection()
    first = claimed_event({"text": "决定采用方案A"}, dedup_key="e1")
    first_result = await process_claimed_event(first, conn=conn)
    known = {first_result.outcomes[0].candidate.content_hash}

    second = claimed_event({"text": "决定采用方案A"}, dedup_key="e2")
    second_result = await process_claimed_event(second, known_hashes=known, conn=conn)
    assert second_result.rejected == 1

    args = audit_rows(conn)[-1]
    assert args[4] == "DENY"
    assert args[5] == "duplicate_content"  # 冲突/重复解决审计
    assert audit_meta(args)["dedup_key"] == "e2"


@pytest.mark.asyncio
async def test_process_owner_isolation_rejected():
    conn = FakeConnection()
    event = claimed_event({"text": "决定采用方案A"})
    result = await process_claimed_event(
        event, authorized_owners=["other-owner"], conn=conn
    )
    # owner 为 None 时不触发隔离检查（候选未绑定 owner）
    assert result.allowed == 1

    owner_event = ClaimedEvent(
        id=uuid4(), event_type="ConversationTurn", source="chat", dedup_key="k",
        payload={"text": "决定采用方案A", "owner_entity_id": "u1"},
        owner_entity_id=None, entity_ids=(), attempts=1, max_attempts=5,
        lease_owner="w1",
    )
    result2 = await process_claimed_event(
        owner_event, authorized_owners=["u2"], conn=conn
    )
    assert result2.rejected == 1
    args = audit_rows(conn)[-1]
    assert args[5] == "owner_not_in_authorized_scope"


@pytest.mark.asyncio
async def test_process_writer_error_audited_and_counted():
    conn = FakeConnection()
    event = claimed_event({"text": "决定采用方案A"})

    async def boom(candidate):
        raise RuntimeError("store down")

    result = await process_claimed_event(event, writer=boom, conn=conn)
    assert result.errored == 1 and result.allowed == 0
    assert result.outcomes[0].error is not None

    args = audit_rows(conn)[-1]
    assert args[4] == "ERROR"
    assert args[5] == "RuntimeError"
    assert "store down" in audit_meta(args)["write_error"]


@pytest.mark.asyncio
async def test_process_no_candidates_no_audits():
    conn = FakeConnection()
    event = claimed_event({"count": 3})
    result = await process_claimed_event(event, conn=conn)
    assert result.outcomes == ()
    assert audit_rows(conn) == []


# ---------------------------------------------------------------------------
# 审计辅助与 drain handler 胶水
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_audit_memory_write_helper_for_updates():
    conn = FakeConnection()
    await audit_memory_write(
        "REVISE", "mem-9",
        metadata={"reason": "user correction"},
        request_id="req-1",
        conn=conn,
    )
    args = audit_rows(conn)[0]
    assert args[1] == "REVISE"
    assert args[2] == "MEMORY"
    assert args[3] == "mem-9"
    assert args[4] == "ALLOW"
    assert args[6] == "req-1"


@pytest.mark.asyncio
async def test_drain_handler_accumulates_hashes_and_escalates_errors():
    conn = FakeConnection()
    bridge = EventBridge()

    async def writer(candidate):
        return "mem-x"

    handler = bridge.make_drain_handler(writer=writer)

    first = await handler(claimed_event({"text": "决定采用方案A"}, dedup_key="e1"), conn=conn)
    assert first.allowed == 1

    # 同一内容再次出现：进程内去重集合命中 → 冲突拒绝并审计
    second = await handler(claimed_event({"text": "决定采用方案A"}, dedup_key="e2"), conn=conn)
    assert second.rejected == 1
    assert audit_rows(conn)[-1][5] == "duplicate_content"

    # writer 错误升级为 MemoryEventError → 管线分诊 retry/dead_letter
    async def boom(candidate):
        raise RuntimeError("store down")

    failing_handler = bridge.make_drain_handler(writer=boom)
    with pytest.raises(MemoryEventError):
        await failing_handler(
            claimed_event({"text": "决定采用方案B"}, dedup_key="e3"), conn=conn
        )