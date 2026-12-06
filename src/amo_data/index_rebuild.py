"""Agent 7：索引重建 worker（规格 §6“索引重建流程”；§7“索引新鲜度 P95 ≤ 120s”）。

两类索引与策略：

1. **FTS**（``retrieval_documents.search_vector`` / ``search_vector_zh``，GIN）：
   两列均为 GENERATED ALWAYS AS ... STORED——新写入自动进索引（天然“双写”，
   无需应用侧配合）。重建只处理历史积压与索引损坏：
   ``CREATE INDEX CONCURRENTLY`` 建影子索引 → 校验 ``indisvalid`` →
   ``ALTER INDEX RENAME`` 原子换入 → DROP 旧索引。
   注意：CREATE INDEX CONCURRENTLY 不能在事务块内执行，worker 连接保持
   autocommit（asyncpg 默认行为，切勿包裹 ``conn.transaction()``）。
2. **Embedding**（``retrieval_documents.embedding``，pgvector，**可选列**）：
   keyset 分批认领 ``embedding_status IN ('PENDING','FAILED')`` 积压
   （FOR UPDATE SKIP LOCKED + PROCESSING 标记防并发重复认领），
   LocalSemanticEncoder 编码写回并置 ``indexed_at``。
   列不存在或模型不可用时**如实降级上报**（embedding_pipeline_unavailable /
   encoder_unavailable），绝不虚标 COMPLETED。

新鲜度：``indexed_at`` 存在时由 memory_instrumentation.refresh_index_state
上报 ``memory.index.freshness_seconds``（health 阈值 120s）；本模块记录自身
周期时长/批次数/失败数并打心跳。worker 需要 owner/migration DSN
（CREATE INDEX / ALTER INDEX / DROP INDEX 属 DDL），缺省取
``AMO_DATA_DATABASE_URL``；生产部署应传 owner 连接工厂（与 grant_runtime
同一约定：``AMO_DATA_MIGRATION_DATABASE_URL``）。

入口::

    python -c "import asyncio; from amo_data.index_rebuild import run_index_rebuild_worker; asyncio.run(run_index_rebuild_worker())"
    await run_rebuild_cycle(conn)               # 单周期（测试/手动）
"""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone
from typing import Any

from amo_data import memory_observability
from amo_data.db import database

__all__ = [
    "FTS_INDEX_SPECS",
    "rebuild_index_steps",
    "rebuild_fts_index",
    "rebuild_embedding_batch",
    "run_rebuild_cycle",
    "run_index_rebuild_worker",
]

# 迁移 001/053 建立的 FTS GIN 索引清单（重建目标）。
FTS_INDEX_SPECS: tuple[dict[str, Any], ...] = (
    {
        "table": "retrieval_documents",
        "index": "idx_retrieval_fts",
        "columns": ("search_vector",),
        "using": "gin",
    },
    {
        "table": "retrieval_documents",
        "index": "idx_retrieval_fts_zh",
        "columns": ("search_vector_zh",),
        "using": "gin",
    },
)

EMBEDDING_TABLE = "retrieval_documents"
_REBUILD_SUFFIX = "__rebuild"
_OLD_SUFFIX = "__old"
_VALIDITY_POLL_SECONDS = 2.0
_VALIDITY_TIMEOUT_SECONDS = 30.0


# ---------------------------------------------------------------------------
# 纯函数：SQL 序列 / 决策（可单测，无需 DB）
# ---------------------------------------------------------------------------


def rebuild_index_steps(spec: dict[str, Any]) -> list[str]:
    """返回幂等重建 SQL 序列（CONCURRENTLY 建影子 → 校验后换入 → 清理）。"""
    table = spec["table"]
    index = spec["index"]
    columns = ", ".join(spec["columns"])
    using = spec.get("using", "gin")
    return [
        f"CREATE INDEX CONCURRENTLY IF NOT EXISTS {index}{_REBUILD_SUFFIX} "
        f"ON {table} USING {using}({columns})",
        f"ALTER INDEX {index} RENAME TO {index}{_OLD_SUFFIX}",
        f"ALTER INDEX {index}{_REBUILD_SUFFIX} RENAME TO {index}",
        f"DROP INDEX IF EXISTS {index}{_OLD_SUFFIX}",
    ]


