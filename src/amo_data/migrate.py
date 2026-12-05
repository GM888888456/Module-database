import argparse
import asyncio
import hashlib
import os
from dataclasses import dataclass
from pathlib import Path

import asyncpg

from amo_data.config import get_settings


def _migration_fingerprint(directory: Path) -> tuple[tuple[str, str], ...]:
    """迁移文件名 + 内容摘要，用于识别同名但内容不同的候选目录。"""
    try:
        if not directory.is_dir():
            return ()
    except OSError:
        return ()
    return tuple(
        (path.name, hashlib.sha256(path.read_bytes()).hexdigest())
        for path in sorted(directory.glob("[0-9][0-9][0-9]_*.sql"))
    )


def _resolve_migrations_dir(candidates: list[Path] | None = None) -> Path:
    """定位 migrations 目录，按优先级回退，并在候选不一致时报错。

    2026-12-05 实测：镜像里 `pip install .` 之后本模块位于 site-packages，
    `parents[2]/migrations` 会解析到 `<sys.prefix>/migrations`（不存在），
    于是 `docker compose run migrate` **静默应用 0 个迁移并退出 0**。
    这里改成显式回退，并且：
    - 显式设置的 AMO_DATA_MIGRATIONS_DIR 无效时立刻报错，不再静默回退；
    - 多个候选目录同时存在且迁移文件集合不一致时报歧义错误，
      避免从 cwd 或旧镜像目录只应用部分迁移。
    """
    if candidates is None:
        override = os.environ.get("AMO_DATA_MIGRATIONS_DIR")
        if override:
            override_dir = Path(override)
            names = _migration_fingerprint(override_dir)
            if not names:
                raise RuntimeError(
                    f"AMO_DATA_MIGRATIONS_DIR is set but contains no migrations: {override_dir}"
                )
            return override_dir
        candidates = [
            # 源码树布局：<repo>/src/amo_data/migrate.py -> <repo>/migrations
            Path(__file__).resolve().parents[2] / "migrations",
            # 容器/安装布局：镜像里迁移被 COPY 到 /app/migrations
            Path("/app/migrations"),
            Path.cwd() / "migrations",
        ]
    valid = [(candidate, _migration_fingerprint(candidate)) for candidate in candidates]
    valid = [(candidate, names) for candidate, names in valid if names]
    if not valid:
        raise RuntimeError(
            "migrations directory not found; tried: "
            + ", ".join(str(c) for c in candidates)
            + " (set AMO_DATA_MIGRATIONS_DIR to override)"
        )
    distinct = {names for _, names in valid}
    if len(distinct) > 1:
        description = "; ".join(f"{c}: {len(n)} files" for c, n in valid)
        raise RuntimeError(
            "ambiguous migrations directories (different file sets): "
            + description
            + "; set AMO_DATA_MIGRATIONS_DIR to choose one"
        )
    return valid[0][0]


MIGRATIONS_DIR = _resolve_migrations_dir()
# Serializes migration runners connected to the same PostgreSQL database.
# The lock is session-scoped and is automatically released if the connection dies.
MIGRATION_ADVISORY_LOCK_KEY = 7_421_036_035


@dataclass(frozen=True)
class MigrationStatus:
    discovered: tuple[str, ...]
    applied: tuple[str, ...]
    pending: tuple[str, ...]
    checksum_mismatches: tuple[str, ...]
    orphaned_ledger_entries: tuple[str, ...]
    ledger_exists: bool


async def inspect_migration_status(
    conn: asyncpg.Connection,
    migrations_dir: Path = MIGRATIONS_DIR,
) -> MigrationStatus:
    """Read the migration ledger and compare it with files currently on disk.

    This function is deliberately read-only. In particular, it does not create
    schema_migrations when inspecting a fresh database.
    """
    paths = sorted(migrations_dir.glob("[0-9][0-9][0-9]_*.sql"))
    ledger_exists = bool(
        await conn.fetchval(
            "SELECT to_regclass('public.schema_migrations') IS NOT NULL"
        )
    )
    rows = (
        await conn.fetch("SELECT version, checksum FROM schema_migrations")
        if ledger_exists
        else []
    )
    ledger = {row["version"]: row["checksum"] for row in rows}

    applied: list[str] = []
    pending: list[str] = []
    mismatches: list[str] = []
    discovered = [path.name for path in paths]

    for path in paths:
        existing_checksum = ledger.get(path.name)
        if existing_checksum is None:
            pending.append(path.name)
            continue

        expected_checksum = hashlib.sha256(path.read_bytes()).hexdigest()
        if existing_checksum != expected_checksum:
            mismatches.append(path.name)
        else:
            applied.append(path.name)

    orphaned = sorted(set(ledger) - set(discovered))
    return MigrationStatus(
        discovered=tuple(discovered),
        applied=tuple(applied),
        pending=tuple(pending),
        checksum_mismatches=tuple(mismatches),
        orphaned_ledger_entries=tuple(orphaned),
        ledger_exists=ledger_exists,
    )


