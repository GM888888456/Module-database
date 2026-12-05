"""运行角色授权契约测试。

2026-12-05 生产部署实测：迁移由 owner 执行，生产数据卷早于 init 脚本初始化，
``pg_default_acl`` 为空，迁移 047+ 新建对象对 runtime 角色报 permission denied。
``python -m amo_data.grant_runtime`` 必须在每次迁移后执行。
"""

import os
from uuid import uuid4

import asyncpg
import pytest

from amo_data import grant_runtime as module


RUNTIME_DSN = os.getenv("AMO_DATA_TEST_RUNTIME_DSN")
OWNER_DSN = os.getenv("AMO_DATA_TEST_OWNER_DSN")


def test_runtime_role_defaults_and_override(monkeypatch):
    monkeypatch.delenv("AMO_DATA_RUNTIME_ROLE", raising=False)
    assert module.runtime_role_name() == "amo_data_runtime"
    monkeypatch.setenv("AMO_DATA_RUNTIME_ROLE", "amo_runtime_min")
    assert module.runtime_role_name() == "amo_runtime_min"


@pytest.mark.parametrize(
    "bad_role",
    [
        'x"; DROP TABLE facts; --',
        "Amo_Runtime",
        "1runtime",
        "runtime role",
        "amo-data",
        "",
    ],
)
def test_runtime_role_rejects_non_identifier(monkeypatch, bad_role):
    monkeypatch.setenv("AMO_DATA_RUNTIME_ROLE", bad_role)
    with pytest.raises(ValueError):
        module.runtime_role_name()


def test_grant_statements_cover_objects_and_keep_ledger_read_only():
    statements = module.grant_statements("amo_data_runtime")
    joined = "\n".join(statements)
    assert 'GRANT USAGE ON SCHEMA public TO "amo_data_runtime"' in joined
    assert 'GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO "amo_data_runtime"' in joined
    assert 'GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO "amo_data_runtime"' in joined
    assert "ALTER DEFAULT PRIVILEGES" in joined
    assert 'REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON schema_migrations FROM "amo_data_runtime"' in joined
    assert 'GRANT SELECT ON schema_migrations TO "amo_data_runtime"' in joined
    assert "DROP" not in joined.upper()


@pytest.mark.asyncio
@pytest.mark.skipif(
    not OWNER_DSN or not RUNTIME_DSN,
    reason="PostgreSQL integration DSNs not configured",
)
async def test_grant_runtime_repairs_missing_grants_and_ledger_write_denied():
    owner = await asyncpg.connect(OWNER_DSN)
    runtime = await asyncpg.connect(RUNTIME_DSN)
    table = f"grant_probe_{uuid4().hex[:12]}"
    try:
        await owner.execute(f"CREATE TABLE public.{table}(id integer primary key)")
        await owner.execute(f'REVOKE ALL ON public.{table} FROM "amo_data_runtime"')
        with pytest.raises(asyncpg.PostgresError):
            await runtime.fetchval(f"SELECT count(*) FROM public.{table}")

        await module.grant_runtime_privileges(owner, "amo_data_runtime")

        assert await runtime.fetchval(f"SELECT count(*) FROM public.{table}") == 0

        with pytest.raises(asyncpg.PostgresError):
            await runtime.execute(
                "INSERT INTO schema_migrations(version, checksum) VALUES ('000_probe', 'x')"
            )
        assert await runtime.fetchval("SELECT count(*) FROM schema_migrations") >= 1
    finally:
        await owner.execute(f"DROP TABLE IF EXISTS public.{table}")
        await runtime.close()
        await owner.close()
