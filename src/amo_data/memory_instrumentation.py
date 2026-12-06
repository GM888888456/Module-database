"""Agent 7：可观测性接线层 —— 把 memory_observability 接入写/召回/巩固/维护路径。

规格映射（ACTIVE_MEMORY_ARCHITECTURE.md §3/§6/§7）：

- **写路径**：``record_write_path`` 供写入路由一行接入（延迟 + 成功/失败结局）；
  调度器侧 ``refresh_pipeline_metrics`` 从 ``memory_events``（UserCorrection 等
  事件的处理耗时近似“事件→记忆写入”端到端延迟，§7 要求 P95 ≤ 60s）与
  ``async_jobs`` 采集队列深度/死信/失败率。
- **召回路径**：``record_recall_path`` 供检索路由一行接入；调度器侧从
  ``retrieval_traces``（memory_retrieval 第 8 步写入，含 latency_ms/abstained）
  聚合召回延迟分位与拒答率。
- **巩固/维护**：``instrument_lifecycle_handlers`` 就地包装
  ``memory_lifecycle_jobs.LIFECYCLE_JOB_HANDLERS``（worker 每轮循环读该 dict，
  包装即时生效），记录作业延迟与成功/失败率。
- **索引新鲜度**：``refresh_index_state`` 从 memory_items/retrieval_documents 的
  ``indexed_at``/``embedding_status`` 计算新鲜度与积压（§7：索引新鲜度 P95 ≤ 120s）。

可靠性约束：

- 所有 DB 轮询 fail-safe：表/列不存在（迁移未到位）时静默跳过并计数，
  单点异常不抛出——观测不得成为调度器的新故障点；
- 所有查询只读（SELECT），不写任何业务表；
- ``maybe_persist_snapshot`` 把指标快照按最小间隔写入追加型 audit_events。
"""

from __future__ import annotations

import time
from collections.abc import Callable, Coroutine
from datetime import datetime, timedelta, timezone
from typing import Any

from amo_data import memory_observability as _obs
from amo_data.memory_observability import MemoryObservability

__all__ = [
    "instrument_handler",
    "instrument_lifecycle_handlers",
    "record_write_path",
    "record_recall_path",
    "record_scheduler_boot",
    "refresh_pipeline_metrics",
    "maybe_persist_snapshot",
]

JobHandler = Callable[[dict[str, Any]], Coroutine[Any, Any, str | None]]

_WRAPPED_ATTR = "_amo_instrumented"
_last_snapshot_persist_monotonic: float | None = None


# ---------------------------------------------------------------------------
# 路径接入钩子（写/召回路由一行调用）
# ---------------------------------------------------------------------------


def _registry(registry: MemoryObservability | None) -> MemoryObservability:
    return registry if registry is not None else _obs.observability


def record_write_path(
    duration_ms: float,
    *,
    outcome: str = "success",
    source: str = "route",
    registry: MemoryObservability | None = None,
) -> None:
    """写路径钩子：记忆写入耗时（ms）与结局。

    ``outcome`` 只接受 success/failure；权限 DENY 不属于失败（正确防御）。
    """
    _registry(registry).record_metric(
        "memory.write.latency_ms",
        duration_ms,
        kind="latency",
        labels={"source": source},
        outcome=_obs.OUTCOME_SUCCESS if outcome == "success" else _obs.OUTCOME_FAILURE,
    )


def record_recall_path(
    duration_ms: float,
    *,
    outcome: str = "success",
    mode: str | None = None,
    abstained: bool = False,
    registry: MemoryObservability | None = None,
) -> None:
    """召回路径钩子：pre-answer retrieval 耗时（ms）、结局与是否 abstain。"""
    reg = _registry(registry)
    reg.record_metric(
        "memory.recall.latency_ms",
        duration_ms,
        kind="latency",
        labels={"mode": mode} if mode else None,
        outcome=_obs.OUTCOME_SUCCESS if outcome == "success" else _obs.OUTCOME_FAILURE,
    )
    if abstained:
        reg.record_metric("memory.recall.abstentions", kind="counter")


def record_scheduler_boot() -> None:
    """调度器/worker 启动标记：重启风暴（crash-loop）可观测。"""
    _obs.observability.record_metric("scheduler.boot", kind="counter")
    _obs.observability.heartbeat()


# ---------------------------------------------------------------------------
# 作业处理函数包装（巩固/维护）
# ---------------------------------------------------------------------------


