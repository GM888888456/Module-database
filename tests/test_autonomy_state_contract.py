"""Autonomous-state read interface contract.

``GET /v1/autonomy/state/{owner_entity_id}`` is the state-read primitive an
orchestrator calls when it wakes the persona on a schedule or event. These tests
cover route registration + scope (no DB) and a full read against a thread the
test creates (DB, transactional/cleanup).
"""

from __future__ import annotations

import hashlib
import os
from uuid import uuid4

import asyncpg
import pytest

OWNER_DSN = os.getenv("AMO_DATA_TEST_OWNER_DSN")
RUNTIME_DSN = os.getenv("AMO_DATA_TEST_RUNTIME_DSN")


def _collect_scope_strings(dependant) -> set[str]:
    """Walk the FastAPI dependency tree and collect scope strings from closures."""
    found: set[str] = set()
    for dep in getattr(dependant, "dependencies", []) or []:
        call = getattr(dep, "call", None)
        for cell in (getattr(call, "__closure__", None) or []):
            value = cell.cell_contents
            if isinstance(value, str) and value.startswith("data:"):
                found.add(value)
        sub = getattr(dep, "dependant", None)
        if sub is not None:
            found |= _collect_scope_strings(sub)
    return found


def test_autonomy_state_route_is_registered_and_read_scoped():
    from amo_data.autonomy_routes import router

    paths = {route.path: route for route in router.routes}
    assert "/v1/autonomy/state/{owner_entity_id}" in paths
    route = paths["/v1/autonomy/state/{owner_entity_id}"]
    assert "GET" in route.methods
    # The endpoint is wired with require_scope("data:read"); the scope string lives
    # in the dependency closure.
    assert "data:read" in _collect_scope_strings(route.dependant)


@pytest.mark.asyncio
@pytest.mark.skipif(not OWNER_DSN or not RUNTIME_DSN, reason="PostgreSQL DSNs not configured")
async def test_autonomy_state_returns_open_threads_and_today_activity():
    import httpx

    from amo_data.db import database
    from amo_data.main import app

    owner = await asyncpg.connect(OWNER_DSN)
    runtime = await asyncpg.connect(RUNTIME_DSN)
    pool = await asyncpg.create_pool(RUNTIME_DSN, min_size=1, max_size=3)
    database.pool = pool
    token = f"autonomy-state:{uuid4()}"
    owner_id = uuid4()
    thread_key = f"thread-{uuid4().hex[:8]}"
    try:
        # owner-created entity + an ACTIVE thread + a BLOCKED thread
        await owner.execute(
            """
            INSERT INTO entities(id, entity_type, canonical_name, partition, visibility,
                                 verification, source_type, mutability)
            VALUES ($1,'PERSON',$2,'GROWTH','PRIVATE','UNCONFIRMED','INTEGRATION_TEST','APPEND_ONLY')
            """,
            owner_id, f"autonomy-owner-{uuid4().hex[:8]}",
        )
        for status, key in (("ACTIVE", f"{thread_key}-a"), ("BLOCKED", f"{thread_key}-b")):
            await owner.execute(
                """
                INSERT INTO life_history_threads(
                    id, owner_entity_id, thread_key, title, goal, status,
                    next_action, blocking_reason, partition, visibility,
                    verification, mutability
                ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,'GROWTH','PRIVATE','UNCONFIRMED','MUTABLE')
                """,
                uuid4(), owner_id, key, f"线程 {key}", "目标", status,
                "下一步" if status == "ACTIVE" else None,
                "被阻塞" if status == "BLOCKED" else None,
            )
        # credential for the runtime principal
        principal_id = await owner.fetchval(
            """
            INSERT INTO principals(code, display_name, principal_type)
            VALUES ($1,'Autonomy State Test','PLUGIN') RETURNING id
            """,
            f"autonomy-state-{uuid4()}",
        )
        await owner.execute(
            """
            INSERT INTO api_credentials(principal_id, token_hash, scopes)
            VALUES ($1,$2,$3)
            """,
            principal_id,
            hashlib.sha256(token.encode("utf-8")).digest(),
            ["data:read", "data:read:private"],
        )

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://amo.test",
            headers={"Authorization": f"Bearer {token}"},
        ) as client:
            resp = await client.get(f"/v1/autonomy/state/{owner_id}")
            assert resp.status_code == 200, resp.text
            body = resp.json()
            assert body["owner_entity_id"] == str(owner_id)
            keys = {t["thread_key"] for t in body["open_threads"]}
            assert f"{thread_key}-a" in keys
            assert f"{thread_key}-b" in keys
            statuses = {t["thread_key"]: t["status"] for t in body["open_threads"]}
            assert statuses[f"{thread_key}-b"] == "BLOCKED"
            assert body["open_thread_count"] == len(body["open_threads"])
            assert "today" in body and "date" in body["today"]

        # a COMPLETED thread must NOT appear in open_threads (and COMPLETED requires ended_at)
        await owner.execute(
            """
            INSERT INTO life_history_threads(
                id, owner_entity_id, thread_key, title, goal, status,
                started_at, ended_at, partition, visibility, verification, mutability
            ) VALUES ($1,$2,$3,'已完成','目标','COMPLETED',
                      CURRENT_DATE - 10, CURRENT_DATE - 1,'GROWTH','PRIVATE','UNCONFIRMED','MUTABLE')
            """,
            uuid4(), owner_id, f"{thread_key}-c",
        )
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://amo.test",
            headers={"Authorization": f"Bearer {token}"},
        ) as client:
            resp = await client.get(f"/v1/autonomy/state/{owner_id}")
            keys = {t["thread_key"] for t in resp.json()["open_threads"]}
            assert f"{thread_key}-c" not in keys
    finally:
        database.pool = None
        await pool.close()
        await runtime.close()
        await owner.close()
