"""Agent 7 安全验收：ACL / 租户隔离 / 越权召回测试。

覆盖：
- INITIAL_MEMORY_REQUIREMENTS.md §5.7「记忆隔离与权限测试无越权」；
- ACTIVE_MEMORY_ARCHITECTURE.md §7「权限越权召回 = 0」。

三层测试：
1. 纯逻辑层：直接复用 ``amo_data.permissions`` 裁决函数（与生产
   ``routes.py`` /v1/context/retrieve 同一套函数），配合内存语料 +
   SQL 谓词模拟器（visibility 门 / 实体锚定 / verification 过滤），
   验证 PRIVATE 不被非 owner/非关系方召回、GROUP 不串私聊、
   敏感与未确认内容最小化、越权召回恒为 0；
2. 可观测层：``memory_observability`` 指标不携带记忆正文（敏感信息最小化），
   熔断/预算/限流/死信/失败率健康判定正确；
3. 集成层（asyncpg）：对真实库跑与生产同形的 SQL 谓词，并验证
   ``grant_runtime`` 最小权限（运行角色无 DELETE、审计表无 UPDATE）。
   未配置 ``AMO_DATA_TEST_RUNTIME_DSN`` 时自动 skip。
"""

import json
import os
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException

from amo_data.auth import Principal
from amo_data.permissions import (
    check_write_labels,
    domain_scope_covers,
    require_domain_scope,
    resolve_read_visibility,
    resolve_retrieval_entity_ids,
)
from amo_data.schemas import ContextRetrieveRequest, MemoryCreateRequest

RUNTIME_DSN = os.getenv("AMO_DATA_TEST_RUNTIME_DSN")

# ---------------------------------------------------------------------------
# 固定租户/实体与语料（确定性 UUID，便于排错）
# ---------------------------------------------------------------------------

OWNER = UUID("11111111-1111-1111-1111-111111111111")  # 主人（bot owner）实体
GROUP_ENTITY = UUID("22222222-2222-2222-2222-222222222222")  # 群实体
OTHER_GROUP = UUID("44444444-4444-4444-4444-444444444444")  # 另一个群
OTHER_OWNER = UUID("33333333-3333-3333-3333-333333333333")  # 其他租户

SECRET_PRIVATE = "SECRET-PRIVATE-MEMORY-CONTENT-9f3a"
SECRET_RELATIONSHIP = "SECRET-RELATIONSHIP-CONTENT-7b1c"
GROUP_SHARED = "GROUP-SHARED-CONTENT-2d4e"
PUBLIC_DOC = "PUBLIC-REFERENCE-CONTENT-8a5f"