def instrument_handler(
    job_type: str,
    handler: JobHandler,
    *,
    registry: MemoryObservability | None = None,
) -> JobHandler:
    """包装作业处理函数：自动记录延迟与成功/失败结局；异常原样上抛。

    幂等：已包装的 handler 原样返回（重复调用不会双层计时）。
    """
    if getattr(handler, _WRAPPED_ATTR, None):
        return handler
    reg = _registry(registry)
    metric_name = f"memory.job.{job_type.lower()}"

    async def wrapped(payload: dict[str, Any]) -> str | None:
        with reg.observe(metric_name):
            return await handler(payload)

    wrapped.__name__ = getattr(handler, "__name__", "handler")
    wrapped.__doc__ = handler.__doc__
    setattr(wrapped, _WRAPPED_ATTR, True)
    return wrapped


def instrument_lifecycle_handlers() -> list[str]:
    """就地包装 memory_lifecycle_jobs 的巩固/维护 handler（幂等）。

    worker 循环每轮 ``LIFECYCLE_JOB_HANDLERS.get(job_type)`` 读 dict，
    因此原地替换即时生效，无需改动 worker 本身。
    返回本轮新包装的 job_type 列表；模块不可用时降级为空列表。
    """
    try:
        from amo_data.memory_lifecycle_jobs import LIFECYCLE_JOB_HANDLERS
    except Exception:
        return []
    newly_wrapped: list[str] = []
    for job_type, handler in list(LIFECYCLE_JOB_HANDLERS.items()):
        if getattr(handler, _WRAPPED_ATTR, None):
            continue
        LIFECYCLE_JOB_HANDLERS[job_type] = instrument_handler(job_type, handler)
        newly_wrapped.append(job_type)
    return newly_wrapped


# ---------------------------------------------------------------------------
# 调度器侧轮询（只读 SELECT；全部 fail-safe）
# ---------------------------------------------------------------------------


async def _table_exists(conn: Any, table: str) -> bool:
    """表存在性探测。查询错误（如连接断开）必须上抛——由
    refresh_pipeline_metrics 按子项捕获计数；“表缺失”才是合法的 False。"""
    return bool(await conn.fetchval("SELECT to_regclass($1) IS NOT NULL", f"public.{table}"))


async def _has_column(conn: Any, table: str, column: str) -> bool:
    return bool(
        await conn.fetchval(
            """
            SELECT EXISTS (
                SELECT 1 FROM information_schema.columns
                WHERE table_name = $1 AND column_name = $2
            )
            """,
            table,
            column,
        )
    )


async def _refresh_event_queue(conn: Any, cutoff: datetime, registry: MemoryObservability) -> None:
    """memory_events 可靠队列：深度/死信/近期失败率/事件→写入延迟代理。"""
    if not await _table_exists(conn, "memory_events"):
        return
    row = await conn.fetchrow(
        """
        SELECT
            count(*) FILTER (WHERE task_state IN ('queued','retry','running')) AS depth,
            count(*) FILTER (WHERE task_state = 'dead_letter') AS dead_letter,
            count(*) FILTER (WHERE task_state = 'failed' AND updated_at >= $1) AS recent_failed,
            count(*) FILTER (WHERE task_state = 'succeeded' AND updated_at >= $1) AS recent_succeeded
        FROM memory_events
        """,
        cutoff,
    )
    registry.record_metric("memory.queue.depth", float(row["depth"]), kind="gauge")
    registry.set_dead_letter_count(float(row["dead_letter"]))
    registry.record_metric(
        "memory.queue.events_dead_letter", float(row["dead_letter"]), kind="gauge"
    )
    registry.record_outcome_batch(
        "memory.events",
        success=int(row["recent_succeeded"]),
        failure=int(row["recent_failed"]),
    )
    # §7：用户纠正写入延迟 P95 ≤ 60s —— 以近期完成事件的端到端耗时近似。
    lag_rows = await conn.fetch(
        """
        SELECT EXTRACT(EPOCH FROM (updated_at - created_at)) * 1000.0 AS latency_ms
        FROM memory_events
        WHERE task_state = 'succeeded' AND updated_at >= $1
        ORDER BY updated_at DESC
        LIMIT 500
        """,
        cutoff,
    )
    for lag in lag_rows:
        latency_ms = lag["latency_ms"]
        if latency_ms is not None:
            record_write_path(float(latency_ms), source="event_pipeline", registry=registry)


async def _refresh_job_queue(conn: Any, registry: MemoryObservability) -> None:
    """async_jobs 作业队列：深度与死信（与事件队列死信合并进总死信数）。"""
    if not await _table_exists(conn, "async_jobs"):
        return
    row = await conn.fetchrow(
        """
        SELECT
            count(*) FILTER (WHERE status IN ('QUEUED','RETRY_WAIT','RUNNING')) AS depth,
            count(*) FILTER (WHERE status = 'DEAD_LETTER') AS dead_letter
        FROM async_jobs
        """
    )
    registry.record_metric("memory.queue.jobs_depth", float(row["depth"]), kind="gauge")
    registry.record_metric(
        "memory.queue.jobs_dead_letter", float(row["dead_letter"]), kind="gauge"
    )
    events_dead_letter = registry.current_dead_letter_count
    registry.set_dead_letter_count(float(row["dead_letter"]) + float(events_dead_letter))


