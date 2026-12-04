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
    assert university["major_direction"] == "计算机相关专业"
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
    assert all(cell["status"] == "UNKNOWN" for cell in ledger["cells"])
    assert all(cell["evidence_refs"] == [] for cell in ledger["cells"])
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
