import json
from pathlib import Path

ROOT = Path(__file__).parents[1]


def test_period_grid_is_81_slots_and_729_track_cells():
    seed = json.loads((ROOT / "seed/life_history/shen_xinmo_timeline_0_25.json").read_text(encoding="utf-8"))
    assert seed["confirmed_education_sequence"][3] == "御茶水女子大学（信息科学/计算机方向）"
    assert seed["total_period_slots"] == 81
    assert len(seed["slots"]) == 81
    assert len(seed["life_tracks"]) == 9
    assert sum(len(slot["tracks"]) for slot in seed["slots"]) == 729
    assert len({slot["slot_id"] for slot in seed["slots"]}) == 81
    assert all(len(slot["tracks"]) == 9 for slot in seed["slots"])


def test_period_grid_preserves_user_precision_and_unknown_cells():
    seed = json.loads((ROOT / "seed/life_history/shen_xinmo_timeline_0_25.json").read_text(encoding="utf-8"))
    by_stage = {}
    for slot in seed["slots"]:
        by_stage.setdefault(slot["life_stage"], set()).add(slot["precision"])
    assert by_stage["PRE_PRIMARY"] == {"YEAR"}
    assert by_stage["PRIMARY"] == {"TERM"}
    assert by_stage["MIDDLE"] == {"TERM"}
    assert by_stage["HIGH"] == {"TERM"}
    assert by_stage["UNIVERSITY"] == {"MONTH"}
    assert by_stage["EARLY_ADULT"] == {"UNSPECIFIED"}
    assert all(track["status"] == "UNKNOWN" for slot in seed["slots"] for track in slot["tracks"])


def test_period_grid_is_persisted_and_bootstrapped_idempotently():
    migration = (ROOT / "migrations/016_life_history_period_grid.sql").read_text(encoding="utf-8")
    bootstrap = (ROOT / "src/amo_data/bootstrap_life_history.py").read_text(encoding="utf-8")
    assert "CREATE TABLE life_history_periods" in migration
    assert "CREATE TABLE life_history_period_coverage" in migration
    assert "CREATE TABLE life_history_period_coverage_history" in migration
    assert "protect_foundation_life_history_periods" in migration
    assert "account_knowledge_storage_life_history_periods" in migration
    assert "async def _bootstrap_period_grid" in bootstrap
    assert "life-history period scaffold drift" in bootstrap
    assert "period_track_cells" in bootstrap
