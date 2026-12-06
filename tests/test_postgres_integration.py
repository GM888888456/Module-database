import json
import os
from uuid import UUID, uuid4

import asyncpg
import pytest
from pathlib import Path


RUNTIME_DSN = os.getenv("AMO_DATA_TEST_RUNTIME_DSN")
OWNER_DSN = os.getenv("AMO_DATA_TEST_OWNER_DSN")


@pytest.mark.asyncio
@pytest.mark.skipif(not RUNTIME_DSN or not OWNER_DSN, reason="PostgreSQL integration DSNs not configured")
async def test_migration_ledger_and_foundation_guards():
    runtime = await asyncpg.connect(RUNTIME_DSN)
    owner = await asyncpg.connect(OWNER_DSN)
    try:
        versions = await runtime.fetchval("SELECT count(*) FROM schema_migrations")
        assert versions == len(list(Path(__file__).parents[1].glob('migrations/[0-9][0-9][0-9]_*.sql')))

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
    from amo_data.jobs import IdempotencyConflictError, claim_next_job, complete_job, enqueue_job, heartbeat_job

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
                payload={"test": True},
                idempotency_key=key,
                max_attempts=2,
            )
            assert duplicate_id == job_id
            with pytest.raises(IdempotencyConflictError):
                await enqueue_job(
                    conn,
                    job_type="INTEGRATION_TEST_JOB",
                    payload={"test": "different"},
                    idempotency_key=key,
                    max_attempts=2,
                )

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


@pytest.mark.asyncio
@pytest.mark.skipif(not RUNTIME_DSN, reason="PostgreSQL runtime DSN not configured")
async def test_due_schedule_creates_idempotent_job_and_execution_record():
    import json
    from datetime import datetime, timedelta, timezone

    from amo_data.db import database
    from amo_data.scheduler import enqueue_due_schedules

    pool = await asyncpg.create_pool(RUNTIME_DSN, min_size=1, max_size=2)
    database.pool = pool
    schedule_id = uuid4()
    due_at = datetime.now(timezone.utc) - timedelta(minutes=2)
    try:
        unconfirmed_schedule_id = uuid4()
        confirmed_schedule_id = uuid4()
        async with pool.acquire() as conn:
            verifier_id = await conn.fetchval(
                """
                INSERT INTO principals(code, display_name, principal_type)
                VALUES ($1,'Schedule Verification Principal','PLUGIN')
                RETURNING id
                """,
                f"schedule-verifier-{uuid4()}",
            )
            await conn.execute(
                """
                INSERT INTO schedules(
                    id, name, timezone, recurrence, next_run_at, enabled,
                    priority, exceptions, payload, partition, visibility,
                    verification, mutability, source_type
                ) VALUES (
                    $1,'integration-once','UTC',$2::jsonb,$3,true,70,'[]'::jsonb,
                    $4::jsonb,'GROWTH','PRIVATE','OBSERVED','MUTABLE','INTEGRATION_TEST'
                )
                """,
                schedule_id,
                json.dumps({"kind": "once", "run_at": due_at.isoformat()}),
                due_at,
                json.dumps({"job_type": "SCHEDULE_TRIGGER", "action": "integration"}),
            )
            await conn.execute(
                """
                INSERT INTO schedules(
                    id, name, timezone, recurrence, next_run_at, enabled,
                    priority, exceptions, payload, partition, visibility,
                    verification, mutability, source_type
                ) VALUES (
                    $1,'unconfirmed-once','UTC',$2::jsonb,$3,true,70,'[]'::jsonb,
                    $4::jsonb,'GROWTH','PRIVATE','UNCONFIRMED','MUTABLE','INTEGRATION_TEST'
                )
                """,
                unconfirmed_schedule_id,
                json.dumps({"kind": "once", "run_at": due_at.isoformat()}),
                due_at,
                json.dumps({"job_type": "SCHEDULE_TRIGGER", "action": "should-not-run"}),
            )
            await conn.execute(
                """
                INSERT INTO schedules(
                    id, name, timezone, recurrence, next_run_at, enabled,
                    priority, exceptions, payload, partition, visibility,
                    verification, mutability, source_type
                ) VALUES (
                    $1,'confirmed-proposal','UTC',$2::jsonb,$3,true,70,'[]'::jsonb,
                    $4::jsonb,'GROWTH','PRIVATE','PROPOSED','MUTABLE','INTEGRATION_TEST'
                )
                """,
                confirmed_schedule_id,
                json.dumps({"kind": "once", "run_at": due_at.isoformat()}),
                due_at,
                json.dumps({"job_type": "SCHEDULE_TRIGGER", "action": "confirmed"}),
            )
            await conn.execute(
                """
                INSERT INTO record_verification_events(
                    source_type, source_id, previous_status, new_status,
                    actor_id, reason, source_ref
                ) VALUES ('SCHEDULE',$1,'PROPOSED','CONFIRMED_BY_USER',$2,
                          'user accepted schedule','message:schedule-confirm')
                """,
                confirmed_schedule_id, verifier_id,
            )

        queued = await enqueue_due_schedules()
        assert queued == 2

        async with pool.acquire() as conn:
            schedule = await conn.fetchrow(
                "SELECT enabled, next_run_at FROM schedules WHERE id = $1",
                schedule_id,
            )
            execution = await conn.fetchrow(
                "SELECT status, job_id FROM schedule_executions WHERE schedule_id = $1",
                schedule_id,
            )
            job = await conn.fetchrow(
                "SELECT job_type, status, idempotency_key FROM async_jobs WHERE id = $1",
                execution["job_id"],
            )
            unconfirmed = await conn.fetchrow(
                "SELECT enabled, next_run_at FROM schedules WHERE id = $1",
                unconfirmed_schedule_id,
            )
            unconfirmed_executions = await conn.fetchval(
                "SELECT count(*) FROM schedule_executions WHERE schedule_id = $1",
                unconfirmed_schedule_id,
            )
            confirmed_execution = await conn.fetchrow(
                "SELECT status, job_id FROM schedule_executions WHERE schedule_id = $1",
                confirmed_schedule_id,
            )

        assert unconfirmed["enabled"] is True
        assert unconfirmed["next_run_at"] is not None
        assert unconfirmed_executions == 0
        assert confirmed_execution["status"] == "ENQUEUED"
        assert schedule["enabled"] is False
        assert schedule["next_run_at"] is None
        assert execution["status"] == "ENQUEUED"
        assert job["job_type"] == "SCHEDULE_TRIGGER"
        assert job["status"] == "QUEUED"
        assert job["idempotency_key"].startswith(f"schedule:{schedule_id}:")
    finally:
        database.pool = None
        await pool.close()


@pytest.mark.asyncio
@pytest.mark.skipif(not RUNTIME_DSN, reason="PostgreSQL runtime DSN not configured")
async def test_expired_lease_cannot_complete_after_reclaim():
    from amo_data.db import database
    from amo_data.jobs import LeaseLostError, claim_next_job, complete_job, enqueue_job

    pool = await asyncpg.create_pool(RUNTIME_DSN, min_size=1, max_size=2)
    database.pool = pool
    key = f"lease-reclaim:{uuid4()}"
    try:
        async with pool.acquire() as conn:
            job_id = await enqueue_job(
                conn,
                job_type="LEASE_TEST_JOB",
                payload={"test": "lease"},
                idempotency_key=key,
                max_attempts=3,
            )

        stale_claim = await claim_next_job("worker:old-instance", ["LEASE_TEST_JOB"])
        assert stale_claim is not None
        async with pool.acquire() as conn:
            await conn.execute(
                "UPDATE async_jobs SET lease_until = now() - interval '1 second' WHERE id = $1",
                job_id,
            )

        current_claim = await claim_next_job("worker:new-instance", ["LEASE_TEST_JOB"])
        assert current_claim is not None
        assert current_claim.attempts == 2
        with pytest.raises(LeaseLostError):
            await complete_job(stale_claim, "object://stale")
        await complete_job(current_claim, "object://current")

        async with pool.acquire() as conn:
            result_ref = await conn.fetchval("SELECT result_ref FROM async_jobs WHERE id = $1", job_id)
        assert result_ref == "object://current"
    finally:
        database.pool = None
        await pool.close()


@pytest.mark.asyncio
@pytest.mark.skipif(not RUNTIME_DSN or not OWNER_DSN, reason="PostgreSQL integration DSNs not configured")
async def test_verification_events_are_append_only_and_block_foundation():
    runtime = await asyncpg.connect(RUNTIME_DSN)
    owner = await asyncpg.connect(OWNER_DSN)
    try:
        principal_id = await runtime.fetchval(
            """
            INSERT INTO principals(code, display_name, principal_type)
            VALUES ($1,'Verification Test Principal','PLUGIN')
            RETURNING id
            """,
            f"verification-test-{uuid4()}",
        )
        growth_id = uuid4()
        await runtime.execute(
            """
            INSERT INTO entities(
                id, entity_type, canonical_name, partition, visibility,
                verification, source_type, mutability
            ) VALUES ($1,'TEST','proposed-growth','GROWTH','PRIVATE',
                      'PROPOSED','INTEGRATION_TEST','APPEND_ONLY')
            """,
            growth_id,
        )
        await runtime.execute(
            """
            INSERT INTO retrieval_documents(
                source_type, source_id, domain, title, body, partition,
                visibility, verification, entity_ids, mutability
            ) VALUES ('ENTITY',$1,'people','proposed-growth','candidate record',
                      'GROWTH','PRIVATE','PROPOSED',ARRAY[$1]::uuid[],'MUTABLE')
            """,
            growth_id,
        )
        event_id = await runtime.fetchval(
            """
            INSERT INTO record_verification_events(
                source_type, source_id, previous_status, new_status,
                actor_id, reason, source_ref
            ) VALUES ('ENTITY',$1,'PROPOSED','CONFIRMED_BY_USER',$2,
                      'explicit test confirmation','message:test-1')
            RETURNING id
            """,
            growth_id, principal_id,
        )
        effective_status = await runtime.fetchval(
            """
            SELECT coalesce(v.new_status, d.verification)
            FROM retrieval_documents d
            LEFT JOIN LATERAL (
                SELECT new_status FROM record_verification_events e
                WHERE e.source_type = d.source_type AND e.source_id = d.source_id
                ORDER BY e.occurred_at DESC LIMIT 1
            ) v ON true
            WHERE d.source_type = 'ENTITY' AND d.source_id = $1
            """,
            growth_id,
        )
        assert effective_status == "CONFIRMED_BY_USER"

        with pytest.raises(asyncpg.PostgresError):
            await runtime.execute(
                "UPDATE record_verification_events SET reason = 'tampered' WHERE id = $1",
                event_id,
            )

        foundation_id = uuid4()
        await owner.execute(
            """
            INSERT INTO entities(
                id, entity_type, canonical_name, partition, visibility,
                verification, source_type, mutability
            ) VALUES ($1,'TEST','foundation-person','FOUNDATION','PRIVATE',
                      'CONFIRMED_BY_USER','BOOTSTRAP_TEST','IMMUTABLE')
            """,
            foundation_id,
        )
        await owner.execute(
            """
            INSERT INTO retrieval_documents(
                source_type, source_id, domain, title, body, partition,
                visibility, verification, entity_ids, mutability
            ) VALUES ('ENTITY',$1,'people','foundation-person','protected record',
                      'FOUNDATION','PRIVATE','CONFIRMED_BY_USER',ARRAY[$1]::uuid[],'MUTABLE')
            """,
            foundation_id,
        )
        with pytest.raises(asyncpg.PostgresError):
            await runtime.execute(
                """
                INSERT INTO record_verification_events(
                    source_type, source_id, previous_status, new_status,
                    actor_id, reason, source_ref
                ) VALUES ('ENTITY',$1,'CONFIRMED_BY_USER','DISPUTED',$2,
                          'runtime tampering','test')
                """,
                foundation_id, principal_id,
            )
    finally:
        await runtime.close()
        await owner.close()


