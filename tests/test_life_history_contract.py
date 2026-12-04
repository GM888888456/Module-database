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

    education = seed["education_sequence"]
    assert [item["institution"] for item in education] == [
        "梅子小学",
        "复兴中学",
        "铜仁一中",
        "御茶水女子大学",
    ]
    university = education[-1]
    assert university["major_direction"] == "计算机与信息科学相关专业"
    assert university["major_official_name"] is None
    assert university["attendance_dates"] is None


def test_unknown_people_and_school_details_are_not_fabricated():
    seed = json.loads((ROOT / "seed/life_history/shen_xinmo.json").read_text())
    for school in seed["education_sequence"]:
        details = school["class_and_staff"]
        assert details["teachers"] == []
        assert details["classmates"] == []
        assert details["best_friends"] == []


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
