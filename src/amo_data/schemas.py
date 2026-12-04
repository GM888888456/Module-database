from datetime import datetime
from uuid import UUID
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from amo_data.enums import RealityMode


def _require_aware_timestamps(*values: datetime | None) -> None:
    for value in values:
        if value is not None and value.utcoffset() is None:
            raise ValueError("timestamps must include a timezone offset")


class ContextRetrieveRequest(BaseModel):
    query: str = Field(min_length=1, max_length=4000)
    domains: list[str] = Field(default_factory=list, max_length=30)
    entity_ids: list[UUID] = Field(default_factory=list, max_length=50)
    product_key: str | None = Field(default=None, min_length=1, max_length=100)
    time_from: datetime | None = None
    time_to: datetime | None = None
    limit: int = Field(default=12, ge=1, le=50)
    include_proposed: bool = False

    @model_validator(mode="after")
    def validate_time_range(self):
        _require_aware_timestamps(self.time_from, self.time_to)
        if self.time_from and self.time_to and self.time_to < self.time_from:
            raise ValueError("time_to must be greater than or equal to time_from")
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
    source_date: datetime | None = None
    freshness: str = "NEEDS_REVIEW"
    reality_mode: str = "USER_ASSERTED"
    product_key: str | None = None
    tags: list[str] = Field(default_factory=list)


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
    event_precision: Literal["YEAR", "TERM", "MONTH", "DAY", "DATETIME", "RANGE"]
    event_start: datetime | None = None
    event_end: datetime | None = None
    clarity: Literal["VAGUE", "PARTIAL", "CLEAR", "PRECISE", "UNKNOWN"] = "UNKNOWN"
    importance: int = Field(default=50, ge=0, le=100)
    emotional_context: dict[str, Any] = Field(default_factory=dict)
    participants: list[UUID] = Field(default_factory=list, max_length=100)
    visibility: Literal["PRIVATE", "RELATIONSHIP", "GROUP", "PUBLIC"] = "PRIVATE"
    verification: Literal["PROPOSED", "UNCONFIRMED", "OBSERVED", "INFERRED"] = "UNCONFIRMED"
    reality_mode: RealityMode = RealityMode.USER_ASSERTED
    confidence: float | None = Field(default=None, ge=0, le=1)
    source_ref: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def validate_event_range(self):
        _require_aware_timestamps(self.event_start, self.event_end)
        if self.event_start and self.event_end and self.event_end < self.event_start:
            raise ValueError("event_end must be greater than or equal to event_start")
        return self


class FactCreateRequest(BaseModel):
    subject_id: UUID
    predicate: str = Field(min_length=1, max_length=100)
    object_value: Any
    domain: str = Field(min_length=1, max_length=60)
    visibility: Literal["PRIVATE", "RELATIONSHIP", "GROUP", "PUBLIC"] = "PRIVATE"
    verification: Literal["PROPOSED", "UNCONFIRMED", "OBSERVED", "INFERRED"] = "UNCONFIRMED"
    reality_mode: RealityMode = RealityMode.USER_ASSERTED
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
    reality_mode: RealityMode = RealityMode.USER_ASSERTED
    confidence: float | None = Field(default=None, ge=0, le=1)
    source_ref: str | None = Field(default=None, max_length=500)


class RelationshipCreateRequest(BaseModel):
    from_entity_id: UUID
    to_entity_id: UUID
    relation_type: str = Field(min_length=1, max_length=80)
    # Relationship edges are domain-labelled so patient/clinical and financial
    # relationships inherit the same restricted retrieval policy as their records.
    domain: str = Field(default="relationship", min_length=1, max_length=60)
    directionality: Literal["DIRECTED", "SYMMETRIC"] = "DIRECTED"
    status: Literal["ACTIVE", "PENDING"] = "PENDING"
    visibility: Literal["PRIVATE", "RELATIONSHIP", "GROUP", "PUBLIC"] = "PRIVATE"
    verification: Literal["PROPOSED", "UNCONFIRMED", "OBSERVED", "INFERRED"] = "UNCONFIRMED"
    reality_mode: RealityMode = RealityMode.USER_ASSERTED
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
    precision: Literal["YEAR", "TERM", "MONTH", "DAY", "DATETIME", "RANGE"]
    start_at: datetime | None = None
    end_at: datetime | None = None
    time_label: str | None = Field(default=None, max_length=120)
    clarity: Literal["VAGUE", "PARTIAL", "CLEAR", "PRECISE", "UNKNOWN"] = "UNKNOWN"
    participants: list[UUID] = Field(default_factory=list, max_length=100)
    details: dict[str, Any] = Field(default_factory=dict)
    visibility: Literal["PRIVATE", "RELATIONSHIP", "GROUP", "PUBLIC"] = "PRIVATE"
    verification: Literal["PROPOSED", "UNCONFIRMED", "OBSERVED", "INFERRED"] = "UNCONFIRMED"
    reality_mode: RealityMode = RealityMode.USER_ASSERTED
    confidence: float | None = Field(default=None, ge=0, le=1)
    source_ref: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def validate_timeline_range(self):
        _require_aware_timestamps(self.start_at, self.end_at)
        if self.start_at and self.end_at and self.end_at < self.start_at:
            raise ValueError("end_at must be greater than or equal to start_at")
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

