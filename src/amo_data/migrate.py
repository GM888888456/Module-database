import argparse
import asyncio
import hashlib
from dataclasses import dataclass
from pathlib import Path

import asyncpg

from amo_data.config import get_settings


MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "migrations"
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
        for path in sorted(MIGRATIONS_DIR.glob("[0-9][0-9][0-9]_*.sql")):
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
