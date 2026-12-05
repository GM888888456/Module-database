from pathlib import Path

ROOT = Path(__file__).parents[1]


def test_one_activity_can_advance_multiple_threads():
    sql = (ROOT / "migrations/031_life_history_multi_thread_progress.sql").read_text(encoding="utf-8")
    assert "CREATE TABLE life_history_activity_segment_threads" in sql
    assert "UNIQUE(activity_segment_id,thread_id)" in sql
    assert "'ADVANCES'" in sql
    assert "'COMPLETES'" in sql
    assert "activity-to-thread link must share owner" in sql


def test_multiple_threads_can_complete_in_one_atomic_progress_batch():
    sql = (ROOT / "migrations/031_life_history_multi_thread_progress.sql").read_text(encoding="utf-8")
    assert "CREATE TABLE life_history_progress_batches" in sql
    assert "progress_batch_id uuid REFERENCES life_history_progress_batches(id)" in sql
    assert "CREATE TABLE life_history_progress_batch_threads" in sql
    assert "UNIQUE(progress_batch_id,thread_id)" in sql
    assert "UNIQUE(update_id)" in sql
    assert "outcome_role" in sql
    assert "COMPLETED" in sql
    assert "progress batch, thread, update owner/date mismatch" in sql
