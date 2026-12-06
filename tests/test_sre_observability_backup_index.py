"""Agent 7 SRE 域单测：observability 接线 / 备份恢复演练 / 索引重建 worker。

全部使用假连接（QueueConn 按调用序出栈）或纯函数，不触真实数据库；
backup_drill/index_rebuild 的 SQL 构造与降级路径均被断言。
"""

import asyncio
import re
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest

from amo_data import backup_drill, index_rebuild, memory_observability
from amo_data.index_rebuild import (
    FTS_INDEX_SPECS,
    embedding_claim_sql,
    embedding_commit_sql,
    rebuild_embedding_batch,
    rebuild_fts_index,
    rebuild_index_steps,
    run_rebuild_cycle,
    vector_literal,
)
from amo_data.memory_instrumentation import (
    _refresh_event_queue,
    _refresh_index_state,
    _refresh_job_queue,
    _refresh_recall_traces,
    instrument_handler,
    instrument_lifecycle_handlers,
    maybe_persist_snapshot,
    record_recall_path,
    record_write_path,
    refresh_pipeline_metrics,
    reset_persist_interval,
)
from amo_data.memory_observability import MemoryObservability


class QueueConn:
    """按调用序出栈的假 asyncpg 连接；execute 记录用于 SQL 断言。"""

    def __init__(self, fetchval=(), fetchrow=(), fetch=()):
        self._fetchval = list(fetchval)
        self._fetchrow = list(fetchrow)
        self._fetch = list(fetch)
        self.executed: list[tuple[str, str, tuple]] = []

    async def fetchval(self, sql, *args):
        self.executed.append(("fetchval", sql, args))
        return self._fetchval.pop(0) if self._fetchval else None

    async def fetchrow(self, sql, *args):
        self.executed.append(("fetchrow", sql, args))
        return self._fetchrow.pop(0) if self._fetchrow else None

    async def fetch(self, sql, *args):
        self.executed.append(("fetch", sql, args))
        return self._fetch.pop(0) if self._fetch else []

    async def execute(self, sql, *args):
        self.executed.append(("execute", sql, args))
        return "OK"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# ① observability 接线
# ---------------------------------------------------------------------------


async def test_instrument_handler_records_success_and_failure():
    reg = MemoryObservability()

    async def ok_handler(payload):
        return "done"

    async def bad_handler(payload):
        raise ValueError("boom")

    wrapped = instrument_handler("MEMORY_CONSOLIDATION", ok_handler, registry=reg)
    assert await wrapped({}) == "done"
    with pytest.raises(ValueError):
        await instrument_handler("MEMORY_MAINTENANCE", bad_handler, registry=reg)({})

    snap = reg.snapshot()
    assert snap["metrics"]["memory.job.memory_consolidation"]["success"] == 1
    assert snap["metrics"]["memory.job.memory_consolidation"]["kind"] == "latency"
    assert snap["metrics"]["memory.job.memory_maintenance"]["failure"] == 1


def test_instrument_handler_is_idempotent():
    reg = MemoryObservability()

    async def handler(payload):
        return None

    first = instrument_handler("X", handler, registry=reg)
    second = instrument_handler("X", first, registry=reg)
    assert first is second


def test_instrument_lifecycle_handlers_wraps_in_place_and_idempotent():
    from amo_data.memory_lifecycle_jobs import LIFECYCLE_JOB_HANDLERS

    originals = dict(LIFECYCLE_JOB_HANDLERS)
    try:
        first = instrument_lifecycle_handlers()
        assert len(first) == len(originals) and first
        assert instrument_lifecycle_handlers() == []
        for handler in LIFECYCLE_JOB_HANDLERS.values():
            assert getattr(handler, "_amo_instrumented", False)
    finally:
        LIFECYCLE_JOB_HANDLERS.clear()
        LIFECYCLE_JOB_HANDLERS.update(originals)


def test_write_and_recall_path_hooks():
    reg = MemoryObservability()
    record_write_path(10.0, registry=reg)
    record_write_path(20.0, outcome="failure", source="correction", registry=reg)
    record_recall_path(5.0, mode="strict", abstained=True, registry=reg)
    snap = reg.snapshot()
    write = snap["metrics"]["memory.write.latency_ms"]
    assert write["count"] == 2 and write["success"] == 1 and write["failure"] == 1
    recall = snap["metrics"]["memory.recall.latency_ms"]
    assert recall["count"] == 1 and recall["success"] == 1
    assert snap["metrics"]["memory.recall.abstentions"]["total"] == 1.0


