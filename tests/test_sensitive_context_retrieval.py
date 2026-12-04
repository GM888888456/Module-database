"""PostgreSQL-backed tests for sensitive-domain context retrieval.

These tests exercise the real HTTP route, bearer-token lookup, SQL filtering,
and audit write against the CI PostgreSQL service. They never connect to a
production database; they require the dedicated AMO_DATA_TEST_RUNTIME_DSN.
"""

import hashlib
import os
from uuid import uuid4

import asyncpg
import httpx
import pytest

RUNTIME_DSN = os.getenv("AMO_DATA_TEST_RUNTIME_DSN")


@pytest.mark.asyncio
@pytest.mark.skipif(not RUNTIME_DSN, reason="PostgreSQL runtime DSN not configured")
async def test_context_retrieve_enforces_sensitive_domain_scopes_end_to_end():
    from amo_data.db import database
    from amo_data.main import app

    pool = await asyncpg.create_pool(RUNTIME_DSN, min_size=1, max_size=4)
    previous_pool = database.pool
    database.pool = pool

    suffix = uuid4().hex
    query = f"scopeprobe{suffix}"
    domains = ("general", "healthcare", "medical", "finance", "banking")
    source_ids = [uuid4() for _ in domains]
    principals: dict[str, tuple[object, str]] = {}

    scope_matrix = {
        "none": {"data:read", "data:read:all"},
        "medical": {
            "data:read",
            "data:read:all",
            "data:read:sensitive:medical",
        },
        "finance": {
            "data:read",
            "data:read:all",
            "data:read:sensitive:finance",
        },
        "both": {
            "data:read",
            "data:read:all",
            "data:read:sensitive:medical",
            "data:read:sensitive:finance",
        },
    }

    try:
        async with pool.acquire() as conn:
            await conn.executemany(
                """
                INSERT INTO retrieval_documents(
                    source_type, source_id, domain, title, body,
                    partition, visibility, verification
                ) VALUES ('SCOPE_TEST', $1, $2, $3, $4,
                          'GROWTH', 'PUBLIC', 'OBSERVED')
                """,
                [
                    (source_id, domain, query, f"{query} marker for {domain}")
                    for source_id, domain in zip(source_ids, domains, strict=True)
                ],
            )

            for label, scopes in scope_matrix.items():
                principal_id = await conn.fetchval(
                    """
                    INSERT INTO principals(code, display_name, principal_type)
                    VALUES ($1, $2, 'PLUGIN')
                    RETURNING id
                    """,
                    f"context-scope-{label}-{suffix}",
                    f"Context Scope Test {label}",
                )
                token = f"test-token-{label}-{suffix}"
                await conn.execute(
                    """
                    INSERT INTO api_credentials(principal_id, token_hash, scopes)
                    VALUES ($1, $2, $3)
                    """,
                    principal_id,
                    hashlib.sha256(token.encode("utf-8")).digest(),
                    sorted(scopes),
                )
                principals[label] = (principal_id, token)

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://amo-data.test",
        ) as client:
            expected = {
                "none": {"general"},
                "medical": {"general", "healthcare", "medical"},
                "finance": {"general", "finance", "banking"},
                "both": set(domains),
            }

            for label, (_, token) in principals.items():
                response = await client.post(
                    "/v1/context/retrieve",
                    headers={"Authorization": f"Bearer {token}"},
                    json={"query": query, "limit": 20},
                )
                assert response.status_code == 200, response.text
                actual = {item["domain"] for item in response.json()["items"]}
                assert actual == expected[label]

            # Explicitly asking for a restricted domain must fail closed.
            _, token_without_sensitive_scope = principals["none"]
            denied = await client.post(
                "/v1/context/retrieve",
                headers={
                    "Authorization": f"Bearer {token_without_sensitive_scope}"
                },
                json={"query": query, "domains": ["healthcare"]},
            )
            assert denied.status_code == 403
            assert denied.json()["detail"] == "medical_sensitive_scope_required"

        async with pool.acquire() as conn:
            principal_ids = [entry[0] for entry in principals.values()]
            await conn.execute(
                "DELETE FROM audit_events WHERE principal_id = ANY($1::uuid[])",
                principal_ids,
            )
            await conn.execute(
                "DELETE FROM api_credentials WHERE principal_id = ANY($1::uuid[])",
                principal_ids,
            )
            await conn.execute(
                "DELETE FROM principals WHERE id = ANY($1::uuid[])",
                principal_ids,
            )
            await conn.execute(
                """
                DELETE FROM retrieval_documents
                WHERE source_type = 'SCOPE_TEST'
                  AND source_id = ANY($1::uuid[])
                """,
                source_ids,
            )
    finally:
        database.pool = previous_pool
        await pool.close()
