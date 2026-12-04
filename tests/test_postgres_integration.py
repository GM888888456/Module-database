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


@pytest.mark.asyncio
@pytest.mark.skipif(not RUNTIME_DSN, reason="PostgreSQL runtime DSN not configured")
async def test_durable_job_claim_heartbeat_and_completion():
    from amo_data.db import database
    from amo_data.jobs import claim_next_job, complete_job, enqueue_job, heartbeat_job

    pool = await asyncpg.create_pool(RUNTIME_DSN, min_size=1, max_size=2)
    database.pool = pool
    key = f"integration-job:{uuid4()}"
    try:
        async with pool.acquire() as conn:
            job_id = await enqueue_job(
                conn,
                job_type="INTEGRATION_TEST_JOB",
                payload={"test": True},
                idempotency_key=key,
                max_attempts=2,
            )
            duplicate_id = await enqueue_job(
                conn,
                job_type="INTEGRATION_TEST_JOB",
                payload={"test": "duplicate"},
                idempotency_key=key,
                max_attempts=2,
            )
            assert duplicate_id == job_id

        assert await claim_next_job("wrong-worker", ["OTHER_JOB"]) is None
        job = await claim_next_job("integration-worker", ["INTEGRATION_TEST_JOB"])
        assert job is not None
        assert job.id == job_id
        assert job.attempts == 1
        await heartbeat_job(job)
        await complete_job(job, "object://integration/result")

        async with pool.acquire() as conn:
            status = await conn.fetchval("SELECT status FROM async_jobs WHERE id = $1", job_id)
            attempt = await conn.fetchrow(
                "SELECT outcome FROM async_job_attempts WHERE job_id = $1 AND attempt_number = 1",
                job_id,
            )
            outbox_count = await conn.fetchval(
                "SELECT count(*) FROM outbox_events WHERE aggregate_id = $1",
                str(job_id),
            )
        assert status == "SUCCEEDED"
        assert attempt["outcome"] == "SUCCEEDED"
        assert outbox_count == 1
    finally:
        database.pool = None
        await pool.close()
