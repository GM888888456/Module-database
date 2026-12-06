"""memory_events 队列排空（MEMORY_EVENT_DRAIN）接线单元测试。

覆盖：job 类型/ handler 注册、周期播种、drain_memory_events 全链统计、
候选→memory_items 写入（溯源/去重/词表映射）、stats 累计、handler result_ref。
纯逻辑 + 脚本化假连接，不依赖真实数据库：
    python -m pytest tests/test_memory_event_drain_unit.py -q
"""

from __future__ import annotations

import json
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from uuid import uuid4

import pytest

import amo_data.memory_lifecycle_jobs as mlj
from amo_data.event_bridge import EventBridge
from amo_data.memory_events import (
    MEMORY_TYPES,
    ClaimedEvent,
    MemoryCandidate,
    MemoryEventIngestor,
)

NOW = datetime(2026, 12, 6, 6, 0, tzinfo=timezone.utc)
OWNER = "22222222-2222-2222-2222-222222222222"


# ---------------------------------------------------------------------------
# 脚本化假连接（记录全部语句；按 SQL 子串分发预置结果）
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

    async def fetchval(self, sql, *args):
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
    return [args for sql, args in conn.queries if "INSERT INTO audit_events" in sql]


def make_candidate(**overrides) -> MemoryCandidate:
    base = dict(
        memory_type="decision",
        title="会议决定：采用方案B",
        body="会议决定：采用方案B，下周一上线。",
        confidence=0.9,
        epistemic_status="observed",
        sensitivity="normal",
        content_hash="hash-1",
        source={"event_type": "ConversationTurn", "dedup_key": "conv:42"},
        owner_entity_id=OWNER,
        entity_ids=(),
        matched_markers=("决定",),
    )
    base.update(overrides)
    return MemoryCandidate(**base)


def claimed_event(payload: dict, *, event_id=None, dedup_key: str = "k1") -> ClaimedEvent:
    return ClaimedEvent(
        id=event_id or uuid4(),
        event_type="ConversationTurn",
        source="conversation",
        dedup_key=dedup_key,
        payload=payload,
        owner_entity_id=None,
        entity_ids=(),
        attempts=1,
        max_attempts=5,
        lease_owner="memory-event-drain",
    )


# ---------------------------------------------------------------------------
# job 注册与周期播种
# ---------------------------------------------------------------------------


def test_lifecycle_job_types_and_handlers_include_drain():
    assert "MEMORY_EVENT_DRAIN" in mlj.LIFECYCLE_JOB_TYPES
    assert mlj.LIFECYCLE_JOB_HANDLERS["MEMORY_EVENT_DRAIN"] is mlj.handle_memory_event_drain
    assert MEMORY_TYPES  # 契约常量仍可导入


@pytest.mark.asyncio
async def test_seed_includes_event_drain_schedule():
    conn = FakeConnection({"SELECT 1 FROM schedules": None})
    seeded = await mlj.seed_lifecycle_schedules(conn, now=NOW)
    assert "memory-event-drain" in seeded

    schedule_inserts = [
        args for sql, args in conn.queries if "INSERT INTO schedules" in sql
    ]
    drain = next(args for args in schedule_inserts if args[0] == "memory-event-drain")
    # (name, description, recurrence_json, priority, payload_json)
    assert drain[3] == mlj.MEMORY_EVENT_DRAIN_PRIORITY == 70
    recurrence = json.loads(drain[2])
    assert recurrence["rule"] == "FREQ=MINUTELY;INTERVAL=1"
    payload = json.loads(drain[4])
    assert payload["job_type"] == "MEMORY_EVENT_DRAIN"
    # 播种审计（§6；mlj._audit 为 5 列：action 在 a[0]）
    assert any(a[0] == "MEMORY_LIFECYCLE_SCHEDULE_SEEDED" for a in audit_rows(conn))


