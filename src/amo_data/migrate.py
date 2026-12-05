import asyncio
import hashlib
from pathlib import Path

import asyncpg

from amo_data.config import get_settings


MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "migrations"
# Serializes migration runners connected to the same PostgreSQL database.
# The lock is session-scoped and is automatically released if the connection dies.
MIGRATION_ADVISORY_LOCK_KEY = 7_421_036_035


async def migrate() -> None:
    settings = get_settings()
    dsn = settings.migration_database_url or settings.database_url
    conn = await asyncpg.connect(dsn)
    lock_acquired = False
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
        for path in sorted(MIGRATIONS_DIR.glob("[0-9][0-9][0-9]_*.sql")):
            raw = path.read_bytes()
            checksum = hashlib.sha256(raw).hexdigest()
            existing = await conn.fetchrow(
                "SELECT checksum FROM schema_migrations WHERE version = $1",
                path.name,
            )
            if existing:
                if existing["checksum"] != checksum:
                    raise RuntimeError(f"applied migration was modified: {path.name}")
                continue

            async with conn.transaction():
                await conn.execute(raw.decode("utf-8"))
                await conn.execute(
                    "INSERT INTO schema_migrations(version, checksum) VALUES($1, $2)",
                    path.name,
                    checksum,
                )
            print(f"applied {path.name}")
    finally:
        try:
            if lock_acquired:
                await conn.execute(
                    "SELECT pg_advisory_unlock($1)",
                    MIGRATION_ADVISORY_LOCK_KEY,
                )
        finally:
            await conn.close()


if __name__ == "__main__":
    asyncio.run(migrate())