def format_migration_status(status: MigrationStatus) -> str:
    lines = [
        "migration status: "
        f"discovered={len(status.discovered)} "
        f"applied={len(status.applied)} "
        f"pending={len(status.pending)} "
        f"checksum_mismatch={len(status.checksum_mismatches)} "
        f"orphaned_ledger={len(status.orphaned_ledger_entries)} "
        f"ledger={'present' if status.ledger_exists else 'missing'}"
    ]
    for label, values in (
        ("pending", status.pending),
        ("checksum mismatch", status.checksum_mismatches),
        ("ledger entry without migration file", status.orphaned_ledger_entries),
    ):
        if values:
            lines.append(f"  {label}: {', '.join(values)}")
    return "\n".join(lines)


async def migrate() -> None:
    settings = get_settings()
    dsn = settings.migration_database_url or settings.database_url
    conn = await asyncpg.connect(dsn)
    lock_acquired = False
    applied_now: list[str] = []
    try:
        await conn.execute(
            "SELECT pg_advisory_lock($1)",
            MIGRATION_ADVISORY_LOCK_KEY,
        )
        lock_acquired = True

        await conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version text PRIMARY KEY,
                checksum text NOT NULL,
                applied_at timestamptz NOT NULL DEFAULT now()
            )
            """
        )
        initial = await inspect_migration_status(conn)
        if initial.checksum_mismatches:
            names = ", ".join(initial.checksum_mismatches)
            raise RuntimeError(f"applied migration was modified: {names}")
        if initial.orphaned_ledger_entries:
            names = ", ".join(initial.orphaned_ledger_entries)
            raise RuntimeError(f"migration ledger contains unknown versions: {names}")

        pending = set(initial.pending)
        migration_paths = sorted(MIGRATIONS_DIR.glob("[0-9][0-9][0-9]_*.sql"))
        if not migration_paths:
            raise RuntimeError(f"no migrations found in {MIGRATIONS_DIR}")
        print(f"migrations dir: {MIGRATIONS_DIR} ({len(migration_paths)} files)")
        for path in migration_paths:
            if path.name not in pending:
                continue
            raw = path.read_bytes()
            checksum = hashlib.sha256(raw).hexdigest()
            async with conn.transaction():
                await conn.execute(raw.decode("utf-8"))
                await conn.execute(
                    "INSERT INTO schema_migrations(version, checksum) VALUES($1, $2)",
                    path.name,
                    checksum,
                )
            applied_now.append(path.name)
            print(f"applied {path.name}")

        final = await inspect_migration_status(conn)
        print(
            format_migration_status(final)
            + f" applied_this_run={len(applied_now)}"
        )
        if final.pending or final.checksum_mismatches or final.orphaned_ledger_entries:
            raise RuntimeError("migration run finished with an inconsistent ledger")
    finally:
        try:
            if lock_acquired:
                await conn.execute(
                    "SELECT pg_advisory_unlock($1)",
                    MIGRATION_ADVISORY_LOCK_KEY,
                )
        finally:
            await conn.close()


async def show_status() -> int:
    """Print migration state using the runtime DSN and perform no writes."""
    settings = get_settings()
    conn = await asyncpg.connect(settings.database_url)
    try:
        status = await inspect_migration_status(conn)
    finally:
        await conn.close()

    print(format_migration_status(status))
    return int(
        bool(
            status.pending
            or status.checksum_mismatches
            or status.orphaned_ledger_entries
        )
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Amo Cognitive Data migrations")
    parser.add_argument(
        "--status",
        action="store_true",
        help="read-only migration status; never applies or creates migrations",
    )
    args = parser.parse_args()
    if args.status:
        raise SystemExit(asyncio.run(show_status()))
    asyncio.run(migrate())


if __name__ == "__main__":
    main()