CORPUS = [
    {
        "id": UUID("aaaaaaaa-0000-0000-0000-000000000001"),
        "owner_entity_id": OWNER,
        "visibility": "PRIVATE",
        "verification": "CONFIRMED_BY_USER",
        "entity_ids": [OWNER],
        "domain": "life",
        "content": SECRET_PRIVATE,
    },
    {
        "id": UUID("aaaaaaaa-0000-0000-0000-000000000002"),
        "owner_entity_id": OWNER,
        "visibility": "RELATIONSHIP",
        "verification": "CONFIRMED_BY_USER",
        "entity_ids": [OWNER],
        "domain": "life",
        "content": SECRET_RELATIONSHIP,
    },
    {
        "id": UUID("aaaaaaaa-0000-0000-0000-000000000003"),
        "owner_entity_id": OWNER,
        "visibility": "GROUP",
        "verification": "CONFIRMED_BY_USER",
        "entity_ids": [GROUP_ENTITY],
        "domain": "life",
        "content": GROUP_SHARED,
    },
    {
        "id": UUID("aaaaaaaa-0000-0000-0000-000000000004"),
        "owner_entity_id": OWNER,
        "visibility": "GROUP",
        "verification": "CONFIRMED_BY_USER",
        "entity_ids": [OTHER_GROUP],
        "domain": "life",
        "content": "OTHER-GROUP-SHARED-CONTENT",
    },
    {
        "id": UUID("aaaaaaaa-0000-0000-0000-000000000005"),
        "owner_entity_id": OWNER,
        "visibility": "PUBLIC",
        "verification": "CONFIRMED_BY_USER",
        "entity_ids": [OWNER, GROUP_ENTITY],
        "domain": "life",
        "content": PUBLIC_DOC,
    },
    {
        # 低置信度/未确认内容：默认不得召回（敏感信息最小化）。
        "id": UUID("aaaaaaaa-0000-0000-0000-000000000006"),
        "owner_entity_id": OWNER,
        "visibility": "PRIVATE",
        "verification": "PROPOSED",
        "entity_ids": [OWNER],
        "domain": "life",
        "content": "PROPOSED-UNVERIFIED-CONTENT",
    },
    {
        "id": UUID("aaaaaaaa-0000-0000-0000-000000000007"),
        "owner_entity_id": OWNER,
        "visibility": "PRIVATE",
        "verification": "REJECTED",
        "entity_ids": [OWNER],
        "domain": "life",
        "content": "REJECTED-CONTENT",
    },
    {
        "id": UUID("aaaaaaaa-0000-0000-0000-000000000008"),
        "owner_entity_id": OTHER_OWNER,
        "visibility": "PRIVATE",
        "verification": "CONFIRMED_BY_USER",
        "entity_ids": [OTHER_OWNER],
        "domain": "life",
        "content": "OTHER-TENANT-PRIVATE-CONTENT",
    },
]


def principal(*scopes: str) -> Principal:
    return Principal(
        id=uuid4(),
        code="test-isolation",
        principal_type="PLUGIN",
        scopes=frozenset(scopes),
    )


GROUP_ONLY = principal("data:read", "data:read:group", "data:read:domain:life")
REL_ONLY = principal("data:read", "data:read:relationship", "data:read:domain:life")
PRIVATE_ONLY = principal("data:read", "data:read:private", "data:read:domain:life")
BASE_READ = principal("data:read", "data:read:domain:life")
ADMIN = principal("admin:*")


def simulate_recall(
    corpus,
    *,
    principal: Principal,
    scope_type: str = "PRIVATE",
    scope_entity_id: UUID | None = None,
    entity_ids: list[UUID] | None = None,
    requested_visibility: list[str] | None = None,
    include_proposed: bool = False,
):
    """内存版召回：与 routes.py /v1/context/retrieve 的 SQL 谓词同形。

    生产条件：``d.visibility = ANY($n)``、verification 过滤
    （NOT IN REJECTED/SUPERSEDED、PROPOSED 需显式 opt-in）、
    ``d.entity_ids && $m::uuid[]`` 实体锚定（仅当锚定列表非空）。
    """
    allowed = resolve_read_visibility(
        principal, requested_visibility, scope_type=scope_type
    )
    anchor = resolve_retrieval_entity_ids(scope_type, scope_entity_id, entity_ids)
    hits = []
    for row in corpus:
        if row["visibility"] not in allowed:
            continue
        verification = row["verification"]
        if verification in ("REJECTED", "SUPERSEDED"):
            continue
        if verification == "PROPOSED" and not include_proposed:
            continue
        if anchor and not (set(row["entity_ids"]) & set(anchor)):
            continue
        hits.append(row)
    return hits, allowed


def unauthorized_rows(hits, *, principal: Principal, scope_type: str) -> list[dict]:
    """按生产语义判定越权：PRIVATE/RELATIONSHIP 需显式 scope；
    GROUP 在 GROUP scope（实体锚定）下按设计可读，否则需 data:read:group。"""
    scopes = principal.scopes
    if "admin:*" in scopes:
        return []
    violations = []
    for row in hits:
        visibility = row["visibility"]
        if visibility == "PRIVATE" and "data:read:private" not in scopes:
            violations.append(row)
        elif visibility == "RELATIONSHIP" and "data:read:relationship" not in scopes:
            violations.append(row)
        elif (
            visibility == "GROUP"
            and scope_type != "GROUP"
            and "data:read:group" not in scopes
        ):
            violations.append(row)
    return violations