@pytest.mark.asyncio
@pytest.mark.skipif(not RUNTIME_DSN, reason="PostgreSQL runtime DSN not configured")
async def test_life_history_coverage_audit_is_append_only_and_rows_cannot_be_deleted():
    runtime = await asyncpg.connect(RUNTIME_DSN)
    try:
        principal_id = await runtime.fetchval(
            """
            INSERT INTO principals(code, display_name, principal_type)
            VALUES ($1,'Life History Coverage Test','PLUGIN')
            RETURNING id
            """,
            f"life-history-coverage-{uuid4()}",
        )
        owner_id = await runtime.fetchval(
            """
            INSERT INTO entities(
                entity_type, canonical_name, partition, visibility,
                verification, source_type, mutability
            ) VALUES ('PERSON',$1,'GROWTH','PRIVATE',
                      'UNCONFIRMED','INTEGRATION_TEST','APPEND_ONLY')
            RETURNING id
            """,
            f"life-history-owner-{uuid4()}",
        )
        coverage_id = await runtime.fetchval(
            """
            INSERT INTO life_history_coverage(
                owner_entity_id, age_band, life_track, coverage_status,
                evidence_refs, review_note, updated_by
            ) VALUES ($1,'18_22','EDUCATION','UNKNOWN','{}','', $2)
            RETURNING id
            """,
            owner_id,
            principal_id,
        )
        await runtime.execute(
            """
            UPDATE life_history_coverage
            SET coverage_status = 'PARTIAL',
                evidence_refs = ARRAY['conversation:integration-test'],
                review_note = 'Some education history is sourced',
                updated_by = $2,
                updated_at = now()
            WHERE id = $1
            """,
            coverage_id,
            principal_id,
        )
        history = await runtime.fetch(
            """
            SELECT operation FROM life_history_coverage_history
            WHERE coverage_id = $1 ORDER BY id
            """,
            coverage_id,
        )
        assert [row["operation"] for row in history] == ["INSERT", "UPDATE"]

        with pytest.raises(asyncpg.PostgresError):
            await runtime.execute(
                "DELETE FROM life_history_coverage WHERE id = $1",
                coverage_id,
            )

        with pytest.raises(asyncpg.PostgresError):
            await runtime.execute(
                "UPDATE life_history_coverage_history SET operation = 'INSERT' WHERE coverage_id = $1",
                coverage_id,
            )
    finally:
        await runtime.close()