class ProfileRetrieveRequest(BaseModel):
    entity_id: UUID
    include_identity: bool = True
    include_traits: bool = True
    include_style_examples: bool = True
    include_proposed: bool = False
    trait_limit: int = Field(default=64, ge=1, le=200)
    style_limit: int = Field(default=12, ge=1, le=50)


class ProfileIdentity(BaseModel):
    id: UUID
    entity_type: str
    canonical_name: str
    aliases: list[str]
    attributes: dict[str, Any]
    partition: str
    visibility: str
    verification: str
    reality_mode: RealityMode
    recorded_at: datetime


class ProfileTrait(BaseModel):
    id: UUID
    trait_domain: str
    trait_key: str
    trait_value: Any
    expression_rules: dict[str, Any]
    context_conditions: dict[str, Any]
    mutability: str
    partition: str
    visibility: str
    verification: str
    reality_mode: RealityMode
    source_ref: str | None
    revision: int
    recorded_at: datetime


class ProfileStyleExample(BaseModel):
    id: UUID
    situation: str
    intent: str | None
    emotional_state: str | None
    example_text: str
    style_tags: list[str]
    avoid_patterns: list[str]
    quality_score: float | None
    partition: str
    visibility: str
    verification: str
    reality_mode: RealityMode
    source_ref: str | None
    recorded_at: datetime


class ProfileRetrieveResponse(BaseModel):
    entity_id: UUID
    identity: ProfileIdentity | None = None
    traits: list[ProfileTrait] = Field(default_factory=list)
    style_examples: list[ProfileStyleExample] = Field(default_factory=list)
    request_id: str

class PersonalityTraitCreateRequest(BaseModel):
    owner_entity_id: UUID
    trait_domain: str = Field(min_length=1, max_length=80)
    trait_key: str = Field(min_length=1, max_length=120)
    trait_value: Any
    expression_rules: dict[str, Any] = Field(default_factory=dict)
    context_conditions: dict[str, Any] = Field(default_factory=dict)
    mutability: Literal["APPEND_ONLY", "MUTABLE"] = "APPEND_ONLY"
    visibility: Literal["PRIVATE", "RELATIONSHIP", "GROUP", "PUBLIC"] = "PRIVATE"
    verification: Literal["PROPOSED", "UNCONFIRMED", "OBSERVED", "INFERRED"] = "UNCONFIRMED"
    source_ref: str | None = Field(default=None, max_length=500)
    reality_mode: RealityMode = RealityMode.USER_ASSERTED


class StyleExampleCreateRequest(BaseModel):
    owner_entity_id: UUID
    situation: str = Field(min_length=1, max_length=120)
    intent: str | None = Field(default=None, max_length=200)
    emotional_state: str | None = Field(default=None, max_length=120)
    example_text: str = Field(min_length=1, max_length=12000)
    style_tags: list[str] = Field(default_factory=list, max_length=40)
    avoid_patterns: list[str] = Field(default_factory=list, max_length=40)
    quality_score: float | None = Field(default=None, ge=0, le=1)
    visibility: Literal["PRIVATE", "RELATIONSHIP", "GROUP", "PUBLIC"] = "PRIVATE"
    verification: Literal["PROPOSED", "UNCONFIRMED", "OBSERVED", "INFERRED"] = "UNCONFIRMED"
    source_ref: str | None = Field(default=None, max_length=500)
    reality_mode: RealityMode = RealityMode.USER_ASSERTED

