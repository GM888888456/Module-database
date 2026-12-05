from datetime import date, datetime
from uuid import UUID
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from amo_data.life_history import LifeStage, required_precision


def _require_aware_timestamps(*values: datetime | None) -> None:
    for value in values:
        if value is not None and value.utcoffset() is None:
            raise ValueError("timestamps must include a timezone offset")


class ContextRetrieveRequest(BaseModel):
    query: str = Field(min_length=1, max_length=4000)
    domains: list[str] = Field(default_factory=list, max_length=30)
    entity_ids: list[UUID] = Field(default_factory=list, max_length=50)
    scope_type: Literal["PRIVATE", "GROUP"] = "PRIVATE"
    scope_entity_id: UUID | None = None
    visibility: list[Literal["PRIVATE", "RELATIONSHIP", "GROUP", "PUBLIC"]] = Field(
        default_factory=list, max_length=4
    )
    time_from: datetime | None = None
    time_to: datetime | None = None
    limit: int = Field(default=12, ge=1, le=50)
    include_proposed: bool = False
    life_stages: list[Literal["PRE_PRIMARY", "PRIMARY", "MIDDLE", "HIGH", "UNIVERSITY", "EARLY_ADULT", "POST_25", "UNKNOWN"]] = Field(default_factory=list, max_length=8)
    life_tracks: list[Literal["FAMILY_HOME", "EDUCATION", "FRIENDS_SOCIAL", "INTERESTS_SKILLS", "WORK_INDEPENDENCE", "RELATIONSHIPS", "DAILY_LIFE", "HEALTH_DEVELOPMENT", "MAJOR_TURNING_POINTS"]] = Field(default_factory=list, max_length=9)
    event_categories: list[Literal["IDENTITY", "EDUCATION_TRANSITION", "ACADEMIC_EXPERIENCE", "FRIENDSHIP", "FAMILY", "INTEREST", "SKILL", "WORK", "RELATIONSHIP", "HEALTH", "MILESTONE", "DAILY_LIFE", "OTHER"]] = Field(default_factory=list, max_length=13)
    age_month_from: int | None = Field(default=None, ge=0)
    age_month_to: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def validate_time_range(self):
        _require_aware_timestamps(self.time_from, self.time_to)
        if self.time_from and self.time_to and self.time_to < self.time_from:
            raise ValueError("time_to must be greater than or equal to time_from")
        if self.age_month_from is not None and self.age_month_to is not None and self.age_month_to < self.age_month_from:
            raise ValueError("age_month_to must be greater than or equal to age_month_from")
        return self

    @model_validator(mode="after")
    def validate_retrieval_scope(self):
        if self.scope_type == "GROUP" and self.scope_entity_id is None:
            raise ValueError("GROUP retrieval requires scope_entity_id")
        if self.scope_type == "PRIVATE" and self.scope_entity_id is not None:
            raise ValueError("scope_entity_id is only valid for GROUP retrieval")
        return self


class EvidenceItem(BaseModel):
    id: str
    source_type: str
    source_id: str
    domain: str
    title: str
    body: str
    partition: str
    visibility: str
    verification: str
    mutability: str
    source_ref: str | None
    confidence: float | None
    valid_from: datetime | None
    valid_to: datetime | None
    recorded_at: datetime
    updated_at: datetime
    life_stage: str = "UNKNOWN"
    life_track: str = "MAJOR_TURNING_POINTS"
    event_category: str = "OTHER"
    age_start_month: int | None = None
    age_end_month: int | None = None


class ContextRetrieveResponse(BaseModel):
    items: list[EvidenceItem]
    count: int
    request_id: str
    retrieval_mode: str = "postgres_full_text"


