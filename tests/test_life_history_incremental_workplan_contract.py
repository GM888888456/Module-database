import json
from pathlib import Path

ROOT = Path(__file__).parents[1]
LIFE = ROOT / "seed/life_history"


def test_workplan_covers_every_life_stage_without_claiming_new_biographical_facts():
    plan = json.loads((LIFE / "shen_xinmo_memory_workplan.json").read_text(encoding="utf-8"))
    ids = [batch["id"] for batch in plan["batches"]]
    assert len(ids) == len(set(ids)) == 11
    assert {"B01_PRE_PRIMARY", "B02_PRIMARY", "B03_MIDDLE", "B04_HIGH",
            "B05_UNIVERSITY", "B06_AGE_23_24", "B07_AGE_25",
            "B08_FAMILY_VILLAGE", "B09_LIFE_TEXTURE", "B10_INTEGRATION"} <= set(ids)
    assert plan["coverage"]["birth_date"] == "2001-05-20"
    assert plan["coverage"]["cutoff_date"] == "2026-12-01"
    assert "不增加个人事实" in plan["purpose"]


def test_workplan_limits_context_and_requires_safe_incremental_writes():
    plan = json.loads((LIFE / "shen_xinmo_memory_workplan.json").read_text(encoding="utf-8"))
    policy = plan["execution_policy"]
    assert policy["one_batch_per_run"] is True
    assert policy["max_primary_seed_files_per_batch"] <= 3
    assert policy["always_fetch_latest_branch_blob_sha"] is True
    assert policy["never_rewrite_large_timeline_for_small_changes"] is True
    assert policy["each_batch_must_add_contract_test"] is True
    assert policy["preserve_unknown_and_conflicts"] is True
    assert policy["branch"] == "feature/shen-xinmo-world-model-cognition"


def test_workplan_distinguishes_capture_slots_from_confirmed_events():
    plan = json.loads((LIFE / "shen_xinmo_memory_workplan.json").read_text(encoding="utf-8"))
    state = plan["current_verified_state"]
    assert state["macro_stage_slots"] == 81
    assert state["monthly_slots"] == 307
    assert state["monthly_retrieval_points"] == 5526
    assert state["daily_calendar_days"] == 9327
    assert state["age_25_daily_capture_days"] == 196
    assert "不等于19件独立事件" in state["note"]
    assert "16条经历账本记录" in state["note"]
    assert "不以填满所有槽位" in plan["completion_definition"]
