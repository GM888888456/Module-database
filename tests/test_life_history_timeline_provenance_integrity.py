import json
from pathlib import Path

ROOT = Path(__file__).parents[1]
LIFE = ROOT / "seed/life_history"


def test_timeline_count_fields_have_distinct_semantics_and_match_actual_arrays():
    seed = json.loads((LIFE / "shen_xinmo_timeline_0_25.json").read_text(encoding="utf-8"))
    macro = len(seed["slots"])
    months = len(seed["monthly_slots"])
    days = seed["daily_calendar"]["day_slots"]
    dimensions = len(seed["retrieval_dimensions"])
    assert macro == seed["total_period_slots"] == 81
    assert months == seed["monthly_period_slots"] == 307
    assert days == 9357
    assert months * dimensions == seed["total_retrieval_points"] == 5526
    assert macro + months + days == seed["total_capture_positions"] == 9745
    assert seed["granularity_model"]["daily_calendar_axis"].endswith("2026-12-31（首尾包含）")
    assert "2027-05-19" not in json.dumps(seed, ensure_ascii=False)
    assert "312个月" not in json.dumps(seed, ensure_ascii=False)
    assert "5616" not in json.dumps(seed, ensure_ascii=False)


def test_experience_events_separate_occurrence_time_from_acquisition_time():
    ledger = json.loads((LIFE / "shen_xinmo_experience_ledger.json").read_text(encoding="utf-8"))
    assert ledger["event_count"] == len(ledger["events"]) == 23
    for event in ledger["events"]:
        acquisition = event["knowledge_acquisition"]
        assert "time" in event
        assert acquisition["recorded_in_project_at"] == "2026-12-05"
        assert acquisition["channel"] == "CHAT_MESSAGE"
        assert acquisition["informant"] == "墨辞烟"
        assert acquisition["perspective"] == "SECOND_HAND"
        assert acquisition["asserted_as"] == "USER_SUPPLIED_CANON"
        assert acquisition["knowledge_holder"] == "PROJECT"
        assert acquisition["acquisition_context"] == "PROJECT_INGESTION"
        assert acquisition["informant_witness_status"] == "UNKNOWN"
        assert acquisition["is_subject_first_person_recollection"] is False
        assert acquisition["source_ref"] == event["source_ref"]
        assert event["first_person_recollection"] == {"status": "UNKNOWN", "text": None}


def test_event_people_and_relation_graph_never_promote_unknown_causality():
    ledger = json.loads((LIFE / "shen_xinmo_experience_ledger.json").read_text(encoding="utf-8"))
    event_ids = {event["event_id"] for event in ledger["events"]}
    for event in ledger["events"]:
        assert event["people_roles"]
        assert any(person["name"] == "沈心沫" and person["role"] == "SUBJECT" for person in event["people_roles"])
        assert event["causality"]["status"] == "NOT_ESTABLISHED"
    for edge in ledger["event_relation_graph"]["edges"]:
        assert edge["from"] in event_ids and edge["to"] in event_ids
        assert edge["causal"] is False
    assert any(edge["relation"] == "EDUCATION_SEQUENCE" for edge in ledger["event_relation_graph"]["edges"])
    assert any(edge["relation"] == "ORGANIZATION_PRODUCT_CONTEXT" for edge in ledger["event_relation_graph"]["edges"])


def test_every_confirmed_experience_record_is_reachable_from_a_timeline_anchor():
    timeline = json.loads((LIFE / "shen_xinmo_timeline_0_25.json").read_text(encoding="utf-8"))
    ledger = json.loads((LIFE / "shen_xinmo_experience_ledger.json").read_text(encoding="utf-8"))
    linked = {
        event_id
        for anchor in timeline["confirmed_anchors"]
        for event_id in anchor.get("experience_event_ids", [])
    }
    assert linked == {event["event_id"] for event in ledger["events"]}
    assert timeline["experience_anchor_integrity"]["record_count"] == len(linked) == 23