@pytest.mark.asyncio
@pytest.mark.skipif(not OWNER_DSN, reason="PostgreSQL bootstrap DSN not configured")
async def test_confirmed_life_history_seed_bootstrap_is_idempotent_and_loads_sourced_events():
    import json
    from pathlib import Path

    from amo_data.bootstrap_life_history import bootstrap_life_history

    seed_path = Path(__file__).parents[1] / "seed" / "life_history" / "shen_xinmo.json"
    seed = json.loads(seed_path.read_text(encoding="utf-8"))
    owner = await asyncpg.connect(OWNER_DSN)
    try:
        first = await bootstrap_life_history(owner, seed)
        assert first == {
            "entities": 9,
            "facts": 11,
            "relationships": 8,
            "memories": 11,
            "coverage_cells": 63,
            "periods": 81,
            "period_track_cells": 729,
            "capture_templates": 63,
            "pre_primary_capture_documents": 115,
            "life_history_reference_indexes": 6,
            "canonical_fact_registry_rows": 26,
            "canonical_fact_source_links": 3,
            "public_context_sources": 4,
            "personality_traits": 15,
            "timeline_events": 23,
            "event_people": 29,
            "event_time_bounds": 23,
            "knowledge_sources": 6,
            "memory_acquisitions": 33,
            "event_source_links": 26,
            "event_relations": 13,
            "event_retrieval_documents": 23,
            "day_event_links": 1,
            "monthly_periods": 307,
            "retrieval_points": 5526,
            "daily_calendar_days": 9357,
            "calendar_sources": 0,
            "confirmed_coverage_cells": 4,
        }

        second = await bootstrap_life_history(owner, seed)
        assert second == {
            "entities": 0,
            "facts": 0,
            "relationships": 0,
            "memories": 0,
            "coverage_cells": 0,
            "periods": 0,
            "period_track_cells": 0,
            "capture_templates": 0,
            "pre_primary_capture_documents": 0,
            "life_history_reference_indexes": 0,
            "canonical_fact_registry_rows": 0,
            "canonical_fact_source_links": 0,
            "public_context_sources": 0,
            "personality_traits": 0,
            "timeline_events": 0,
            "event_people": 0,
            "event_time_bounds": 0,
            "knowledge_sources": 0,
            "memory_acquisitions": 0,
            "event_source_links": 0,
            "event_relations": 0,
            "event_retrieval_documents": 0,
            "day_event_links": 0,
            "monthly_periods": 0,
            "retrieval_points": 0,
            "daily_calendar_days": 0,
            "calendar_sources": 0,
            "confirmed_coverage_cells": 0,
        }

        person_id = await owner.fetchval(
            "SELECT id FROM entities WHERE entity_type = 'PERSON' AND canonical_name = '沈心沫'"
        )
        company_id = await owner.fetchval(
            "SELECT id FROM entities WHERE entity_type = 'ORGANIZATION' AND canonical_name = '智慧幻方科技集团'"
        )
        brand = await owner.fetchrow(
            "SELECT id, entity_type, attributes FROM entities WHERE canonical_name = 'AiopAmo'"
        )
        brand_relation = await owner.fetchval(
            "SELECT count(*) FROM relationships WHERE from_entity_id = $1 AND to_entity_id = $2 AND relation_type = 'BRAND_OF'",
            brand["id"], company_id,
        )
        architecture_fact = await owner.fetchval(
            "SELECT object_value FROM facts WHERE subject_id = $1 AND predicate = 'architecture_reference' AND domain = 'company.architecture'",
            company_id,
        )
        if isinstance(architecture_fact, str):
            architecture_fact = json.loads(architecture_fact)
        assert brand["entity_type"] == "AI_MODEL_BRAND"
        assert brand_relation == 1
        assert architecture_fact["reference"] == "幻方量化"
        assert architecture_fact["reference_person"] == "梁文锋"
        assert architecture_fact["is_affiliation_or_partnership"] is False
        coverage_count = await owner.fetchval(
            "SELECT count(*) FROM life_history_coverage WHERE owner_entity_id = $1",
            person_id,
        )
        period_count = await owner.fetchval(
            "SELECT count(*) FROM life_history_periods WHERE owner_entity_id = $1",
            person_id,
        )
        canonical_fact_count = await owner.fetchval(
            "SELECT count(*) FROM life_history_canonical_fact_registry WHERE owner_entity_id=$1",
            person_id,
        )
        canonical_event_targets = await owner.fetchval(
            "SELECT count(*) FROM life_history_canonical_fact_registry WHERE owner_entity_id=$1 AND timeline_event_id IS NOT NULL",
            person_id,
        )
        canonical_context_targets = await owner.fetchval(
            "SELECT count(*) FROM life_history_canonical_fact_registry WHERE owner_entity_id=$1 AND fact_id IS NOT NULL",
            person_id,
        )
        assert (canonical_fact_count, canonical_event_targets, canonical_context_targets) == (26, 23, 3)
        university_period = await owner.fetchrow(
            """
            SELECT period_data, institution, precision
            FROM life_history_periods
            WHERE owner_entity_id = $1 AND slot_id = 'UNI-M01'
            """,
            person_id,
        )
        school_period = await owner.fetchrow(
            """
            SELECT period_data, institution, precision
            FROM life_history_periods
            WHERE owner_entity_id = $1 AND slot_id = 'PRI-1-T1'
            """,
            person_id,
        )
        period_track_count = await owner.fetchval(
            """
            SELECT count(*) FROM life_history_period_coverage c
            JOIN life_history_periods p ON p.id = c.period_id
            WHERE p.owner_entity_id = $1
            """,
            person_id,
        )
        unknown_period_cells = await owner.fetchval(
            """
            SELECT count(*) FROM life_history_period_coverage c
            JOIN life_history_periods p ON p.id = c.period_id
            WHERE p.owner_entity_id = $1 AND c.coverage_status = 'UNKNOWN'
            """,
            person_id,
        )
        confirmed_period_cells = await owner.fetchval(
            """
            SELECT count(*) FROM life_history_period_coverage c
            JOIN life_history_periods p ON p.id = c.period_id
            WHERE p.owner_entity_id = $1 AND c.coverage_status = 'USER_CONFIRMED'
            """,
            person_id,
        )
        marriage_period_event_links = await owner.fetchval(
            """
            SELECT count(*) FROM life_history_period_coverage c
            JOIN life_history_periods p ON p.id = c.period_id
            JOIN memory_items m ON m.id = ANY(c.event_ids)
            WHERE p.owner_entity_id = $1 AND p.slot_id = 'EARLY-ADULT-25'
              AND m.idempotency_key = 'shen-xinmo:REL-005'
            """,
            person_id,
        )
        timeline_count = await owner.fetchval(
            "SELECT count(*) FROM timeline_events WHERE owner_entity_id = $1",
            person_id,
        )
        retrieval_count = await owner.fetchval(
            "SELECT count(*) FROM retrieval_documents WHERE entity_ids @> ARRAY[$1]::uuid[]",
            person_id,
        )
        pre_primary_doc_count = await owner.fetchval(
            """
            SELECT count(*) FROM retrieval_documents
            WHERE entity_ids @> ARRAY[$1]::uuid[]
              AND source_ref = 'seed:shen_xinmo_pre_primary_capture_matrix:v1'
            """,
            person_id,
        )
        assert pre_primary_doc_count == 115
        reference_index_count = await owner.fetchval(
            """
            SELECT count(*) FROM retrieval_documents
            WHERE entity_ids @> ARRAY[$1]::uuid[]
              AND source_type IN (
                  'CANONICAL_FACT_REGISTRY','EVENT_DEDUP_MAP','LIFE_HISTORY_CAPTURE_INDEX'
              )
              AND source_ref IN (
                  'seed/life_history/canonical_fact_registry.json',
                  'seed/life_history/event_dedup_map.json',
                  'seed/life_history/shen_xinmo_family_network.json',
                  'seed/life_history/shen_xinmo_interests.json',
                  'seed/life_history/shen_xinmo_life_texture.json',
                  'seed/life_history/shen_xinmo_school_network.json'
              )
            """,
            person_id,
        )
        assert reference_index_count == 6
        memory_count = await owner.fetchval(
            "SELECT count(*) FROM memory_items WHERE owner_entity_id = $1",
            person_id,
        )
        personality_count = await owner.fetchval(
            "SELECT count(*) FROM personality_traits WHERE owner_entity_id = $1",
            person_id,
        )
        foundation_memory_count = await owner.fetchval(
            "SELECT count(*) FROM memory_items WHERE owner_entity_id = $1 AND partition = 'FOUNDATION'",
            person_id,
        )
        growth_memory_count = await owner.fetchval(
            "SELECT count(*) FROM memory_items WHERE owner_entity_id = $1 AND partition = 'GROWTH'",
            person_id,
        )
        proposed_wedding = await owner.fetchrow(
            """
            SELECT verification, visibility, life_stage, life_track, partition
            FROM retrieval_documents
            WHERE domain = 'life_history.wedding'
              AND title = '完整中式婚礼仪式流程框架（待核实实际细节）'
            """
        )
        spouse_edge_count = await owner.fetchval(
            """
            SELECT count(*) FROM relationships
            WHERE from_entity_id = $1 AND relation_type = 'SPOUSE_OF'
            """,
            person_id,
        )
        confirmed_coverage_count = await owner.fetchval(
            """
            SELECT count(*) FROM life_history_coverage
            WHERE owner_entity_id = $1 AND age_band = '23_25'
              AND coverage_status = 'USER_CONFIRMED'
            """,
            person_id,
        )
        assert confirmed_coverage_count == 2
        total_confirmed_coverage = await owner.fetchval(
            """
            SELECT count(*) FROM life_history_coverage
            WHERE owner_entity_id = $1 AND coverage_status = 'USER_CONFIRMED'
            """,
            person_id,
        )
        early_family_confirmed = await owner.fetchval(
            """
            SELECT count(*) FROM life_history_coverage
            WHERE owner_entity_id = $1 AND life_track = 'FAMILY_HOME'
              AND age_band IN ('0_2','3_5') AND coverage_status = 'USER_CONFIRMED'
            """,
            person_id,
        )
        # seed 的 4 个已确认格必须全部落库，不能只落 23_25 的两格。
        assert total_confirmed_coverage == 4
        assert early_family_confirmed == 2
        assert coverage_count == 63
        assert period_count == 81
        university_period_data = university_period["period_data"]
        if isinstance(university_period_data, str):
            university_period_data = json.loads(university_period_data)
        school_period_data = school_period["period_data"]
        if isinstance(school_period_data, str):
            school_period_data = json.loads(school_period_data)
        assert university_period["institution"] == "御茶水女子大学"
        assert university_period["precision"] == "MONTH"
        assert university_period_data["major_direction"] == "信息科学/计算机方向"
        assert university_period_data["record_kind"] == "CAPTURE_SLOT"
        assert len(university_period_data["tracks"]) == 9
        assert school_period["institution"] == "梅子小学"
        assert school_period["precision"] == "TERM"
        assert school_period_data["period"]["label"] == "小学1年级第1学期"
        assert len(school_period_data["tracks"]) == 9
        assert period_track_count == 729
        assert unknown_period_cells == 727
        assert confirmed_period_cells == 2
        assert marriage_period_event_links == 2
        assert timeline_count == 23
        assert memory_count == 11
        event_people_count = await owner.fetchval(
            "SELECT count(*) FROM life_history_event_people WHERE owner_entity_id = $1",
            person_id,
        )
        time_bound_count = await owner.fetchval(
            "SELECT count(*) FROM life_history_event_time_bounds WHERE owner_entity_id = $1",
            person_id,
        )
        knowledge_source_count = await owner.fetchval(
            "SELECT count(*) FROM life_history_knowledge_sources WHERE owner_entity_id = $1",
            person_id,
        )
        acquisition_count = await owner.fetchval(
            "SELECT count(*) FROM life_history_memory_acquisitions WHERE owner_entity_id = $1",
            person_id,
        )
        event_source_link_count = await owner.fetchval(
            "SELECT count(*) FROM life_history_event_source_links WHERE owner_entity_id = $1",
            person_id,
        )
        causal_relation_count = await owner.fetchval(
            "SELECT count(*) FROM life_history_event_causality WHERE owner_entity_id = $1",
            person_id,
        )
        temporal_relation_count = await owner.fetchval(
            "SELECT count(*) FROM life_history_event_relations WHERE owner_entity_id = $1",
            person_id,
        )
        assert (event_people_count, time_bound_count, knowledge_source_count) == (29, 23, 6)
        assert (acquisition_count, event_source_link_count) == (33, 26)
        assert causal_relation_count + temporal_relation_count == 13
        day_event_link_count = await owner.fetchval(
            "SELECT count(*) FROM life_history_day_event_links WHERE owner_entity_id = $1",
            person_id,
        )
        assert day_event_link_count == 1
        calendar_day_count = await owner.fetchval(
            "SELECT count(*) FROM life_history_calendar_days WHERE owner_entity_id = $1",
            person_id,
        )
        birth_link_date = await owner.fetchval(
            """
            SELECT d.calendar_date
            FROM life_history_day_event_links l
            JOIN life_history_calendar_days d ON d.id = l.calendar_day_id
            JOIN timeline_events e ON e.id = l.timeline_event_id
            WHERE l.owner_entity_id = $1 AND e.details->>'seed_event_id' = 'EXP-010'
            """,
            person_id,
        )
        assert calendar_day_count == 9357
        assert birth_link_date.isoformat() == "2001-05-20"
        project_scope_count = await owner.fetchval(
            """
            SELECT count(*) FROM life_history_memory_acquisitions
            WHERE owner_entity_id = $1 AND knowledge_holder = 'PROJECT'
              AND acquisition_context = 'PROJECT_INGESTION'
            """,
            person_id,
        )
        assert project_scope_count == 33
        event_birth = await owner.fetchrow(
            "SELECT precision, start_at, end_at, time_label FROM timeline_events WHERE owner_entity_id = $1 AND details->>'seed_event_id' = 'EXP-010'",
            person_id,
        )
        assert event_birth["precision"] == "DAY"
        assert event_birth["start_at"].date().isoformat() == "2001-05-20"
        assert event_birth["time_label"].startswith("2001-05-20")
        event_return = await owner.fetchrow(
            "SELECT precision, start_at, time_label, age_start_month, age_end_month FROM timeline_events WHERE owner_entity_id = $1 AND details->>'seed_event_id' = 'EXP-015'",
            person_id,
        )
        assert event_return["precision"] == "UNKNOWN"
        assert event_return["start_at"] is None
        assert event_return["time_label"].startswith("25岁")
        assert event_return["age_start_month"] is None
        assert event_return["age_end_month"] is None
        caregiver_context = await owner.fetchrow(
            "SELECT precision, start_at, end_at, time_label, age_start_month, age_end_month FROM timeline_events WHERE owner_entity_id = $1 AND details->>'seed_event_id' = 'EXP-017'",
            person_id,
        )
        assert caregiver_context["precision"] == "RANGE"
        assert caregiver_context["start_at"].date().isoformat() == "2001-05-20"
        assert caregiver_context["end_at"].date().isoformat() == "2007-05-19"
        assert (caregiver_context["age_start_month"], caregiver_context["age_end_month"]) == (0, 71)
        assert caregiver_context["time_label"].startswith("0至5岁")
        banquet_context = await owner.fetchrow(
            "SELECT precision, start_at, time_label, age_start_month, age_end_month FROM timeline_events WHERE owner_entity_id = $1 AND details->>'seed_event_id' = 'EXP-021'",
            person_id,
        )
        assert banquet_context["precision"] == "UNKNOWN"
        assert banquet_context["start_at"] is None
        assert banquet_context["age_start_month"] is None and banquet_context["age_end_month"] is None
        assert banquet_context["time_label"].startswith("童年")
        home_context = await owner.fetchrow(
            "SELECT location_label, location_precision FROM timeline_events WHERE owner_entity_id = $1 AND details->>'seed_event_id' = 'EXP-011'",
            person_id,
        )
        assert home_context["location_label"] == "贵州省铜仁市德江县复兴镇贾村村"
        assert home_context["location_precision"] == "REGION"
        assert personality_count == 15  # canon 已扩到 15 条（062 corporate_culture_embodyment）
        assert foundation_memory_count == 6
        assert growth_memory_count == 5
        assert spouse_edge_count == 1
        assert proposed_wedding["verification"] == "PROPOSED"
        assert proposed_wedding["visibility"] == "PRIVATE"
        assert proposed_wedding["partition"] == "GROWTH"
        assert proposed_wedding["life_stage"] == "EARLY_ADULT"
        assert proposed_wedding["life_track"] == "RELATIONSHIPS"
        assert retrieval_count >= 24
    finally:
        await owner.close()


def test_memory_revision_contract_is_append_only_and_source_bound():
    from pathlib import Path

    root = Path(__file__).parents[1]
    migration = (root / "migrations" / "014_memory_revision_lifecycle.sql").read_text()
    route = (root / "src" / "amo_data" / "write_routes.py").read_text()
    assert "'SUPERSEDED'" in migration
    assert "uq_memory_single_successor" in migration
    assert '@router.post("/memories/{memory_id}/revisions"' in route
    assert "revision_source_ref_required" in route
    assert "memory_owner_mismatch" in route
    assert "memory_revision_not_active" in route
    assert "revision_must_start_proposed" in route
    assert "INSERT INTO record_verification_events" not in route
    assert "old[\"revision\"] + 1" in route
    assert "revision_must_start_proposed" in route
    verification = (root / "src" / "amo_data" / "verification_routes.py").read_text()
    assert "WITH RECURSIVE ancestry" in verification
    assert "superseded_ancestor_ids" in verification
    assert "CONFIRMED_BY_USER" in verification