class MemoryCreateRequest(BaseModel):
    owner_entity_id: UUID
    memory_type: str = Field(min_length=1, max_length=60)
    domain: str = Field(min_length=1, max_length=60)
    title: str = Field(default="", max_length=300)
    summary: str = Field(default="", max_length=2000)
    content: str = Field(min_length=1, max_length=30000)
    event_precision: Literal["YEAR", "TERM", "MONTH", "DAY", "DATETIME", "RANGE", "UNKNOWN"]
    event_start: datetime | None = None
    event_end: datetime | None = None
    clarity: Literal["VAGUE", "PARTIAL", "CLEAR", "PRECISE", "UNKNOWN"] = "UNKNOWN"
    importance: int = Field(default=50, ge=0, le=100)
    emotional_context: dict[str, Any] = Field(default_factory=dict)
    participants: list[UUID] = Field(default_factory=list, max_length=100)
    visibility: Literal["PRIVATE", "RELATIONSHIP", "GROUP", "PUBLIC"] = "PRIVATE"
    verification: Literal["PROPOSED", "UNCONFIRMED", "OBSERVED", "INFERRED"] = "UNCONFIRMED"
    confidence: float | None = Field(default=None, ge=0, le=1)
    source_ref: str | None = Field(default=None, max_length=500)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=200)
    life_stage: Literal["PRE_PRIMARY", "PRIMARY", "MIDDLE", "HIGH", "UNIVERSITY", "EARLY_ADULT", "POST_25", "UNKNOWN"] = "UNKNOWN"
    life_track: Literal["FAMILY_HOME", "EDUCATION", "FRIENDS_SOCIAL", "INTERESTS_SKILLS", "WORK_INDEPENDENCE", "RELATIONSHIPS", "DAILY_LIFE", "HEALTH_DEVELOPMENT", "MAJOR_TURNING_POINTS"] = "MAJOR_TURNING_POINTS"
    event_category: Literal["IDENTITY", "EDUCATION_TRANSITION", "ACADEMIC_EXPERIENCE", "FRIENDSHIP", "FAMILY", "INTEREST", "SKILL", "WORK", "RELATIONSHIP", "HEALTH", "MILESTONE", "DAILY_LIFE", "OTHER"] = "OTHER"
    age_start_month: int | None = Field(default=None, ge=0)
    age_end_month: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def validate_event_range(self):
        _require_aware_timestamps(self.event_start, self.event_end)
        if self.event_start and self.event_end and self.event_end < self.event_start:
            raise ValueError("event_end must be greater than or equal to event_start")
        if self.age_start_month is not None and self.age_end_month is not None and self.age_end_month < self.age_start_month:
            raise ValueError("age_end_month must be greater than or equal to age_start_month")
        if self.event_precision == "UNKNOWN" and (self.event_start or self.event_end):
            raise ValueError("UNKNOWN event precision cannot include exact timestamps")
        if self.event_precision in {"DAY", "DATETIME"} and self.event_start is None:
            raise ValueError("DAY and DATETIME memory precision require an exact event_start")
        expected = {
            "PRE_PRIMARY": "YEAR",
            "PRIMARY": "TERM",
            "MIDDLE": "TERM",
            "HIGH": "TERM",
            "UNIVERSITY": "MONTH",
            "POST_25": "DAY",
        }.get(self.life_stage)
        if expected and self.event_precision not in {expected, "UNKNOWN"}:
            raise ValueError(f"{self.life_stage} capture precision should be {expected} or UNKNOWN")
        return self


class MemoryFoundationPromotionRequest(BaseModel):
    owner_entity_id: UUID
    slot_id: str = Field(min_length=1, max_length=40)
    life_track: Literal["FAMILY_HOME", "EDUCATION", "FRIENDS_SOCIAL", "INTERESTS_SKILLS", "WORK_INDEPENDENCE", "RELATIONSHIPS", "DAILY_LIFE", "HEALTH_DEVELOPMENT", "MAJOR_TURNING_POINTS"]
    source_ref: str = Field(min_length=1, max_length=500)
    idempotency_key: str = Field(min_length=1, max_length=200)
    review_note: str = Field(min_length=1, max_length=2000)
    event_start: datetime | None = None
    event_end: datetime | None = None
    age_start_month: int | None = Field(default=None, ge=0)
    age_end_month: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def validate_promotion_anchor(self):
        _require_aware_timestamps(self.event_start, self.event_end)
        if self.event_start and self.event_end and self.event_end < self.event_start:
            raise ValueError("event_end must be greater than or equal to event_start")
        if self.age_start_month is not None and self.age_end_month is not None and self.age_end_month < self.age_start_month:
            raise ValueError("age_end_month must be greater than or equal to age_start_month")
        return self


