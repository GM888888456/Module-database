import os

import asyncpg
import pytest


RUNTIME_DSN = os.getenv("AMO_DATA_TEST_RUNTIME_DSN")


@pytest.mark.asyncio
@pytest.mark.skipif(not RUNTIME_DSN, reason="PostgreSQL runtime DSN not configured")
async def test_partition_capacity_policy_is_300_700_mb():
    conn = await asyncpg.connect(RUNTIME_DSN)
    try:
        rows = await conn.fetch(
            "SELECT partition, budget_bytes FROM partition_capacity_policy"
        )
        budgets = {row["partition"]: row["budget_bytes"] for row in rows}
        assert budgets == {
            "FOUNDATION": 300_000_000,
            "GROWTH": 700_000_000,
        }
        status = await conn.fetch(
            "SELECT partition, used_bytes, remaining_bytes FROM partition_capacity_status"
        )
        assert {row["partition"] for row in status} == {"FOUNDATION", "GROWTH"}
        assert all(row["remaining_bytes"] >= 0 for row in status)
    finally:
        await conn.close()