@pytest.mark.asyncio
@pytest.mark.skipif(not RUNTIME_DSN or not OWNER_DSN, reason="PostgreSQL integration DSNs not configured")
async def test_memory_revision_waits_for_confirmation_then_supersedes_ancestor():
    import hashlib
    from uuid import uuid4

    import httpx

    from amo_data.db import database
    from amo_data.main import app

    pool = await asyncpg.create_pool(RUNTIME_DSN, min_size=1, max_size=3)
    database.pool = pool
    token = f"memory-revision-integration:{uuid4()}"
    owner_id = uuid4()
    source_ref = f"integration:{uuid4()}"
    try:
        async with pool.acquire() as conn:
            principal_id = await conn.fetchval(
                """
                INSERT INTO principals(code, display_name, principal_type)
                VALUES ($1,'Memory Revision Integration','PLUGIN')
                RETURNING id
                """,
                f"memory-revision-{uuid4()}",
            )
            # 凭证发放属于 owner 的 provision 流程；runtime 角色只能读/更新 last_used_at。
            provisioner = await asyncpg.connect(OWNER_DSN)
            try:
                await provisioner.execute(
                    """
                    INSERT INTO api_credentials(principal_id, token_hash, scopes)
                    VALUES ($1,$2,$3)
                    """,
                    principal_id,
                    hashlib.sha256(token.encode("utf-8")).digest(),
                    [
                    "data:write:memory",
                    "data:write:domain:life_history.relationships",
                    "data:verify",
                    "data:verify:domain:life_history.relationships",
                    "data:confirm:user",
                    "data:write:memory",
                    "data:write:domain:life_history",
                    "data:verify",
                    "data:verify:domain:life_history",
                    "data:promote:foundation",
                ],
                )
            finally:
                await provisioner.close()
            await conn.execute(
                """
                INSERT INTO entities(
                    id, entity_type, canonical_name, partition, visibility,
                    verification, source_type, mutability
                ) VALUES ($1,'PERSON',$2,'GROWTH','PRIVATE',
                          'UNCONFIRMED','INTEGRATION_TEST','APPEND_ONLY')
                """,
                owner_id,
                f"revision-owner-{uuid4()}",
            )

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://amo.test",
            headers={"Authorization": f"Bearer {token}"},
        ) as client:
            initial = await client.post(
                "/v1/memories",
                json={
                    "owner_entity_id": str(owner_id),
                    "memory_type": "LIFE_EVENT",
                    "domain": "life_history.relationships",
                    "title": "Original memory",
                    "summary": "Original confirmed account",
                    "content": "Original story detail",
                    "event_precision": "UNKNOWN",
                    "verification": "UNCONFIRMED",
                    "source_ref": source_ref,
                    "idempotency_key": f"initial:{uuid4()}",
                    "life_stage": "UNKNOWN",
                    "life_track": "RELATIONSHIPS",
                    "event_category": "RELATIONSHIP",
                },
            )
            assert initial.status_code == 200, initial.text
            initial_id = initial.json()["id"]

            confirmed = await client.post(
                f"/v1/records/memory/{initial_id}/verification",
                json={
                    "new_status": "CONFIRMED_BY_USER",
                    "reason": "Initial memory confirmed for integration test",
                    "source_ref": source_ref,
                },
            )
            assert confirmed.status_code == 200, confirmed.text

            revision_payload = {
                "owner_entity_id": str(owner_id),
                "memory_type": "LIFE_EVENT",
                "domain": "life_history.relationships",
                "title": "Corrected memory",
                "summary": "Candidate correction awaiting confirmation",
                "content": "Corrected story detail",
                "event_precision": "UNKNOWN",
                "verification": "PROPOSED",
                "source_ref": source_ref,
                "idempotency_key": f"revision:{uuid4()}",
                "life_stage": "UNKNOWN",
                "life_track": "RELATIONSHIPS",
                "event_category": "RELATIONSHIP",
            }
            candidate = await client.post(
                f"/v1/memories/{initial_id}/revisions",
                json=revision_payload,
            )
            assert candidate.status_code == 200, candidate.text
            candidate_id = candidate.json()["id"]

            async with pool.acquire() as conn:
                old_status = await conn.fetchval(
                    """
                    SELECT coalesce((
                        SELECT new_status FROM record_verification_events
                        WHERE source_type='MEMORY' AND source_id=$1
                        ORDER BY occurred_at DESC LIMIT 1
                    ), verification)
                    FROM memory_items WHERE id=$1
                    """,
                    initial_id,
                )
                candidate_status = await conn.fetchval(
                    "SELECT verification FROM memory_items WHERE id=$1",
                    candidate_id,
                )
            assert old_status == "CONFIRMED_BY_USER"
            assert candidate_status == "PROPOSED"

            activated = await client.post(
                f"/v1/records/memory/{candidate_id}/verification",
                json={
                    "new_status": "CONFIRMED_BY_USER",
                    "reason": "Correction explicitly confirmed",
                    "source_ref": source_ref,
                },
            )
            assert activated.status_code == 200, activated.text

            retry = await client.post(
                f"/v1/memories/{initial_id}/revisions",
                json=revision_payload,
            )
            assert retry.status_code == 200, retry.text
            assert retry.json()["id"] == candidate_id

        async with pool.acquire() as conn:
            old_status = await conn.fetchval(
                """
                SELECT new_status FROM record_verification_events
                WHERE source_type='MEMORY' AND source_id=$1
                ORDER BY occurred_at DESC LIMIT 1
                """,
                initial_id,
            )
            new_status = await conn.fetchval(
                """
                SELECT new_status FROM record_verification_events
                WHERE source_type='MEMORY' AND source_id=$1
                ORDER BY occurred_at DESC LIMIT 1
                """,
                candidate_id,
            )
            revision_number = await conn.fetchval(
                "SELECT revision FROM memory_items WHERE id=$1",
                candidate_id,
            )
        assert old_status == "SUPERSEDED"
        assert new_status == "CONFIRMED_BY_USER"
        assert revision_number == 2
    finally:
        database.pool = None
        await pool.close()


@pytest.mark.asyncio
@pytest.mark.skipif(not RUNTIME_DSN or not OWNER_DSN, reason="PostgreSQL bootstrap/runtime DSNs not configured")
async def test_period_coverage_api_reads_and_updates_growth_cells_without_rewriting_foundation_periods():
    import hashlib
    import httpx

    from amo_data.db import database
    from amo_data.main import app

    pool = await asyncpg.create_pool(RUNTIME_DSN, min_size=1, max_size=3)
    database.pool = pool
    token = f"period-coverage-api:{uuid4()}"
    try:
        async with pool.acquire() as conn:
            owner_id = await conn.fetchval(
                "SELECT id FROM entities WHERE entity_type = 'PERSON' AND canonical_name = '沈心沫'"
            )
            assert owner_id is not None
            marriage_memory_id = await conn.fetchval(
                "SELECT id FROM memory_items WHERE owner_entity_id = $1 AND idempotency_key = 'shen-xinmo:REL-005'",
                owner_id,
            )
            assert marriage_memory_id is not None
            principal_id = await conn.fetchval(
                """
                INSERT INTO principals(code, display_name, principal_type)
                VALUES ($1,'Period Coverage API Test','PLUGIN')
                RETURNING id
                """,
                f"period-coverage-api-{uuid4()}",
            )
            # 凭证发放属于 owner 的 provision 流程；runtime 角色只能读/更新 last_used_at。
            provisioner = await asyncpg.connect(OWNER_DSN)
            try:
                await provisioner.execute(
                    """
                    INSERT INTO api_credentials(principal_id, token_hash, scopes)
                    VALUES ($1,$2,$3)
                    """,
                    principal_id,
                    hashlib.sha256(token.encode("utf-8")).digest(),
                    [
                    "data:read",
                    "data:read:private",
                    "data:read:domain:life_history",
                    "data:write:timeline",
                    "data:write:memory",
                    "data:write:domain:life_history",
                    "data:verify",
                    "data:verify:domain:life_history",
                    "data:confirm:user",
                    "data:promote:foundation",
                ],
                )
            finally:
                await provisioner.close()

        owner = await asyncpg.connect(OWNER_DSN)
        try:
            event_id = await owner.fetchval(
                """
                INSERT INTO timeline_events(
                    owner_entity_id, title, narrative, domain, precision,
                    partition, visibility, verification, source_type, source_ref,
                    life_stage, life_track, event_category, age_start_month, age_end_month
                ) VALUES (
                    $1, 'Integration test age-25 event', 'Test-only event link',
                    'life_history.relationships', 'UNKNOWN', 'GROWTH', 'PRIVATE',
                    'CONFIRMED_BY_USER', 'INTEGRATION_TEST', 'test:age25',
                    'EARLY_ADULT', 'MAJOR_TURNING_POINTS', 'MILESTONE', 300, 311
                ) RETURNING id
                """,
                owner_id,
            )
        finally:
            await owner.close()

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://amo.test",
            headers={"Authorization": f"Bearer {token}"},
        ) as client:
            resolved = await client.get(
                "/v1/entities/resolve",
                params={"canonical_name": "沈心沫"},
            )
            assert resolved.status_code == 200, resolved.text
            assert resolved.json()["id"] == str(owner_id)

            response = await client.get(f"/v1/life-history/period-coverage/{owner_id}")
            assert response.status_code == 200, response.text
            payload = response.json()
            assert payload["period_count"] == 81
            assert payload["track_cell_count"] == 729

            updated = await client.put(
                "/v1/life-history/period-coverage",
                json={
                    "owner_entity_id": str(owner_id),
                    "slot_id": "PRE-0",
                    "life_track": "FAMILY_HOME",
                    "coverage_status": "PARTIAL",
                    "review_note": "Integration test: one sourced detail is still incomplete.",
                },
            )
            assert updated.status_code == 200, updated.text
            assert updated.json()["coverage_status"] == "PARTIAL"

            candidate = await client.post(
                "/v1/memories",
                json={
                    "owner_entity_id": str(owner_id),
                    "memory_type": "LIFE_EVENT",
                    "domain": "life_history",
                    "title": "幼年家庭生活记忆候选",
                    "summary": "用户补充的一条幼年家庭生活记忆。",
                    "content": "这是一条用于验证增长记忆经用户确认后提升为固定人生记忆的集成测试记录。",
                    "event_precision": "YEAR",
                    "clarity": "CLEAR",
                    "importance": 70,
                    "visibility": "PRIVATE",
                    "verification": "UNCONFIRMED",
                    "source_ref": "conversation:integration-promotion",
                    "idempotency_key": "integration:growth-memory:promotion",
                    "life_stage": "PRE_PRIMARY",
                    "life_track": "FAMILY_HOME",
                    "event_category": "FAMILY",
                },
            )
            assert candidate.status_code == 200, candidate.text
            candidate_id = candidate.json()["id"]

            verified = await client.post(
                f"/v1/records/memory/{candidate_id}/verification",
                json={
                    "new_status": "CONFIRMED_BY_USER",
                    "reason": "The user explicitly confirmed this childhood memory.",
                    "source_ref": "conversation:integration-promotion-confirmation",
                },
            )
            assert verified.status_code == 200, verified.text

            promoted = await client.post(
                f"/v1/memories/{candidate_id}/promote-to-foundation",
                json={
                    "owner_entity_id": str(owner_id),
                    "slot_id": "PRE-0",
                    "life_track": "FAMILY_HOME",
                    "source_ref": "conversation:integration-promotion-confirmation",
                    "idempotency_key": "integration:foundation-memory:promotion",
                    "review_note": "User-confirmed and placed in the birth-to-age-25 Foundation period.",
                },
            )
            assert promoted.status_code == 200, promoted.text
            assert promoted.json()["partition"] == "FOUNDATION"
            promoted_id = promoted.json()["id"]

            retried = await client.post(
                f"/v1/memories/{candidate_id}/promote-to-foundation",
                json={
                    "owner_entity_id": str(owner_id),
                    "slot_id": "PRE-0",
                    "life_track": "FAMILY_HOME",
                    "source_ref": "conversation:integration-promotion-confirmation",
                    "idempotency_key": "integration:foundation-memory:promotion",
                    "review_note": "User-confirmed and placed in the birth-to-age-25 Foundation period.",
                },
            )
            assert retried.status_code == 200, retried.text
            assert retried.json()["id"] == promoted_id

            confirmed = await client.put(
                "/v1/life-history/period-coverage",
                json={
                    "owner_entity_id": str(owner_id),
                    "slot_id": "EARLY-ADULT-25",
                    "life_track": "MAJOR_TURNING_POINTS",
                    "coverage_status": "USER_CONFIRMED",
                    "evidence_refs": ["conversation:2026-12-05"],
                    "event_ids": [str(event_id)],
                    "review_note": "The confirmed age-25 marriage memory supports this life track.",
                },
            )
            assert confirmed.status_code == 200, confirmed.text
            assert confirmed.json()["coverage_status"] == "USER_CONFIRMED"

            reread = await client.get(f"/v1/life-history/period-coverage/{owner_id}")
            assert reread.status_code == 200, reread.text
            first = next(item for item in reread.json()["periods"] if item["slot_id"] == "PRE-0")
            family_cell = next(item for item in first["tracks"] if item["life_track"] == "FAMILY_HOME")
            assert family_cell["coverage_status"] == "USER_CONFIRMED"

        async with pool.acquire() as conn:
            with pytest.raises(asyncpg.PostgresError):
                await conn.execute(
                    "UPDATE life_history_periods SET label = 'tampered' WHERE owner_entity_id = $1 AND slot_id = 'PRE-0'",
                    owner_id,
                )
            history_count = await conn.fetchval(
                """
                SELECT count(*) FROM life_history_period_coverage_history h
                JOIN life_history_period_coverage c ON c.id = h.coverage_id
                JOIN life_history_periods p ON p.id = c.period_id
                WHERE p.owner_entity_id = $1
                """,
                owner_id,
            )
            promoted_record = await conn.fetchrow(
                """
                SELECT id, partition, mutability, revision, supersedes_id, verification,
                       domain, age_start_month, age_end_month
                FROM memory_items
                WHERE owner_entity_id = $1
                  AND idempotency_key = 'integration:foundation-memory:promotion'
                """,
                owner_id,
            )
            source_status = await conn.fetchval(
                """
                SELECT new_status FROM record_verification_events
                WHERE source_type = 'MEMORY' AND source_id = $1
                ORDER BY occurred_at DESC LIMIT 1
                """,
                UUID(candidate_id),
            )
            promotion_coverage_links = await conn.fetchval(
                """
                SELECT count(*) FROM life_history_period_coverage
                WHERE event_ids @> ARRAY[$1]::uuid[]
                """,
                promoted_record["id"],
            )
        assert history_count >= 733
        assert promoted_record["partition"] == "FOUNDATION"
        assert promoted_record["mutability"] == "IMMUTABLE"
        assert promoted_record["revision"] == 2
        assert promoted_record["supersedes_id"] == UUID(candidate_id)
        assert promoted_record["verification"] == "CONFIRMED_BY_USER"
        assert promoted_record["domain"] == "life_history"
        assert promoted_record["age_start_month"] == 0
        assert promoted_record["age_end_month"] == 11
        assert source_status == "SUPERSEDED"
        assert promotion_coverage_links == 1
    finally:
        database.pool = None
        await pool.close()