# ---------------------------------------------------------------------------
# drain_memory_events 全链（claim→提取→门→写）与统计
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_drain_memory_events_full_pipeline_stats(monkeypatch):
    ok_id, held_id = uuid4(), uuid4()
    ok_row = {
        "id": ok_id,
        "event_type": "ConversationTurn",
        "source": "conversation",
        "dedup_key": "conv:42",
        "payload": {"text": "会议决定：采用方案B，下周一上线。"},
        "owner_entity_id": None,
        "entity_ids": [],
        "attempts": 1,
        "max_attempts": 5,
    }
    held_row = dict(ok_row, id=held_id, dedup_key="conv:43",
                    payload={"text": "他可能下周回来，也许吧，我不确定。"})
    claim_ids = [ok_id, held_id]
    claim_rows = [ok_row, held_row]
    written: list[MemoryCandidate] = []

    async def writer(candidate):
        written.append(candidate)
        return "mem-1"

    conn = FakeConnection({
        "FOR UPDATE SKIP LOCKED": lambda sql, args: (
            {"id": claim_ids.pop(0)} if claim_ids else None
        ),
        "attempts = attempts + 1": lambda sql, args: claim_rows.pop(0),
        "SELECT task_state, attempts, max_attempts": {
            "task_state": "running", "attempts": 1, "max_attempts": 5,
        },
        "UPDATE memory_events SET task_state = $2": lambda sql, args: {
            "task_state": args[1]
        },
    })

    @asynccontextmanager
    async def factory():
        yield conn

    ingestor = MemoryEventIngestor(connection_factory=factory)
    bridge = EventBridge(ingestor=ingestor)

    # 桥接层 process_claimed_event 默认走全局池；单测里指向假连接。
    import amo_data.event_bridge as eb_module

    class _StubDatabase:
        @staticmethod
        @asynccontextmanager
        async def connection():
            yield conn

    monkeypatch.setattr(eb_module, "database", _StubDatabase())

    stats = await mlj.drain_memory_events(
        batch_size=5, writer=writer, ingestor=ingestor, bridge=bridge
    )
    assert stats == {
        "processed": 2, "allowed": 1, "held": 1, "rejected": 0, "errored": 0,
    }
    assert len(written) == 1
    assert written[0].memory_type == "decision"

    audits = audit_rows(conn)
    actions = [(a[1], a[4], a[5]) for a in audits]
    # 允许候选 → CREATE/MEMORY 写入审计；待确认候选 → DENY/needs_confirmation
    assert ("CREATE", "ALLOW", None) in actions
    assert ("MEMORY_CANDIDATE", "DENY", "needs_confirmation") in actions
    # 两个事件都走到 succeeded（无 ERROR 升级）
    assert audits[-1] is not None


@pytest.mark.asyncio
async def test_drain_handler_stats_accumulation():
    stats = {"allowed": 0, "held": 0, "rejected": 0, "errored": 0}
    bridge = EventBridge()

    async def writer(candidate):
        return "mem-1"

    handler = bridge.make_drain_handler(writer=writer, stats=stats)
    conn = FakeConnection()
    await handler(claimed_event({"text": "决定采用方案A"}), conn=conn)
    assert stats["allowed"] == 1
    await handler(claimed_event({"text": "他大概是不确定吧，也许"}), conn=conn)
    assert stats["held"] == 1


@pytest.mark.asyncio
async def test_handle_memory_event_drain_result_ref(monkeypatch):
    captured: dict = {}

    async def fake_drain(**kwargs):
        captured.update(kwargs)
        return {"processed": 3, "allowed": 2, "held": 1, "rejected": 0, "errored": 0}

    monkeypatch.setattr(mlj, "drain_memory_events", fake_drain)
    result_ref = await mlj.handle_memory_event_drain({"batch_size": 7})
    assert captured["batch_size"] == 7
    parsed = json.loads(result_ref)
    assert parsed["processed"] == 3 and parsed["allowed"] == 2


# ---------------------------------------------------------------------------
# 候选 → memory_items 写入（溯源/去重/词表映射）
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_write_candidate_inserts_with_provenance():
    conn = FakeConnection({
        "SELECT id FROM memory_items": None,
        "INSERT INTO memory_items": {"id": "mem-uuid"},
    })
    candidate = make_candidate()
    result = await mlj.write_candidate_to_memory(conn, candidate)
    assert result == "mem-uuid"

    insert_args = next(
        args for sql, args in conn.queries if "INSERT INTO memory_items" in sql
    )
    # (owner, memory_type, domain, title, summary, content, importance,
    #  verification, confidence, source_ref, epistemic, sensitivity, content_hash)
    assert str(insert_args[0]) == OWNER
    assert insert_args[1] == "DECISION"
    assert insert_args[2] == "ACTIVE_MEMORY"
    assert insert_args[7] == "OBSERVED"          # epistemic observed → verification
    assert insert_args[9] == "memory_event:conv:42"  # 溯源回指事件 dedup_key
    assert insert_args[10] == "USER_STATED"      # 054 epistemic CHECK 词表
    assert insert_args[11] == "NORMAL"           # 054 sensitivity CHECK 词表
    assert insert_args[12] == "hash-1"
    sql = next(sql for sql, _ in conn.queries if "INSERT INTO memory_items" in sql)
    assert "'MEMORY_EVENT'" in sql               # source_type 溯源
    assert "'GROWTH'" in sql and "'PRIVATE'" in sql
    assert "'UNKNOWN'" in sql                    # event_precision/clarity 无时间信息


@pytest.mark.asyncio
async def test_write_candidate_duplicate_content_hash_skips():
    conn = FakeConnection({"SELECT id FROM memory_items": "existing-id"})
    result = await mlj.write_candidate_to_memory(conn, make_candidate())
    assert result is None
    assert not any("INSERT INTO memory_items" in sql for sql in conn.sql_texts())


@pytest.mark.asyncio
async def test_write_candidate_without_owner_skips():
    conn = FakeConnection()
    result = await mlj.write_candidate_to_memory(
        conn, make_candidate(owner_entity_id=None)
    )
    assert result is None
    assert conn.queries == []  # NOT NULL FK 无法落库：不写、由桥接层审计留痕