class FactCreateRequest(BaseModel):
    subject_id: UUID
    predicate: str = Field(min_length=1, max_length=100)
    object_value: Any
    domain: str = Field(min_length=1, max_length=60)
    visibility: Literal["PRIVATE", "RELATIONSHIP", "GROUP", "PUBLIC"] = "PRIVATE"
    verification: Literal["PROPOSED", "UNCONFIRMED", "OBSERVED", "INFERRED"] = "UNCONFIRMED"
    confidence: float | None = Field(default=None, ge=0, le=1)
    source_ref: str | None = Field(default=None, max_length=500)
    valid_from: datetime | None = None
    valid_to: datetime | None = None

    @model_validator(mode="after")
    def validate_fact_range(self):
        _require_aware_timestamps(self.valid_from, self.valid_to)
        if self.valid_from and self.valid_to and self.valid_to < self.valid_from:
            raise ValueError("valid_to must be greater than or equal to valid_from")
        return self


class CreatedRecordResponse(BaseModel):
    id: UUID
    verification: str
    partition: str
    created_at: datetime


class EntityCreateRequest(BaseModel):
    entity_type: str = Field(min_length=1, max_length=60)
    canonical_name: str = Field(min_length=1, max_length=300)
    aliases: list[str] = Field(default_factory=list, max_length=100)
    attributes: dict[str, Any] = Field(default_factory=dict)
    domain: str = Field(default="entity", max_length=60)
    visibility: Literal["PRIVATE", "RELATIONSHIP", "GROUP", "PUBLIC"] = "PRIVATE"
    verification: Literal["PROPOSED", "UNCONFIRMED", "OBSERVED", "INFERRED"] = "UNCONFIRMED"
    confidence: float | None = Field(default=None, ge=0, le=1)
    source_ref: str | None = Field(default=None, max_length=500)


class RelationshipCreateRequest(BaseModel):
    from_entity_id: UUID
    to_entity_id: UUID
    relation_type: str = Field(min_length=1, max_length=80)
    directionality: Literal["DIRECTED", "SYMMETRIC"] = "DIRECTED"
    status: Literal["ACTIVE", "PENDING"] = "PENDING"
    visibility: Literal["PRIVATE", "RELATIONSHIP", "GROUP", "PUBLIC"] = "PRIVATE"
    verification: Literal["PROPOSED", "UNCONFIRMED", "OBSERVED", "INFERRED"] = "UNCONFIRMED"
    attributes: dict[str, Any] = Field(default_factory=dict)
    source_ref: str | None = Field(default=None, max_length=500)
    valid_from: datetime | None = None
    valid_to: datetime | None = None

    @model_validator(mode="after")
    def validate_relationship(self):
        _require_aware_timestamps(self.valid_from, self.valid_to)
        if self.from_entity_id == self.to_entity_id:
            raise ValueError("relationship endpoints must be different")
        if self.valid_from and self.valid_to and self.valid_to < self.valid_from:
            raise ValueError("valid_to must be greater than or equal to valid_from")
        return self


