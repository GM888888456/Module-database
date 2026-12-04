import os
from uuid import uuid4

import asyncpg
import pytest


RUNTIME_DSN = os.getenv("AMO_DATA_TEST_RUNTIME_DSN")
OWNER_DSN = os.getenv("AMO_DATA_TEST_OWNER_DSN")


@pytest.mark.asyncio
@pytest.mark.skipif(not RUNTIME_DSN or not OWNER_DSN, reason="PostgreSQL integration DSNs not configured")
async def test_migration_ledger_and_foundation_guards():
    runtime = await asyncpg.connect(RUNTIME_DSN)
    owner = await asyncpg.connect(OWNER_DSN)
    try:
        versions = await runtime.fetchval("SELECT count(*) FROM schema_migrations")
        assert versions == 8

        growth_id = await runtime.fetchval(
            """
            INSERT INTO entities(
                entity_type, canonical_name, partition, visibility,
                verification, source_type, mutability
            ) VALUES ('TEST','runtime-growth','GROWTH','PRIVATE',
                      'UNCONFIRMED','INTEGRATION_TEST','APPEND_ONLY')
            RETURNING id
            """
        )

        with pytest.raises(asyncpg.PostgresError):
            await runtime.execute(
                """
                INSERT INTO entities(
                    entity_type, canonical_name, partition, visibility,
                    verification, source_type, mutability
                ) VALUES ('TEST','runtime-foundation','FOUNDATION','PRIVATE',
                          'CONFIRMED_BY_USER','INTEGRATION_TEST','IMMUTABLE')
                """
            )

        foundation_id = await owner.fetchval(
            """
            INSERT INTO entities(
                entity_type, canonical_name, partition, visibility,
                verification, source_type, mutability
            ) VALUES ('TEST',$1,'FOUNDATION','PRIVATE',
                      'CONFIRMED_BY_USER','BOOTSTRAP_TEST','IMMUTABLE')
            RETURNING id
            """,
            f"bootstrap-{uuid4()}",
        )

        with pytest.raises(asyncpg.PostgresError):
            await runtime.execute(
                "UPDATE entities SET canonical_name = 'tampered' WHERE id = $1",
                foundation_id,
            )

        with pytest.raises(asyncpg.PostgresError):
            await runtime.execute(
                "UPDATE entities SET canonical_name = 'changed' WHERE id = $1",
                growth_id,
            )
    finally:
        await runtime.close()
        await owner.close()