@pytest.mark.asyncio
@pytest.mark.skipif(not RUNTIME_DSN or not OWNER_DSN, reason="PostgreSQL runtime/bootstrap DSNs not configured")
async def test_storage_budget_enforces_partition_capacity_and_protects_policy():
    runtime = await asyncpg.connect(RUNTIME_DSN)
    owner = await asyncpg.connect(OWNER_DSN)
    try:
        policy = await owner.fetchrow(
            """
            SELECT partition, limit_bytes, used_bytes
            FROM knowledge_partition_usage
            WHERE partition = 'GROWTH'
            """
        )
        assert policy is not None
        assert policy["limit_bytes"] == 700_000_000
        assert policy["used_bytes"] >= 0

        with pytest.raises(asyncpg.PostgresError):
            await runtime.execute(
                """
                UPDATE knowledge_partition_usage
                SET limit_bytes = limit_bytes + 1
                WHERE partition = 'GROWTH'
                """
            )

        async with owner.transaction():
            await owner.execute(
                """
                UPDATE knowledge_partition_usage
                SET limit_bytes = used_bytes + 1
                WHERE partition = 'GROWTH'
                """
            )
            with pytest.raises(asyncpg.PostgresError):
                async with owner.transaction():
                    await owner.execute(
                        """
                        INSERT INTO entities(
                            entity_type, canonical_name, partition, visibility,
                            verification, source_type, mutability
                        ) VALUES ('TEST',$1,'GROWTH','PRIVATE','UNCONFIRMED',
                                  'STORAGE_BUDGET_TEST','MUTABLE')
                        """,
                        f"over-budget-{uuid4()}",
                    )
            await owner.execute(
                """
                UPDATE knowledge_partition_usage
                SET limit_bytes = $1
                WHERE partition = 'GROWTH'
                """,
                policy["limit_bytes"],
            )

        event_count = await owner.fetchval(
            "SELECT count(*) FROM knowledge_storage_events WHERE partition = 'GROWTH'"
        )
        assert event_count > 0
    finally:
        await runtime.close()
        await owner.close()



@pytest.mark.asyncio
@pytest.mark.skipif(not OWNER_DSN, reason="PostgreSQL bootstrap DSN not configured")
async def test_event_people_links_validate_person_identity_without_owner_identity_confusion():
    owner = await asyncpg.connect(OWNER_DSN)
    suffix = str(uuid4())
    try:
        async def create_entity(entity_type: str, name: str):
            return await owner.fetchval(
                """
                INSERT INTO entities(
                    entity_type, canonical_name, partition, visibility,
                    verification, source_type, mutability
                ) VALUES ($1,$2,'GROWTH','PRIVATE',
                          'UNCONFIRMED','INTEGRATION_TEST','APPEND_ONLY')
                RETURNING id
                """,
                entity_type, f"{name}-{suffix}",
            )

        subject_id = await create_entity("PERSON", "event-subject")
        friend_id = await create_entity("PERSON", "event-friend")
        organization_id = await create_entity("ORGANIZATION", "event-organization")
        event_id = await owner.fetchval(
            """
            INSERT INTO timeline_events(
                owner_entity_id, title, narrative, domain, precision,
                partition, visibility, verification, source_type, source_ref
            ) VALUES (
                $1,'Participant identity test','Test-only event',
                'life_history.test','UNKNOWN','GROWTH','PRIVATE',
                'UNCONFIRMED','INTEGRATION_TEST',$2
            ) RETURNING id
            """,
            subject_id, f"integration:event-participant:{suffix}",
        )

        await owner.execute(
            """
            INSERT INTO life_history_event_people(
                owner_entity_id,event_id,person_entity_id,role,source_refs,
                verification,partition,visibility,mutability
            ) VALUES ($1,$2,$3,'FRIEND',$4,'UNCONFIRMED','GROWTH','PRIVATE','APPEND_ONLY')
            """,
            subject_id, event_id, friend_id, [f"test:{suffix}"],
        )

        with pytest.raises(asyncpg.PostgresError, match="active PERSON entity"):
            await owner.execute(
                """
                INSERT INTO life_history_event_people(
                    owner_entity_id,event_id,person_entity_id,role,source_refs,
                    verification,partition,visibility,mutability
                ) VALUES ($1,$2,$3,'PARTICIPANT',$4,'UNCONFIRMED','GROWTH','PRIVATE','APPEND_ONLY')
                """,
                subject_id, event_id, organization_id, [f"test:{suffix}"],
            )

        with pytest.raises(asyncpg.PostgresError, match="SUBJECT role"):
            await owner.execute(
                """
                INSERT INTO life_history_event_people(
                    owner_entity_id,event_id,person_entity_id,role,source_refs,
                    verification,partition,visibility,mutability
                ) VALUES ($1,$2,$3,'SUBJECT',$4,'UNCONFIRMED','GROWTH','PRIVATE','APPEND_ONLY')
                """,
                subject_id, event_id, friend_id, [f"test:{suffix}"],
            )
    finally:
        await owner.close()


@pytest.mark.asyncio
@pytest.mark.skipif(not OWNER_DSN, reason="PostgreSQL owner DSN not configured")
async def test_temporal_event_relations_are_separate_from_causal_edges():
    owner = await asyncpg.connect(OWNER_DSN)
    suffix = uuid4().hex
    try:
        subject_id = await owner.fetchval(
            """
            INSERT INTO entities(
                entity_type, canonical_name, partition, visibility,
                verification, source_type, mutability
            ) VALUES ('PERSON',$1,'GROWTH','PRIVATE',
                      'UNCONFIRMED','INTEGRATION_TEST','APPEND_ONLY')
            RETURNING id
            """,
            f"relation-subject-{suffix}",
        )

        async def create_event(label: str):
            return await owner.fetchval(
                """
                INSERT INTO timeline_events(
                    owner_entity_id,title,narrative,domain,precision,
                    partition,visibility,verification,source_type,source_ref
                ) VALUES ($1,$2,'test event','life_history.test','UNKNOWN',
                          'GROWTH','PRIVATE','UNCONFIRMED','INTEGRATION_TEST',$3)
                RETURNING id
                """,
                subject_id, label, f"integration:{label}:{suffix}",
            )

        event_a = await create_event(f"relation-a-{suffix}")
        event_b = await create_event(f"relation-b-{suffix}")
        event_c = await create_event(f"relation-c-{suffix}")

        await owner.execute(
            """
            INSERT INTO life_history_event_relations(
                owner_entity_id,from_event_id,to_event_id,relation_type,
                directionality,source_refs,verification,partition,visibility,mutability
            ) VALUES
                ($1,$2,$3,'BEFORE','DIRECTED',$5,'UNCONFIRMED','GROWTH','PRIVATE','APPEND_ONLY'),
                ($1,$3,$4,'OVERLAPS','UNDIRECTED',$5,'UNCONFIRMED','GROWTH','PRIVATE','APPEND_ONLY')
            """,
            subject_id, event_a, event_b, event_c, [f"test:{suffix}"],
        )

        with pytest.raises(asyncpg.PostgresError):
            await owner.execute(
                """
                INSERT INTO life_history_event_causality(
                    owner_entity_id,cause_event_id,effect_event_id,relation_type,
                    source_refs,verification,partition,visibility,mutability
                ) VALUES ($1,$2,$3,'PRECEDES',$4,'UNCONFIRMED','GROWTH','PRIVATE','APPEND_ONLY')
                """,
                subject_id, event_a, event_b, [f"test:{suffix}"],
            )

        await owner.execute(
            """
            INSERT INTO life_history_event_causality(
                owner_entity_id,cause_event_id,effect_event_id,relation_type,
                source_refs,verification,partition,visibility,mutability
            ) VALUES ($1,$2,$3,'DIRECT_CAUSE',$4,'UNCONFIRMED','GROWTH','PRIVATE','APPEND_ONLY')
            """,
            subject_id, event_a, event_c, [f"test:{suffix}"],
        )

        with pytest.raises(asyncpg.PostgresError, match="causal event graph"):
            await owner.execute(
                """
                INSERT INTO life_history_event_causality(
                    owner_entity_id,cause_event_id,effect_event_id,relation_type,
                    source_refs,verification,partition,visibility,mutability
                ) VALUES ($1,$2,$3,'ENABLES',$4,'UNCONFIRMED','GROWTH','PRIVATE','APPEND_ONLY')
                """,
                subject_id, event_c, event_a, [f"test:{suffix}"],
            )

        with pytest.raises(asyncpg.PostgresError, match="temporal precedence graph"):
            await owner.execute(
                """
                INSERT INTO life_history_event_relations(
                    owner_entity_id,from_event_id,to_event_id,relation_type,
                    directionality,source_refs,verification,partition,visibility,mutability
                ) VALUES ($1,$2,$3,'PRECEDES','DIRECTED',$4,'UNCONFIRMED','GROWTH','PRIVATE','APPEND_ONLY')
                """,
                subject_id, event_b, event_a, [f"test:{suffix}"],
            )

        temporal_count = await owner.fetchval(
            "SELECT count(*) FROM life_history_event_relations WHERE owner_entity_id=$1",
            subject_id,
        )
        causal_count = await owner.fetchval(
            "SELECT count(*) FROM life_history_event_causality WHERE owner_entity_id=$1",
            subject_id,
        )
        assert temporal_count == 2
        assert causal_count == 1
    finally:
        await owner.close()