class TimelineEventCreateRequest(BaseModel):
    owner_entity_id: UUID
    title: str = Field(min_length=1, max_length=300)
    narrative: str = Field(default="", max_length=30000)
    domain: str = Field(min_length=1, max_length=60)
    precision: Literal["YEAR", "TERM", "MONTH", "DAY", "DATETIME", "RANGE", "UNKNOWN"]
    start_at: datetime | None = None
    end_at: datetime | None = None
    calendar_date: date | None = None
    calendar_link_role: Literal["OCCURRED_ON", "STARTED_ON", "ENDED_ON", "DURING", "ANNIVERSARY_OF", "OBSERVED_ON"] = "OCCURRED_ON"
    time_label: str | None = Field(default=None, max_length=120)
    clarity: Literal["VAGUE", "PARTIAL", "CLEAR", "PRECISE", "UNKNOWN"] = "UNKNOWN"
    participants: list[UUID] = Field(default_factory=list, max_length=100)
    details: dict[str, Any] = Field(default_factory=dict)
    visibility: Literal["PRIVATE", "RELATIONSHIP", "GROUP", "PUBLIC"] = "PRIVATE"
    verification: Literal["PROPOSED", "UNCONFIRMED", "OBSERVED", "INFERRED"] = "UNCONFIRMED"
    confidence: float | None = Field(default=None, ge=0, le=1)
    source_ref: str | None = Field(default=None, max_length=500)
    life_stage: Literal["PRE_PRIMARY", "PRIMARY", "MIDDLE", "HIGH", "UNIVERSITY", "EARLY_ADULT", "POST_25", "UNKNOWN"] = "UNKNOWN"
    life_track: Literal["FAMILY_HOME", "EDUCATION", "FRIENDS_SOCIAL", "INTERESTS_SKILLS", "WORK_INDEPENDENCE", "RELATIONSHIPS", "DAILY_LIFE", "HEALTH_DEVELOPMENT", "MAJOR_TURNING_POINTS"] = "MAJOR_TURNING_POINTS"
    event_category: Literal["IDENTITY", "EDUCATION_TRANSITION", "ACADEMIC_EXPERIENCE", "FRIENDSHIP", "FAMILY", "INTEREST", "SKILL", "WORK", "RELATIONSHIP", "HEALTH", "MILESTONE", "DAILY_LIFE", "OTHER"] = "OTHER"
    age_start_month: int | None = Field(default=None, ge=0)
    age_end_month: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def validate_timeline_range(self):
        _require_aware_timestamps(self.start_at, self.end_at)
        if self.start_at and self.end_at and self.end_at < self.start_at:
            raise ValueError("end_at must be greater than or equal to start_at")
        if self.age_start_month is not None and self.age_end_month is not None and self.age_end_month < self.age_start_month:
            raise ValueError("age_end_month must be greater than or equal to age_start_month")
        if self.precision == "UNKNOWN" and (self.start_at or self.end_at):
            raise ValueError("UNKNOWN timeline precision cannot include exact timestamps")
        if self.calendar_date is not None and self.precision not in {"DAY", "DATETIME"}:
            raise ValueError("calendar_date requires DAY or DATETIME precision")
        if self.precision in {"DAY", "DATETIME"} and self.start_at is None:
            raise ValueError("DAY and DATETIME timeline precision require an exact start_at")
        expected = {
            "PRE_PRIMARY": "YEAR",
            "PRIMARY": "TERM",
            "MIDDLE": "TERM",
            "HIGH": "TERM",
            "UNIVERSITY": "MONTH",
            "POST_25": "DAY",
        }.get(self.life_stage)
        if expected and self.precision not in {expected, "UNKNOWN"}:
            raise ValueError(f"{self.life_stage} capture precision should be {expected} or UNKNOWN")
        return self


class ScheduleCreateRequest(BaseModel):
    owner_entity_id: UUID | None = None
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=2000)
    timezone: str = Field(min_length=1, max_length=64)
    recurrence: dict[str, Any]
    effective_from: datetime | None = None
    effective_to: datetime | None = None
    priority: int = Field(default=50, ge=0, le=100)
    exceptions: list[str] = Field(default_factory=list, max_length=500)
    payload: dict[str, Any] = Field(default_factory=dict)
    visibility: Literal["PRIVATE", "RELATIONSHIP", "GROUP", "PUBLIC"] = "PRIVATE"
    verification: Literal["PROPOSED", "UNCONFIRMED", "OBSERVED", "INFERRED"] = "OBSERVED"
    source_ref: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def validate_schedule(self):
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        try:
            ZoneInfo(self.timezone)
        except ZoneInfoNotFoundError as error:
            raise ValueError("timezone must be a valid IANA timezone") from error
        _require_aware_timestamps(self.effective_from, self.effective_to)
        if self.effective_from and self.effective_to and self.effective_to < self.effective_from:
            raise ValueError("effective_to must be greater than or equal to effective_from")
        if self.recurrence.get("kind") not in {"once", "rrule"}:
            raise ValueError("recurrence.kind must be once or rrule")
        if self.recurrence.get("misfire_policy", "SKIP") not in {"SKIP", "CATCH_UP"}:
            raise ValueError("misfire_policy must be SKIP or CATCH_UP")
        return self


class ScheduleUpdateRequest(BaseModel):
    enabled: bool | None = None
    recurrence: dict[str, Any] | None = None
    exceptions: list[str] | None = Field(default=None, max_length=500)
    priority: int | None = Field(default=None, ge=0, le=100)
    payload: dict[str, Any] | None = None


class JobEnqueueRequest(BaseModel):
    job_type: str = Field(pattern=r"^[A-Z][A-Z0-9_]{1,79}$")
    payload: dict[str, Any]
    idempotency_key: str | None = Field(default=None, max_length=200)
    priority: int = Field(default=50, ge=0, le=100)
    max_attempts: int = Field(default=5, ge=1, le=20)
    available_at: datetime | None = None

class JobCreatedResponse(BaseModel):
    id: UUID
    status: str


