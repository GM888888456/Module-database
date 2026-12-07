"""Mainline database chain integrity.

The mainline branch (`mainline/db-2026-12-05`) is the single deployable
migration chain: world-model 001-046 plus the re-numbered akc-only migrations
047-051 plus the domain operation modules 052, Chinese FTS 053, the
active-memory series 054-058, and the multi-agent domain expansions 059-066
(company/health 059, finance/relationship 060, relation governance 061,
company/finance/hospital operations 062, finance realtime balance 063,
finance balance backfill 064, context retrieval engine 065, knowledge
cross-reference graph 066).

Since 058 the chain grew by domain module: several migrations may share one
number prefix (the ledger primary key is the full file name and
`python -m amo_data.migrate` sorts by name, so shared prefixes are applied in
a deterministic order). The 001-058 core chain must stay hole-free; numbers
beyond 058 may repeat but must never skip. These tests are filesystem-only
and do not need PostgreSQL.
"""

import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS = ROOT / "migrations"
MIGRATION_PATTERN = re.compile(r"^\d{3}_[a-z0-9_]+\.sql$")
#: 001-058 核心链 + 059-066 域模块扩展（含共享编号：059×2、060×2、062×3）。
EXPECTED_MIGRATION_COUNT = 70
#: 核心链止于 058；域模块扩展后的最大编号。
CORE_CHAIN_LAST = 58
MAX_MIGRATION_NUMBER = 66


def migration_files() -> list[Path]:
    return sorted(MIGRATIONS.glob("[0-9][0-9][0-9]_*.sql"))


def read(name: str) -> str:
    return (MIGRATIONS / name).read_text(encoding="utf-8")


def test_migration_numbers_are_contiguous_from_001_to_066():
    files = migration_files()

    assert len(files) == EXPECTED_MIGRATION_COUNT
    numbers = [int(path.name[:3]) for path in files]
    # 001-058 核心链无洞无重复；059 起允许域模块共享编号，但不得跳号。
    core = [n for n in numbers if n <= CORE_CHAIN_LAST]
    assert core == list(range(1, CORE_CHAIN_LAST + 1))
    assert sorted(set(numbers)) == list(range(1, MAX_MIGRATION_NUMBER + 1))
    # 账本主键是文件名：文件名唯一，migrate 按名排序确定性应用。
    assert len(set(path.name for path in files)) == EXPECTED_MIGRATION_COUNT


def test_every_migration_has_a_canonical_versioned_filename():
    for path in migration_files():
        assert MIGRATION_PATTERN.match(path.name), path.name
        assert path.stat().st_size > 0


def test_akc_migrations_are_merged_as_047_through_051():
    for name in (
        "047_reality_provenance.sql",
        "048_relationship_domains.sql",
        "049_knowledge_sources_and_chunks.sql",
        "050_partition_capacity_budget.sql",
        "051_protect_capacity_policy.sql",
    ):
        assert (MIGRATIONS / name).is_file()


def test_reality_provenance_backfills_all_eight_canonical_tables_idempotently():
    sql = read("047_reality_provenance.sql")

    assert "ADD COLUMN IF NOT EXISTS reality_mode" in sql
    assert "CHECK (reality_mode IN (" in sql
    for table in (
        "entities",
        "facts",
        "relationships",
        "timeline_events",
        "memory_items",
        "personality_traits",
        "style_examples",
        "schedules",
    ):
        assert f"'{table}'" in sql
    # `ck_<table>_reality_mode` is only added when absent, so the file is re-runnable.
    assert "ck_%s_reality_mode" in sql
    assert "pg_constraint" in sql


def test_relationship_domains_are_additive_and_indexed():
    sql = read("048_relationship_domains.sql")

    assert "ADD COLUMN IF NOT EXISTS domain text NOT NULL DEFAULT 'relationship'" in sql
    assert "CREATE INDEX IF NOT EXISTS idx_relationships_domain_status" in sql


def test_knowledge_merge_does_not_create_duplicate_akc_tables():
    sql = read("049_knowledge_sources_and_chunks.sql")

    # Same concept must live on the world-model tables, never in a second store.
    assert "CREATE TABLE knowledge_sources" not in sql
    assert "CREATE TABLE knowledge_chunks" not in sql
    assert "knowledge_source_registry" in sql
    assert "knowledge_document_chunks" in sql
    assert "ADD COLUMN IF NOT EXISTS reality_mode" in sql
    assert "ADD COLUMN IF NOT EXISTS freshness" in sql
    assert "ADD COLUMN IF NOT EXISTS product_key" in sql
    assert "ADD COLUMN IF NOT EXISTS tags" in sql


def test_capacity_budget_reuses_the_mainline_accounting_table():
    sql = read("050_partition_capacity_budget.sql")

    assert "ALTER TABLE knowledge_partition_usage" in sql
    assert "ADD COLUMN IF NOT EXISTS warning_percent" in sql
    assert "ADD COLUMN IF NOT EXISTS enforce_hard_limit" in sql
    # No second budget table with duplicated 300 MB / 700 MB amounts.
    assert "CREATE TABLE partition_capacity_policy" not in sql
    assert "300000000" not in sql
    assert "700000000" not in sql
    for view in (
        "partition_capacity_policy",
        "partition_logical_usage",
        "partition_capacity_status",
    ):
        assert f"CREATE OR REPLACE VIEW {view} AS" in sql
    assert "limit_bytes AS budget_bytes" in sql


def test_capacity_policy_guard_is_bootstrap_only_and_idempotent():
    sql = read("051_protect_capacity_policy.sql")

    assert "CREATE OR REPLACE FUNCTION guard_partition_capacity_policy_mutation()" in sql
    assert "runtime role cannot mutate partition capacity policy" in sql
    assert "pg_has_role(current_user, 'amo_data_bootstrap', 'member')" in sql
    assert "DROP TRIGGER IF EXISTS protect_knowledge_partition_usage" in sql
    assert "BEFORE INSERT OR UPDATE OR DELETE ON knowledge_partition_usage" in sql