async def test_refresh_event_queue_metrics():
    reg = MemoryObservability()
    conn = QueueConn(
        fetchval=[True],  # memory_events 存在
        fetchrow=[{"depth": 3, "dead_letter": 1, "recent_failed": 2, "recent_succeeded": 8}],
        fetch=[[{"latency_ms": 1000.0}, {"latency_ms": 2000.0}, {"latency_ms": None}]],
    )
    await _refresh_event_queue(conn, _utcnow(), reg)
    snap = reg.snapshot()
    assert snap["metrics"]["memory.queue.depth"]["value"] == 3.0
    assert snap["dead_letter_count"] == 1.0
    events = snap["metrics"]["memory.events"]
    assert events["success"] == 8 and events["failure"] == 2
    assert events["recent_failure_rate"] == 0.2
    # None 延迟被跳过：只有 2 个有效写入延迟样本（事件→写入延迟代理）。
    assert snap["metrics"]["memory.write.latency_ms"]["count"] == 2


async def test_refresh_job_queue_merges_dead_letters():
    reg = MemoryObservability()
    reg.set_dead_letter_count(1.0)  # 事件队列死信
    conn = QueueConn(fetchval=[True], fetchrow=[{"depth": 4, "dead_letter": 2}])
    await _refresh_job_queue(conn, reg)
    snap = reg.snapshot()
    assert snap["dead_letter_count"] == 3.0
    assert snap["metrics"]["memory.queue.jobs_depth"]["value"] == 4.0
    assert snap["metrics"]["memory.queue.jobs_dead_letter"]["value"] == 2.0


async def test_refresh_recall_traces_feeds_recall_latency():
    reg = MemoryObservability()
    conn = QueueConn(
        fetchval=[True],
        fetch=[[
            {"latency_ms": 12.0, "abstained": False},
            {"latency_ms": 34.0, "abstained": True},
        ]],
    )
    await _refresh_recall_traces(conn, _utcnow(), reg)
    snap = reg.snapshot()
    assert snap["metrics"]["memory.recall.latency_ms"]["count"] == 2
    assert snap["metrics"]["memory.recall.abstentions"]["total"] == 1.0


async def test_refresh_index_state_reports_freshness_and_backlog():
    reg = MemoryObservability()
    now = _utcnow()
    conn = QueueConn(
        fetchval=[True, True, True, True],  # 两表存在 + 两表有 embedding_status
        fetchrow=[
            {"backlog": 5, "last_indexed": now - timedelta(seconds=30)},
            {"backlog": 0, "last_indexed": None},
        ],
    )
    await _refresh_index_state(conn, now, reg)
    snap = reg.snapshot()
    assert snap["metrics"]["memory.index.embedding_backlog"]["value"] == 5.0
    freshness = snap["metrics"]["memory.index.freshness_seconds"]["value"]
    assert 25 <= freshness <= 35


async def test_refresh_index_state_missing_tables_is_quiet():
    reg = MemoryObservability()
    conn = QueueConn(fetchval=[False, False])  # 两表均不存在（迁移未到位）
    await _refresh_index_state(conn, _utcnow(), reg)
    snap = reg.snapshot()
    assert "memory.index.freshness_seconds" not in snap["metrics"]
    assert snap["metrics"]["memory.index.embedding_backlog"]["value"] == 0.0


async def test_refresh_index_state_reports_unavailable_pipeline():
    reg = MemoryObservability()
    conn = QueueConn(
        fetchval=[True, False, True, False],  # 表存在但无 embedding_status 列
    )
    await _refresh_index_state(conn, _utcnow(), reg)
    snap = reg.snapshot()
    assert (
        snap["metrics"]["memory.index.embedding_pipeline_unavailable"]["value"] == 2.0
    )
    assert "memory.index.freshness_seconds" not in snap["metrics"]


