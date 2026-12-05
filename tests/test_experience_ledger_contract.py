import json
from pathlib import Path

ROOT = Path(__file__).parents[1]


def test_confirmed_experience_ledger_only_indexes_source_backed_events():
    data = json.loads((ROOT / "seed/life_history/shen_xinmo_experience_ledger.json").read_text())
    assert data["subject"] == "沈心沫"
    assert data["event_count"] == 23
    assert len(data["events"]) == 23
    assert all(x["verification"] == "USER_CONFIRMED" for x in data["events"])
    assert all(x["source_ref"] and x["source_seed_ref"] for x in data["events"])
    assert next(x for x in data["events"] if x["event_id"] == "EXP-008")["time"]["age_year"] == 25


def test_unknown_event_dates_are_not_guessed_and_retrieval_is_topic_routed():
    data = json.loads((ROOT / "seed/life_history/shen_xinmo_experience_ledger.json").read_text())
    by_id = {x["event_id"]: x for x in data["events"]}
    assert by_id["EXP-001"]["time"]["precision"] == "UNKNOWN"
    assert by_id["EXP-004"]["time"]["precision"] == "MONTH"
    assert by_id["EXP-008"]["time"]["precision"] == "UNKNOWN"
    assert data["retrieval_hints"]["共同阅读"] == "EXP-002"
    assert data["retrieval_hints"]["成绩"] == "EXP-009"
    assert data["retrieval_hints"]["成绩"] == "EXP-009"
    assert next(e for e in data["events"] if e["event_id"] == "EXP-009")["domain"] == "EDUCATION_PERFORMANCE"
    assert any("不得按生日、常见学制或年龄倒推" in x for x in data["integrity_rules"])


def test_ledger_uses_canonical_life_stage_enum_and_source_seed_paths():
    import json
    from pathlib import Path

    root = Path(__file__).parents[1]
    data = json.loads((root / "seed/life_history/shen_xinmo_experience_ledger.json").read_text())
    allowed = {"PRE_PRIMARY", "PRIMARY", "MIDDLE", "HIGH", "UNIVERSITY", "EARLY_ADULT", "POST_25", "UNKNOWN"}
    assert all(event["life_stage"] in allowed for event in data["events"])
    assert all(event["source_seed_ref"].startswith("seed/life_history/") for event in data["events"])
    assert next(e for e in data["events"] if e["event_id"] == "EXP-008")["life_stage"] == "EARLY_ADULT"


def test_experience_events_have_rich_but_empty_when_unreported_recollection_slots():
    import json
    from pathlib import Path

    root = Path(__file__).parents[1]
    data = json.loads((root / "seed/life_history/shen_xinmo_experience_ledger.json").read_text())
    for event in data["events"]:
        assert event["visibility"] == "PRIVATE"
        assert event["revision"] >= 1
        assert event["first_person_recollection"] == {"status": "UNKNOWN", "text": None}
        assert event["scene"]["sensory_details"]["status"] == "UNKNOWN"
        assert event["emotional_context"]["status"] == "UNKNOWN"
        assert event["personal_meaning"]["text"] is None
        assert event["artifacts"] == []