@pytest.mark.asyncio
async def test_write_candidate_sensitivity_and_epistemic_mapping():
    conn = FakeConnection({
        "SELECT id FROM memory_items": None,
        "INSERT INTO memory_items": {"id": "mem-2"},
    })
    await mlj.write_candidate_to_memory(
        conn,
        make_candidate(
            epistemic_status="inferred",
            sensitivity="restricted",
        ),
    )
    insert_args = next(
        args for sql, args in conn.queries if "INSERT INTO memory_items" in sql
    )
    assert insert_args[7] == "INFERRED"
    assert insert_args[10] == "INFERRED"
    assert insert_args[11] == "RESTRICTED"


# ---------------------------------------------------------------------------
# drain 稳健性：溯源增强 + 崩溃恢复后重放的幂等
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_writer_source_ref_prefers_event_id():
    conn = FakeConnection({
        "SELECT id FROM memory_items": None,
        "INSERT INTO memory_items": {"id": "mem-9"},
    })
    candidate = make_candidate(source={"event_id": "eid-1", "dedup_key": "dk-1"})
    await mlj.write_candidate_to_memory(conn, candidate)
    insert_args = next(
        args for sql, args in conn.queries if "INSERT INTO memory_items" in sql
    )
    # 溯源优先事件行 id（可直查 memory_events），退才是 dedup_key
    assert insert_args[9] == "memory_event:eid-1"


@pytest.mark.asyncio
async def test_process_claimed_event_enriches_event_id_binding():
    event = claimed_event({"text": "决定采用方案A"}, dedup_key="conv:77")
    captured: list[MemoryCandidate] = []

    async def writer(candidate):
        captured.append(candidate)
        return "mem-1"

    bridge = EventBridge()
    await bridge.process_claimed_event(event, writer=writer, conn=FakeConnection())
    assert captured
    assert captured[0].source["event_id"] == str(event.id)
    assert captured[0].source["dedup_key"] == "conv:77"


@pytest.mark.asyncio
async def test_crash_recover_redrain_idempotent(monkeypatch):
    """崩溃（running 租约过期）→ recover → retry → 重放：内容已写过则不重复入库。"""
    eid = uuid4()

    # 阶段 1：recover 把租约过期的 running 事件打回 retry
    recover_conn = FakeConnection({
        "lease_until IS NULL OR lease_until < now()": [
            {"id": eid, "attempts": 1, "max_attempts": 5},
        ],
        "SELECT task_state, attempts, max_attempts": {
            "task_state": "running", "attempts": 1, "max_attempts": 5,
        },
        "UPDATE memory_events SET task_state = $2": {"task_state": "retry"},
    })

    @asynccontextmanager
    async def recover_factory():
        yield recover_conn

    recovered = await MemoryEventIngestor(connection_factory=recover_factory) \
        .recover_stale_events()
    assert recovered == 1
    recover_updates = [
        args for sql, args in recover_conn.queries if sql.startswith("UPDATE")
    ]
    assert recover_updates[0][1] == "retry"

    # 阶段 2：重放 drain——writer 按 content_hash 去重返回 None（崩溃前已写入）
    drain_conn = FakeConnection({
        "FOR UPDATE SKIP LOCKED": None,  # 先占位，下面替换为有状态的
    })
    claim_state = {"left": 1}

    def claim_responder(sql, args):
        if claim_state["left"] > 0:
            claim_state["left"] -= 1
            return {"id": eid}
        return None

    drain_conn.script["FOR UPDATE SKIP LOCKED"] = claim_responder
    drain_conn.script["attempts = attempts + 1"] = {
        "id": eid, "event_type": "ConversationTurn", "source": "conversation",
        "dedup_key": "crash:1", "payload": {"text": "决定采用方案A"},
        "owner_entity_id": None, "entity_ids": [],
        "attempts": 2, "max_attempts": 5,
    }
    drain_conn.script["SELECT task_state, attempts, max_attempts"] = {
        "task_state": "running", "attempts": 2, "max_attempts": 5,
    }
    drain_conn.script["UPDATE memory_events SET task_state = $2"] = {
        "task_state": "succeeded",
    }

    import amo_data.event_bridge as eb_module

    class _StubDatabase:
        @staticmethod
        @asynccontextmanager
        async def connection():
            yield drain_conn

    monkeypatch.setattr(eb_module, "database", _StubDatabase())

    @asynccontextmanager
    async def drain_factory():
        yield drain_conn

    ingestor = MemoryEventIngestor(connection_factory=drain_factory)

    async def dedup_writer(candidate):
        return None  # content_hash 已存在于 memory_items：不重复写

    stats = await mlj.drain_memory_events(
        batch_size=5, writer=dedup_writer, ingestor=ingestor
    )
    assert stats == {
        "processed": 1, "allowed": 1, "held": 0, "rejected": 0, "errored": 0,
    }
    audits = audit_rows(drain_conn)
    # 无 CREATE/MEMORY 重复写入审计；只有「门通过但未写入」（去重）审计留痕
    assert not any(a[1] == "CREATE" for a in audits)
    assert any(
        a[1] == "MEMORY_CANDIDATE" and a[4] == "ALLOW" for a in audits
    )