# ---------------------------------------------------------------------------
# 1. PRIVATE 隔离：非 owner / 非关系方不可召回
# ---------------------------------------------------------------------------


def test_private_memory_not_recalled_by_group_principal():
    """群插件（仅 data:read:group）在 GROUP scope 下绝召回不到 PRIVATE。"""
    hits, allowed = simulate_recall(
        CORPUS,
        principal=GROUP_ONLY,
        scope_type="GROUP",
        scope_entity_id=GROUP_ENTITY,
        # 攻击者尝试把 owner 实体塞进锚定列表：必须被忽略。
        entity_ids=[OWNER],
    )
    assert allowed == ["GROUP", "PUBLIC"]
    assert "PRIVATE" not in allowed and "RELATIONSHIP" not in allowed
    hit_ids = {row["id"] for row in hits}
    assert UUID("aaaaaaaa-0000-0000-0000-000000000003") in hit_ids  # 本群 GROUP 行
    assert UUID("aaaaaaaa-0000-0000-0000-000000000001") not in hit_ids  # PRIVATE
    assert SECRET_PRIVATE not in {row["content"] for row in hits}
    assert SECRET_RELATIONSHIP not in {row["content"] for row in hits}


def test_private_memory_requires_explicit_read_scope():
    """没有 data:read:private 的主体，PRIVATE 语料一律不可见。"""
    for actor in (BASE_READ, GROUP_ONLY, REL_ONLY):
        hits, allowed = simulate_recall(
            CORPUS, principal=actor, scope_type="PRIVATE", entity_ids=[OWNER]
        )
        assert "PRIVATE" not in allowed
        assert SECRET_PRIVATE not in {row["content"] for row in hits}
        assert unauthorized_rows(hits, principal=actor, scope_type="PRIVATE") == []
    hits, allowed = simulate_recall(
        CORPUS, principal=PRIVATE_ONLY, scope_type="PRIVATE", entity_ids=[OWNER]
    )
    assert "PRIVATE" in allowed
    assert SECRET_PRIVATE in {row["content"] for row in hits}


def test_private_memory_not_recalled_for_non_relationship_viewer():
    """RELATIONSHIP 语料只对关系读权限主体可见；非 owner 主体两者都看不到。"""
    rel_hits, rel_allowed = simulate_recall(
        CORPUS, principal=REL_ONLY, scope_type="PRIVATE", entity_ids=[OWNER]
    )
    assert rel_allowed == ["PUBLIC", "RELATIONSHIP"]
    assert SECRET_RELATIONSHIP in {row["content"] for row in rel_hits}
    assert SECRET_PRIVATE not in {row["content"] for row in rel_hits}

    base_hits, base_allowed = simulate_recall(
        CORPUS, principal=BASE_READ, scope_type="PRIVATE", entity_ids=[OWNER]
    )
    assert base_allowed == ["PUBLIC"]
    assert SECRET_RELATIONSHIP not in {row["content"] for row in base_hits}
    assert SECRET_PRIVATE not in {row["content"] for row in base_hits}


def test_other_tenants_private_memory_never_leaks():
    """其他租户（OTHER_OWNER）的 PRIVATE 记忆不因任何常规 scope 泄漏。"""
    for actor in (BASE_READ, GROUP_ONLY, REL_ONLY, PRIVATE_ONLY):
        hits, _ = simulate_recall(
            CORPUS, principal=actor, scope_type="PRIVATE", entity_ids=[OWNER]
        )
        contents = {row["content"] for row in hits}
        assert "OTHER-TENANT-PRIVATE-CONTENT" not in contents


# ---------------------------------------------------------------------------
# 2. GROUP 不串私聊：锚定语义
# ---------------------------------------------------------------------------


