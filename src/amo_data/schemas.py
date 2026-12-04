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
