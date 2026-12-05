import json
from pathlib import Path

ROOT = Path(__file__).parents[1]


def test_confirmed_experience_ledger_only_indexes_source_backed_events():
    data = json.loads((ROOT / "seed/life_history/shen_xinmo_experience_ledger.json").read_text())
    assert data["subject"] == "沈心沫"
    assert data["event_count"] == 8
    assert len(data["events"]) == 8
    assert all(x["verification"] == "USER_CONFIRMED" for x in data["events"])
    assert all(x["source_ref"] and x["source_seed_ref"] for x in data["events"])
    assert next(x for x in data["events"] if x["event_id"] == "EXP-008")["time"]["age_year"] == 25


def test_unknown_event_dates_are_not_guessed_and_retrieval_is_topic_routed():
    data = json.loads((ROOT / "seed/life_history/shen_xinmo_experience_ledger.json").read_text())
    by_id = {x["event_id"]: x for x in data["events"]}
    assert by_id["EXP-001"]["time"]["precision"] == "UNKNOWN"
    assert by_id["EXP-004"]["time"]["precision"] == "MONTH"
    assert by_id["EXP-008"]["time"]["precision"] == "DAY"
    assert data["retrieval_hints"]["共同阅读"] == "EXP-002"
    assert any("不得按生日、常见学制或年龄倒推" in x for x in data["integrity_rules"])