async def _refresh_recall_traces(conn: Any, cutoff: datetime, registry: MemoryObservability) -> None:
    """retrieval_traces：召回延迟分位样本与 abstain 计数（§2.5/§3）。"""
    if not await _table_exists(conn, "retrieval_traces"):
        return
    rows = await conn.fetch(
        """
        SELECT latency_ms, abstained
        FROM retrieval_traces
        WHERE created_at >= $1 AND latency_ms IS NOT NULL
        ORDER BY created_at DESC
        LIMIT 1000
        """,
        cutoff,
    )
    for trace in rows:
        record_recall_path(float(trace["latency_ms"]), mode="traced", registry=registry)
    abstained = sum(1 for trace in rows if trace["abstained"])
    if abstained:
        registry.record_metric("memory.recall.abstentions", abstained, kind="counter")


async def _refresh_index_state(conn: Any, now: datetime, registry: MemoryObservability) -> None:
    """索引新鲜度与 embedding 积压（§7：索引新鲜度 P95 ≤ 120s）。

    embedding 列/管线未部署时如实上报 ``embedding_pipeline_unavailable``，
    绝不虚报新鲜度；``indexed_at`` 全空时不设置新鲜度仪表（health 报
    “not reported”而非假装健康）。
    """
    backlog_total = 0.0
    last_indexed: datetime | None = None
    tables_missing_embedding = 0
    for table in ("retrieval_documents", "memory_items"):
        if not await _table_exists(conn, table):
            continue
        if not await _has_column(conn, table, "embedding_status"):
            tables_missing_embedding += 1
            continue
        row = await conn.fetchrow(
            f"""
            SELECT
                count(*) FILTER (WHERE embedding_status <> 'COMPLETED') AS backlog,
                max(indexed_at) AS last_indexed
            FROM {table}
            """
        )
        backlog_total += float(row["backlog"] or 0)
        last_indexed_row = row["last_indexed"]
        if last_indexed_row is not None:
            if last_indexed is None or last_indexed_row > last_indexed:
                last_indexed = last_indexed_row
    registry.record_metric("memory.index.embedding_backlog", backlog_total, kind="gauge")
    if tables_missing_embedding:
        registry.record_metric(
            "memory.index.embedding_pipeline_unavailable",
            float(tables_missing_embedding),
            kind="gauge",
        )
    if last_indexed is not None:
        if last_indexed.tzinfo is None:
            last_indexed = last_indexed.replace(tzinfo=timezone.utc)
        freshness = (now - last_indexed).total_seconds()
        registry.record_metric(
            "memory.index.freshness_seconds", max(0.0, freshness), kind="gauge"
        )


async def refresh_pipeline_metrics(
    conn: Any,
    *,
    now: datetime | None = None,
    window_minutes: int = 15,
    registry: MemoryObservability | None = None,
) -> dict[str, Any]:
    """调度器每轮调用：刷新全部 DB 派生指标；返回各子项状态（fail-safe）。"""
    reg = _registry(registry)
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(minutes=window_minutes)
    results: dict[str, str] = {}
    for name, coro in (
        ("event_queue", _refresh_event_queue(conn, cutoff, reg)),
        ("job_queue", _refresh_job_queue(conn, reg)),
        ("recall_traces", _refresh_recall_traces(conn, cutoff, reg)),
        ("index_state", _refresh_index_state(conn, now, reg)),
    ):
        try:
            await coro
            results[name] = "ok"
        except Exception:
            # 单项失败不拖累其余指标；失败本身进入观测。
            reg.record_metric("memory.observability.refresh_errors", kind="counter")
            results[name] = "error"
    return results


async def maybe_persist_snapshot(
    conn: Any,
    *,
    min_interval_seconds: float = 300.0,
    registry: MemoryObservability | None = None,
) -> bool:
    """按最小间隔把指标快照写入追加型 audit_events；返回是否写入。

    fail-safe：审计持久化失败只计数（``memory.observability.audit_persist_errors``），
    不影响调度主循环。
    """
    global _last_snapshot_persist_monotonic
    reg = _registry(registry)
    now_mono = time.monotonic()
    if (
        _last_snapshot_persist_monotonic is not None
        and now_mono - _last_snapshot_persist_monotonic < min_interval_seconds
    ):
        return False
    try:
        await reg.persist_snapshot_to_audit(conn)
        _last_snapshot_persist_monotonic = now_mono
        return True
    except Exception:
        reg.record_metric("memory.observability.audit_persist_errors", kind="counter")
        return False


def reset_persist_interval() -> None:
    """测试辅助：清除快照持久化的最小间隔状态。"""
    global _last_snapshot_persist_monotonic
    _last_snapshot_persist_monotonic = None