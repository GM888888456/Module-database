import json
from pathlib import Path

ROOT = Path(__file__).parents[1]
LIFE = ROOT / "seed/life_history"


def test_pre_primary_has_six_anniversary_bounded_age_years():
    data = json.loads((LIFE / "stages/pre_primary.json").read_text(encoding="utf-8"))
    assert len(data["periods"]) == 6
    assert [(p["time"]["start"], p["time"]["end"]) for p in data["periods"]] == [
        ("2001-05-20", "2002-05-19"), ("2002-05-20", "2003-05-19"),
        ("2003-05-20", "2004-05-19"), ("2004-05-20", "2005-05-19"),
        ("2005-05-20", "2006-05-19"), ("2006-05-20", "2007-05-19")]
    assert [p["age_year"] for p in data["periods"]] == list(range(6))


def test_pre_primary_only_places_birth_event_on_supported_date():
    data = json.loads((LIFE / "stages/pre_primary.json").read_text(encoding="utf-8"))
    assert data["periods"][0]["known_event_refs"] == ["FACT-EXP-010"]
    assert all(not p["known_event_refs"] for p in data["periods"][1:])
    assert data["confirmed_context_anchors"][1]["period_assignment"] == "UNPERIODIZED_CONTEXT_ONLY"


def test_pre_primary_unknown_tracks_are_not_claimed_as_memories():
    data = json.loads((LIFE / "stages/pre_primary.json").read_text(encoding="utf-8"))
    assert len(data["periods"]) * 9 == 54
    assert all(track["status"] == "UNKNOWN" and track["facts"] == []
               for period in data["periods"] for track in period["tracks"])
    assert data["completeness"]["personal_scene_memories"] == 0
