import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC_PATH = ROOT / "seed/life_history/personality_psychological_growth_capture.json"


def load_doc():
    return json.loads(DOC_PATH.read_text(encoding="utf-8"))


def test_psychological_growth_has_twelve_distinct_domains():
    doc = load_doc()
    domains = [item["domain"] for item in doc["domain_catalog"]]
    assert len(domains) == 12
    assert len(domains) == len(set(domains))


def test_six_age_year_slots_cover_pre_primary_window():
    doc = load_doc()
    slots = doc["age_slots"]
    assert len(slots) == 6
    assert slots[0]["start"] == "2001-05-20"
    assert slots[-1]["end"] == "2007-05-19"
    assert [slot["age_year"] for slot in slots] == list(range(6))


def test_every_age_domain_cell_starts_unknown():
    doc = load_doc()
    cells = [cell for slot in doc["age_slots"] for cell in slot["capture_cells"]]
    assert len(cells) == 72
    assert all(cell["status"] == "UNKNOWN" for cell in cells)
    assert all(not cell["candidate_records"] for cell in cells)


def test_status_vocabulary_preserves_unknown_and_disputes():
    states = set(load_doc()["state_vocabulary"])
    assert {"UNKNOWN", "NOT_OBSERVED", "CANDIDATE", "CONFIRMED",
            "DISPUTED", "ABSENT_CONFIRMED", "NOT_APPLICABLE"} <= states


def test_event_acquisition_and_recording_times_are_separate():
    temporal = load_doc()["temporal_model"]
    assert set(temporal["required_time_fields"]) == {
        "event_time", "acquired_time", "recorded_time"
    }


def test_evidence_distinguishes_subject_and_project_knowledge():
    evidence = load_doc()["evidence_contract"]
    assert set(evidence["knowledge_holder"]) == {"SUBJECT", "PROJECT"}
    assert "FRIEND_TOLD" in evidence["acquisition_channels"]
    assert "FAMILY_TOLD" in evidence["acquisition_channels"]
    assert "WEB_SEARCH" in evidence["acquisition_channels"]
    assert "original_witness" in evidence["required_fields"]


def test_psychological_traits_are_contextual_and_time_bounded():
    doc = load_doc()
    fields = set(doc["observation_model"]["required_record_fields"])
    assert {"context", "valid_from", "valid_to", "alternative_explanations"} <= fields
    rules = " ".join(doc["observation_model"]["rules"])
    assert "永久不变标签" in rules
    assert "跨时间或重复证据" in rules


def test_no_diagnosis_or_normative_age_labeling():
    rules = " ".join(load_doc()["observation_model"]["rules"])
    assert "不作精神科或心理诊断" in rules
    assert "不以年龄常模直接判断正常/异常" in rules


def test_temporal_association_does_not_imply_causation():
    graph = load_doc()["event_graph"]
    assert graph["causal_edges_separate_from_temporal_edges"] is True
    assert "mechanism" in graph["required_causal_fields"]
    assert "alternative_explanations" in graph["required_causal_fields"]


def test_cross_references_and_zero_confirmed_records():
    doc = load_doc()
    refs = doc["scope"]
    assert refs["age_period_ref"].endswith("stages/pre_primary.json")
    assert refs["developmental_growth_ref"].endswith("developmental_growth_timeline_capture.json")
    assert refs["daily_life_ref"].endswith("daily_life_timeline_capture.json")
    state = doc["current_verified_state"]
    assert state["confirmed_records"] == 0
    assert state["personal_psychological_profile"] == "NOT_ESTABLISHED"
