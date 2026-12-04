import os
from uuid import uuid4

import asyncpg
import pytest


RUNTIME_DSN = os.getenv("AMO_DATA_TEST_RUNTIME_DSN")
OWNER_DSN = os.getenv("AMO_DATA_TEST_OWNER_DSN")


@pytest.mark.asyncio
@pytest.mark.skipif(not RUNTIME_DSN or not OWNER_DSN, reason="PostgreSQL integration DSNs not configured")
async def test_knowledge_sources_and_chunks_enforce_foundation_guards():
    runtime = await asyncpg.connect(RUNTIME_DSN)
    owner = await asyncpg.connect(OWNER_DSN)
    source_id = uuid4()
    chunk_id = uuid4()
    try:
        await owner.execute(
            """
            INSERT INTO knowledge_sources (
                id, source_key, title, original_filename, source_kind,
                reality_mode, verification, freshness, visibility,
                access_scope, partition, mutability, content, content_sha256
            ) VALUES (
                $1,$2,'foundation source','foundation.md','TEST',
                'USER_ASSERTED','UNCONFIRMED','NEEDS_REVIEW','PRIVATE',
                'PRIVATE','FOUNDATION','IMMUTABLE','test source','sha256-test'
            )
            """,
            source_id,
            "test-foundation-" + str(source_id),
        )

        await owner.execute(
            """
            INSERT INTO knowledge_chunks (
                id, source_id, chunk_index, heading, domain, title, body,
                reality_mode, verification, freshness, visibility,
                partition, mutability
            ) VALUES (
                $1,$2,0,'test','identity','foundation chunk','test body',
                'USER_ASSERTED','UNCONFIRMED','NEEDS_REVIEW','PRIVATE',
                'FOUNDATION','IMMUTABLE'
            )
            """,
            chunk_id,
            source_id,
        )

        with pytest.raises(asyncpg.PostgresError):
            await runtime.execute(
                "UPDATE knowledge_sources SET title = 'tampered' WHERE id = $1",
                source_id,
            )

        with pytest.raises(asyncpg.PostgresError):
            await runtime.execute(
                "UPDATE knowledge_chunks SET body = 'tampered' WHERE id = $1",
                chunk_id,
            )
    finally:
        await owner.execute("DELETE FROM knowledge_chunks WHERE id = $1", chunk_id)
        await owner.execute("DELETE FROM knowledge_sources WHERE id = $1", source_id)
        await runtime.close()
        await owner.close()
