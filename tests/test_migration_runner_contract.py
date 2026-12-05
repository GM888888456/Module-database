from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_migration_runner_serializes_concurrent_deployments():
    source = (ROOT / "src/amo_data/migrate.py").read_text(encoding="utf-8")
    assert "MIGRATION_ADVISORY_LOCK_KEY" in source
    assert "SELECT pg_advisory_lock($1)" in source
    assert "SELECT pg_advisory_unlock($1)" in source
    assert source.index("SELECT pg_advisory_lock($1)") < source.index(
        'CREATE TABLE IF NOT EXISTS schema_migrations'
    )
    assert source.index("SELECT pg_advisory_unlock($1)") < source.index(
        "await conn.close()"
    )


def test_migration_runner_keeps_checksum_drift_protection():
    source = (ROOT / "src/amo_data/migrate.py").read_text(encoding="utf-8")
    assert "hashlib.sha256(raw).hexdigest()" in source
    assert "applied migration was modified" in source
    assert "async with conn.transaction()" in source