async def test_refresh_pipeline_metrics_is_fail_safe():
    class BoomConn:
        async def fetchval(self, *args, **kwargs):
            raise RuntimeError("db down")

        async def fetchrow(self, *args, **kwargs):
            raise RuntimeError("db down")

        async def fetch(self, *args, **kwargs):
            raise RuntimeError("db down")

    reg = MemoryObservability()
    results = await refresh_pipeline_metrics(BoomConn(), registry=reg)
    assert results == {
        "event_queue": "error",
        "job_queue": "error",
        "recall_traces": "error",
        "index_state": "error",
    }
    snap = reg.snapshot()
    assert snap["metrics"]["memory.observability.refresh_errors"]["total"] == 4.0


async def test_maybe_persist_snapshot_interval_and_fail_safe():
    reset_persist_interval()
    reg = MemoryObservability()
    conn = QueueConn()
    assert await maybe_persist_snapshot(conn, registry=reg) is True
    assert any(
        kind == "execute" and "audit_events" in sql for kind, sql, _ in conn.executed
    )
    # 间隔内重复调用不再写审计。
    assert await maybe_persist_snapshot(conn, registry=reg) is False

    reset_persist_interval()

    class FailConn:
        async def execute(self, *args, **kwargs):
            raise RuntimeError("audit down")

    assert await maybe_persist_snapshot(FailConn(), registry=reg) is False
    snap = reg.snapshot()
    assert snap["metrics"]["memory.observability.audit_persist_errors"]["total"] == 1.0
    reset_persist_interval()


# ---------------------------------------------------------------------------
# ② 备份/恢复演练（纯函数 + 源级无 DELETE 不变量）
# ---------------------------------------------------------------------------


def test_scratch_database_name_is_valid_and_unique():
    first = backup_drill.scratch_database_name()
    second = backup_drill.scratch_database_name()
    assert first != second
    assert re.match(r"^[a-z_][a-z0-9_]{0,62}$", first)
    with pytest.raises(ValueError):
        backup_drill.scratch_database_name(prefix="BAD; DROP")


def test_pg_commands_and_scratch_dsn_construction():
    dump_cmd = backup_drill.pg_dump_command("postgresql://u:p@h:5432/amo_data", "/tmp/x.dump")
    assert dump_cmd[:2] == ["pg_dump", "-Fc"]
    assert dump_cmd[dump_cmd.index("-d") + 1] == "postgresql://u:p@h:5432/amo_data"
    assert "/tmp/x.dump" in dump_cmd
    restore_cmd = backup_drill.pg_restore_command("postgresql://h/scratch1", "/tmp/x.dump")
    assert restore_cmd[0] == "pg_restore"
    assert "--no-owner" in restore_cmd
    assert (
        backup_drill.scratch_dsn_from("postgresql://u:p@h:5432/amo_data", "scratch1")
        == "postgresql://u:p@h:5432/scratch1"
    )


def test_row_count_and_hash_sql_is_read_only():
    sql = backup_drill.row_count_and_hash_sql("memory_items")
    upper = sql.upper()
    assert "DELETE" not in upper and "TRUNCATE" not in upper and "DROP" not in upper
    assert "count(*)" in sql and "md5" in sql
    with pytest.raises(ValueError):
        backup_drill.row_count_and_hash_sql("bad table;--")


def test_compare_manifests_detects_all_diff_classes():
    expected = {
        "memory_items": {"row_count": 10, "content_hash": "abc"},
        "facts": {"skipped": "table_missing"},
    }
    assert (
        backup_drill.compare_manifests(
            expected, {"memory_items": {"row_count": 10, "content_hash": "abc"}}
        )
        == []
    )
    assert any(
        "row_count" in diff
        for diff in backup_drill.compare_manifests(
            expected, {"memory_items": {"row_count": 9, "content_hash": "abc"}}
        )
    )
    assert any(
        "content_hash" in diff
        for diff in backup_drill.compare_manifests(
            expected, {"memory_items": {"row_count": 10, "content_hash": "xyz"}}
        )
    )
    assert any("missing" in diff for diff in backup_drill.compare_manifests(expected, {}))
    # 备份时即缺席的表不算差异。
    assert backup_drill.compare_manifests({"facts": {"skipped": "table_missing"}}, {}) == []


def test_backup_drill_source_contains_no_delete_statements():
    source = Path(backup_drill.__file__).read_text(encoding="utf-8").upper()
    assert "DELETE FROM" not in source
    assert "TRUNCATE TABLE" not in source


