import json
from pathlib import Path

ROOT = Path(__file__).parents[1]


def test_storage_allocation_matches_fixed_and_growth_contract():
    sql = (ROOT / "migrations/015_knowledge_storage_budget.sql").read_text(encoding="utf-8")
    assert "'FOUNDATION', 300000000" in sql
    assert "'GROWTH', 700000000" in sql
    assert "knowledge_partition_usage" in sql
    assert "knowledge_storage_events" in sql
    assert "SECURITY DEFINER" in sql
    assert "capacity exceeded" in sql
    assert "pg_column_size(to_jsonb(NEW))" in sql
    assert "pg_column_size(to_jsonb(OLD))" in sql
    assert "pg_column_size(to_jsonb(t))" in sql


def test_storage_accounting_covers_all_canonical_knowledge_partitions():
    sql = (ROOT / "migrations/015_knowledge_storage_budget.sql").read_text(encoding="utf-8")
    for table in (
        "entities", "facts", "relationships", "timeline_events",
        "memory_items", "personality_traits", "style_examples",
        "retrieval_documents",
    ):
        assert f"'{table}'" in sql
    assert "partition reassignment is forbidden" in sql
    assert "knowledge storage events are append-only" in sql
    assert "knowledge storage events are written only by the accounting trigger" in sql


def test_provenance_conflict_and_audit_tables_are_included_in_storage_accounting():
    migration = (ROOT / "migrations/040_complete_knowledge_storage_accounting.sql").read_text(encoding="utf-8")
    for table in (
        "knowledge_conflicts",
        "timeline_event_participants",
        "record_verification_events",
        "life_history_period_coverage_history",
    ):
        assert f"account_knowledge_storage_{table}" in migration
        assert f"'{table}'" in migration
    assert "raw_record_id := to_jsonb(NEW)->>'id'" in migration
    assert "raw_record_id := to_jsonb(OLD)->>'id'" in migration
    assert "MIGRATION_SNAPSHOT" in migration
    assert "record_id uuid" in (ROOT / "migrations/015_knowledge_storage_budget.sql").read_text(encoding="utf-8")


def test_schedule_verification_and_history_partition_sync_precede_accounting():
    migration = (ROOT / "migrations/041_preserve_schedule_verification_partition_routing.sql").read_text(encoding="utf-8")
    assert "IF NEW.source_type = 'SCHEDULE' THEN" in migration
    assert "FROM schedules WHERE id = NEW.source_id" in migration
    assert "FROM retrieval_documents" in migration
    accounting = (ROOT / "migrations/040_complete_knowledge_storage_accounting.sql").read_text(encoding="utf-8")
    assert "CREATE TRIGGER a_sync_period_coverage_history_partition" in accounting