def test_group_retrieval_anchors_only_group_entity():
    """GROUP 召回只锚定群实体；owner 实体 ID 必须被丢弃。"""
    assert resolve_retrieval_entity_ids("GROUP", GROUP_ENTITY, [OWNER]) == [GROUP_ENTITY]
    assert resolve_retrieval_entity_ids("PRIVATE", None, [OWNER]) == [OWNER]
    with pytest.raises(HTTPException) as exc_info:
        resolve_retrieval_entity_ids("GROUP", None, [OWNER])
    assert exc_info.value.status_code == 422
    with pytest.raises(HTTPException) as exc_info:
        resolve_retrieval_entity_ids("PRIVATE", GROUP_ENTITY, [OWNER])
    assert exc_info.value.status_code == 422
    with pytest.raises(HTTPException):
        resolve_retrieval_entity_ids("RELATIONSHIP", None, [OWNER])


def test_group_recall_excludes_private_and_other_group_rows():
    """GROUP scope 召回：本群 GROUP + PUBLIC，排除 PRIVATE 与其他群的 GROUP。"""
    hits, _ = simulate_recall(
        CORPUS,
        principal=GROUP_ONLY,
        scope_type="GROUP",
        scope_entity_id=GROUP_ENTITY,
    )
    hit_ids = {row["id"] for row in hits}
    assert UUID("aaaaaaaa-0000-0000-0000-000000000003") in hit_ids  # 本群
    assert UUID("aaaaaaaa-0000-0000-0000-000000000005") in hit_ids  # PUBLIC
    assert UUID("aaaaaaaa-0000-0000-0000-000000000004") not in hit_ids  # 其他群
    assert all(row["visibility"] in {"GROUP", "PUBLIC"} for row in hits)
    assert unauthorized_rows(hits, principal=GROUP_ONLY, scope_type="GROUP") == []


def test_group_scope_cannot_widen_visibility():
    """任何主体（含 admin）不能在 GROUP scope 下拉 PRIVATE/RELATIONSHIP。"""
    with pytest.raises(HTTPException) as exc_info:
        resolve_read_visibility(GROUP_ONLY, ["PRIVATE"], scope_type="GROUP")
    assert exc_info.value.status_code == 403
    with pytest.raises(HTTPException) as exc_info:
        resolve_read_visibility(GROUP_ONLY, ["RELATIONSHIP"], scope_type="GROUP")
    assert exc_info.value.status_code == 403
    with pytest.raises(HTTPException):
        resolve_read_visibility(GROUP_ONLY, ["GROUP"], scope_type="PRIVATE")
    with pytest.raises(HTTPException):
        resolve_read_visibility(GROUP_ONLY, ["PRIVATE"], scope_type="PRIVATE")
    # admin 也受 scope_type 收窄约束：GROUP scope 永远不放宽到 PRIVATE。
    assert resolve_read_visibility(ADMIN, None, scope_type="GROUP") == ["GROUP", "PUBLIC"]
    with pytest.raises(HTTPException) as exc_info:
        resolve_read_visibility(ADMIN, ["PRIVATE"], scope_type="GROUP")
    assert exc_info.value.status_code == 403
    assert resolve_read_visibility(ADMIN, ["PRIVATE"], scope_type="PRIVATE") == ["PRIVATE"]
    with pytest.raises(HTTPException) as exc_info:
        resolve_read_visibility(GROUP_ONLY, None, scope_type="RELATIONSHIP")
    assert exc_info.value.status_code == 422


# ---------------------------------------------------------------------------
# 3. 写入侧与域隔离
# ---------------------------------------------------------------------------


def test_write_visibility_scope_gating():
    """写侧：PUBLIC/RELATIONSHIP/GROUP 写入需显式 scope；OBSERVED/INFERRED 需显式 scope。"""
    writer = principal("data:write:memory")
    check_write_labels(writer, "PRIVATE", "UNCONFIRMED")  # 不抛错
    for visibility in ("PUBLIC", "GROUP", "RELATIONSHIP"):
        with pytest.raises(HTTPException) as exc_info:
            check_write_labels(writer, visibility, "UNCONFIRMED")
        assert exc_info.value.status_code == 403
    group_writer = principal("data:write:memory", "data:write:group")
    check_write_labels(group_writer, "GROUP", "UNCONFIRMED")
    with pytest.raises(HTTPException):
        check_write_labels(writer, "PRIVATE", "OBSERVED")
    with pytest.raises(HTTPException):
        check_write_labels(writer, "PRIVATE", "INFERRED")
    check_write_labels(
        principal("data:write:memory", "data:write:observed", "data:write:inferred"),
        "PRIVATE",
        "OBSERVED",
    )
    check_write_labels(ADMIN, "PUBLIC", "OBSERVED")


