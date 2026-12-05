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


def test_world_knowledge_fts_indexes_use_immutable_regconfig_overload():
    migration = (
        ROOT / "migrations/019_world_knowledge_foundation_and_search.sql"
    ).read_text(encoding="utf-8")
    assert migration.count("to_tsvector('simple'::regconfig,") == 3
    assert "to_tsvector('simple'," not in migration
    assert "array_to_string" not in migration
    assert "CREATE INDEX idx_knowledge_concepts_aliases" in migration


def test_knowledge_route_migration_escapes_sql_string_apostrophes():
    migration = (
        ROOT / "migrations/020_knowledge_acquisition_routes_expansion.sql"
    ).read_text(encoding="utf-8")
    assert "distinguish author''s claim" in migration
    assert "distinguish author's claim" not in migration


def test_learning_log_partition_matches_storage_accounting_contract():
    migration = (
        ROOT / "migrations/020_knowledge_acquisition_routes_expansion.sql"
    ).read_text(encoding="utf-8")
    assert "ADD COLUMN partition text NOT NULL DEFAULT 'GROWTH'" in migration
    assert "CHECK (partition IN ('FOUNDATION','GROWTH'))" in migration


def test_event_people_migration_uses_balanced_dollar_quoted_functions():
    migration = (
        ROOT / "migrations/032_life_history_event_people_causality_dependencies.sql"
    ).read_text(encoding="utf-8")
    assert "LANGUAGE plpgsql AS $\n" not in migration
    assert "END; $;" not in migration
    assert migration.count("LANGUAGE plpgsql AS $$") == migration.count("END; $$;")

def test_schedule_verification_partition_backfill_preserves_storage_accounting():
    migration = (
        ROOT / "migrations/042_reconcile_schedule_verification_storage_partitions.sql"
    ).read_text(encoding="utf-8")
    assert "orphan SCHEDULE verification events require manual reconciliation" in migration
    assert "v.source_type = 'SCHEDULE'" in migration
    assert "s.partition AS new_partition" in migration
    assert "DROP TRIGGER account_knowledge_storage_record_verification_events" in migration
    assert "DROP TRIGGER protect_foundation_record_verification_events" in migration
    assert "DROP TRIGGER protect_verification_event_mutation" in migration
    assert "a_sync_verification_event_partition" in migration
    assert "pg_column_size(to_jsonb(v))" in migration
    assert "knowledge_partition_usage" in migration
    assert "projected < 0 OR projected > capacity" in migration
    assert "MIGRATION_SNAPSHOT" in migration
    assert migration.count("CREATE TRIGGER account_knowledge_storage_record_verification_events") == 1
    assert migration.count("CREATE TRIGGER protect_foundation_record_verification_events") == 1
    assert migration.count("CREATE TRIGGER protect_verification_event_mutation") == 1
