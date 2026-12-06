"""主动记忆事件管线单元测试（纯逻辑 + 脚本化假连接，不依赖真实数据库）。

覆盖：054 契约枚举、dedup 幂等入库、状态机、指数退避、失败分诊/死信/重放、
滞留恢复、候选记忆提取、策略门。
"""

from __future__ import annotations

import json
from contextlib import asynccontextmanager
from uuid import UUID, uuid4

import pytest

from amo_data.memory_events import (
    EPISTEMIC_STATUS_TO_STORE,
    SENSITIVITY_TO_STORE,
    EVENT_TYPES,
    TASK_STATES,
    EventStateConflict,
    IngestResult,
    MemoryCandidate,
    MemoryEventConflictError,
    MemoryEventIngestor,
    PermanentEventError,
    backoff_seconds,
    can_transition,
    detect_sensitivity,
    extract_candidates,
    policy_gate,
    resolve_failure_state,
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
#: 057 深化捕获扩展（插件侧路由产生）。
DEEPENED_EVENT_TYPES = {
    "InterestExpressed",
    "ScheduleMentioned",
    "EmotionTriggered",
    "PromiseMade",
}
#: 065 上下文检索引擎扩展（记忆更新三步产出，context_retrieval.py 同常量）。
CONTEXT_ENGINE_EVENT_TYPES = {
    "MessageReceived",
    "ConversationSummarized",
    "RelationExtracted",
}
CONTRACT_TASK_STATES = {
    "queued", "running", "retry", "succeeded", "failed", "dead_letter",
}


# ---------------------------------------------------------------------------
# 脚本化假 asyncpg 连接：按 SQL 子串匹配返回预置结果，并记录全部查询。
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
        return "UPDATE 1"

    def transaction(self):
        return _FakeTransaction()

    def sql_texts(self) -> list[str]:
        return [sql for sql, _ in self.queries]


def make_ingestor(conn: FakeConnection) -> MemoryEventIngestor:
    @asynccontextmanager
    async def factory():
        yield conn

    return MemoryEventIngestor(connection_factory=factory)


def make_candidate(**overrides) -> MemoryCandidate:
    base = dict(
        memory_type="decision",
        title="t",
        body="b",
        confidence=0.9,
        epistemic_status="observed",
        sensitivity="normal",
        content_hash="h1",
        source={},
        owner_entity_id=None,
        entity_ids=(),
        matched_markers=(),
    )
    base.update(overrides)
    return MemoryCandidate(**base)


# ---------------------------------------------------------------------------
# 契约与纯逻辑
# ---------------------------------------------------------------------------


def test_contract_enums_match_migration_054():
    # 054 核心七类始终保留（057 只做扩展）；六态不变。
    assert CONTRACT_EVENT_TYPES <= set(EVENT_TYPES)
    assert set(TASK_STATES) == CONTRACT_TASK_STATES
    assert len(CONTRACT_EVENT_TYPES) == 7
    assert len(TASK_STATES) == 6


def test_event_types_include_deepened_capture_057():
    # 054 七类 + 057 深化四类 + 065 上下文引擎三类；契约常量与迁移 CHECK 一致。
    assert set(EVENT_TYPES) == (
        CONTRACT_EVENT_TYPES | DEEPENED_EVENT_TYPES | CONTEXT_ENGINE_EVENT_TYPES
    )
    assert len(EVENT_TYPES) == 14
    assert set(TASK_STATES) == CONTRACT_TASK_STATES


def test_interest_event_fallback_preference_candidate():
    # InterestExpressed 即使文本无标记：事件类型本身就是路由信号 → preference 候选。
    candidates = extract_candidates(
        {"text": "咖啡喝起来真不错"}, event_type="InterestExpressed"
    )
    assert candidates
    preference = candidates[0]
    assert preference.memory_type == "preference"
    assert preference.matched_markers == ("event_type_signal",)
    assert preference.confidence >= 0.85  # 0.75 + 0.10 兴趣事件加成
    assert preference.epistemic_status == "observed"


def test_promise_and_schedule_marker_routing():
    promise = extract_candidates(
        {"text": "我答应你每周都去"}, event_type="PromiseMade"
    )
    assert any(c.memory_type == "decision" for c in promise)
    decision = next(c for c in promise if c.memory_type == "decision")
    assert decision.confidence >= 0.9  # 0.80 + 0.10 承诺加成

    schedule = extract_candidates(
        {"text": "周末待会儿一起去"}, event_type="ScheduleMentioned"
    )
    assert any(c.memory_type == "timeline" for c in schedule)


def test_emotion_event_no_forced_memory_candidates():
    # EmotionTriggered：情景记录进事件队列，但不强行产出记忆候选（路由保守）。
    assert extract_candidates({"text": "今天好难过"}, event_type="EmotionTriggered") == []


def test_store_vocabulary_mappings_cover_candidate_values():
    # 候选 epistemic_status/sensitivity 必须能映射到 054 facts 的 CHECK 值。
    assert set(EPISTEMIC_STATUS_TO_STORE) == {"observed", "inferred", "unconfirmed"}
    assert set(EPISTEMIC_STATUS_TO_STORE.values()) <= {
        "USER_STATED", "SOURCE_VERIFIED", "DERIVED", "INFERRED", "UNKNOWN",
    }
    assert set(SENSITIVITY_TO_STORE) == {"normal", "sensitive", "restricted"}
    assert set(SENSITIVITY_TO_STORE.values()) <= {
        "NORMAL", "SENSITIVE", "CONFIDENTIAL", "RESTRICTED",
    }


def test_state_machine_transitions():
    assert can_transition("queued", "running")
    assert can_transition("retry", "running")
    for target in ("succeeded", "failed", "retry", "dead_letter"):
        assert can_transition("running", target)
    assert can_transition("failed", "queued")   # 可重放
    assert can_transition("dead_letter", "queued")  # 死信可重放
    assert not can_transition("succeeded", "queued")  # 终态
    assert not can_transition("succeeded", "running")
    assert not can_transition("queued", "succeeded")
    assert not can_transition("queued", "failed")
    assert not can_transition("running", "queued")
    assert not can_transition("retry", "queued")
    assert not can_transition("failed", "succeeded")


def test_backoff_is_exponential_and_capped():
    assert backoff_seconds(1) == 2.0
    assert backoff_seconds(2) == 4.0
    assert backoff_seconds(3) == 8.0
    assert backoff_seconds(0) == 2.0  # attempts<1 按 1 处理
    assert backoff_seconds(11) == 2048.0
    assert backoff_seconds(12) == 3600.0  # 封顶
    assert backoff_seconds(50) == 3600.0
    sequence = [backoff_seconds(i) for i in range(1, 30)]
    assert sequence == sorted(sequence)  # 单调不减


def test_failure_resolution_permanent_vs_retryable():
    assert resolve_failure_state(1, 5, PermanentEventError("poison")) == "failed"
    assert resolve_failure_state(1, 5, RuntimeError("db timeout")) == "retry"
    assert resolve_failure_state(5, 5, RuntimeError("db timeout")) == "dead_letter"
    assert resolve_failure_state(6, 5, None) == "dead_letter"


# ---------------------------------------------------------------------------
# 候选提取
# ---------------------------------------------------------------------------


def test_extract_decision_candidate_with_source_binding():
    payload = {
        "text": "会议决定：采用方案B，下周一上线。",
        "event_type": "DecisionMade",
        "source": "chat",
        "dedup_key": "k1",
    }
    candidates = extract_candidates(payload)
    assert candidates
    decision = next(c for c in candidates if c.memory_type == "decision")
    assert decision.confidence >= 0.7
    assert decision.epistemic_status in ("observed", "inferred")
    assert decision.source["event_type"] == "DecisionMade"
    assert decision.source["source"] == "chat"
    assert decision.source["dedup_key"] == "k1"
    assert "方案B" in decision.body


def test_extract_kwargs_override_payload_binding():
    candidates = extract_candidates(
        {"text": "我们决定采用增量迁移方案。"},
        event_type="DecisionMade",
        source="task_runner",
        dedup_key="d1",
        owner_entity_id="owner-1",
        entity_ids=("e1",),
    )
    decision = next(c for c in candidates if c.memory_type == "decision")
    assert decision.source["event_type"] == "DecisionMade"
    assert decision.source["dedup_key"] == "d1"
    assert decision.owner_entity_id == "owner-1"
    assert decision.entity_ids == ("e1",)


def test_extract_uncertain_content_is_low_confidence_unconfirmed():
    candidates = extract_candidates({"text": "他可能下周回来，也许吧，我不确定。"})
    assert candidates
    assert all(c.confidence < 0.7 for c in candidates)
    assert all(c.epistemic_status == "unconfirmed" for c in candidates)
    assert all(c.memory_type == "unconfirmed" for c in candidates)


def test_extract_user_correction_preference_is_observed():
    candidates = extract_candidates(
        {"text": "我不喜欢香菜，喜欢喝美式。"}, event_type="UserCorrection"
    )
    preference = next(c for c in candidates if c.memory_type == "preference")
    assert preference.confidence >= 0.85  # 0.75 + 0.15 用户纠正加成
    assert preference.epistemic_status == "observed"


def test_extract_incident_experience_candidate():
    candidates = extract_candidates(
        {"text": "故障原因是连接池耗尽，后来把 max_size 调到 20 解决了。"},
        event_type="IncidentResolved",
    )
    experience = next(c for c in candidates if c.memory_type == "experience")
    assert experience.confidence >= 0.7


def test_extract_timeline_with_explicit_date():
    candidates = extract_candidates({"text": "2026-11-20 搬迁到新办公室。"})
    timeline = next(c for c in candidates if c.memory_type == "timeline")
    assert timeline.confidence >= 0.7  # 基础 0.65 + 显式日期加成


def test_extract_sensitive_and_restricted_patterns():
    restricted = extract_candidates({"text": "我的密码是 Amo2026!，我习惯用密码管理器。"})
    assert restricted[0].sensitivity == "restricted"
    sensitive = extract_candidates({"text": "我的手机号是 13800001111，一直用这个号。"})
    assert sensitive[0].sensitivity == "sensitive"


def test_detect_sensitivity_declared_override():
    assert detect_sensitivity("普通文本", payload={"restricted": True}) == "restricted"
    assert detect_sensitivity("普通文本", payload={"sensitivity": "sensitive"}) == "sensitive"
    assert detect_sensitivity("普通文本") == "normal"


def test_extract_no_text_returns_empty():
    assert extract_candidates({"count": 3, "flag": True}) == []


def test_extract_requires_dict_payload():
    with pytest.raises(TypeError):
        extract_candidates("not-a-dict")  # type: ignore[arg-type]


def test_content_hash_is_stable_and_body_specific():
    a = extract_candidates({"text": "决定采用方案A"})[0]
    a_again = extract_candidates({"text": "决定采用方案A"})[0]
    b = extract_candidates({"text": "决定采用方案B"})[0]
    assert a.content_hash == a_again.content_hash
    assert a.content_hash != b.content_hash


def test_extract_nested_message_payload():
    payload = {"turns": [{"role": "user", "text": "我决定以后每天早晨跑步。"}]}
    candidates = extract_candidates(payload)
    assert any(c.memory_type == "decision" for c in candidates)


# ---------------------------------------------------------------------------
# 策略门
# ---------------------------------------------------------------------------


def test_gate_allows_high_confidence_normal():
    decision = policy_gate(make_candidate())
    assert decision.action == "allow"
    assert decision.reasons == ()


def test_gate_low_confidence_needs_confirmation():
    decision = policy_gate(make_candidate(confidence=0.5, epistemic_status="unconfirmed"))
    assert decision.action == "needs_confirmation"
    assert "low_confidence" in decision.reasons
    assert "unconfirmed_epistemic_status" in decision.reasons


def test_gate_sensitive_needs_confirmation():
    decision = policy_gate(make_candidate(sensitivity="sensitive"))
    assert decision.action == "needs_confirmation"
    assert "sensitive_content_requires_review" in decision.reasons


def test_gate_restricted_rejected_unless_approved():
    decision = policy_gate(make_candidate(sensitivity="restricted"))
    assert decision.action == "reject"
    assert "restricted_sensitivity_requires_human_approval" in decision.reasons
    approved = policy_gate(make_candidate(sensitivity="restricted"), allow_restricted=True)
    assert approved.action == "allow"


def test_gate_duplicate_content_rejected():
    decision = policy_gate(make_candidate(content_hash="abc"), known_hashes=frozenset({"abc"}))
    assert decision.action == "reject"
    assert "duplicate_content" in decision.reasons


def test_gate_owner_isolation():
    decision = policy_gate(make_candidate(owner_entity_id="u1"), authorized_owners=["u2"])
    assert decision.action == "reject"
    assert "owner_not_in_authorized_scope" in decision.reasons
    allowed = policy_gate(make_candidate(owner_entity_id="u1"), authorized_owners=["u1"])
    assert allowed.action == "allow"


# ---------------------------------------------------------------------------
# 幂等入库（dedup）
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_ingest_inserts_queued_with_dedup_key():
    event_id = uuid4()
    conn = FakeConnection({
        "INSERT INTO memory_events": {"id": event_id, "task_state": "queued"},
    })
    result = await make_ingestor(conn).ingest(
        "ConversationTurn",
        "chat",
        {"text": "hi"},
        owner_entity_id=uuid4(),
        entity_ids=[uuid4()],
        dedup_key="conv:42",
    )
    assert isinstance(result, IngestResult)
    assert result.created and result.event_id == event_id and result.task_state == "queued"
    sql, args = conn.queries[0]
    assert "ON CONFLICT (dedup_key) DO NOTHING" in sql
    assert "'queued'" in sql
    assert args[0] == "ConversationTurn"
    assert args[1] == "conv:42"
    assert json.loads(args[3]) == {"text": "hi"}


@pytest.mark.asyncio
async def test_ingest_dedup_hit_returns_existing_event():
    event_id = uuid4()
    conn = FakeConnection({
        "INSERT INTO memory_events": None,
        "WHERE dedup_key": {
            "id": event_id,
            "event_type": "ConversationTurn",
            "task_state": "queued",
        },
    })
    result = await make_ingestor(conn).ingest(
        "ConversationTurn", "chat", {"text": "again"}, dedup_key="conv:42"
    )
    assert not result.created
    assert result.event_id == event_id


@pytest.mark.asyncio
async def test_ingest_conflict_on_different_event_type():
    conn = FakeConnection({
        "INSERT INTO memory_events": None,
        "WHERE dedup_key": {
            "id": uuid4(),
            "event_type": "TaskCompleted",
            "task_state": "succeeded",
        },
    })
    with pytest.raises(MemoryEventConflictError):
        await make_ingestor(conn).ingest("ConversationTurn", "chat", {}, dedup_key="k")


@pytest.mark.asyncio
async def test_ingest_validates_event_type_and_payload():
    ingestor = make_ingestor(FakeConnection())
    with pytest.raises(ValueError):
        await ingestor.ingest("BogusType", "chat", {})
    with pytest.raises(TypeError):
        await ingestor.ingest("ConversationTurn", "chat", "not-a-dict")
    with pytest.raises(ValueError):
        await ingestor.ingest("ConversationTurn", "", {})


@pytest.mark.asyncio
async def test_ingest_generates_auto_dedup_key_when_missing():
    conn = FakeConnection({
        "INSERT INTO memory_events": {"id": uuid4(), "task_state": "queued"},
    })
    result = await make_ingestor(conn).ingest("FileChanged", "watcher", {}, dedup_key=None)
    assert result.created
    _, args = conn.queries[0]
    assert args[1].startswith("auto:")


# ---------------------------------------------------------------------------
# 状态机推进 / 完成 / 失败分诊 / 重放 / 恢复
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_advance_infers_queued_to_running():
    conn = FakeConnection({
        "SELECT task_state, attempts, max_attempts": {
            "task_state": "queued", "attempts": 0, "max_attempts": 5,
        },
        "UPDATE memory_events SET task_state = $2": {"task_state": "running"},
    })
    state = await make_ingestor(conn).advance(uuid4())  # advance(event_id) 单参调用
    assert state == "running"


@pytest.mark.asyncio
async def test_advance_rejects_illegal_transition_before_update():
    conn = FakeConnection({
        "SELECT task_state, attempts, max_attempts": {
            "task_state": "succeeded", "attempts": 1, "max_attempts": 5,
        },
    })
    with pytest.raises(EventStateConflict):
        await make_ingestor(conn).advance(uuid4(), "running")
    assert not any("UPDATE" in sql for sql in conn.sql_texts())


@pytest.mark.asyncio
async def test_advance_cas_conflict_raises():
    conn = FakeConnection({
        "SELECT task_state, attempts, max_attempts": {
            "task_state": "running", "attempts": 1, "max_attempts": 5,
        },
        "UPDATE memory_events SET task_state = $2": None,
    })
    with pytest.raises(EventStateConflict):
        await make_ingestor(conn).advance(uuid4(), "succeeded")


@pytest.mark.asyncio
async def test_complete_event_clears_lease_with_owner_cas():
    conn = FakeConnection({
        "SELECT task_state, attempts, max_attempts": {
            "task_state": "running", "attempts": 1, "max_attempts": 5,
        },
        "UPDATE memory_events SET task_state = $2": {"task_state": "succeeded"},
    })
    state = await make_ingestor(conn).complete_event(uuid4(), lease_owner="w1")
    assert state == "succeeded"
    sql, args = conn.queries[-1]
    assert "lease_owner = NULL" in sql
    assert "lease_until = NULL" in sql
    assert "lease_owner = $4" in sql
    assert args[-1] == "w1"


@pytest.mark.asyncio
async def test_fail_event_transient_goes_retry_with_backoff():
    conn = FakeConnection({
        "SELECT task_state, attempts, max_attempts": {
            "task_state": "running", "attempts": 2, "max_attempts": 5,
        },
        "UPDATE memory_events SET task_state = $2": {"task_state": "retry"},
    })
    state = await make_ingestor(conn).fail_event(uuid4(), RuntimeError("db timeout"))
    assert state == "retry"
    sql, args = conn.queries[-1]
    assert "available_at = now()" in sql
    assert "interval '1 second'" in sql
    assert args[3] == 4.0  # backoff_seconds(2)
    assert args[4].startswith("RuntimeError")  # last_error 记录


@pytest.mark.asyncio
async def test_fail_event_permanent_goes_failed():
    conn = FakeConnection({
        "SELECT task_state, attempts, max_attempts": {
            "task_state": "running", "attempts": 1, "max_attempts": 5,
        },
        "UPDATE memory_events SET task_state = $2": {"task_state": "failed"},
    })
    state = await make_ingestor(conn).fail_event(uuid4(), PermanentEventError("poison payload"))
    assert state == "failed"
    sql, _ = conn.queries[-1]
    assert "available_at" not in sql  # 永久错误不安排重试


@pytest.mark.asyncio
async def test_fail_event_exhausted_goes_dead_letter():
    conn = FakeConnection({
        "SELECT task_state, attempts, max_attempts": {
            "task_state": "running", "attempts": 5, "max_attempts": 5,
        },
        "UPDATE memory_events SET task_state = $2": {"task_state": "dead_letter"},
    })
    state = await make_ingestor(conn).fail_event(uuid4(), RuntimeError("still failing"))
    assert state == "dead_letter"


@pytest.mark.asyncio
async def test_replay_dead_letter_resets_attempts():
    conn = FakeConnection({
        "SELECT task_state, attempts, max_attempts": {
            "task_state": "dead_letter", "attempts": 5, "max_attempts": 5,
        },
        "UPDATE memory_events SET task_state = $2": {"task_state": "queued"},
    })
    state = await make_ingestor(conn).replay_event(uuid4())
    assert state == "queued"
    sql, _ = conn.queries[-1]
    assert "attempts = 0" in sql


@pytest.mark.asyncio
async def test_replay_succeeded_is_rejected():
    conn = FakeConnection({
        "SELECT task_state, attempts, max_attempts": {
            "task_state": "succeeded", "attempts": 1, "max_attempts": 5,
        },
    })
    with pytest.raises(EventStateConflict):
        await make_ingestor(conn).replay_event(uuid4())


@pytest.mark.asyncio
async def test_replay_queued_is_idempotent_noop():
    conn = FakeConnection({
        "SELECT task_state, attempts, max_attempts": {
            "task_state": "queued", "attempts": 0, "max_attempts": 5,
        },
    })
    state = await make_ingestor(conn).replay_event(uuid4())
    assert state == "queued"
    assert not any("UPDATE" in sql for sql in conn.sql_texts())


@pytest.mark.asyncio
async def test_recover_stale_events_requeues_or_dead_letters():
    u1, u2 = uuid4(), uuid4()
    order = [{"task_state": "dead_letter"}, {"task_state": "retry"}]

    def update_responder(sql, args):
        return order.pop(0)

    conn = FakeConnection({
        "lease_until IS NULL OR lease_until < now()": [
            {"id": u1, "attempts": 5, "max_attempts": 5},
            {"id": u2, "attempts": 1, "max_attempts": 5},
        ],
        "SELECT task_state, attempts, max_attempts": {
            "task_state": "running", "attempts": 1, "max_attempts": 5,
        },
        "UPDATE memory_events SET task_state = $2": update_responder,
    })
    recovered = await make_ingestor(conn).recover_stale_events()
    assert recovered == 2
    updates = [args for sql, args in conn.queries if sql.startswith("UPDATE")]
    assert updates[0][1] == "dead_letter"  # attempts 耗尽
    assert updates[1][1] == "retry"


# ---------------------------------------------------------------------------
# 认领与批量消费
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_claim_next_event_increments_attempts_and_sets_lease():
    event_id = uuid4()
    claimed = {
        "id": event_id,
        "event_type": "ConversationTurn",
        "source": "chat",
        "dedup_key": "conv:42",
        "payload": {"text": "决定上线"},
        "owner_entity_id": None,
        "entity_ids": [],
        "attempts": 1,
        "max_attempts": 5,
    }
    conn = FakeConnection({
        "FOR UPDATE SKIP LOCKED": {"id": event_id},
        "attempts = attempts + 1": claimed,
    })
    event = await make_ingestor(conn).claim_next_event("w1", lease_seconds=90)
    assert event is not None
    assert event.id == event_id
    assert event.dedup_key == "conv:42"
    assert event.attempts == 1
    assert event.payload == {"text": "决定上线"}
    sql, args = conn.queries[-1]
    assert args[1] == "w1"
    assert args[2] == 90.0
    assert "'running'" in sql
    assert "lease_until" in sql


@pytest.mark.asyncio
async def test_claim_next_event_returns_none_when_queue_empty():
    conn = FakeConnection({"FOR UPDATE SKIP LOCKED": None})
    assert await make_ingestor(conn).claim_next_event("w1") is None


@pytest.mark.asyncio
async def test_drain_events_completes_success_and_triages_failures():
    ok_id, bad_id, poison_id = uuid4(), uuid4(), uuid4()

    def full_row(event_id: UUID, event_type: str) -> dict:
        return {
            "id": event_id,
            "event_type": event_type,
            "source": "chat",
            "dedup_key": f"{event_type}:1",
            "payload": {"text": "决定采用方案A"},
            "owner_entity_id": None,
            "entity_ids": [],
            "attempts": 1,
            "max_attempts": 5,
        }

    candidate_ids = [ok_id, bad_id, poison_id]
    candidate_rows = [
        full_row(ok_id, "ConversationTurn"),
        full_row(bad_id, "UserCorrection"),
        full_row(poison_id, "TaskCompleted"),
    ]
    states: list[str] = []

    def claim_candidate_responder(sql, args):
        return {"id": candidate_ids.pop(0)} if candidate_ids else None

    def claim_update_responder(sql, args):
        return candidate_rows.pop(0)

    def advance_responder(sql, args):
        states.append(args[1])
        return {"task_state": args[1]}

    conn = FakeConnection({
        "FOR UPDATE SKIP LOCKED": claim_candidate_responder,
        "attempts = attempts + 1": claim_update_responder,
        "SELECT task_state, attempts, max_attempts": {
            "task_state": "running", "attempts": 1, "max_attempts": 5,
        },
        "UPDATE memory_events SET task_state = $2": advance_responder,
    })

    seen: list[UUID] = []

    async def handler(event):
        seen.append(event.id)
        if event.event_type == "UserCorrection":
            raise RuntimeError("handler exploded")
        if event.event_type == "TaskCompleted":
            raise PermanentEventError("poison payload")

    processed = await make_ingestor(conn).drain_events(handler, worker_id="w1", batch_size=10)
    assert processed == 3
    assert set(seen) == {ok_id, bad_id, poison_id}
    assert "succeeded" in states  # 成功事件
    assert "retry" in states     # 瞬时错误 -> 指数退避重试
    assert "failed" in states    # 永久错误 -> 不重试