@pytest.mark.asyncio
@pytest.mark.skipif(not OWNER_DSN, reason="PostgreSQL owner DSN not configured")
async def test_memory_acquisition_knowledge_holder_and_source_identity_guards():
    owner = await asyncpg.connect(OWNER_DSN)
    suffix = uuid4().hex
    try:
        async def create_entity(kind: str, label: str):
            return await owner.fetchval(
                """
                INSERT INTO entities(
                    entity_type,canonical_name,partition,visibility,
                    verification,source_type,mutability
                ) VALUES ($1,$2,'GROWTH','PRIVATE','UNCONFIRMED',
                          'INTEGRATION_TEST','APPEND_ONLY')
                RETURNING id
                """,
                kind, f"{label}-{suffix}",
            )

        subject_id = await create_entity("PERSON", "memory-subject")
        informant_id = await create_entity("PERSON", "memory-informant")
        organization_id = await create_entity("ORGANIZATION", "memory-organization")

        source_id = await owner.fetchval(
            """
            INSERT INTO life_history_knowledge_sources(
                owner_entity_id,source_kind,source_entity_id,display_name,
                verification,partition,visibility,mutability
            ) VALUES ($1,'PERSON',$2,'integration informant',
                      'UNCONFIRMED','GROWTH','PRIVATE','APPEND_ONLY')
            RETURNING id
            """,
            subject_id, informant_id,
        )

        acquisition_id = await owner.fetchval(
            """
            INSERT INTO life_history_memory_acquisitions(
                owner_entity_id,source_id,acquisition_channel,perspective,
                informant_entity_id,informant_role,knowledge_holder,
                acquisition_context,verification,partition,visibility,mutability
            ) VALUES ($1,$2,'TOLD_BY_PERSON','SECOND_HAND',$3,'FRIEND',
                      'PROJECT','PROJECT_INGESTION','UNCONFIRMED',
                      'GROWTH','PRIVATE','APPEND_ONLY')
            RETURNING id
            """,
            subject_id, source_id, informant_id,
        )
        assert acquisition_id is not None

        with pytest.raises(asyncpg.PostgresError, match="life_history_acquisition_knowledge_scope_check"):
            await owner.execute(
                """
                INSERT INTO life_history_memory_acquisitions(
                    owner_entity_id,source_id,acquisition_channel,perspective,
                    informant_entity_id,informant_role,knowledge_holder,
                    acquisition_context,verification,partition,visibility,mutability
                ) VALUES ($1,$2,'TOLD_BY_PERSON','SECOND_HAND',$3,'FRIEND',
                          'PROJECT','SUBJECT_LEARNING','UNCONFIRMED',
                          'GROWTH','PRIVATE','APPEND_ONLY')
                """,
                subject_id, source_id, informant_id,
            )

        with pytest.raises(asyncpg.PostgresError, match="active PERSON entity"):
            await owner.execute(
                """
                INSERT INTO life_history_memory_acquisitions(
                    owner_entity_id,source_id,acquisition_channel,perspective,
                    informant_entity_id,informant_role,knowledge_holder,
                    acquisition_context,verification,partition,visibility,mutability
                ) VALUES ($1,$2,'TOLD_BY_PERSON','SECOND_HAND',$3,'ORGANIZATION',
                          'PROJECT','PROJECT_INGESTION','UNCONFIRMED',
                          'GROWTH','PRIVATE','APPEND_ONLY')
                """,
                subject_id, source_id, organization_id,
            )

        with pytest.raises(asyncpg.PostgresError, match="PERSON knowledge source"):
            await owner.execute(
                """
                INSERT INTO life_history_knowledge_sources(
                    owner_entity_id,source_kind,source_entity_id,display_name,
                    verification,partition,visibility,mutability
                ) VALUES ($1,'PERSON',$2,'invalid organization source',
                          'UNCONFIRMED','GROWTH','PRIVATE','APPEND_ONLY')
                """,
                subject_id, organization_id,
            )
    finally:
        await owner.close()


@pytest.mark.asyncio
@pytest.mark.skipif(not OWNER_DSN, reason="PostgreSQL owner DSN not configured")
async def test_concurrent_temporal_and_causal_inserts_cannot_create_cycles():
    import asyncio

    setup = await asyncpg.connect(OWNER_DSN)
    conn_a = await asyncpg.connect(OWNER_DSN)
    conn_b = await asyncpg.connect(OWNER_DSN)
    suffix = uuid4().hex
    try:
        subject_id = await setup.fetchval(
            """
            INSERT INTO entities(
                entity_type,canonical_name,partition,visibility,
                verification,source_type,mutability
            ) VALUES ('PERSON',$1,'GROWTH','PRIVATE','UNCONFIRMED',
                      'INTEGRATION_TEST','APPEND_ONLY')
            RETURNING id
            """,
            f"concurrent-graph-subject-{suffix}",
        )

        async def create_event(label: str):
            return await setup.fetchval(
                """
                INSERT INTO timeline_events(
                    owner_entity_id,title,narrative,domain,precision,
                    partition,visibility,verification,source_type,source_ref
                ) VALUES ($1,$2,'concurrency test','life_history.concurrent','UNKNOWN',
                          'GROWTH','PRIVATE','UNCONFIRMED','INTEGRATION_TEST',$3)
                RETURNING id
                """,
                subject_id, label, f"concurrent:{label}:{suffix}",
            )

        ta = await create_event(f"temporal-a-{suffix}")
        tb = await create_event(f"temporal-b-{suffix}")
        ca = await create_event(f"causal-a-{suffix}")
        cb = await create_event(f"causal-b-{suffix}")

        async def temporal_insert(conn, source, target):
            try:
                await conn.execute(
                    """
                    INSERT INTO life_history_event_relations(
                        owner_entity_id,from_event_id,to_event_id,relation_type,
                        directionality,source_refs,verification,partition,visibility,mutability
                    ) VALUES ($1,$2,$3,'PRECEDES','DIRECTED',$4,'UNCONFIRMED','GROWTH','PRIVATE','APPEND_ONLY')
                    """,
                    subject_id, source, target, [f"concurrent:{suffix}"],
                )
                return None
            except asyncpg.PostgresError as exc:
                return exc

        temporal_results = await asyncio.gather(
            temporal_insert(conn_a, ta, tb),
            temporal_insert(conn_b, tb, ta),
        )
        assert sum(result is None for result in temporal_results) == 1
        assert sum(isinstance(result, asyncpg.PostgresError) for result in temporal_results) == 1

        async def causal_insert(conn, source, target):
            try:
                await conn.execute(
                    """
                    INSERT INTO life_history_event_causality(
                        owner_entity_id,cause_event_id,effect_event_id,relation_type,
                        source_refs,verification,partition,visibility,mutability
                    ) VALUES ($1,$2,$3,'DIRECT_CAUSE',$4,'UNCONFIRMED','GROWTH','PRIVATE','APPEND_ONLY')
                    """,
                    subject_id, source, target, [f"concurrent:{suffix}"],
                )
                return None
            except asyncpg.PostgresError as exc:
                return exc

        causal_results = await asyncio.gather(
            causal_insert(conn_a, ca, cb),
            causal_insert(conn_b, cb, ca),
        )
        assert sum(result is None for result in causal_results) == 1
        assert sum(isinstance(result, asyncpg.PostgresError) for result in causal_results) == 1
    finally:
        await setup.close()
        await conn_a.close()
        await conn_b.close()


@pytest.mark.asyncio
@pytest.mark.skipif(not OWNER_DSN, reason="PostgreSQL owner DSN not configured")
async def test_provenance_and_conflict_audit_rows_are_included_in_storage_budget():
    import json

    owner = await asyncpg.connect(OWNER_DSN)
    suffix = uuid4().hex
    try:
        subject_id = await owner.fetchval(
            """
            INSERT INTO entities(
                entity_type,canonical_name,partition,visibility,
                verification,source_type,mutability
            ) VALUES ('PERSON',$1,'GROWTH','PRIVATE','UNCONFIRMED',
                      'INTEGRATION_TEST','APPEND_ONLY')
            RETURNING id
            """,
            f"storage-subject-{suffix}",
        )
        participant_id = await owner.fetchval(
            """
            INSERT INTO entities(
                entity_type,canonical_name,partition,visibility,
                verification,source_type,mutability
            ) VALUES ('PERSON',$1,'GROWTH','PRIVATE','UNCONFIRMED',
                      'INTEGRATION_TEST','APPEND_ONLY')
            RETURNING id
            """,
            f"storage-participant-{suffix}",
        )
        event_id = await owner.fetchval(
            """
            INSERT INTO timeline_events(
                owner_entity_id,title,narrative,domain,precision,
                partition,visibility,verification,source_type,source_ref
            ) VALUES ($1,$2,'storage accounting test','life_history.storage','UNKNOWN',
                      'GROWTH','PRIVATE','UNCONFIRMED','INTEGRATION_TEST',$3)
            RETURNING id
            """,
            subject_id, f"storage-event-{suffix}", f"storage:{suffix}",
        )
        principal_id = await owner.fetchval(
            """
            INSERT INTO principals(code,display_name,principal_type)
            VALUES ($1,'Storage Accounting Test','PLUGIN')
            RETURNING id
            """,
            f"storage-accounting-{suffix}",
        )
        await owner.execute(
            """
            INSERT INTO retrieval_documents(
                source_type,source_id,domain,title,body,partition,
                visibility,verification,entity_ids,mutability
            ) VALUES ('ENTITY',$1,'people','storage subject','storage test record',
                      'GROWTH','PRIVATE','UNCONFIRMED',ARRAY[$1]::uuid[],'MUTABLE')
            """,
            subject_id,
        )

        before_usage = await owner.fetchval(
            "SELECT used_bytes FROM knowledge_partition_usage WHERE partition='GROWTH'"
        )
        before_event_id = await owner.fetchval(
            "SELECT coalesce(max(id),0) FROM knowledge_storage_events"
        )

        await owner.execute(
            """
            INSERT INTO knowledge_conflicts(subject_entity_id,domain,predicate,record_refs)
            VALUES ($1,'integration','storage-conflict',$2::jsonb)
            """,
            subject_id, json.dumps({"refs": [f"storage:{suffix}"]}),
        )
        await owner.execute(
            """
            INSERT INTO timeline_event_participants(event_id,entity_id,participation_role)
            VALUES ($1,$2,'PARTICIPANT')
            """,
            event_id, participant_id,
        )
        await owner.execute(
            """
            INSERT INTO record_verification_events(
                source_type,source_id,previous_status,new_status,actor_id,reason,source_ref
            ) VALUES ('ENTITY',$1,'UNCONFIRMED','CONFIRMED_BY_USER',$2,
                      'storage accounting integration test',$3)
            """,
            subject_id, principal_id, f"storage:{suffix}",
        )

        period_id = await owner.fetchval(
            """
            INSERT INTO life_history_periods(
                owner_entity_id,slot_id,period_order,life_stage,precision,label,
                partition,visibility,mutability,source_ref
            ) VALUES ($1,$2,0,'PRE_PRIMARY','YEAR','storage test period',
                      'GROWTH','PRIVATE','MUTABLE',$3)
            RETURNING id
            """,
            subject_id, f"storage-period-{suffix}", f"storage:{suffix}",
        )
        await owner.execute(
            """
            INSERT INTO life_history_period_coverage(
                period_id,life_track,coverage_status,partition,visibility,mutability
            ) VALUES ($1,'FAMILY_HOME','UNKNOWN','GROWTH','PRIVATE','MUTABLE')
            """,
            period_id,
        )

        after_usage = await owner.fetchval(
            "SELECT used_bytes FROM knowledge_partition_usage WHERE partition='GROWTH'"
        )
        accounted = await owner.fetch(
            """
            SELECT table_name,delta_bytes,record_id
            FROM knowledge_storage_events
            WHERE id > $1 AND table_name = ANY($2::text[])
            ORDER BY table_name
            """,
            before_event_id,
            [
                "knowledge_conflicts",
                "timeline_event_participants",
                "record_verification_events",
                "life_history_period_coverage_history",
            ],
        )
        assert after_usage > before_usage
        assert {row["table_name"] for row in accounted} == {
            "knowledge_conflicts",
            "timeline_event_participants",
            "record_verification_events",
            "life_history_period_coverage_history",
        }
        assert all(row["delta_bytes"] > 0 for row in accounted)
        assert all(
            row["record_id"] is None
            for row in accounted
            if row["table_name"] in {
                "timeline_event_participants",
                "life_history_period_coverage_history",
            }
        )
    finally:
        await owner.close()