def embedding_claim_sql(
    table: str,
    limit: int,
    claimable_mutabilities: tuple[str, ...] = ("MUTABLE",),
) -> str:
    """keyset 分批认领：SKIP LOCKED + PROCESSING 标记（防并发重复处理）。

    只认领 mutability 允许状态回写的行：迁移 005 的 reject_foundation_mutation()
    对 IMMUTABLE/APPEND_ONLY/ADMIN_ONLY（runtime 角色）行拒绝一切 UPDATE，
    混入认领会让整条 UPDATE 语句失败（2026-12-06 演练实证）。被策略挡住的
    积压由 embedding_backlog_blocked 指标单独上报，需 bootstrap 角色 worker
    或策略豁免才能处理。
    """
    mutability_list = ", ".join(f"'{m}'" for m in claimable_mutabilities) or "'MUTABLE'"
    return f"""
        UPDATE {table} t
        SET embedding_status = 'PROCESSING', updated_at = now()
        WHERE t.id IN (
            SELECT id FROM {table}
            WHERE embedding_status IN ('PENDING','FAILED')
              AND mutability IN ({mutability_list})
            ORDER BY id
            LIMIT {int(limit)}
            FOR UPDATE SKIP LOCKED
        )
        RETURNING t.id, t.title, t.body
    """


def embedding_commit_sql(table: str) -> str:
    return f"""
        UPDATE {table}
        SET embedding = $2::vector, embedding_status = 'COMPLETED', indexed_at = now()
        WHERE id = $1
    """


def embedding_fail_sql(table: str) -> str:
    return f"""
        UPDATE {table}
        SET embedding_status = 'FAILED'
        WHERE id = $1
    """


def vector_literal(values: list[float]) -> str:
    return "[" + ",".join(repr(float(v)) for v in values) + "]"


# ---------------------------------------------------------------------------
# FTS 重建
# ---------------------------------------------------------------------------


async def _index_states(conn: Any, table: str, names: list[str]) -> dict[str, bool]:
    rows = await conn.fetch(
        """
        SELECT ic.relname AS index_name, i.indisvalid
        FROM pg_index i
        JOIN pg_class ic ON ic.oid = i.indexrelid
        JOIN pg_class t ON t.oid = i.indrelid
        WHERE t.relname = $1 AND ic.relname = ANY($2::text[])
        """,
        table,
        names,
    )
    return {row["index_name"]: bool(row["indisvalid"]) for row in rows}


def _create_index_sql(spec: dict[str, Any], name: str) -> str:
    return (
        f"CREATE INDEX CONCURRENTLY IF NOT EXISTS {name} "
        f"ON {spec['table']} USING {spec.get('using', 'gin')}"
        f"({', '.join(spec['columns'])})"
    )


async def _await_valid(conn: Any, table: str, index_name: str) -> bool:
    """轮询 pg_index.indisvalid（CONCURRENTLY 构建为异步过程）。"""
    elapsed = 0.0
    while elapsed < _VALIDITY_TIMEOUT_SECONDS:
        states = await _index_states(conn, table, [index_name])
        if states.get(index_name):
            return True
        await asyncio.sleep(_VALIDITY_POLL_SECONDS)
        elapsed += _VALIDITY_POLL_SECONDS
    return False