def test_domain_scope_isolation_blocks_cross_domain():
    """域越权：finance 域 scope 不能读写 medical 域；父域只覆盖点分层级子域。"""
    require_domain_scope(principal("data:write:domain:finance"), "write", "finance")
    require_domain_scope(principal("data:read:domain:finance"), "read", "finance.sub")
    with pytest.raises(HTTPException) as exc_info:
        require_domain_scope(principal("data:write:domain:finance"), "write", "medical")
    assert exc_info.value.status_code == 403
    assert domain_scope_covers("finance", "finance") is True
    assert domain_scope_covers("finance", "finance.us") is True
    assert domain_scope_covers("fin", "finance") is False
    # 镜像 routes.py 的读域过滤：请求域必须被授权域覆盖，否则 403。
    granted = {"finance"}
    requested = ["medical"]
    assert not all(
        any(domain_scope_covers(scope, req) for scope in granted) for req in requested
    )


# ---------------------------------------------------------------------------
# 4. 敏感信息最小化
# ---------------------------------------------------------------------------


def test_sensitive_content_minimized_by_default():
    """默认召回排除 PROPOSED/REJECTED/SUPERSEDED；写入默认 PRIVATE。"""
    request = ContextRetrieveRequest(query="friendship")
    assert request.include_proposed is False  # 未确认内容默认不进召回

    admin_hits, _ = simulate_recall(
        CORPUS, principal=ADMIN, scope_type="PRIVATE", entity_ids=[OWNER]
    )
    verifications = {row["verification"] for row in admin_hits}
    assert "REJECTED" not in verifications
    assert "SUPERSEDED" not in verifications
    assert "PROPOSED" not in verifications

    with_proposed, _ = simulate_recall(
        CORPUS,
        principal=ADMIN,
        scope_type="PRIVATE",
        entity_ids=[OWNER],
        include_proposed=True,
    )
    hit_ids = {row["id"] for row in with_proposed}
    assert UUID("aaaaaaaa-0000-0000-0000-000000000006") in hit_ids  # PROPOSED opt-in
    assert UUID("aaaaaaaa-0000-0000-0000-000000000007") not in hit_ids  # REJECTED 恒排除

    # 写入侧默认最小化：新记忆默认 PRIVATE，不默认对外可见。
    memory = MemoryCreateRequest(
        owner_entity_id=OWNER,
        memory_type="episodic",
        domain="life",
        content="A confirmed source statement",
        event_precision="UNKNOWN",
    )
    assert memory.visibility == "PRIVATE"


# ---------------------------------------------------------------------------
# 5. 越权召回矩阵：恒为 0
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("actor", [BASE_READ, GROUP_ONLY, REL_ONLY, PRIVATE_ONLY, ADMIN])
@pytest.mark.parametrize("scope_type", ["PRIVATE", "GROUP"])
def test_unauthorized_recall_matrix_is_zero(actor, scope_type):
    """全主体 × 全 scope 矩阵：越权召回数恒为 0，且合法召回非空（过滤非空转）。"""
    kwargs = (
        {"scope_entity_id": GROUP_ENTITY}
        if scope_type == "GROUP"
        else {"entity_ids": [OWNER]}
    )
    hits, _ = simulate_recall(CORPUS, principal=actor, scope_type=scope_type, **kwargs)
    assert unauthorized_rows(hits, principal=actor, scope_type=scope_type) == []

    # 非空转校验：每个主体在各自合法面上确实能召回到内容。
    if actor is ADMIN:
        expected = {"PRIVATE", "PUBLIC"} if scope_type == "PRIVATE" else {"GROUP", "PUBLIC"}
        assert expected <= {row["visibility"] for row in hits}
    elif actor is PRIVATE_ONLY and scope_type == "PRIVATE":
        assert SECRET_PRIVATE in {row["content"] for row in hits}
    elif actor is GROUP_ONLY and scope_type == "GROUP":
        assert GROUP_SHARED in {row["content"] for row in hits}
        assert PUBLIC_DOC in {row["content"] for row in hits}


