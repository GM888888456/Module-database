import json
from pathlib import Path

from amo_data.life_history import (
    AgeBand,
    CoverageStatus,
    EventCategory,
    LifeStage,
    LifeTrack,
    required_precision,
)


ROOT = Path(__file__).parents[1]


def test_life_history_seed_contains_only_confirmed_core_facts():
    seed = json.loads((ROOT / "seed/life_history/shen_xinmo.json").read_text())
    subject = seed["subject"]

    assert subject["canonical_name"] == "沈心沫"
    assert subject["birth_date"]["value"] == "2001-05-20"
    assert subject["ethnicity"]["value"] == "土家族"
    assert subject["family_structure"]["only_child"] is True
    assert subject["languages"][0]["language"] == "日语"
    assert subject["languages"][0]["proficiency"] == "熟练"

    education = seed["education_sequence"]
    assert [item["institution"] for item in education] == [
        "梅子小学",
        "复兴中学",
        "铜仁一中",
        "御茶水女子大学",
    ]
    university = education[-1]
    assert university["major_direction"] == "信息科学/计算机方向"
    assert university["major_official_name"] is None
    assert seed["organization_and_product"]["organization"]["name"] == "智慧幻方科技集团"
    assert seed["organization_and_product"]["organization"]["title"] == "创始人、总裁"
    assert university["attendance_dates"] is None


def test_unknown_people_and_school_details_are_not_fabricated():
    seed = json.loads((ROOT / "seed/life_history/shen_xinmo.json").read_text())
    for school in seed["education_sequence"]:
        details = school["class_and_staff"]
        assert details["teachers"] == {"status": "UNKNOWN", "records": []}
        assert details["classmates"] == {"status": "UNKNOWN", "records": []}
        assert details["best_friends"] == {"status": "UNKNOWN", "records": []}


def test_precision_policy_matches_user_instructions_without_extrapolation():
    assert required_precision(LifeStage.PRE_PRIMARY) == "YEAR"
    assert required_precision(LifeStage.PRIMARY) == "TERM"
    assert required_precision(LifeStage.MIDDLE) == "TERM"
    assert required_precision(LifeStage.HIGH) == "TERM"
    assert required_precision(LifeStage.UNIVERSITY) == "MONTH"
    assert required_precision(LifeStage.POST_25) == "DAY"
    assert required_precision(LifeStage.EARLY_ADULT) is None


def test_enum_values_are_unique_and_stable():
    for enum_type in (AgeBand, CoverageStatus, EventCategory, LifeStage, LifeTrack):
        values = [item.value for item in enum_type]
        assert len(values) == len(set(values))


def test_coverage_ledger_has_all_age_band_track_cells_and_no_fabricated_events():
    ledger = json.loads((ROOT / "seed/life_history/shen_xinmo_coverage.json").read_text())
    assert len(ledger["cells"]) == 7 * 9
    confirmed = [cell for cell in ledger["cells"] if cell["status"] == "USER_CONFIRMED"]
    assert {(c["age_band"], c["life_track"]) for c in confirmed} == {("0_2", "FAMILY_HOME"), ("3_5", "FAMILY_HOME"), ("23_25", "RELATIONSHIPS"), ("23_25", "MAJOR_TURNING_POINTS")}
    assert all(cell["status"] == "UNKNOWN" for cell in ledger["cells"] if cell not in confirmed)
    assert all(cell["evidence_refs"] == [] for cell in ledger["cells"] if cell["status"] == "UNKNOWN")
    assert all(cell["evidence_refs"] == ["conversation:2026-12-05"] for cell in confirmed)
    assert len({(c["age_band"], c["life_track"]) for c in ledger["cells"]}) == 63