class ClaimedJobResponse(BaseModel):
    id: UUID
    job_type: str
    payload: dict[str, Any]
    attempts: int
    max_attempts: int
    lease_owner: str
    lease_seconds: int


class JobLeaseRequest(BaseModel):
    lease_owner: str = Field(min_length=8, max_length=200)


class JobCompleteRequest(JobLeaseRequest):
    result_ref: str | None = Field(default=None, max_length=1000)


class JobFailureRequest(JobLeaseRequest):
    error_code: str = Field(min_length=1, max_length=80)
    error_summary: str = Field(min_length=1, max_length=2000)
    permanent: bool = False


    @model_validator(mode="after")
    def validate_available_at(self):
        _require_aware_timestamps(self.available_at)
        return self


class RecordVerificationRequest(BaseModel):
    new_status: Literal[
        "CONFIRMED_BY_USER",
        "CONFIRMED_BY_ADMIN",
        "DISPUTED",
        "REJECTED",
    ]
    reason: str = Field(default="", max_length=2000)
    source_ref: str = Field(min_length=1, max_length=500)


class RecordVerificationResponse(BaseModel):
    event_id: UUID
    source_type: str
    source_id: UUID
    previous_status: str
    new_status: str
    occurred_at: datetime


class LifeHistoryCoverageInitializeRequest(BaseModel):
    owner_entity_id: UUID


class LifeHistoryCoverageUpsertRequest(BaseModel):
    owner_entity_id: UUID
    age_band: Literal["0_2", "3_5", "6_11", "12_14", "15_17", "18_22", "23_25"]
    life_track: Literal["FAMILY_HOME", "EDUCATION", "FRIENDS_SOCIAL", "INTERESTS_SKILLS", "WORK_INDEPENDENCE", "RELATIONSHIPS", "DAILY_LIFE", "HEALTH_DEVELOPMENT", "MAJOR_TURNING_POINTS"]
    coverage_status: Literal["UNKNOWN", "NOT_APPLICABLE", "PARTIAL", "SOURCED", "USER_CONFIRMED"] = "UNKNOWN"
    evidence_refs: list[str] = Field(default_factory=list, max_length=50)
    review_note: str = Field(default="", max_length=2000)

    @model_validator(mode="after")
    def validate_coverage_evidence(self):
        if self.coverage_status in {"SOURCED", "USER_CONFIRMED"} and not self.evidence_refs:
            raise ValueError("SOURCED and USER_CONFIRMED coverage require evidence_refs")
        if self.coverage_status == "NOT_APPLICABLE" and not self.review_note.strip():
            raise ValueError("NOT_APPLICABLE coverage requires a reason in review_note")
        return self


class LifeHistoryPeriodCoverageUpsertRequest(BaseModel):
    owner_entity_id: UUID
    slot_id: str = Field(min_length=1, max_length=40)
    life_track: Literal["FAMILY_HOME", "EDUCATION", "FRIENDS_SOCIAL", "INTERESTS_SKILLS", "WORK_INDEPENDENCE", "RELATIONSHIPS", "DAILY_LIFE", "HEALTH_DEVELOPMENT", "MAJOR_TURNING_POINTS"]
    coverage_status: Literal["UNKNOWN", "NOT_APPLICABLE", "PARTIAL", "SOURCED", "USER_CONFIRMED"] = "UNKNOWN"
    evidence_refs: list[str] = Field(default_factory=list, max_length=50)
    event_ids: list[UUID] = Field(default_factory=list, max_length=50)
    review_note: str = Field(default="", max_length=2000)

    @model_validator(mode="after")
    def validate_period_coverage_evidence(self):
        if self.coverage_status in {"SOURCED", "USER_CONFIRMED"} and not self.evidence_refs:
            raise ValueError("SOURCED and USER_CONFIRMED period coverage require evidence_refs")
        if self.coverage_status == "NOT_APPLICABLE" and not self.review_note.strip():
            raise ValueError("NOT_APPLICABLE period coverage requires a reason in review_note")
        if len(set(self.event_ids)) != len(self.event_ids):
            raise ValueError("event_ids must be unique")
        return self


class LifeHistoryCoverageItem(BaseModel):
    id: UUID
    owner_entity_id: UUID
    age_band: str
    life_track: str
    coverage_status: str
    evidence_refs: list[str]
    review_note: str
    updated_at: datetime


class LifeHistoryCoverageResponse(BaseModel):
    items: list[LifeHistoryCoverageItem]
    count: int