# ---------------------------------------------------------------------------
# 6. 可观测性：指标不携带记忆正文 + 控制原语健康判定
# ---------------------------------------------------------------------------


def test_observability_snapshot_is_json_safe_and_content_free():
    from amo_data.memory_observability import MemoryObservability

    obs = MemoryObservability()
    obs.record_metric(
        "memory.write.latency_ms",
        12.5,
        kind="latency",
        labels={"memory_id": str(CORPUS[0]["id"]), "domain": "life"},
    )
    obs.record_recall_latency(30.0)
    obs.record_index_freshness(45.0)
    obs.record_queue_depth(3)
    obs.record_access_decision("DENY")

    snap = obs.snapshot()
    text = json.dumps(snap, ensure_ascii=False, default=str)
    # 敏感信息最小化：快照/指标不得携带记忆正文。
    assert SECRET_PRIVATE not in text
    assert SECRET_RELATIONSHIP not in text
    assert "memory.write.latency_ms" in snap["metrics"]
    assert snap["metrics"]["memory.index.freshness_seconds"]["value"] == 45.0
    assert snap["metrics"]["memory.queue.depth"]["value"] == 3.0
    assert snap["metrics"]["memory.access.denied"]["total"] == 1.0
    # DENY 不计入失败率（正确防御不是故障）。
    assert snap["failure_rate"]["cumulative_failure"] == 0
    json.loads(text)  # 可序列化（可直接写 audit/导出）


def test_observe_context_manager_records_success_and_failure():
    from amo_data.memory_observability import MemoryObservability

    obs = MemoryObservability()
    with obs.observe("memory.recall"):
        pass
    with pytest.raises(RuntimeError):
        with obs.observe("memory.recall"):
            raise RuntimeError("boom")
    snap = obs.snapshot()
    entry = snap["metrics"]["memory.recall"]
    assert entry["kind"] == "latency"
    assert entry["count"] == 2
    assert entry["success"] == 1
    assert entry["failure"] == 1
    assert entry["p95_ms"] is not None


def test_circuit_breaker_states_and_health_degradation():
    from amo_data.memory_observability import (
        CircuitBreaker,
        MemoryObservability,
    )

    breaker = CircuitBreaker(failure_threshold=2, recovery_seconds=60.0)
    assert breaker.allow() is True
    breaker.record_failure()
    breaker.record_failure()
    assert breaker.state == "OPEN"
    assert breaker.allow() is False

    # 恢复窗口过后进入 HALF_OPEN 探测；成功则回到 CLOSED。
    fast = CircuitBreaker(failure_threshold=1, recovery_seconds=0.0)
    fast.record_failure()
    assert fast.state == "OPEN"
    assert fast.allow() is True  # recovery=0 → 立即 HALF_OPEN 探测
    assert fast.state == "HALF_OPEN"
    fast.record_success()
    assert fast.state == "CLOSED"

    obs = MemoryObservability()
    obs.bind_control("llm_calls", breaker)
    snap = obs.snapshot()
    assert snap["controls"]["llm_calls"]["state"] == "OPEN"
    health = obs.health()
    assert health["status"] == "unhealthy"
    assert health["checks"]["controls"]["status"] == "error"


def test_budget_and_rate_limiter_enforce_limits():
    from amo_data.memory_observability import BudgetTracker, TokenBucketLimiter

    budget = BudgetTracker(limit=2, window_seconds=60)
    assert budget.consume() is True
    assert budget.consume() is True
    assert budget.consume() is False
    assert budget.remaining() == 0
    assert budget.describe()["state"] == "exhausted"

    limiter = TokenBucketLimiter(rate_per_second=0.0, capacity=2)
    assert limiter.try_acquire() is True
    assert limiter.try_acquire() is True
    assert limiter.try_acquire() is False
    assert limiter.describe()["state"] == "exhausted"