@pytest.mark.asyncio
@pytest.mark.skipif(not OWNER_DSN, reason="PostgreSQL owner DSN not configured")
async def test_schedule_verification_routes_to_parent_partition_and_storage_budget():
    import json

    owner = await asyncpg.connect(OWNER_DSN)
    suffix = uuid4().hex
    try:
        principal_id = await owner.fetchval(
            """
            INSERT INTO principals(code,display_name,principal_type)
            VALUES ($1,'Foundation Schedule Verification Test','SYSTEM')
            RETURNING id
            """,
            f"foundation-schedule-verifier-{suffix}",
        )
        schedule_id = await owner.fetchval(
            """
            INSERT INTO schedules(
                id,name,timezone,recurrence,next_run_at,enabled,priority,
                exceptions,payload,partition,visibility,verification,mutability,source_type
            ) VALUES (
                $1,$2,'UTC',$3::jsonb,NULL,false,50,'[]'::jsonb,$4::jsonb,
                'FOUNDATION','PRIVATE','CONFIRMED_BY_USER','IMMUTABLE','BOOTSTRAP_TEST'
            )
            RETURNING id
            """,
            uuid4(),
            f"foundation-verification-{suffix}",
            json.dumps({"kind": "once"}),
            json.dumps({"job_type": "INTEGRATION_TEST"}),
        )

        before_usage = await owner.fetchval(
            "SELECT used_bytes FROM knowledge_partition_usage WHERE partition='FOUNDATION'"
        )
        event_id = await owner.fetchval(
            """
            INSERT INTO record_verification_events(
                source_type,source_id,previous_status,new_status,actor_id,reason,source_ref
            ) VALUES ('SCHEDULE',$1,'PROPOSED','CONFIRMED_BY_USER',$2,
                      'foundation schedule routing integration test',$3)
            RETURNING id
            """,
            schedule_id, principal_id, f"schedule-verification:{suffix}",
        )
        after_usage = await owner.fetchval(
            "SELECT used_bytes FROM knowledge_partition_usage WHERE partition='FOUNDATION'"
        )
        routed_partition = await owner.fetchval(
            "SELECT partition FROM record_verification_events WHERE id=$1",
            event_id,
        )
        accounting = await owner.fetchrow(
            """
            SELECT partition,table_name,record_id,operation,delta_bytes
            FROM knowledge_storage_events
            WHERE table_name='record_verification_events' AND record_id=$1
            ORDER BY id DESC LIMIT 1
            """,
            event_id,
        )

        assert routed_partition == "FOUNDATION"
        assert after_usage > before_usage
        assert accounting["partition"] == "FOUNDATION"
        assert accounting["record_id"] == event_id
        assert accounting["operation"] == "INSERT"
        assert accounting["delta_bytes"] > 0
    finally:
        await owner.close()

@pytest.mark.asyncio
@pytest.mark.skipif(not OWNER_DSN, reason="PostgreSQL owner DSN not configured")
async def test_normalized_intake_channels_persist_without_fabricated_informants():
    owner = await asyncpg.connect(OWNER_DSN)
    suffix = uuid4().hex
    try:
        subject_id = await owner.fetchval(
            """
            INSERT INTO entities(
                entity_type,canonical_name,partition,visibility,
                verification,source_type,mutability
            ) VALUES ('PERSON',$1,'GROWTH','PRIVATE','UNCONFIRMED',
                      'INTEGRATION_TEST','APPEND_ONLY')
            RETURNING id
            """,
            f"intake-subject-{suffix}",
        )

        async def create_source(source_kind: str, label: str):
            return await owner.fetchval(
                """
                INSERT INTO life_history_knowledge_sources(
                    owner_entity_id,source_kind,display_name,verification,
                    partition,visibility,mutability
                ) VALUES ($1,$2,$3,'UNCONFIRMED','GROWTH','PRIVATE','APPEND_ONLY')
                RETURNING id
                """,
                subject_id, source_kind, f"{label}-{suffix}",
            )

        async def create_acquisition(source_id, channel, perspective, holder, context):
            return await owner.fetchval(
                """
                INSERT INTO life_history_memory_acquisitions(
                    owner_entity_id,source_id,acquisition_channel,perspective,
                    knowledge_holder,acquisition_context,verification,
                    partition,visibility,mutability
                ) VALUES ($1,$2,$3,$4,$5,$6,'UNCONFIRMED',
                          'GROWTH','PRIVATE','APPEND_ONLY')
                RETURNING id
                """,
                subject_id, source_id, channel, perspective, holder, context,
            )

        user_source = await create_source("OTHER_PERSON_ACCOUNT", "user-supplied account")
        family_source = await create_source("FAMILY_ORAL_ACCOUNT", "unresolved family testimony")
        subject_source = await create_source("SUBJECT_RECOLLECTION", "subject recollection")

        user_acquisition = await create_acquisition(
            user_source, "USER_SUPPLIED_ACCOUNT", "SECOND_HAND", "PROJECT", "PROJECT_INGESTION"
        )
        family_acquisition = await create_acquisition(
            family_source, "FAMILY_TOLD", "THIRD_PARTY_REPORT", "UNKNOWN", "UNKNOWN"
        )
        subject_acquisition = await create_acquisition(
            subject_source, "SELF_RECOLLECTION", "FIRST_PERSON", "SUBJECT", "SUBJECT_LEARNING"
        )

        rows = await owner.fetch(
            """
            SELECT acquisition_channel,knowledge_holder,acquisition_context,informant_entity_id
            FROM life_history_memory_acquisitions
            WHERE id = ANY($1::uuid[])
            ORDER BY acquisition_channel
            """,
            [user_acquisition, family_acquisition, subject_acquisition],
        )
        by_channel = {row["acquisition_channel"]: row for row in rows}
        assert by_channel["USER_SUPPLIED_ACCOUNT"]["knowledge_holder"] == "PROJECT"
        assert by_channel["USER_SUPPLIED_ACCOUNT"]["acquisition_context"] == "PROJECT_INGESTION"
        assert by_channel["FAMILY_TOLD"]["knowledge_holder"] == "UNKNOWN"
        assert by_channel["FAMILY_TOLD"]["informant_entity_id"] is None
        assert by_channel["SELF_RECOLLECTION"]["knowledge_holder"] == "SUBJECT"
        assert by_channel["SELF_RECOLLECTION"]["acquisition_context"] == "SUBJECT_LEARNING"
    finally:
        await owner.close()

@pytest.mark.asyncio
@pytest.mark.skipif(not OWNER_DSN, reason="PostgreSQL owner DSN not configured")
async def test_informant_original_witness_and_subject_role_remain_distinct():
    owner = await asyncpg.connect(OWNER_DSN)
    suffix = uuid4().hex
    try:
        async def create_entity(kind: str, label: str):
            return await owner.fetchval(
                """
                INSERT INTO entities(
                    entity_type,canonical_name,partition,visibility,
                    verification,source_type,mutability
                ) VALUES ($1,$2,'GROWTH','PRIVATE','UNCONFIRMED',
                          'INTEGRATION_TEST','APPEND_ONLY')
                RETURNING id
                """,
                kind, f"{label}-{suffix}",
            )

        subject_id = await create_entity("PERSON", "provenance-subject")
        informant_id = await create_entity("PERSON", "provenance-informant")
        witness_id = await create_entity("PERSON", "provenance-witness")
        organization_id = await create_entity("ORGANIZATION", "provenance-organization")
        source_id = await owner.fetchval(
            """
            INSERT INTO life_history_knowledge_sources(
                owner_entity_id,source_kind,display_name,verification,
                partition,visibility,mutability
            ) VALUES ($1,'FAMILY_ORAL_ACCOUNT',$2,'UNCONFIRMED',
                      'GROWTH','PRIVATE','APPEND_ONLY')
            RETURNING id
            """,
            subject_id, f"family-test-source-{suffix}",
        )

        resolved_id = await owner.fetchval(
            """
            INSERT INTO life_history_memory_acquisitions(
                owner_entity_id,source_id,acquisition_channel,perspective,
                informant_entity_id,informant_label,original_witness_entity_id,
                original_witness_label,original_witness_status,subject_witness_role,
                source_independence,source_lineage_note,knowledge_holder,
                acquisition_context,verification,partition,visibility,mutability
            ) VALUES (
                $1,$2,'FAMILY_TOLD','THIRD_PARTY_REPORT',
                $3,'亲属A',$4,'见证者B','RESOLVED','INDIRECTLY_INFORMED',
                'INDEPENDENT_ORIGIN','independent first-hand account chain',
                'PROJECT','PROJECT_INGESTION','UNCONFIRMED','GROWTH','PRIVATE','APPEND_ONLY'
            )
            RETURNING id
            """,
            subject_id, source_id, informant_id, witness_id,
        )
        unresolved_id = await owner.fetchval(
            """
            INSERT INTO life_history_memory_acquisitions(
                owner_entity_id,source_id,acquisition_channel,perspective,
                informant_label,original_witness_label,original_witness_status,
                subject_witness_role,source_independence,knowledge_holder,
                acquisition_context,verification,partition,visibility,mutability
            ) VALUES (
                $1,$2,'FAMILY_TOLD','THIRD_PARTY_REPORT',
                '身份未核实的亲属','某位在场者','UNRESOLVED','UNKNOWN','UNKNOWN',
                'UNKNOWN','UNKNOWN','UNCONFIRMED','GROWTH','PRIVATE','APPEND_ONLY'
            )
            RETURNING id
            """,
            subject_id, source_id,
        )

        resolved = await owner.fetchrow(
            """
            SELECT informant_entity_id,original_witness_entity_id,
                   original_witness_status,subject_witness_role,source_independence
            FROM life_history_memory_acquisitions WHERE id=$1
            """,
            resolved_id,
        )
        unresolved = await owner.fetchrow(
            """
            SELECT informant_entity_id,informant_label,original_witness_entity_id,
                   original_witness_label,original_witness_status,subject_witness_role,
                   source_independence
            FROM life_history_memory_acquisitions WHERE id=$1
            """,
            unresolved_id,
        )
        assert resolved["informant_entity_id"] == informant_id
        assert resolved["original_witness_entity_id"] == witness_id
        assert resolved["informant_entity_id"] != resolved["original_witness_entity_id"]
        assert resolved["original_witness_status"] == "RESOLVED"
        assert resolved["subject_witness_role"] == "INDIRECTLY_INFORMED"
        assert resolved["source_independence"] == "INDEPENDENT_ORIGIN"
        assert unresolved["informant_entity_id"] is None
        assert unresolved["informant_label"] == "身份未核实的亲属"
        assert unresolved["original_witness_entity_id"] is None
        assert unresolved["original_witness_status"] == "UNRESOLVED"
        assert unresolved["subject_witness_role"] == "UNKNOWN"
        assert unresolved["source_independence"] == "UNKNOWN"

        with pytest.raises(asyncpg.PostgresError, match="original witness must reference an active PERSON entity"):
            await owner.execute(
                """
                INSERT INTO life_history_memory_acquisitions(
                    owner_entity_id,source_id,acquisition_channel,perspective,
                    original_witness_entity_id,original_witness_status,
                    knowledge_holder,acquisition_context,verification,
                    partition,visibility,mutability
                ) VALUES ($1,$2,'FAMILY_TOLD','THIRD_PARTY_REPORT',$3,'RESOLVED',
                          'PROJECT','PROJECT_INGESTION','UNCONFIRMED',
                          'GROWTH','PRIVATE','APPEND_ONLY')
                """,
                subject_id, source_id, organization_id,
            )
    finally:
        await owner.close()