# ---------------------------------------------------------------------------
# ③ 索引重建 worker（SQL 构造 + 降级路径 + 周期决策）
# ---------------------------------------------------------------------------


def test_rebuild_index_steps_is_idempotent_swap_sequence():
    steps = rebuild_index_steps(FTS_INDEX_SPECS[0])
    assert len(steps) == 4
    assert steps[0].startswith("CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_retrieval_fts__rebuild")
    assert steps[1] == "ALTER INDEX idx_retrieval_fts RENAME TO idx_retrieval_fts__old"
    assert steps[2] == "ALTER INDEX idx_retrieval_fts__rebuild RENAME TO idx_retrieval_fts"
    assert steps[3] == "DROP INDEX IF EXISTS idx_retrieval_fts__old"
    assert all("DELETE" not in step.upper() for step in steps)


def test_embedding_sql_builders():
    claim = embedding_claim_sql("retrieval_documents", 50)
    assert "FOR UPDATE SKIP LOCKED" in claim
    assert "LIMIT 50" in claim
    assert "'PROCESSING'" in claim
    # 演练实证（2026-12-06）：认领必须过滤 mutability，否则 APPEND_ONLY 行
    # 触发迁移 005 拒绝，整条 UPDATE 失败。
    assert "mutability IN ('MUTABLE')" in claim
    assert "$2::vector" in embedding_commit_sql("retrieval_documents")
    assert vector_literal([0.5, -1.25]) == "[0.5,-1.25]"


async def test_rebuild_fts_index_healthy_skips():
    conn = QueueConn(fetch=[[{"index_name": "idx_retrieval_fts", "indisvalid": True}]])
    result = await rebuild_fts_index(conn, FTS_INDEX_SPECS[0])
    assert result == {"index": "idx_retrieval_fts", "result": "healthy"}
    # 健康索引零 DDL（只有探测性 fetch，无 execute）。
    assert [entry for entry in conn.executed if entry[0] == "execute"] == []


async def test_rebuild_fts_index_creates_missing_index_under_original_name():
    conn = QueueConn(
        fetch=[
            [],  # 无任何索引
            [{"index_name": "idx_retrieval_fts", "indisvalid": True}],  # 建后校验
        ]
    )
    result = await rebuild_fts_index(conn, FTS_INDEX_SPECS[0])
    assert result["result"] == "created"
    executed_sql = [sql for _, sql, _ in conn.executed]
    assert any(
        "CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_retrieval_fts " in sql
        and "__rebuild" not in sql
        for sql in executed_sql
    )


async def test_rebuild_fts_index_swaps_in_rebuilt_invalid_index():
    conn = QueueConn(
        fetch=[
            [{"index_name": "idx_retrieval_fts", "indisvalid": False}],
            [{"index_name": "idx_retrieval_fts__rebuild", "indisvalid": True}],
        ]
    )
    result = await rebuild_fts_index(conn, FTS_INDEX_SPECS[0])
    assert result == {"index": "idx_retrieval_fts", "result": "rebuilt"}
    executed_sql = [sql for _, sql, _ in conn.executed]
    assert any("CREATE INDEX CONCURRENTLY" in sql and "__rebuild" in sql for sql in executed_sql)
    assert any("RENAME TO idx_retrieval_fts__old" in sql for sql in executed_sql)
    assert any("DROP INDEX IF EXISTS idx_retrieval_fts__old" in sql for sql in executed_sql)


async def test_rebuild_fts_index_drops_stale_invalid_shadow_first():
    conn = QueueConn(
        fetch=[
            [{"index_name": "idx_retrieval_fts__rebuild", "indisvalid": False}],
            [{"index_name": "idx_retrieval_fts", "indisvalid": True}],
        ]
    )
    result = await rebuild_fts_index(conn, FTS_INDEX_SPECS[0])
    executed_sql = [sql for kind, sql, _ in conn.executed if kind == "execute"]
    # 第一步必须清理遗留 invalid 影子索引；主索引缺失 → 直接重建（created）。
    assert executed_sql[0] == "DROP INDEX IF EXISTS idx_retrieval_fts__rebuild"
    assert result["result"] == "created"


class FakeEncoder:
    def __init__(self, fail: bool = False):
        self._fail = fail

    def encode(self, texts):
        if self._fail:
            raise RuntimeError("no local model")
        return [[0.1, 0.2, 0.3, 0.4] for _ in texts]