def test_migration_adds_auditable_coverage_and_life_history_indexes():
    sql = (ROOT / "migrations/012_life_history_structure.sql").read_text()
    for expected in (
        "CREATE TABLE life_history_coverage",
        "CREATE TABLE life_history_coverage_history",
        "trg_audit_life_history_coverage",
        "trg_immutable_life_history_coverage_history",
        "trg_prevent_life_history_coverage_delete",
        "idx_timeline_life_history",
        "idx_memory_life_history",
        "'USER_CONFIRMED'",
        "'NOT_APPLICABLE'",
    ):
        assert expected in sql


def test_api_schemas_enforce_stage_precision_and_age_order():
    import pytest
    from pydantic import ValidationError
    from uuid import uuid4

    from amo_data.schemas import MemoryCreateRequest, TimelineEventCreateRequest

    common = {
        "owner_entity_id": uuid4(),
        "title": "A school-term memory",
        "domain": "life_history",
        "precision": "TERM",
        "life_stage": "PRIMARY",
        "life_track": "EDUCATION",
        "event_category": "ACADEMIC_EXPERIENCE",
        "age_start_month": 72,
        "age_end_month": 83,
    }
    event = TimelineEventCreateRequest(**common)
    assert event.life_track == "EDUCATION"

    with pytest.raises(ValidationError):
        TimelineEventCreateRequest(**{**common, "precision": "YEAR"})

    with pytest.raises(ValidationError):
        TimelineEventCreateRequest(**{**common, "age_start_month": 90, "age_end_month": 80})

    memory = MemoryCreateRequest(
        owner_entity_id=uuid4(),
        memory_type="LIFE_EVENT",
        domain="life_history",
        content="A sourced recollection",
        event_precision="MONTH",
        life_stage="UNIVERSITY",
        life_track="EDUCATION",
        event_category="ACADEMIC_EXPERIENCE",
        age_start_month=216,
        age_end_month=217,
    )
    assert memory.life_stage == "UNIVERSITY"

    with pytest.raises(ValidationError):
        MemoryCreateRequest(
            owner_entity_id=uuid4(),
            memory_type="LIFE_EVENT",
            domain="life_history",
            content="Bad precision",
            event_precision="YEAR",
            life_stage="UNIVERSITY",
        )

    unknown_time = MemoryCreateRequest(
        owner_entity_id=uuid4(),
        memory_type="LIFE_EVENT",
        domain="life_history",
        content="Confirmed event, exact date not recalled",
        event_precision="UNKNOWN",
        life_stage="UNIVERSITY",
        age_start_month=216,
        age_end_month=263,
    )
    assert unknown_time.event_precision == "UNKNOWN"


def test_coverage_status_requires_provenance_or_reason():
    import pytest
    from pydantic import ValidationError
    from uuid import uuid4

    from amo_data.schemas import LifeHistoryCoverageUpsertRequest

    with pytest.raises(ValidationError):
        LifeHistoryCoverageUpsertRequest(
            owner_entity_id=uuid4(),
            age_band="18_22",
            life_track="EDUCATION",
            coverage_status="SOURCED",
        )

    with pytest.raises(ValidationError):
        LifeHistoryCoverageUpsertRequest(
            owner_entity_id=uuid4(),
            age_band="0_2",
            life_track="FAMILY_HOME",
            coverage_status="NOT_APPLICABLE",
        )

    accepted = LifeHistoryCoverageUpsertRequest(
        owner_entity_id=uuid4(),
        age_band="18_22",
        life_track="EDUCATION",
        coverage_status="SOURCED",
        evidence_refs=["conversation:2026-12-05"],
    )
    assert accepted.coverage_status == "SOURCED"