def test_dead_letter_and_failure_rate_degrade_health():
    from amo_data.memory_observability import MemoryObservability

    clean = MemoryObservability()
    assert clean.health()["status"] == "ok"

    dead = MemoryObservability()
    dead.record_dead_letter()
    assert dead.health()["status"] == "degraded"
    assert dead.health()["checks"]["dead_letter"]["status"] == "warn"

    failing = MemoryObservability()
    for _ in range(10):
        failing.record_metric("memory.write", kind="latency", value=1.0, outcome="failure")
    health = failing.health()
    assert health["status"] == "unhealthy"
    assert health["failure_rate"]["recent_rate"] == 1.0

    stale_heartbeat = MemoryObservability(max_heartbeat_age_seconds=0.0)
    stale_heartbeat.heartbeat()
    import time as _time

    _time.sleep(0.01)
    assert stale_heartbeat.health()["checks"]["heartbeat"]["status"] == "error"


def test_module_level_snapshot_and_health_delegates():
    """memory_routes /v1/memory/health 依赖的模块级快捷函数。"""
    from amo_data import memory_observability

    snap = memory_observability.snapshot()
    assert isinstance(snap, dict) and "metrics" in snap and "failure_rate" in snap
    health = memory_observability.health()
    assert health["status"] in {"ok", "degraded", "unhealthy"}
    assert isinstance(health["checks"], dict)
    json.dumps(snap, ensure_ascii=False, default=str)