async def rebuild_fts_index(conn: Any, spec: dict[str, Any]) -> dict[str, Any]:
    """单个 FTS 索引重建：健康跳过 / 缺失直建 / 损坏影子重建换入。

    返回 {"index", "result"}；result ∈ healthy/created/rebuilt/
    rebuild_failed_invalid/failed。
    """
    table = spec["table"]
    index = spec["index"]
    rebuild_name = f"{index}{_REBUILD_SUFFIX}"
    old_name = f"{index}{_OLD_SUFFIX}"
    started = time.monotonic()
    result = "healthy"
    try:
        states = await _index_states(conn, table, [index, rebuild_name, old_name])
        if states.get(rebuild_name) is False:
            # 上一轮 CONCURRENTLY 失败遗留的 invalid 影子索引：先清理。
            await conn.execute(f"DROP INDEX IF EXISTS {rebuild_name}")
            states.pop(rebuild_name, None)
        if index not in states:
            # 索引缺失：直接以原名 CONCURRENTLY 建（无需换入）。
            await conn.execute(_create_index_sql(spec, index))
            states = await _index_states(conn, table, [index])
            if not states.get(index):
                await conn.execute(f"DROP INDEX IF EXISTS {index}")
                result = "rebuild_failed_invalid"
            else:
                result = "created"
        elif states.get(index) is False:
            # 主索引 invalid（历史损坏）：影子重建后原子换入。
            await conn.execute(_create_index_sql(spec, rebuild_name))
            valid = await _await_valid(conn, table, rebuild_name)
            if not valid:
                await conn.execute(f"DROP INDEX IF EXISTS {rebuild_name}")
                result = "rebuild_failed_invalid"
            else:
                await conn.execute(f"ALTER INDEX {index} RENAME TO {old_name}")
                await conn.execute(f"ALTER INDEX {rebuild_name} RENAME TO {index}")
                await conn.execute(f"DROP INDEX IF EXISTS {old_name}")
                result = "rebuilt"
        return {"index": index, "result": result}
    except Exception as error:
        result = "failed"
        return {
            "index": index,
            "result": result,
            "error": f"{type(error).__name__}: {error}"[:300],
        }
    finally:
        duration_ms = (time.monotonic() - started) * 1000.0
        memory_observability.record_metric(
            "memory.index.rebuild_fts.duration_ms", duration_ms, kind="latency"
        )
        memory_observability.record_metric(
            f"memory.index.rebuild_fts.{result}", kind="counter"
        )


# ---------------------------------------------------------------------------
# Embedding 积压分批处理
# ---------------------------------------------------------------------------


async def _column_exists(conn: Any, table: str, column: str) -> bool:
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


async def rebuild_embedding_batch(
    conn: Any,
    *,
    table: str = EMBEDDING_TABLE,
    batch_size: int = 100,
    encoder: Any = None,
    claimable_mutabilities: tuple[str, ...] = ("MUTABLE",),
) -> dict[str, Any]:
    """处理一批 embedding 积压；encoder 缺省时惰性获取本地语义编码器。

    返回 {"status", "processed", "failed", "blocked_by_policy"}；status ∈
    ok/no_backlog/embedding_column_absent/encoder_unavailable/failed。
    降级是诚实上报：列/模型不可用时不把行标成 COMPLETED；被 mutability
    策略挡住的积压单独计数（不能靠重试解决）。
    """
    started = time.monotonic()
    status = "ok"
    processed = 0
    failed = 0
    mutability_list = ", ".join(f"'{m}'" for m in claimable_mutabilities) or "'MUTABLE'"
    try:
        if not await _column_exists(conn, table, "embedding"):
            status = "embedding_column_absent"
            memory_observability.record_metric(
                "memory.index.embedding_pipeline_unavailable", 1, kind="gauge"
            )
            return {"status": status, "processed": 0, "failed": 0, "blocked_by_policy": 0}
        if not await _column_exists(conn, table, "embedding_status"):
            status = "embedding_column_absent"
            return {"status": status, "processed": 0, "failed": 0, "blocked_by_policy": 0}

        # 被 mutability 策略挡住的积压：runtime 角色无法回写状态，单独上报。
        blocked = int(
            await conn.fetchval(
                f"""
                SELECT count(*) FROM {table}
                WHERE embedding_status IN ('PENDING','FAILED')
                  AND mutability NOT IN ({mutability_list})
                """
            )
            or 0
        )
        if blocked:
            memory_observability.record_metric(
                "memory.index.embedding_backlog_blocked", float(blocked), kind="gauge"
            )

        if encoder is None:
            try:
                from amo_data.local_semantic import get_local_semantic_encoder

                encoder = get_local_semantic_encoder()
            except Exception:
                status = "encoder_unavailable"
                memory_observability.record_metric(
                    "memory.index.encoder_unavailable", 1, kind="gauge"
                )
                return {
                    "status": status,
                    "processed": 0,
                    "failed": 0,
                    "blocked_by_policy": blocked,
                }

        rows = await conn.fetch(
            embedding_claim_sql(table, batch_size, claimable_mutabilities)
        )
        if not rows:
            status = "no_backlog"
            return {
                "status": status,
                "processed": 0,
                "failed": 0,
                "blocked_by_policy": blocked,
            }

        texts = [f"{row['title'] or ''}\n{row['body'] or ''}".strip() for row in rows]
        try:
            vectors = encoder.encode(texts)
        except Exception:
            # 编码整体失败：认领的行回退 FAILED，避免悬挂 PROCESSING。
            for row in rows:
                await conn.execute(embedding_fail_sql(table), row["id"])
            status = "encoder_unavailable"
            memory_observability.record_metric(
                "memory.index.encoder_unavailable", 1, kind="gauge"
            )
            return {
                "status": status,
                "processed": 0,
                "failed": len(rows),
                "blocked_by_policy": blocked,
            }

        commit_sql = embedding_commit_sql(table)
        fail_sql = embedding_fail_sql(table)
        for row, vector in zip(rows, vectors):
            try:
                await conn.execute(commit_sql, row["id"], vector_literal(vector))
                processed += 1
            except Exception:
                await conn.execute(fail_sql, row["id"])
                failed += 1
        return {
            "status": status,
            "processed": processed,
            "failed": failed,
            "blocked_by_policy": blocked,
        }
    except Exception as error:
        status = "failed"
        return {
            "status": status,
            "processed": processed,
            "failed": failed,
            "blocked_by_policy": locals().get("blocked", 0),
            "error": f"{type(error).__name__}: {error}"[:300],
        }
    finally:
        duration_ms = (time.monotonic() - started) * 1000.0
        memory_observability.record_metric(
            "memory.index.rebuild_embedding.duration_ms", duration_ms, kind="latency"
        )
        memory_observability.record_metric(
            "memory.index.rebuild_embedding.batches", kind="counter"
        )
        memory_observability.record_metric(
            "memory.index.rebuild_embedding.rows", float(processed), kind="counter"
        )


