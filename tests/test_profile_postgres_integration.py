import os
from uuid import uuid4

import asyncpg
import pytest

RUNTIME_DSN = os.getenv("AMO_DATA_TEST_RUNTIME_DSN")
OWNER_DSN = os.getenv("AMO_DATA_TEST_OWNER_DSN")


@pytest.mark.asyncio
@pytest.mark.skipif(
    not RUNTIME_DSN or not OWNER_DSN,
    reason="PostgreSQL runtime and owner DSNs not configured",
)
async def test_profile_style_examples_use_real_verification_event_timestamp():
    from amo_data.auth import Principal
    from amo_data.db import database
    from amo_data.profile_routes import retrieve_profile
    from amo_data.schemas import ProfileRetrieveRequest

    pool = await asyncpg.create_pool(RUNTIME_DSN, min_size=1, max_size=3)
    previous_pool = database.pool
    database.pool = pool

    principal_id = uuid4()
    entity_id = uuid4()
    style_id = uuid4()
    principal = Principal(
        id=principal_id,
        code=f"profile-style-test-{principal_id.hex}",
        principal_type="PLUGIN",
        scopes=frozenset({
            "data:read",
            "data:read:domain:personality",
            "data:read:private",
        }),
    )

    try:
        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO principals(id, code, display_name, principal_type)
                VALUES ($1, $2, 'Profile Style Integration Test', 'PLUGIN')
                """,
                principal_id,
                principal.code,
            )
            await conn.execute(
                """
                INSERT INTO entities(
                    id, entity_type, canonical_name, partition, visibility,
                    verification, source_type, created_by
                ) VALUES (
                    $1, 'PERSON', 'profile-style-integration-test', 'GROWTH',
                    'PRIVATE', 'OBSERVED', 'INTEGRATION_TEST', $2
                )
                """,
                entity_id,
                principal_id,
            )
            await conn.execute(
                """
                INSERT INTO style_examples(
                    id, owner_entity_id, situation, example_text, partition,
                    visibility, verification, source_type, created_by, reality_mode
                ) VALUES (
                    $1, $2, 'casual_chat', '自然、简短，不重复固定开场。',
                    'GROWTH', 'PRIVATE', 'PROPOSED', 'INTEGRATION_TEST',
                    $3, 'USER_ASSERTED'
                )
                """,
                style_id,
                entity_id,
                principal_id,
            )
            await conn.execute(
                """
                INSERT INTO retrieval_documents(
                    source_type, source_id, domain, title, body, partition,
                    visibility, verification, source_ref, entity_ids,
                    mutability, reality_mode
                ) VALUES (
                    'STYLE_EXAMPLE', $1, 'personality', 'casual_chat',
                    '自然、简短，不重复固定开场。',
                    'GROWTH', 'PRIVATE', 'PROPOSED', 'integration:style-example',
                    ARRAY[$2]::uuid[], 'APPEND_ONLY', 'USER_ASSERTED'
                )
                """,
                style_id,
                entity_id,
            )
            await conn.execute(
                """
                INSERT INTO record_verification_events(
                    source_type, source_id, previous_status, new_status,
                    actor_id, reason, source_ref
                ) VALUES (
                    'STYLE_EXAMPLE', $1, 'PROPOSED', 'CONFIRMED_BY_USER',
                    $2, 'integration test confirmation', 'integration:confirm-style'
                )
                """,
                style_id,
                principal_id,
            )

        result = await retrieve_profile(
            ProfileRetrieveRequest(
                entity_id=entity_id,
                include_identity=False,
                include_traits=False,
                include_style_examples=True,
            ),
            principal,
        )

        assert len(result.style_examples) == 1
        assert result.style_examples[0].id == style_id
        assert result.style_examples[0].verification == "CONFIRMED_BY_USER"
        assert result.style_examples[0].example_text == "自然、简短，不重复固定开场。"
    finally:
        database.pool = previous_pool
        await pool.close()

        owner = await asyncpg.connect(OWNER_DSN)
        try:
            async with owner.transaction():
                await owner.execute(
                    "DELETE FROM audit_events WHERE principal_id = $1",
                    principal_id,
                )
                await owner.execute(
                    "DELETE FROM record_verification_events WHERE source_type = 'STYLE_EXAMPLE' AND source_id = $1",
                    style_id,
                )
                await owner.execute(
                    "DELETE FROM retrieval_documents WHERE source_type = 'STYLE_EXAMPLE' AND source_id = $1",
                    style_id,
                )
                await owner.execute(
                    "DELETE FROM style_examples WHERE id = $1",
                    style_id,
                )
                await owner.execute("DELETE FROM entities WHERE id = $1", entity_id)
                await owner.execute("DELETE FROM principals WHERE id = $1", principal_id)
        finally:
            await owner.close()
