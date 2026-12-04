"""Canonical life-history enums and user-defined timeline precision policy.

This module defines classification vocabulary only. It never generates events,
dates, classmates, teachers, relatives, or other biographical facts.
"""
from enum import StrEnum


class LifeStage(StrEnum):
    PRE_PRIMARY = "PRE_PRIMARY"
    PRIMARY = "PRIMARY"
    MIDDLE = "MIDDLE"
    HIGH = "HIGH"
    UNIVERSITY = "UNIVERSITY"
    EARLY_ADULT = "EARLY_ADULT"
    POST_25 = "POST_25"
    UNKNOWN = "UNKNOWN"


class LifeTrack(StrEnum):
    FAMILY_HOME = "FAMILY_HOME"
    EDUCATION = "EDUCATION"
    FRIENDS_SOCIAL = "FRIENDS_SOCIAL"
    INTERESTS_SKILLS = "INTERESTS_SKILLS"
    WORK_INDEPENDENCE = "WORK_INDEPENDENCE"
    RELATIONSHIPS = "RELATIONSHIPS"
    DAILY_LIFE = "DAILY_LIFE"
    HEALTH_DEVELOPMENT = "HEALTH_DEVELOPMENT"
    MAJOR_TURNING_POINTS = "MAJOR_TURNING_POINTS"


class EventCategory(StrEnum):
    IDENTITY = "IDENTITY"
    EDUCATION_TRANSITION = "EDUCATION_TRANSITION"
    ACADEMIC_EXPERIENCE = "ACADEMIC_EXPERIENCE"
    FRIENDSHIP = "FRIENDSHIP"
    FAMILY = "FAMILY"
    INTEREST = "INTEREST"
    SKILL = "SKILL"
    WORK = "WORK"
    RELATIONSHIP = "RELATIONSHIP"
    HEALTH = "HEALTH"
    MILESTONE = "MILESTONE"
    DAILY_LIFE = "DAILY_LIFE"
    OTHER = "OTHER"


class AgeBand(StrEnum):
    AGE_0_2 = "0_2"
    AGE_3_5 = "3_5"
    AGE_6_11 = "6_11"
    AGE_12_14 = "12_14"
    AGE_15_17 = "15_17"
    AGE_18_22 = "18_22"
    AGE_23_25 = "23_25"


class CoverageStatus(StrEnum):
    UNKNOWN = "UNKNOWN"
    NOT_APPLICABLE = "NOT_APPLICABLE"
    PARTIAL = "PARTIAL"
    SOURCED = "SOURCED"
    USER_CONFIRMED = "USER_CONFIRMED"


# Exact granularity rules supplied by the user. Ages 23–25 are intentionally
# left unspecified; "after 25" is a separate stage and must not be backdated.
TIMELINE_PRECISION_BY_STAGE = {
    LifeStage.PRE_PRIMARY: "YEAR",
    LifeStage.PRIMARY: "TERM",
    LifeStage.MIDDLE: "TERM",
    LifeStage.HIGH: "TERM",
    LifeStage.UNIVERSITY: "MONTH",
    LifeStage.POST_25: "DAY",
}


def required_precision(stage: LifeStage) -> str | None:
    """Return the user's required precision, or None when not specified."""
    return TIMELINE_PRECISION_BY_STAGE.get(stage)
