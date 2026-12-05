import json
from pathlib import Path

ROOT = Path(__file__).parents[1]


def test_age_25_marriage_is_early_adult_and_exact_date_remains_unknown():
    relationship = json.loads((ROOT / "seed/life_history/shen_xinmo_relationship.json").read_text(encoding="utf-8"))
    wedding = json.loads((ROOT / "seed/life_history/shen_xinmo_wedding.json").read_text(encoding="utf-8"))
    milestone = next(item for item in relationship["milestones"] if item["id"] == "REL-005")
    assert milestone["life_stage"] == "EARLY_ADULT"
    assert milestone["time"]["precision"] == "UNKNOWN"
    assert milestone["time"]["exact_date"] is None
    assert wedding["timeline_anchor"]["bride_age"] == 25
    assert wedding["timeline_anchor"]["precision"] == "UNKNOWN"
    assert wedding["timeline_anchor"]["exact_date"] is None


def test_bootstrap_does_not_promote_age_25_to_post_25_day_precision():
    source = (ROOT / "src/amo_data/bootstrap_life_history.py").read_text(encoding="utf-8")
    assert 'event_precision="UNKNOWN", life_stage="EARLY_ADULT"' in source
    assert 'event_precision="DAY", life_stage="POST_25"' not in source


def test_age25_is_not_the_post25_daily_precision_boundary():
    import json
    timeline = json.loads((ROOT / "seed/life_history/shen_xinmo_timeline_0_25.json").read_text(encoding="utf-8"))
    slot = next(item for item in timeline["slots"] if item["slot_id"] == "EARLY-ADULT-25")
    assert slot["life_stage"] == "EARLY_ADULT"
    assert slot["precision"] == "UNSPECIFIED"
