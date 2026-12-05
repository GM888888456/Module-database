"""运行角色最小权限契约测试。

2026-12-05 生产部署实测：迁移由 owner 执行，生产数据卷早于 init 脚本初始化时
``pg_default_acl`` 可能为空，迁移新建对象对 runtime 角色报 permission denied。
``python -m amo_data.grant_runtime`` 必须在每次迁移后执行。

2026-12-05 独立审计后收紧：运行角色不得 DELETE/TRUNCATE 任何表，不得 UPDATE
追加型审计表，不得自建/删除 api_credentials 或写 schema_migrations。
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


def test_grant_statements_are_least_privilege():
    statements = module.grant_statements("amo_data_runtime")
    joined = "\n".join(statements)
    # 业务读写
    assert 'GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA public TO "amo_data_runtime"' in joined
    # 任何表都不给删除
    assert 'REVOKE DELETE, TRUNCATE ON ALL TABLES IN SCHEMA public FROM "amo_data_runtime"' in joined
    assert "GRANT DELETE" not in joined
    assert "GRANT TRUNCATE" not in joined
    # 追加型审计表禁止 UPDATE
    assert ("REVOKE UPDATE ON audit_events, record_verification_events, "
            'life_history_coverage_history, principals, schema_migrations FROM "amo_data_runtime"') in joined
    # 凭证与迁移账本收紧
    assert 'REVOKE INSERT ON api_credentials, schema_migrations FROM "amo_data_runtime"' in joined
    assert 'GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO "amo_data_runtime"' in joined
    assert "ALTER DEFAULT PRIVILEGES" in joined
    assert "DROP" not in joined.upper()


@pytest.mark.asyncio
@pytest.mark.skipif(
    not OWNER_DSN or not RUNTIME_DSN,
    reason="PostgreSQL integration DSNs not configured",
)
async def test_grant_runtime_repairs_grants_and_enforces_least_privilege():
    owner = await asyncpg.connect(OWNER_DSN)
    runtime = await asyncpg.connect(RUNTIME_DSN)
    table = f"grant_probe_{uuid4().hex[:12]}"
    try:
        # 1) 缺失授权会被修复
        await owner.execute(f"CREATE TABLE public.{table}(id integer primary key)")
        await owner.execute(f'REVOKE ALL ON public.{table} FROM "amo_data_runtime"')
        with pytest.raises(asyncpg.PostgresError):
            await runtime.fetchval(f"SELECT count(*) FROM public.{table}")

        statements = await module.grant_runtime_privileges(owner, "amo_data_runtime")
        assert len(statements) == 8
        assert await runtime.fetchval(f"SELECT count(*) FROM public.{table}") == 0

        # 2) 任何表都不允许删除（运行时代码没有 DELETE）
        with pytest.raises(asyncpg.PostgresError):
            await runtime.execute("DELETE FROM audit_events")
        with pytest.raises(asyncpg.PostgresError):
            await runtime.execute("DELETE FROM schema_migrations")
        with pytest.raises(asyncpg.PostgresError):
            await runtime.execute(f"DELETE FROM public.{table}")
        with pytest.raises(asyncpg.PostgresError):
            await runtime.execute("TRUNCATE audit_events")

        # 3) 追加型审计表不允许 UPDATE
        with pytest.raises(asyncpg.PostgresError):
            await runtime.execute("UPDATE audit_events SET action = 'tampered'")

        # 4) 运行角色不能自建/删除凭证，但可更新 last_used_at
        with pytest.raises(asyncpg.PostgresError):
            await runtime.execute(
                "INSERT INTO api_credentials(principal_id, token_hash, scopes) "
                "VALUES ($1, $2, ARRAY['data:read'])",
                uuid4(), b"\x00" * 32,
            )
        updated = await runtime.execute(
            "UPDATE api_credentials SET last_used_at = now() WHERE token_hash = $1",
            b"\xff" * 32,
        )
        assert updated == "UPDATE 0"

        # 5) 迁移账本只读
        with pytest.raises(asyncpg.PostgresError):
            await runtime.execute(
                "INSERT INTO schema_migrations(version, checksum) VALUES ('000_probe', 'x')"
            )
        assert await runtime.fetchval("SELECT count(*) FROM schema_migrations") >= 1
    finally:
        await owner.execute(f"DROP TABLE IF EXISTS public.{table}")
        await runtime.close()
        await owner.close()
