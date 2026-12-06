"""步骤② 索引重建演练驱动（一次性脚本，不入库）。

(a) 生产只读探测：FTS 健康检测（健康→零 DDL）+ embedding 缺列诚实降级；
(b) 临时库端到端：DROP→CONCURRENTLY 重建（created）、补 embedding 列后
    假编码器分批提交（COMPLETED+indexed_at）、失败编码器回退（FAILED）。
"""

import asyncio
import json
import os
from uuid import uuid4

import asyncpg

from amo_data import memory_observability
from amo_data.index_rebuild import (
    FTS_INDEX_SPECS,
    rebuild_embedding_batch,
    rebuild_fts_index,
)

PROD_DSN = (
    "postgresql://amo_data_runtime:" + os.environ.get("AMO_DATA_RUNTIME_PASSWORD", "")
    + "@postgres:5432/amo_data"
)
SCRATCH_DSN = (
    "postgresql://amo_data:" + os.environ.get("POSTGRES_PASSWORD", "")
    + "@postgres:5432/amo_drill_20261206090005_c31e7fe3"
)


class FakeEncoder:
    def encode(self, texts):
        return [[0.01] * 512 for _ in texts]


class FailEncoder:
    def encode(self, texts):
        raise RuntimeError("drill: model unavailable")


async def _index_valid(conn, index_name: str) -> bool:
    return bool(
        await conn.fetchval(
            """
            SELECT i.indisvalid
            FROM pg_index i
            JOIN pg_class ic ON ic.oid = i.indexrelid
            JOIN pg_class t ON t.oid = i.indrelid
            WHERE t.relname = 'retrieval_documents' AND ic.relname = $1
            """,
            index_name,
        )
    )


async def main() -> dict:
    result: dict = {}

    # (a) 生产只读探测
    prod = await asyncpg.connect(PROD_DSN)
    try:
        before = {
            "memory_items": await prod.fetchval("SELECT count(*) FROM memory_items"),
            "async_jobs": await prod.fetchval("SELECT count(*) FROM async_jobs"),
        }
        fts = [await rebuild_fts_index(prod, spec) for spec in FTS_INDEX_SPECS]
        emb = await rebuild_embedding_batch(prod, batch_size=5)
        after = {
            "memory_items": await prod.fetchval("SELECT count(*) FROM memory_items"),
            "async_jobs": await prod.fetchval("SELECT count(*) FROM async_jobs"),
        }
        result["prod"] = {"fts": fts, "embedding": emb, "before": before, "after": after}
    finally:
        await prod.close()

    # (b) 临时库端到端
    scr = await asyncpg.connect(SCRATCH_DSN)
    try:
        # 干净状态：清掉上一轮演练可能加的 embedding 列（临时库可弃）。
        await scr.execute(
            "ALTER TABLE retrieval_documents DROP COLUMN IF EXISTS embedding"
        )
        # b1: 健康检测（应为 healthy，零 DDL）
        healthy = await rebuild_fts_index(scr, FTS_INDEX_SPECS[0])
        # b2: DROP → 真实 CREATE INDEX CONCURRENTLY（2273 行）→ created
        await scr.execute("DROP INDEX IF EXISTS idx_retrieval_fts")
        created = await rebuild_fts_index(scr, FTS_INDEX_SPECS[0])
        created_valid = await _index_valid(scr, "idx_retrieval_fts")
        # b3: embedding 列缺失 → 诚实降级（零写入）
        emb_absent = await rebuild_embedding_batch(scr, batch_size=5)
        # b4: 补列 + 3 行 PENDING → 假编码器分批 → COMPLETED + indexed_at
        await scr.execute(
            "ALTER TABLE retrieval_documents ADD COLUMN IF NOT EXISTS embedding vector(512)"
        )
        ids = []
        for i in range(3):
            rid = await scr.fetchval(
                """
                INSERT INTO retrieval_documents(
                    source_type, source_id, domain, body, partition,
                    visibility, verification, embedding_status
                ) VALUES ('TEST',$2,'life',$1,'GROWTH','PUBLIC',
                          'CONFIRMED_BY_USER','PENDING')
                RETURNING id
                """,
                f"drill-emb-{i}-{uuid4().hex[:6]}",
                uuid4(),
            )
            ids.append(rid)
        emb_ok = await rebuild_embedding_batch(scr, batch_size=10, encoder=FakeEncoder())
        emb_rows = await scr.fetch(
            """
            SELECT embedding_status, (indexed_at IS NOT NULL) AS has_indexed_at,
                   (embedding IS NOT NULL) AS has_vector
            FROM retrieval_documents WHERE id = ANY($1::uuid[])
            """,
            ids,
        )
        # b5: 失败编码器 → 认领行回退 FAILED（不悬挂 PROCESSING）
        rid_fail = await scr.fetchval(
            """
            INSERT INTO retrieval_documents(
                source_type, source_id, domain, body, partition,
                visibility, verification, embedding_status
            ) VALUES ('TEST',$1,'life','drill-fail','GROWTH','PUBLIC',
                      'CONFIRMED_BY_USER','PENDING')
            RETURNING id
            """,
            uuid4(),
        )
        emb_fail = await rebuild_embedding_batch(scr, batch_size=10, encoder=FailEncoder())
        fail_status = await scr.fetchval(
            "SELECT embedding_status FROM retrieval_documents WHERE id = $1", rid_fail
        )
        result["scratch"] = {
            "healthy_detect": healthy,
            "drop_then_created": created,
            "created_index_valid": created_valid,
            "embedding_absent_degrade": emb_absent,
            "embedding_batch_ok": emb_ok,
            "embedding_rows_after": [dict(r) for r in emb_rows],
            "embedding_fail_batch": emb_fail,
            "fail_row_status_after": fail_status,
        }
    finally:
        await scr.close()

    result["metrics"] = {
        k: v
        for k, v in memory_observability.snapshot()["metrics"].items()
        if "index" in k
    }
    return result


if __name__ == "__main__":
    print(json.dumps(asyncio.run(main()), ensure_ascii=False, indent=2, default=str))