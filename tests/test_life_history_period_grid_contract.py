import json
from pathlib import Path

ROOT = Path(__file__).parents[1]


def test_period_grid_is_81_slots_and_729_track_cells():
    seed = json.loads((ROOT / "seed/life_history/shen_xinmo_timeline_0_25.json").read_text(encoding="utf-8"))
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
    assert all(track["status"] == "UNKNOWN" for slot in seed["slots"] for track in slot["tracks"])