@pytest.mark.asyncio
@pytest.mark.skipif(not OWNER_DSN, reason="PostgreSQL owner DSN not configured")
async def test_source_lineage_graph_enforces_owner_privacy_and_independence():
    owner = await asyncpg.connect(OWNER_DSN)
    suffix = uuid4().hex
    try:
        async def create_owner(label: str):
            return await owner.fetchval(
                """
                INSERT INTO entities(
                    entity_type,canonical_name,partition,visibility,
                    verification,source_type,mutability
                ) VALUES ('PERSON',$1,'GROWTH','PRIVATE','UNCONFIRMED',
                          'INTEGRATION_TEST','APPEND_ONLY')
                RETURNING id
                """,
                f"{label}-{suffix}",
            )

        async def create_source(owner_id, label: str, visibility: str = "PRIVATE"):
            return await owner.fetchval(
                """
                INSERT INTO life_history_knowledge_sources(
                    owner_entity_id,source_kind,display_name,verification,
                    partition,visibility,mutability
                ) VALUES ($1,'OTHER_PERSON_ACCOUNT',$2,'UNCONFIRMED',
                          'GROWTH',$3,'APPEND_ONLY')
                RETURNING id
                """,
                owner_id, f"{label}-{suffix}", visibility,
            )

        subject_a = await create_owner("lineage-owner-a")
        subject_b = await create_owner("lineage-owner-b")
        source_a = await create_source(subject_a, "lineage-source-a")
        source_b = await create_source(subject_a, "lineage-source-b")
        source_public = await create_source(subject_a, "lineage-source-public", "PUBLIC")
        source_other_owner = await create_source(subject_b, "lineage-source-other-owner")

        before_usage = await owner.fetchval(
            "SELECT used_bytes FROM knowledge_partition_usage WHERE partition='GROWTH'"
        )
        edge_id = await owner.fetchval(
            """
            INSERT INTO life_history_source_lineage_edges(
                owner_entity_id,source_id,related_source_id,relation_type,
                independence_assessment,independence_rationale,evidence_refs,
                partition,visibility,mutability
            ) VALUES ($1,$2,$3,'COPIED_FROM','DERIVED_FROM_SAME_SOURCE',
                      'copied from the same upstream account',$4,
                      'GROWTH','PRIVATE','APPEND_ONLY')
            RETURNING id
            """,
            subject_a, source_a, source_b, [f"lineage:{suffix}"],
        )
        after_usage = await owner.fetchval(
            "SELECT used_bytes FROM knowledge_partition_usage WHERE partition='GROWTH'"
        )
        edge = await owner.fetchrow(
            """
            SELECT partition,visibility,relation_type,independence_assessment
            FROM life_history_source_lineage_edges WHERE id=$1
            """,
            edge_id,
        )
        assert after_usage > before_usage
        assert edge["partition"] == "GROWTH"
        assert edge["visibility"] == "PRIVATE"
        assert edge["relation_type"] == "COPIED_FROM"
        assert edge["independence_assessment"] == "DERIVED_FROM_SAME_SOURCE"

        with pytest.raises(asyncpg.PostgresError, match="source lineage endpoints must share the declared owner"):
            await owner.execute(
                """
                INSERT INTO life_history_source_lineage_edges(
                    owner_entity_id,source_id,related_source_id,relation_type
                ) VALUES ($1,$2,$3,'RETOLD_FROM')
                """,
                subject_a, source_a, source_other_owner,
            )

        with pytest.raises(asyncpg.PostgresError, match="source lineage visibility cannot exceed either endpoint visibility"):
            await owner.execute(
                """
                INSERT INTO life_history_source_lineage_edges(
                    owner_entity_id,source_id,related_source_id,relation_type,
                    partition,visibility
                ) VALUES ($1,$2,$3,'QUOTED_FROM','GROWTH','PUBLIC')
                """,
                subject_a, source_a, source_public,
            )

        await owner.execute(
            """
            INSERT INTO life_history_source_lineage_edges(
                owner_entity_id,source_id,related_source_id,relation_type,
                independence_assessment
            ) VALUES ($1,$2,$3,'SAME_ORIGINAL_WITNESS_AS','SAME_WITNESS_REPEAT')
            """,
            subject_a, source_a, source_b,
        )
        with pytest.raises(asyncpg.UniqueViolationError):
            await owner.execute(
                """
                INSERT INTO life_history_source_lineage_edges(
                    owner_entity_id,source_id,related_source_id,relation_type,
                    independence_assessment
                ) VALUES ($1,$2,$3,'SAME_ORIGINAL_WITNESS_AS','SAME_WITNESS_REPEAT')
                """,
                subject_a, source_b, source_a,
            )
    finally:
        await owner.close()

@pytest.mark.asyncio
@pytest.mark.skipif(not OWNER_DSN, reason="PostgreSQL owner DSN not configured")
async def test_life_history_evidence_intake_persists_and_reuses_provenance():
    from amo_data.auth import Principal
    from amo_data.db import database
    from amo_data.life_history_evidence_routes import (
        LifeHistoryEvidenceIntakeRequest,
        intake_life_history_evidence,
    )

    pool = await asyncpg.create_pool(OWNER_DSN)
    previous_pool = database.pool
    database.pool = pool
    suffix = uuid4().hex
    try:
        async with pool.acquire() as owner:
            principal_id = await owner.fetchval(
                """
                INSERT INTO principals(code,display_name,principal_type)
                VALUES ($1,'Evidence Intake Integration Test','SYSTEM')
                RETURNING id
                """,
                f"evidence-intake-test-{suffix}",
            )
            owner_id = await owner.fetchval(
                """
                INSERT INTO entities(
                    entity_type,canonical_name,partition,visibility,
                    verification,source_type
                ) VALUES ('PERSON',$1,'GROWTH','PRIVATE','UNCONFIRMED','INTEGRATION_TEST')
                RETURNING id
                """,
                f"evidence-intake-owner-{suffix}",
            )
            fact_id = await owner.fetchval(
                """
                INSERT INTO facts(
                    subject_id,predicate,object_value,domain,partition,visibility,
                    mutability,verification,source_type,source_ref,created_by
                ) VALUES ($1,'childhood_context',$2::jsonb,'life_history.family','GROWTH',
                          'PRIVATE','APPEND_ONLY','UNCONFIRMED','INTEGRATION_TEST',$3,$4)
                RETURNING id
                """,
                owner_id, json.dumps({"status": "test"}), f"fact:{suffix}", principal_id,
            )

        principal = Principal(
            id=principal_id,
            code=f"evidence-intake-test-{suffix}",
            principal_type="SYSTEM",
            scopes=frozenset({
                "data:write:timeline",
                "data:write:domain:life_history",
            }),
        )
        request = LifeHistoryEvidenceIntakeRequest(
            owner_entity_id=owner_id,
            fact_id=fact_id,
            source_ref=f"conversation:intake-test:{suffix}",
            source_kind="CHAT",
            display_name="Integration test conversation source",
            acquisition_channel="USER_SUPPLIED_ACCOUNT",
            perspective="SECOND_HAND",
            knowledge_holder="PROJECT",
            acquisition_context="PROJECT_INGESTION",
            acquisition_note="Test-only source acquisition",
        )

        first = await intake_life_history_evidence(request, principal)
        second = await intake_life_history_evidence(request, principal)

        composite_ref = f"FACT-COMPOSITE-{suffix}"
        async with pool.acquire() as owner:
            await owner.execute(
                """
                INSERT INTO life_history_canonical_fact_registry(
                    owner_entity_id,canonical_fact_ref,fact_id,fact_payload,source_refs,
                    verification,knowledge_holder,acquisition_context,partition,visibility,mutability
                ) VALUES ($1,$2,$3,$4::jsonb,$5,'UNCONFIRMED','PROJECT','PROJECT_INGESTION',
                          'GROWTH','PRIVATE','APPEND_ONLY')
                """,
                owner_id, composite_ref, fact_id,
                json.dumps({"fact_id": composite_ref, "canonicality": "NON_CANONICAL_COMPOSITE"}),
                [f"conversation:intake-test:{suffix}"],
            )
        from fastapi import HTTPException
        with pytest.raises(HTTPException) as composite_error:
            await intake_life_history_evidence(
                request.model_copy(update={
                    "canonical_fact_ref": composite_ref,
                    "source_ref": f"conversation:composite-intake-test:{suffix}",
                }),
                principal,
            )
        assert composite_error.value.status_code == 422

        assert first["status"] == "created"
        assert second["status"] == "reused"
        assert first["source_id"] == second["source_id"]
        assert first["acquisition_id"] == second["acquisition_id"]

        async with pool.acquire() as owner:
            assert await owner.fetchval(
                "SELECT count(*) FROM life_history_knowledge_sources WHERE id=$1",
                UUID(first["source_id"]),
            ) == 1
            assert await owner.fetchval(
                "SELECT count(*) FROM life_history_memory_acquisitions WHERE id=$1",
                UUID(first["acquisition_id"]),
            ) == 1
            assert await owner.fetchval(
                "SELECT count(*) FROM life_history_fact_source_links WHERE fact_id=$1 AND acquisition_id=$2",
                fact_id, UUID(first["acquisition_id"]),
            ) == 1
            assert await owner.fetchval(
                "SELECT count(*) FROM audit_events WHERE resource_type='LIFE_HISTORY_EVIDENCE' AND resource_id=$1",
                first["acquisition_id"],
            ) == 1
    finally:
        database.pool = previous_pool
        await pool.close()
