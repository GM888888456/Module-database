"""润色回答落库契约（1024 项目）。

验证 docs/RETRIEVAL_AND_POLISHED_ANSWER.md §2 的持久化约定能被 PostgreSQL 接受并读回：
memory_type='ASSISTANT_RESPONSE'、partition='GROWTH'、verification='UNCONFIRMED'、
reality_mode='TOOL_OBSERVED'、idempotency_key 去重、append-only。
整个测试在事务内执行并回滚，不污染共享测试库。
"""

from __future__ import annotations

import os
from uuid import uuid4

import asyncpg
import pytest

OWNER_DSN = os.getenv("AMO_DATA_TEST_OWNER_DSN")


POLISHED_ANSWER_CONVENTION = {
    "memory_type": "ASSISTANT_RESPONSE",
    "partition": "GROWTH",
    "verification": "UNCONFIRMED",
    "reality_mode": "TOOL_OBSERVED",
    "mutability": "APPEND_ONLY",
}


@pytest.mark.asyncio
@pytest.mark.skipif(not OWNER_DSN, reason="PostgreSQL owner DSN not configured")
async def test_polished_answer_convention_round_trips_and_is_idempotent():
    conn = await asyncpg.connect(OWNER_DSN)
    transaction = conn.transaction()
    await transaction.start()
    try:
        # 自包含：在事务内创建一个临时 PERSON 作为回答的所有者，回滚后不残留。
        owner_id = await conn.fetchval(
            """
            INSERT INTO entities(
                entity_type, canonical_name, partition, visibility, verification,
                source_type, mutability, reality_mode
            ) VALUES ('PERSON',$1,'GROWTH','PRIVATE','UNCONFIRMED',
                      'INTEGRATION_TEST','APPEND_ONLY','TOOL_OBSERVED')
            RETURNING id
            """,
            f"polished-contract-{uuid4()}",
        )
        assert owner_id is not None
        idempotency_key = f"chat:polished-contract:{uuid4()}"
        insert_sql = """
            INSERT INTO memory_items(
                owner_entity_id, memory_type, domain, title, summary, content,
                event_precision, clarity, importance, participants, partition, visibility,
                verification, confidence, source_type, source_ref, mutability,
                idempotency_key, life_stage, life_track, event_category, reality_mode
            ) VALUES ($1,$2,$3,$4,$5,$6,'UNKNOWN','PARTIAL',60,$7,$8,$9,$10,$11,$12,$13,$14,$15,
                      'UNKNOWN','RELATIONSHIPS','OTHER',$16)
            ON CONFLICT (owner_entity_id, idempotency_key) WHERE idempotency_key IS NOT NULL DO NOTHING
            RETURNING id
        """
        first = await conn.fetchrow(
            insert_sql, owner_id, POLISHED_ANSWER_CONVENTION["memory_type"],
            "life_history.conversation", "润色回答契约测试", "摘要", "润色后的成品文本。",
            [], POLISHED_ANSWER_CONVENTION["partition"], "PRIVATE",
            POLISHED_ANSWER_CONVENTION["verification"], 0.9,
            "USER_AUTHORIZED_GENERATION", "contract:test",
            POLISHED_ANSWER_CONVENTION["mutability"], idempotency_key,
            POLISHED_ANSWER_CONVENTION["reality_mode"],
        )
        assert first is not None
        # 同一 idempotency_key 重试不产生新行
        second = await conn.fetchrow(
            insert_sql, owner_id, POLISHED_ANSWER_CONVENTION["memory_type"],
            "life_history.conversation", "润色回答契约测试", "摘要", "润色后的成品文本。",
            [], POLISHED_ANSWER_CONVENTION["partition"], "PRIVATE",
            POLISHED_ANSWER_CONVENTION["verification"], 0.9,
            "USER_AUTHORIZED_GENERATION", "contract:test",
            POLISHED_ANSWER_CONVENTION["mutability"], idempotency_key,
            POLISHED_ANSWER_CONVENTION["reality_mode"],
        )
        assert second is None

        row = await conn.fetchrow(
            "SELECT memory_type, partition, verification, reality_mode, mutability, idempotency_key "
            "FROM memory_items WHERE id = $1", first["id"],
        )
        assert row["memory_type"] == "ASSISTANT_RESPONSE"
        assert row["partition"] == "GROWTH"
        assert row["verification"] == "UNCONFIRMED"
        assert row["reality_mode"] == "TOOL_OBSERVED"
        assert row["mutability"] == "APPEND_ONLY"

        # 回答记录可被按 memory_type 检索，与个人记忆隔离
        count = await conn.fetchval(
            "SELECT count(*) FROM memory_items WHERE owner_entity_id=$1 AND memory_type='ASSISTANT_RESPONSE'",
            owner_id,
        )
        assert count >= 1
    finally:
        await transaction.rollback()
        await conn.close()
