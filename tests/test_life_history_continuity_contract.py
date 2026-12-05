import json
from pathlib import Path
ROOT = Path(__file__).parents[1]

def test_timeline_declares_continuity_and_daily_carry_forward_contract():
    seed=json.loads((ROOT/"seed/life_history/shen_xinmo_timeline_0_25.json").read_text(encoding="utf-8"))
    model=seed["continuity_model"]
    assert {"ACTIVE","BLOCKED","PAUSED","COMPLETED"} <= set(model["thread_status"])
    assert any("前一日" in x for x in model["daily_close_protocol"])
    assert any("不自动关闭" in x for x in model["daily_close_protocol"])
    assert model["temporal_integrity"]["no_silent_completion"] is True
    assert model["temporal_integrity"]["allow_parallel_threads"] is True
    concurrency = model["daily_concurrency"]
    assert concurrency["day_cardinality"] == "UNBOUNDED_EVENTS_AND_ACTIVITY_SEGMENTS"
    assert concurrency["same_day_updates"].startswith("A thread may have multiple")
    assert concurrency["overlap"].startswith("Overlapping activity intervals are allowed")
    assert len(concurrency["sample_not_biography"]["ordered_segments"]) == 4
    assert "不属于沈心沫已发生的个人经历" in model["factuality"]

def test_migration_persists_threads_daily_states_and_event_edges():
    sql=(ROOT/"migrations/029_life_history_continuity.sql").read_text(encoding="utf-8")
    assert "CREATE TABLE life_history_threads" in sql
    assert "CREATE TABLE life_history_thread_updates" in sql
    assert "CREATE TABLE life_history_event_continuity" in sql
    assert "previous_state_id" in sql and "transition_reason" in sql
    assert "CREATE TABLE life_history_activity_segments" in sql
    assert "CREATE TABLE life_history_daily_activity_stream" in sql
    assert "UNIQUE(thread_id,calendar_date,sequence_no)" in sql
    assert "resumes_segment_id" in sql
    assert "parallel_group_key" in sql
    assert "UNIQUE(owner_entity_id,calendar_date,sequence_no)" in sql
    assert "target cannot precede its source event" in sql
    assert "status_after NOT IN ('COMPLETED','CANCELLED','ABANDONED')" in sql

def test_continuity_contract_does_not_invent_biography():
    seed=json.loads((ROOT/"seed/life_history/shen_xinmo_timeline_0_25.json").read_text(encoding="utf-8"))
    assert "仍需用户确认或来源证据" in seed["continuity_model"]["factuality"]
