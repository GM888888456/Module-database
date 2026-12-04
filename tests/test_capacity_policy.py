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



@pytest.mark.asyncio
@pytest.mark.skipif(not RUNTIME_DSN, reason="PostgreSQL runtime DSN not configured")
async def test_runtime_cannot_modify_capacity_budget_policy():
    conn = await asyncpg.connect(RUNTIME_DSN)
    try:
        # Row-level triggers do not fire for TRUNCATE; the runtime role must
        # lack that table privilege independently of the trigger guard.
        assert not await conn.fetchval(
            "SELECT has_table_privilege(current_user, 'partition_capacity_policy', 'TRUNCATE')"
        )
        for statement in (
            "UPDATE partition_capacity_policy SET budget_bytes = budget_bytes WHERE partition = 'FOUNDATION'",
            "DELETE FROM partition_capacity_policy WHERE partition = 'FOUNDATION'",
            "INSERT INTO partition_capacity_policy(partition, budget_bytes) VALUES ('FOUNDATION', 300000000)",
        ):
            with pytest.raises(asyncpg.PostgresError, match="runtime role cannot mutate partition capacity policy"):
                await conn.execute(statement)
    finally:
        await conn.close()
