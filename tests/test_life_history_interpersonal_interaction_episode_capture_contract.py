import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC_PATH = ROOT / "seed/life_history/interpersonal_interaction_episode_capture.json"


def load_doc():
    return json.loads(DOC_PATH.read_text(encoding="utf-8"))


def test_interaction_model_has_twelve_distinct_categories():
    doc = load_doc()
    categories = [item["category"] for item in doc["episode_categories"]]
    assert len(categories) == 12
    assert len(categories) == len(set(categories))


def test_six_age_slots_have_seventy_two_unknown_capture_slots():
    doc = load_doc()
    slots = doc["capture_matrix"]["age_slots"]
    assert len(slots) == 6
    assert sum(len(slot["category_slots"]) for slot in slots) == 72
    assert all(item["status"] == "UNKNOWN" for slot in slots for item in slot["category_slots"])


def test_person_entities_are_reused_not_duplicated():
    contract = load_doc()["identity_and_relationship_resolution"]
    assert contract["reuse_existing_entity_ids"] is True
    assert contract["create_duplicate_person_entities"] is False
    assert "匿名参与者槽" in contract["unresolved_person_policy"]


def test_episode_records_distinguish_observation_and_subjective_accounts():
    fields = set(load_doc()["episode_contract"]["required_fields"])
    assert {"observable_actions", "subjective_accounts", "communication_evidence"} <= fields
    assert "is_direct_quote" in load_doc()["episode_contract"]["subjective_account_fields"]


def test_participant_roles_support_multi_person_events():
    roles = set(load_doc()["episode_contract"]["participant_roles"])
    assert {"SUBJECT", "INITIATOR", "RESPONDER", "CAREGIVER", "OBSERVER", "MEDIATOR"} <= roles


def test_event_acquisition_and_recording_times_are_separate():
    times = set(load_doc()["temporal_and_event_graph"]["required_times"])
    assert times == {"event_time", "acquired_time", "recorded_time"}


def test_parallel_nested_and_causal_relations_are_distinct():
    relations = set(load_doc()["temporal_and_event_graph"]["relation_types"])
    assert {"OVERLAPS", "DURING", "CAUSES", "CORRELATES_WITH"} <= relations


def test_relationship_change_requires_temporal_evidence():
    model = load_doc()["relationship_state_model"]
    assert "contact_frequency" in model["dimensions"]
    assert "emotional_closeness" in model["dimensions"]
    assert "两个有时间边界的可比较观察" in model["change_requires"]


def test_cross_domain_links_do_not_duplicate_canonical_facts():
    contract = load_doc()["cross_domain_link_contract"]
    assert len(contract["allowed_refs"]) == 6
    rules = " ".join(contract["rules"])
    assert "不复制并产生第二事实源" in rules


def test_evidence_provenance_and_unknowns_are_preserved():
    doc = load_doc()
    evidence = doc["evidence_contract"]
    assert {"SUBJECT", "PROJECT"} == set(evidence["knowledge_holder"])
    assert {"FRIEND_TOLD", "FAMILY_TOLD", "WEB_SEARCH"} <= set(evidence["acquisition_channels"])
    state = doc["current_verified_state"]
    assert state["confirmed_episodes"] == 0
    assert state["all_capture_slots_default"] == "UNKNOWN"
