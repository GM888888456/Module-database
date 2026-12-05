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