def test_childhood_friends_to_spouses_story_preserves_confirmed_separation_and_reunion():
    profile = json.loads((ROOT / "seed/life_history/shen_xinmo.json").read_text())
    story = json.loads((ROOT / "seed/life_history/shen_xinmo_relationship.json").read_text())

    assert profile["relationship"]["relationship_type"] == "CHILDHOOD_FRIENDS_TO_SPOUSES"
    assert profile["relationship"]["spouse"] == "墨辞烟"
    assert profile["relationship"]["life_path_divergence"]["user"] == "初中毕业后进入职业学校"
    assert profile["relationship"]["life_path_divergence"]["shen_xinmo"] == "初中毕业后继续升入铜仁一中读高中"
    assert story["milestones"][-1]["title"] == "25岁回国并与墨辞烟结婚"
    assert story["milestones"][-1]["time"]["age_start_month"] == 300
    assert story["milestones"][-1]["time"]["exact_date"] is None
    shared_reading = next(x for x in story["milestones"] if x["id"] == "REL-002")
    assert shared_reading["verification"] == "USER_CONFIRMED"
    assert "书名" in "、".join(shared_reading["unknowns"])


def test_interests_inventory_separates_confirmed_from_unknown():
    interests = json.loads((ROOT / "seed/life_history/shen_xinmo_interests.json").read_text())
    assert any(x["domain"] == "READING" and x["verification"] == "USER_CONFIRMED" for x in interests["confirmed"])
    assert any(x["domain"] == "LANGUAGES" and x["item"] == "日语熟练" for x in interests["confirmed"])
    assert all(x["status"] == "UNKNOWN" for x in interests["inventory"])
    assert "专业方向不自动等于兴趣爱好" in interests["rules"][1]
    assert len(interests["confirmed_experiences"]) == 5
    assert len(interests["experience_inventory"]) >= 10
    assert all(x["status"] == "UNKNOWN" for x in interests["experience_inventory"])


def test_wedding_memory_has_complete_chinese_ceremony_structure_without_fake_specifics():
    wedding = json.loads((ROOT / "seed/life_history/shen_xinmo_wedding.json").read_text())
    framework = wedding["ceremony_framework"]
    assert wedding["wedding_style"]["value"] == "完整中式婚礼"
    assert [x["name"] for x in framework["pre_wedding"]] == [
        "纳采", "问名", "纳吉", "纳征", "请期", "亲迎准备"
    ]
    assert any(x["name"] == "拜堂" and x["substeps"] == ["一拜天地", "二拜高堂", "夫妻对拜"] for x in framework["wedding_day"])
    assert any(x["name"] == "回门" for x in framework["after_wedding"])
    assert wedding["timeline_anchor"]["exact_date"] is None
    assert "婚礼具体日期与地点" in wedding["not_yet_confirmed"]
    assert framework["framework_status"] == "PROPOSED_STRUCTURE_PENDING_PERSONAL_DETAILS"


def test_zero_to_twenty_five_timeline_has_81_period_slots_and_729_unknown_track_cells():
    timeline = json.loads((ROOT / "seed/life_history/shen_xinmo_timeline_0_25.json").read_text())
    assert timeline["total_period_slots"] == 81
    assert len(timeline["slots"]) == 81
    assert sum(x["life_stage"] == "PRE_PRIMARY" for x in timeline["slots"]) == 6
    assert sum(x["life_stage"] == "PRIMARY" for x in timeline["slots"]) == 12
    assert sum(x["life_stage"] == "MIDDLE" for x in timeline["slots"]) == 6
    assert sum(x["life_stage"] == "HIGH" for x in timeline["slots"]) == 6
    assert sum(x["life_stage"] == "UNIVERSITY" for x in timeline["slots"]) == 48
    assert sum(x["life_stage"] == "EARLY_ADULT" for x in timeline["slots"]) == 3
    age_25 = next(x for x in timeline["slots"] if x["slot_id"] == "EARLY-ADULT-25")
    assert age_25["precision"] == "UNSPECIFIED"
    assert all(next(x for x in timeline["slots"] if x["slot_id"] == f"EARLY-ADULT-{age}")["precision"] == "UNSPECIFIED" for age in (23, 24))
    assert all(slot["status"] == "UNKNOWN" for slot in timeline["slots"])
    assert all(track["status"] == "UNKNOWN" for slot in timeline["slots"] for track in slot["tracks"])
    assert sum(len(slot["tracks"]) for slot in timeline["slots"]) == 729
