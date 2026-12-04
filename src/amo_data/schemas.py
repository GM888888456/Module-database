from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field, model_validator


class ContextRetrieveRequest(BaseModel):
    query: str = Field(min_length=1, max_length=4000)
    domains: list[str] = Field(default_factory=list, max_length=30)
    entity_ids: list[UUID] = Field(default_factory=list, max_length=50)
    time_from: datetime | None = None
    time_to: datetime | None = None
    limit: int = Field(default=12, ge=1, le=50)
    include_proposed: bool = False

    @model_validator(mode="after")
    def validate_time_range(self):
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
    source_ref: str | None
    confidence: float | None
    valid_from: datetime | None
    valid_to: datetime | None
    recorded_at: datetime
    updated_at: datetime


class ContextRetrieveResponse(BaseModel):
    items: list[EvidenceItem]
    count: int
    request_id: str
    retrieval_mode: str = "postgres_full_text"


from typing import Any, Literal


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
    confidence: float | None = Field(default=None, ge=0, le=1)
    source_ref: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def validate_event_range(self):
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
    confidence: float | None = Field(default=None, ge=0, le=1)
    source_ref: str | None = Field(default=None, max_length=500)
    valid_from: datetime | None = None
    valid_to: datetime | None = None

    @model_validator(mode="after")
    def validate_fact_range(self):
        if self.valid_from and self.valid_to and self.valid_to < self.valid_from:
            raise ValueError("valid_to must be greater than or equal to valid_from")
        return self


class CreatedRecordResponse(BaseModel):
    id: UUID
    verification: str
    partition: str
    created_at: datetime
