"""给最小权限运行角色补齐数据库对象权限。

迁移总是由数据库 owner（``AMO_DATA_MIGRATION_DATABASE_URL``）执行。
PostgreSQL 不会把 owner 新建的表/视图/序列自动授权给 runtime 角色：
``ALTER DEFAULT PRIVILEGES`` 只对之后创建的对象生效，而且部署时数据卷可能
早于 ``deploy/postgres-init`` 初始化（实测 2026-12-05：生产库 role 存在，
但 default ACL 为空）。结果是迁移 047+ 新建的对象对 API 报
``permission denied``。因此部署流程必须在迁移后显式补授权。

    AMO_DATA_MIGRATION_DATABASE_URL=postgresql://amo_data:***@host:5432/amo_data \\
        python -m amo_data.grant_runtime

安全边界：
- 只授予 runtime 角色对业务表/视图/序列的 SELECT/INSERT/UPDATE/DELETE/USAGE；
- ``schema_migrations`` 只保留 SELECT（迁移账本属于部署工具，不归运行角色写）；
- 角色名来自 ``AMO_DATA_RUNTIME_ROLE``（默认 ``amo_data_runtime``），必须是合法
  PostgreSQL 标识符，拒绝任何注入尝试。
"""

import asyncio
import os
import re

import asyncpg

from amo_data.config import get_settings


DEFAULT_RUNTIME_ROLE = "amo_data_runtime"
_IDENTIFIER_RE = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")


def runtime_role_name() -> str:
    role = os.environ.get("AMO_DATA_RUNTIME_ROLE", DEFAULT_RUNTIME_ROLE).strip()
    if not _IDENTIFIER_RE.match(role):
        raise ValueError(
            f"AMO_DATA_RUNTIME_ROLE must be a lowercase PostgreSQL identifier, got {role!r}"
        )
    return role


def grant_statements(role: str) -> list[str]:
    """返回幂等的最小权限授权语句；调用前必须已经执行过迁移。

    权限策略（2026-12-05 独立审计后收紧）：
    - 业务表/视图：SELECT + INSERT + UPDATE；
    - 任何表都不给 DELETE / TRUNCATE：应用代码没有任何 ``DELETE FROM`` /
      ``TRUNCATE``，删除类操作只能由 owner 在受控运维中执行；
    - 追加型表（audit_events、record_verification_events、
      life_history_coverage_history）不给 UPDATE，防止篡改审计链；
    - ``principals`` 只允许 SELECT + INSERT（凭证发放属于 owner 的 provision 流程）；
    - ``api_credentials`` 只允许 SELECT + UPDATE（认证时更新 last_used_at），
      不允许运行角色自建或删除凭证；
    - ``schema_migrations`` 对运行角色只读。
    """
    if not _IDENTIFIER_RE.match(role):
        raise ValueError(f"invalid runtime role name: {role!r}")
    quoted = f'"{role}"'
    return [
        f"GRANT USAGE ON SCHEMA public TO {quoted}",
        f"GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA public TO {quoted}",
        f"REVOKE DELETE, TRUNCATE ON ALL TABLES IN SCHEMA public FROM {quoted}",
        (
            "REVOKE UPDATE ON audit_events, record_verification_events, "
            f"life_history_coverage_history, principals, schema_migrations FROM {quoted}"
        ),
        f"REVOKE INSERT ON api_credentials, schema_migrations FROM {quoted}",
        f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {quoted}",
        (
            "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
            f"GRANT SELECT, INSERT, UPDATE ON TABLES TO {quoted}"
        ),
        (
            "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
            f"GRANT USAGE, SELECT ON SEQUENCES TO {quoted}"
        ),
    ]


async def grant_runtime_privileges(
    conn: asyncpg.Connection, role: str | None = None
) -> list[str]:
    role = role or runtime_role_name()
    statements = grant_statements(role)
    async with conn.transaction():
        for statement in statements:
            await conn.execute(statement)
    return statements


async def grant_runtime() -> None:
    settings = get_settings()
    dsn = settings.migration_database_url or settings.database_url
    role = runtime_role_name()
    conn = await asyncpg.connect(dsn)
    try:
        statements = await grant_runtime_privileges(conn, role)
        ledger_grants = await conn.fetchval(
            """
            SELECT EXISTS (
                SELECT 1
                FROM information_schema.role_table_grants
                WHERE table_schema = 'public'
                  AND table_name = 'schema_migrations'
                  AND grantee = $1
                  AND privilege_type = 'SELECT'
            )
            """,
            role,
        )
        ledger_write_privileges = await conn.fetchval(
            """
            SELECT count(*)
            FROM information_schema.role_table_grants
            WHERE table_schema = 'public'
              AND table_name = 'schema_migrations'
              AND grantee = $1
              AND privilege_type IN ('INSERT','UPDATE','DELETE','TRUNCATE')
            """,
            role,
        )
    finally:
        await conn.close()
    print(
        f"runtime privileges: role={role} statements={len(statements)} "
        f"ledger_granted={bool(ledger_grants)} "
        f"ledger_write_privileges={ledger_write_privileges}"
    )


def main() -> None:
    asyncio.run(grant_runtime())


if __name__ == "__main__":
    main()
