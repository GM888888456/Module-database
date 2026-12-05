from pathlib import Path

ROOT = Path(__file__).parents[1]


def test_continuity_migration_has_storage_metadata_for_all_triggered_tables():
    sql = (ROOT / "migrations/030_life_history_continuity_integrity.sql").read_text(encoding="utf-8")
    for table in (
        "life_history_thread_updates",
        "life_history_activity_segments",
        "life_history_daily_activity_stream",
        "life_history_event_continuity",
    ):
        assert f"ALTER TABLE {table}" in sql
    assert "ADD COLUMN IF NOT EXISTS partition" in sql
    assert "ADD COLUMN IF NOT EXISTS visibility" in sql
    assert "ADD COLUMN IF NOT EXISTS mutability" in sql


def test_continuity_migration_guards_thread_owner_and_state_chain():
    sql = (ROOT / "migrations/030_life_history_continuity_integrity.sql").read_text(encoding="utf-8")
    assert "validate_life_history_thread_update" in sql
    assert "previous state must belong to the same thread" in sql
    assert "status_before must equal previous state status_after" in sql
    assert "sync_life_history_thread_latest_state" in sql


def test_continuity_migration_guards_resumption_and_daily_stream_ownership():
    sql = (ROOT / "migrations/030_life_history_continuity_integrity.sql").read_text(encoding="utf-8")
    assert "validate_life_history_activity_segment" in sql
    assert "resumed segment must belong to the same thread and owner" in sql
    assert "validate_life_history_daily_stream_entry" in sql
    assert "daily stream entry owner/date must match its activity segment" in sql
    assert "terminal thread requires an explicit new thread" in sql