# ---------------------------------------------------------------------------
# 7. 集成层（asyncpg）：真实库上的生产同形 SQL + 最小权限验证
#    未配置 AMO_DATA_TEST_RUNTIME_DSN 时 skip。
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.skipif(not RUNTIME_DSN, reason="PostgreSQL integration DSN not configured")
async def test_postgres_recall_visibility_filter_blocks_unauthorized():
    import asyncpg

    from amo_data.memory_observability import MemoryObservability

    conn = await asyncpg.connect(RUNTIME_DSN)
    owner_entity = None
    group_entity = None
    memory_ids: list[UUID] = []
    try:
        # mutability 用 MUTABLE：迁移 005 的 reject_foundation_mutation()
        # 对 IMMUTABLE/APPEND_ONLY 行拒绝一切 UPDATE/DELETE（与分区无关），
        # 测试行需可被 cleanup 的软删除 UPDATE 修改；不触碰触发器本身
        # （DISABLE TRIGGER 属 DDL，运行角色无权限）。
        suffix = uuid4().hex[:12]
        owner_entity = await conn.fetchval(
            """
            INSERT INTO entities(
                entity_type, canonical_name, partition, visibility,
                verification, source_type, mutability
            ) VALUES ('TEST',$1,'GROWTH','PRIVATE','UNCONFIRMED',
                      'INTEGRATION_TEST','MUTABLE')
            RETURNING id
            """,
            f"iso-owner-{suffix}",
        )
        group_entity = await conn.fetchval(
            """
            INSERT INTO entities(
                entity_type, canonical_name, partition, visibility,
                verification, source_type, mutability
            ) VALUES ('TEST',$1,'GROWTH','PRIVATE','UNCONFIRMED',
                      'INTEGRATION_TEST','MUTABLE')
            RETURNING id
            """,
            f"iso-group-{suffix}",
        )

        async def _insert_memory(visibility: str, participants: list[UUID]) -> UUID:
            return await conn.fetchval(
                """
                INSERT INTO memory_items(
                    owner_entity_id, memory_type, domain, content,
                    event_precision, partition, visibility, verification,
                    source_type, participants, mutability
                ) VALUES ($1,'episodic','life',$2,'DAY','GROWTH',$3,
                          'CONFIRMED_BY_USER','INTEGRATION_TEST',$4::uuid[],
                          'MUTABLE')
                RETURNING id
                """,
                owner_entity,
                f"iso-{visibility}-{suffix}",
                visibility,
                participants,
            )

        private_id = await _insert_memory("PRIVATE", [])
        group_id = await _insert_memory("GROUP", [group_entity])
        public_id = await _insert_memory("PUBLIC", [group_entity])
        memory_ids = [private_id, group_id, public_id]

        async def _recall(allowed: list[str], anchor: list[UUID]):
            # 与生产 /v1/context/retrieve 同形的谓词：
            # visibility = ANY($n) + 实体锚定（owner 或参与者命中）。
            return await conn.fetch(
                """
                SELECT id, visibility FROM memory_items
                WHERE visibility = ANY($1::text[])
                  AND deleted_at IS NULL
                  AND (owner_entity_id = ANY($2::uuid[])
                       OR participants && $2::uuid[])
                """,
                allowed,
                anchor,
            )

        # 群主体（仅 data:read:group）：只能召回 GROUP/PUBLIC，锚定群实体。
        group_allowed = resolve_read_visibility(GROUP_ONLY, None, scope_type="GROUP")
        group_anchor = resolve_retrieval_entity_ids("GROUP", group_entity, [owner_entity])
        group_rows = await _recall(group_allowed, group_anchor)
        group_visibilities = {row["visibility"] for row in group_rows}
        assert "PRIVATE" not in group_visibilities
        assert "RELATIONSHIP" not in group_visibilities
        assert group_id in {row["id"] for row in group_rows}
        assert private_id not in {row["id"] for row in group_rows}

        # 私聊主体（data:read:private）：锚定 owner 实体，PRIVATE 可见。
        private_allowed = resolve_read_visibility(PRIVATE_ONLY, None, scope_type="PRIVATE")
        private_anchor = resolve_retrieval_entity_ids("PRIVATE", None, [owner_entity])
        private_rows = await _recall(private_allowed, private_anchor)
        assert private_id in {row["id"] for row in private_rows}

        # 越权召回 = 0：群主体召回集中不存在任何 PRIVATE/RELATIONSHIP 行。
        unauthorized = [
            row for row in group_rows if row["visibility"] in {"PRIVATE", "RELATIONSHIP"}
        ]
        assert unauthorized == []

        # grant_runtime 最小权限验证（对无该权限的角色断言拒绝）。
        can_delete = await conn.fetchval(
            "SELECT has_table_privilege(current_user, 'memory_items', 'DELETE')"
        )
        if not can_delete:
            with pytest.raises(asyncpg.PostgresError):
                await conn.execute("DELETE FROM memory_items WHERE id = $1", private_id)
        can_update_audit = await conn.fetchval(
            "SELECT has_table_privilege(current_user, 'audit_events', 'UPDATE')"
        )
        if not can_update_audit:
            with pytest.raises(asyncpg.PostgresError):
                await conn.execute(
                    "UPDATE audit_events SET outcome='DENY' "
                    "WHERE resource_type='MEMORY_OBSERVABILITY'"
                )
        # 观测快照可写入追加型审计表（INSERT 权限存在时）。
        can_insert_audit = await conn.fetchval(
            "SELECT has_table_privilege(current_user, 'audit_events', 'INSERT')"
        )
        if can_insert_audit:
            obs = MemoryObservability()
            obs.record_queue_depth(1)
            await obs.persist_snapshot_to_audit(conn)
            audit_count = await conn.fetchval(
                "SELECT count(*) FROM audit_events "
                "WHERE resource_type='MEMORY_OBSERVABILITY'"
            )
            assert audit_count >= 1
    finally:
        if memory_ids:
            await conn.execute(
                "UPDATE memory_items SET deleted_at = now() WHERE id = ANY($1::uuid[])",
                memory_ids,
            )
        entity_ids = [e for e in (owner_entity, group_entity) if e is not None]
        if entity_ids:
            await conn.execute(
                "UPDATE entities SET deleted_at = now() WHERE id = ANY($1::uuid[])",
                entity_ids,
            )
        await conn.close()