async def test_rebuild_embedding_batch_reports_absent_column_honestly():
    conn = QueueConn(fetchval=[False])  # 无 embedding 列
    result = await rebuild_embedding_batch(conn, encoder=FakeEncoder())
    assert result["status"] == "embedding_column_absent"
    assert result["processed"] == 0


async def test_rebuild_embedding_batch_processes_backlog():
    row_id = uuid4()
    conn = QueueConn(
        fetchval=[True, True, 0],
        fetch=[[{"id": row_id, "title": "t", "body": "b"}]],
    )
    result = await rebuild_embedding_batch(conn, encoder=FakeEncoder())
    assert result == {"status": "ok", "processed": 1, "failed": 0, "blocked_by_policy": 0}
    executed_sql = [sql for _, sql, _ in conn.executed]
    assert any("COMPLETED" in sql and "$2::vector" in sql for sql in executed_sql)


async def test_rebuild_embedding_batch_no_backlog():
    conn = QueueConn(fetchval=[True, True, 0], fetch=[])
    result = await rebuild_embedding_batch(conn, encoder=FakeEncoder())
    assert result["status"] == "no_backlog"
    assert result["blocked_by_policy"] == 0


async def test_rebuild_embedding_batch_reports_policy_blocked_backlog():
    conn = QueueConn(fetchval=[True, True, 7], fetch=[])
    result = await rebuild_embedding_batch(conn, encoder=FakeEncoder())
    assert result["blocked_by_policy"] == 7
    snap = memory_observability.snapshot()
    assert (
        snap["metrics"]["memory.index.embedding_backlog_blocked"]["value"] == 7.0
    )


async def test_rebuild_embedding_batch_encoder_failure_resets_claimed_rows():
    conn = QueueConn(
        fetchval=[True, True],
        fetch=[[{"id": uuid4(), "title": "", "body": "x"}]],
    )
    result = await rebuild_embedding_batch(conn, encoder=FakeEncoder(fail=True))
    assert result["status"] == "encoder_unavailable"
    assert result["failed"] == 1
    executed_sql = [sql for _, sql, _ in conn.executed]
    # 认领后编码失败：必须回退 FAILED，避免悬挂 PROCESSING。
    assert any("embedding_status = 'FAILED'" in sql for sql in executed_sql)


async def test_run_rebuild_cycle_stops_on_no_backlog():
    conn = QueueConn(
        fetch=[
            [{"index_name": "idx_retrieval_fts", "indisvalid": True}],
            [{"index_name": "idx_retrieval_fts_zh", "indisvalid": True}],
            [],  # embedding 认领 → 无积压
        ],
        fetchval=[True, True],
    )
    cycle = await run_rebuild_cycle(conn, max_batches=5, encoder=FakeEncoder())
    assert [item["result"] for item in cycle["fts"]] == ["healthy", "healthy"]
    assert cycle["embedding_statuses"] == ["no_backlog"]


async def test_worker_loop_survives_cycle_errors(monkeypatch):
    @asynccontextmanager
    async def failing_connect():
        raise RuntimeError("db down")
        yield  # pragma: no cover

    real_sleep = asyncio.sleep

    async def fast_sleep(_delay):
        await real_sleep(0)

    monkeypatch.setattr(asyncio, "sleep", fast_sleep)
    with pytest.raises(asyncio.TimeoutError):
        await asyncio.wait_for(
            index_rebuild.run_index_rebuild_worker(
                interval_seconds=0.0, connect=failing_connect
            ),
            timeout=0.5,
        )
    snap = memory_observability.snapshot()
    assert snap["metrics"]["memory.index.rebuild.cycle_errors"]["total"] >= 1


# ---------------------------------------------------------------------------
# scheduler 接线契约
# ---------------------------------------------------------------------------


def test_scheduler_wires_observability_into_loop():
    import inspect

    from amo_data import scheduler

    source = inspect.getsource(scheduler.run_scheduler)
    assert "memory_observability.heartbeat()" in source
    assert 'observe("scheduler.enqueue_due_schedules")' in source
    assert "refresh_pipeline_metrics" in source
    assert "maybe_persist_snapshot" in source
    # 原纯函数契约不变。
    assert callable(scheduler.next_schedule_time)
    assert callable(scheduler.enqueue_due_schedules)