# ---------------------------------------------------------------------------
# 周期与常驻循环
# ---------------------------------------------------------------------------


async def run_rebuild_cycle(
    conn: Any,
    *,
    max_batches: int = 20,
    batch_size: int = 100,
    encoder: Any = None,
) -> dict[str, Any]:
    """单周期：FTS 重建检查 + embedding 积压分批（直到清空或达批上限）。"""
    memory_observability.heartbeat()
    fts_results = [await rebuild_fts_index(conn, spec) for spec in FTS_INDEX_SPECS]

    embedding_statuses: list[str] = []
    for _ in range(max(1, max_batches)):
        result = await rebuild_embedding_batch(conn, batch_size=batch_size, encoder=encoder)
        embedding_statuses.append(result["status"])
        if result["status"] in {
            "no_backlog",
            "embedding_column_absent",
            "encoder_unavailable",
            "failed",
        }:
            break

    memory_observability.record_metric("memory.index.rebuild.cycles", kind="counter")
    return {
        "fts": fts_results,
        "embedding_statuses": embedding_statuses,
        "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


async def run_index_rebuild_worker(
    *,
    worker_id: str = "index-rebuild",
    interval_seconds: float = 60.0,
    max_batches: int = 20,
    batch_size: int = 100,
    connect: Any = None,
) -> None:
    """常驻循环：fail-safe，单周期异常不退出（§6：worker 健康检查与恢复）。

    ``connect`` 为 async context manager 工厂（默认 ``database.connection``）。
    DDL 需要 owner 权限：生产部署应传 migration/owner DSN 的连接工厂。
    连续失败按指数退避（上限 1h），避免故障期间空转打库。
    """
    connect = connect or database.connection
    consecutive_errors = 0
    while True:
        started = time.monotonic()
        try:
            async with connect() as conn:
                await run_rebuild_cycle(conn, max_batches=max_batches, batch_size=batch_size)
            consecutive_errors = 0
        except Exception:
            consecutive_errors += 1
            memory_observability.record_metric(
                "memory.index.rebuild.cycle_errors", kind="counter"
            )
            memory_observability.record_access_decision("ERROR")
        finally:
            memory_observability.heartbeat()
            memory_observability.record_metric(
                "memory.index.rebuild.cycle_ms",
                (time.monotonic() - started) * 1000.0,
                kind="latency",
            )
        if consecutive_errors:
            # 指数封顶 2**16：避免长期故障时 2**n 溢出 float（OverflowError）。
            backoff = interval_seconds * float(2 ** min(consecutive_errors, 16))
            await asyncio.sleep(min(3600.0, backoff))
        else:
            await asyncio.sleep(interval_seconds)