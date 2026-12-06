"""Hospital / health domain operation routes (migration 052).

Tables served here:

- ``health_records``       append-only ledger (corrections are new records)
- ``medical_appointments`` mutable state (status transitions)
- ``medications``          mutable state (status transitions)

Every write carries the standard governance columns (partition GROWTH,
mutability APPEND_ONLY for records / MUTABLE for state tables, reality_mode
defaulting to USER_ASSERTED, source_type PLUGIN_EVENT) and is audited into
``audit_events``. Reads resolve visibility through ``resolve_read_visibility``
so group/plugin principals can never widen into private data.

Deepened domain logic (pure functions, unit-tested in
tests/test_health_domain_logic.py):

- condition severity grading with adjacent-only deterioration
  (``POST /conditions/assess`` appends a FOLLOWUP ledger record)
- medication cost estimation from administration frequency
  (``POST /medications/cost-estimates``)
- insurance reimbursement with deductible / ratio / annual cap
  (``POST /insurance/assess``)
"""

import json
import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, model_validator

from amo_data.auth import Principal, require_scope
from amo_data.db import database
from amo_data.permissions import (
    check_write_labels,
    require_domain_scope,
    resolve_read_visibility,
)

router = APIRouter(prefix="/v1/health", tags=["domain-health"])

WRITE_SCOPE = "data:write:domain:health"
READ_SCOPE = "data:read:domain:health"
DOMAIN = "health"

_RECORD_COLUMNS = """
    id, owner_entity_id, record_type, title, description, institution,
    department, recorded_on, occurred_on, partition, visibility,
    verification, mutability, reality_mode, source_type, source_ref, created_at
"""
_APPOINTMENT_COLUMNS = """
    id, owner_entity_id, appointment_at, department, doctor, institution,
    status, note, partition, visibility, verification, mutability,
    reality_mode, source_type, source_ref, created_at, updated_at
"""
_MEDICATION_COLUMNS = """
    id, owner_entity_id, name, dosage, frequency, route, started_on,
    ended_on, status, partition, visibility, verification, mutability,
    reality_mode, source_type, source_ref, created_at, updated_at
"""


# ---------------------------------------------------------------------------
# Pydantic models (defined in-module; mirror migration 052 columns exactly).
# ---------------------------------------------------------------------------
class HealthRecordCreateRequest(BaseModel):
    owner_entity_id: UUID
    record_type: Literal[
        "DIAGNOSIS", "SYMPTOM", "ALLERGY", "SURGERY", "MEDICATION_HISTORY",
        "IMMUNIZATION", "FOLLOWUP", "LAB_RESULT", "INSURANCE", "OTHER",
    ]
    title: str = Field(min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=4000)
    institution: str | None = Field(default=None, max_length=300)
    department: str | None = Field(default=None, max_length=200)
    recorded_on: date | None = None
    occurred_on: date | None = None
    visibility: Literal["PRIVATE", "RELATIONSHIP", "GROUP", "PUBLIC"] = "PRIVATE"
    verification: Literal[
        "CONFIRMED_BY_USER", "CONFIRMED_BY_ADMIN", "OBSERVED", "PROPOSED",
        "UNCONFIRMED", "INFERRED", "DISPUTED", "SUPERSEDED", "REJECTED",
    ] = "UNCONFIRMED"
    reality_mode: Literal[
        "REAL_WORLD_SOURCE", "FICTIONAL_CANON", "FICTIONAL_PROPOSAL",
        "USER_ASSERTED", "TOOL_OBSERVED",
    ] = "USER_ASSERTED"
    source_ref: str | None = Field(default=None, max_length=400)

    @model_validator(mode="after")
    def validate_title_not_blank(self):
        if not self.title.strip():
            raise ValueError("title must not be blank")
        return self


class HealthRecordResponse(BaseModel):
    id: UUID
    owner_entity_id: UUID
    record_type: str
    title: str
    description: str | None
    institution: str | None
    department: str | None
    recorded_on: date | None
    occurred_on: date | None
    partition: str
    visibility: str
    verification: str
    mutability: str
    reality_mode: str
    source_type: str
    source_ref: str | None
    created_at: datetime


class HealthRecordListResponse(BaseModel):
    items: list[HealthRecordResponse]
    count: int


class HealthAppointmentCreateRequest(BaseModel):
    owner_entity_id: UUID
    appointment_at: datetime
    department: str | None = Field(default=None, max_length=200)
    doctor: str | None = Field(default=None, max_length=200)
    institution: str | None = Field(default=None, max_length=300)
    status: Literal["SCHEDULED", "CONFIRMED", "COMPLETED", "CANCELLED", "NO_SHOW"] = "SCHEDULED"
    note: str | None = Field(default=None, max_length=2000)
    visibility: Literal["PRIVATE", "RELATIONSHIP", "GROUP", "PUBLIC"] = "PRIVATE"
    verification: Literal[
        "CONFIRMED_BY_USER", "CONFIRMED_BY_ADMIN", "OBSERVED", "PROPOSED",
        "UNCONFIRMED", "INFERRED", "DISPUTED", "SUPERSEDED", "REJECTED",
    ] = "UNCONFIRMED"
    reality_mode: Literal[
        "REAL_WORLD_SOURCE", "FICTIONAL_CANON", "FICTIONAL_PROPOSAL",
        "USER_ASSERTED", "TOOL_OBSERVED",
    ] = "USER_ASSERTED"
    source_ref: str | None = Field(default=None, max_length=400)

    @model_validator(mode="after")
    def validate_aware_timestamp(self):
        if self.appointment_at.utcoffset() is None:
            raise ValueError("appointment_at must include a timezone offset")
        return self


class HealthAppointmentStatusUpdateRequest(BaseModel):
    status: Literal["SCHEDULED", "CONFIRMED", "COMPLETED", "CANCELLED", "NO_SHOW"]


class HealthAppointmentResponse(BaseModel):
    id: UUID
    owner_entity_id: UUID
    appointment_at: datetime
    department: str | None
    doctor: str | None
    institution: str | None
    status: str
    note: str | None
    partition: str
    visibility: str
    verification: str
    mutability: str
    reality_mode: str
    source_type: str
    source_ref: str | None
    created_at: datetime
    updated_at: datetime


class HealthAppointmentListResponse(BaseModel):
    items: list[HealthAppointmentResponse]
    count: int


class HealthMedicationCreateRequest(BaseModel):
    owner_entity_id: UUID
    name: str = Field(min_length=1, max_length=300)
    dosage: str | None = Field(default=None, max_length=200)
    frequency: str | None = Field(default=None, max_length=200)
    route: str | None = Field(default=None, max_length=100)
    started_on: date | None = None
    ended_on: date | None = None
    status: Literal["ACTIVE", "COMPLETED", "PAUSED", "DISCONTINUED"] = "ACTIVE"
    visibility: Literal["PRIVATE", "RELATIONSHIP", "GROUP", "PUBLIC"] = "PRIVATE"
    verification: Literal[
        "CONFIRMED_BY_USER", "CONFIRMED_BY_ADMIN", "OBSERVED", "PROPOSED",
        "UNCONFIRMED", "INFERRED", "DISPUTED", "SUPERSEDED", "REJECTED",
    ] = "UNCONFIRMED"
    reality_mode: Literal[
        "REAL_WORLD_SOURCE", "FICTIONAL_CANON", "FICTIONAL_PROPOSAL",
        "USER_ASSERTED", "TOOL_OBSERVED",
    ] = "USER_ASSERTED"
    source_ref: str | None = Field(default=None, max_length=400)

    @model_validator(mode="after")
    def validate_fields(self):
        if not self.name.strip():
            raise ValueError("name must not be blank")
        if self.started_on and self.ended_on and self.ended_on < self.started_on:
            raise ValueError("medication_ended_before_started")
        return self


class HealthMedicationStatusUpdateRequest(BaseModel):
    status: Literal["ACTIVE", "COMPLETED", "PAUSED", "DISCONTINUED"]


class HealthMedicationResponse(BaseModel):
    id: UUID
    owner_entity_id: UUID
    name: str
    dosage: str | None
    frequency: str | None
    route: str | None
    started_on: date | None
    ended_on: date | None
    status: str
    partition: str
    visibility: str
    verification: str
    mutability: str
    reality_mode: str
    source_type: str
    source_ref: str | None
    created_at: datetime
    updated_at: datetime


class HealthMedicationListResponse(BaseModel):
    items: list[HealthMedicationResponse]
    count: int


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
async def _require_owner(conn, owner_entity_id: UUID) -> None:
    exists = await conn.fetchval(
        "SELECT EXISTS(SELECT 1 FROM entities WHERE id = $1 AND deleted_at IS NULL)",
        owner_entity_id,
    )
    if not exists:
        raise HTTPException(status_code=404, detail="owner_entity_not_found")


async def _audit(
    conn,
    principal: Principal,
    action: str,
    resource_type: str,
    resource_id: UUID,
    metadata: dict,
) -> None:
    await conn.execute(
        """
        INSERT INTO audit_events
            (principal_id, action, resource_type, resource_id, outcome, metadata)
        VALUES ($1,$2,$3,$4,'ALLOW',$5::jsonb)
        """,
        principal.id, action, resource_type, str(resource_id), json.dumps(metadata),
    )


# ---------------------------------------------------------------------------
# Health records (append-only)
# ---------------------------------------------------------------------------
@router.post("/records", response_model=HealthRecordResponse)
async def create_health_record(
    request: HealthRecordCreateRequest,
    principal: Annotated[Principal, Depends(require_scope(WRITE_SCOPE))],
) -> HealthRecordResponse:
    check_write_labels(principal, request.visibility, request.verification)
    require_domain_scope(principal, "write", DOMAIN)
    record_id = uuid4()
    async with database.connection() as conn:
        async with conn.transaction():
            await _require_owner(conn, request.owner_entity_id)
            row = await conn.fetchrow(
                f"""
                INSERT INTO health_records (
                    id, owner_entity_id, record_type, title, description,
                    institution, department, recorded_on, occurred_on,
                    partition, visibility, verification, mutability,
                    reality_mode, source_type, source_ref
                ) VALUES (
                    $1,$2,$3,$4,$5,$6,$7,$8,$9,
                    'GROWTH',$10,$11,'APPEND_ONLY',$12,'PLUGIN_EVENT',$13
                )
                RETURNING {_RECORD_COLUMNS}
                """,
                record_id, request.owner_entity_id, request.record_type,
                request.title, request.description, request.institution,
                request.department, request.recorded_on, request.occurred_on,
                request.visibility, request.verification, request.reality_mode,
                request.source_ref,
            )
            await _audit(
                conn, principal, "CREATE", "HEALTH_RECORD", record_id,
                {"record_type": request.record_type, "title": request.title},
            )
    return HealthRecordResponse(**dict(row))


@router.get("/records", response_model=HealthRecordListResponse)
async def list_health_records(
    principal: Annotated[Principal, Depends(require_scope(READ_SCOPE))],
    owner_entity_id: UUID | None = None,
    record_type: str | None = None,
    visibility: list[str] | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
) -> HealthRecordListResponse:
    allowed_visibility = resolve_read_visibility(principal, visibility)
    conditions = ["visibility = ANY($1::text[])"]
    args: list[object] = [allowed_visibility]
    next_arg = 2
    if owner_entity_id is not None:
        conditions.append(f"owner_entity_id = ${next_arg}")
        args.append(owner_entity_id)
        next_arg += 1
    if record_type is not None:
        conditions.append(f"record_type = ${next_arg}")
        args.append(record_type)
        next_arg += 1
    args.append(limit)
    async with database.connection() as conn:
        rows = await conn.fetch(
            f"""
            SELECT {_RECORD_COLUMNS}
            FROM health_records
            WHERE {' AND '.join(conditions)}
            ORDER BY recorded_on DESC NULLS LAST, created_at DESC
            LIMIT ${next_arg}
            """,
            *args,
        )
    return HealthRecordListResponse(
        items=[HealthRecordResponse(**dict(row)) for row in rows],
        count=len(rows),
    )


@router.get("/records/{record_id}", response_model=HealthRecordResponse)
async def get_health_record(
    record_id: UUID,
    principal: Annotated[Principal, Depends(require_scope(READ_SCOPE))],
) -> HealthRecordResponse:
    allowed_visibility = resolve_read_visibility(principal)
    async with database.connection() as conn:
        row = await conn.fetchrow(
            f"""
            SELECT {_RECORD_COLUMNS}
            FROM health_records
            WHERE id = $1 AND visibility = ANY($2::text[])
            """,
            record_id, allowed_visibility,
        )
    if row is None:
        raise HTTPException(status_code=404, detail="health_record_not_found")
    return HealthRecordResponse(**dict(row))


# ---------------------------------------------------------------------------
# Medical appointments (mutable)
# ---------------------------------------------------------------------------
@router.post("/appointments", response_model=HealthAppointmentResponse)
async def create_medical_appointment(
    request: HealthAppointmentCreateRequest,
    principal: Annotated[Principal, Depends(require_scope(WRITE_SCOPE))],
) -> HealthAppointmentResponse:
    check_write_labels(principal, request.visibility, request.verification)
    require_domain_scope(principal, "write", DOMAIN)
    appointment_id = uuid4()
    async with database.connection() as conn:
        async with conn.transaction():
            await _require_owner(conn, request.owner_entity_id)
            row = await conn.fetchrow(
                f"""
                INSERT INTO medical_appointments (
                    id, owner_entity_id, appointment_at, department, doctor,
                    institution, status, note, partition, visibility,
                    verification, mutability, reality_mode, source_type, source_ref
                ) VALUES (
                    $1,$2,$3,$4,$5,$6,$7,$8,
                    'GROWTH',$9,$10,'MUTABLE',$11,'PLUGIN_EVENT',$12
                )
                RETURNING {_APPOINTMENT_COLUMNS}
                """,
                appointment_id, request.owner_entity_id, request.appointment_at,
                request.department, request.doctor, request.institution,
                request.status, request.note, request.visibility,
                request.verification, request.reality_mode, request.source_ref,
            )
            await _audit(
                conn, principal, "CREATE", "MEDICAL_APPOINTMENT", appointment_id,
                {
                    "appointment_at": request.appointment_at.isoformat(),
                    "department": request.department,
                    "doctor": request.doctor,
                },
            )
    return HealthAppointmentResponse(**dict(row))


@router.get("/appointments", response_model=HealthAppointmentListResponse)
async def list_medical_appointments(
    principal: Annotated[Principal, Depends(require_scope(READ_SCOPE))],
    owner_entity_id: UUID | None = None,
    status: str | None = None,
    visibility: list[str] | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
) -> HealthAppointmentListResponse:
    allowed_visibility = resolve_read_visibility(principal, visibility)
    conditions = ["visibility = ANY($1::text[])"]
    args: list[object] = [allowed_visibility]
    next_arg = 2
    if owner_entity_id is not None:
        conditions.append(f"owner_entity_id = ${next_arg}")
        args.append(owner_entity_id)
        next_arg += 1
    if status is not None:
        conditions.append(f"status = ${next_arg}")
        args.append(status)
        next_arg += 1
    args.append(limit)
    async with database.connection() as conn:
        rows = await conn.fetch(
            f"""
            SELECT {_APPOINTMENT_COLUMNS}
            FROM medical_appointments
            WHERE {' AND '.join(conditions)}
            ORDER BY appointment_at DESC, created_at DESC
            LIMIT ${next_arg}
            """,
            *args,
        )
    return HealthAppointmentListResponse(
        items=[HealthAppointmentResponse(**dict(row)) for row in rows],
        count=len(rows),
    )


@router.patch(
    "/appointments/{appointment_id}", response_model=HealthAppointmentResponse
)
async def update_medical_appointment_status(
    appointment_id: UUID,
    request: HealthAppointmentStatusUpdateRequest,
    principal: Annotated[Principal, Depends(require_scope(WRITE_SCOPE))],
) -> HealthAppointmentResponse:
    require_domain_scope(principal, "write", DOMAIN)
    async with database.connection() as conn:
        async with conn.transaction():
            current = await conn.fetchrow(
                "SELECT mutability FROM medical_appointments WHERE id = $1 FOR UPDATE",
                appointment_id,
            )
            if current is None:
                raise HTTPException(status_code=404, detail="appointment_not_found")
            if current["mutability"] in {"IMMUTABLE", "APPEND_ONLY"}:
                raise HTTPException(status_code=409, detail="appointment_is_not_mutable")
            row = await conn.fetchrow(
                f"""
                UPDATE medical_appointments
                SET status = $2, updated_at = now()
                WHERE id = $1
                RETURNING {_APPOINTMENT_COLUMNS}
                """,
                appointment_id, request.status,
            )
            await _audit(
                conn, principal, "UPDATE", "MEDICAL_APPOINTMENT", appointment_id,
                {"status": request.status},
            )
    return HealthAppointmentResponse(**dict(row))


# ---------------------------------------------------------------------------
# Medications (mutable)
# ---------------------------------------------------------------------------
@router.post("/medications", response_model=HealthMedicationResponse)
async def create_medication(
    request: HealthMedicationCreateRequest,
    principal: Annotated[Principal, Depends(require_scope(WRITE_SCOPE))],
) -> HealthMedicationResponse:
    check_write_labels(principal, request.visibility, request.verification)
    require_domain_scope(principal, "write", DOMAIN)
    medication_id = uuid4()
    async with database.connection() as conn:
        async with conn.transaction():
            await _require_owner(conn, request.owner_entity_id)
            row = await conn.fetchrow(
                f"""
                INSERT INTO medications (
                    id, owner_entity_id, name, dosage, frequency, route,
                    started_on, ended_on, status, partition, visibility,
                    verification, mutability, reality_mode, source_type, source_ref
                ) VALUES (
                    $1,$2,$3,$4,$5,$6,$7,$8,$9,
                    'GROWTH',$10,$11,'MUTABLE',$12,'PLUGIN_EVENT',$13
                )
                RETURNING {_MEDICATION_COLUMNS}
                """,
                medication_id, request.owner_entity_id, request.name,
                request.dosage, request.frequency, request.route,
                request.started_on, request.ended_on, request.status,
                request.visibility, request.verification, request.reality_mode,
                request.source_ref,
            )
            await _audit(
                conn, principal, "CREATE", "MEDICATION", medication_id,
                {"name": request.name, "status": request.status},
            )
    return HealthMedicationResponse(**dict(row))


@router.get("/medications", response_model=HealthMedicationListResponse)
async def list_medications(
    principal: Annotated[Principal, Depends(require_scope(READ_SCOPE))],
    owner_entity_id: UUID | None = None,
    status: str | None = None,
    visibility: list[str] | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
) -> HealthMedicationListResponse:
    allowed_visibility = resolve_read_visibility(principal, visibility)
    conditions = ["visibility = ANY($1::text[])"]
    args: list[object] = [allowed_visibility]
    next_arg = 2
    if owner_entity_id is not None:
        conditions.append(f"owner_entity_id = ${next_arg}")
        args.append(owner_entity_id)
        next_arg += 1
    if status is not None:
        conditions.append(f"status = ${next_arg}")
        args.append(status)
        next_arg += 1
    args.append(limit)
    async with database.connection() as conn:
        rows = await conn.fetch(
            f"""
            SELECT {_MEDICATION_COLUMNS}
            FROM medications
            WHERE {' AND '.join(conditions)}
            ORDER BY created_at DESC
            LIMIT ${next_arg}
            """,
            *args,
        )
    return HealthMedicationListResponse(
        items=[HealthMedicationResponse(**dict(row)) for row in rows],
        count=len(rows),
    )


@router.patch(
    "/medications/{medication_id}", response_model=HealthMedicationResponse
)
async def update_medication_status(
    medication_id: UUID,
    request: HealthMedicationStatusUpdateRequest,
    principal: Annotated[Principal, Depends(require_scope(WRITE_SCOPE))],
) -> HealthMedicationResponse:
    require_domain_scope(principal, "write", DOMAIN)
    async with database.connection() as conn:
        async with conn.transaction():
            current = await conn.fetchrow(
                "SELECT mutability FROM medications WHERE id = $1 FOR UPDATE",
                medication_id,
            )
            if current is None:
                raise HTTPException(status_code=404, detail="medication_not_found")
            if current["mutability"] in {"IMMUTABLE", "APPEND_ONLY"}:
                raise HTTPException(status_code=409, detail="medication_is_not_mutable")
            row = await conn.fetchrow(
                f"""
                UPDATE medications
                SET status = $2, updated_at = now()
                WHERE id = $1
                RETURNING {_MEDICATION_COLUMNS}
                """,
                medication_id, request.status,
            )
            await _audit(
                conn, principal, "UPDATE", "MEDICATION", medication_id,
                {"status": request.status},
            )
    return HealthMedicationResponse(**dict(row))

# ---------------------------------------------------------------------------
# Condition severity grading (病情分级)
#
# Levels are ordinal; deterioration may only move one level at a time
# (恶化仅相邻档), improvement may jump directly to any lighter level.
# ---------------------------------------------------------------------------
ConditionSeverity = Literal["MILD", "MODERATE", "SEVERE", "CRITICAL"]

CONDITION_SEVERITY_LEVELS: dict[str, int] = {
    "MILD": 1,
    "MODERATE": 2,
    "SEVERE": 3,
    "CRITICAL": 4,
}


class HealthDomainRuleError(ValueError):
    """Domain rule violation carrying a machine-readable error code."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def grade_severity(severity: str) -> int:
    try:
        return CONDITION_SEVERITY_LEVELS[severity]
    except KeyError:
        raise HealthDomainRuleError("unknown_condition_severity") from None


def classify_severity_transition(current: str, proposed: str) -> str:
    current_level = grade_severity(current)
    proposed_level = grade_severity(proposed)
    if proposed_level > current_level:
        return "DETERIORATED"
    if proposed_level < current_level:
        return "IMPROVED"
    return "UNCHANGED"


def validate_severity_transition(current: str, proposed: str) -> None:
    """Deterioration must move exactly one adjacent level; improvement may jump."""
    delta = grade_severity(proposed) - grade_severity(current)
    if delta > 1:
        raise HealthDomainRuleError("severity_deterioration_must_be_adjacent")


class ConditionAssessRequest(BaseModel):
    owner_entity_id: UUID
    condition: str = Field(min_length=1, max_length=200)
    current_severity: ConditionSeverity
    proposed_severity: ConditionSeverity
    institution: str | None = Field(default=None, max_length=300)
    department: str | None = Field(default=None, max_length=200)
    note: str | None = Field(default=None, max_length=2000)
    visibility: Literal["PRIVATE", "RELATIONSHIP", "GROUP", "PUBLIC"] = "PRIVATE"
    verification: Literal[
        "CONFIRMED_BY_USER", "CONFIRMED_BY_ADMIN", "OBSERVED", "PROPOSED",
        "UNCONFIRMED", "INFERRED", "DISPUTED", "SUPERSEDED", "REJECTED",
    ] = "UNCONFIRMED"
    reality_mode: Literal[
        "REAL_WORLD_SOURCE", "FICTIONAL_CANON", "FICTIONAL_PROPOSAL",
        "USER_ASSERTED", "TOOL_OBSERVED",
    ] = "USER_ASSERTED"
    source_ref: str | None = Field(default=None, max_length=400)

    @model_validator(mode="after")
    def validate_condition_not_blank(self):
        if not self.condition.strip():
            raise ValueError("condition must not be blank")
        return self


class ConditionAssessResponse(BaseModel):
    record_id: UUID
    condition: str
    current_severity: str
    proposed_severity: str
    current_level: int
    proposed_level: int
    transition: str


@router.post("/conditions/assess", response_model=ConditionAssessResponse)
async def assess_condition(
    request: ConditionAssessRequest,
    principal: Annotated[Principal, Depends(require_scope(WRITE_SCOPE))],
) -> ConditionAssessResponse:
    check_write_labels(principal, request.visibility, request.verification)
    require_domain_scope(principal, "write", DOMAIN)
    try:
        validate_severity_transition(request.current_severity, request.proposed_severity)
    except HealthDomainRuleError as error:
        raise HTTPException(status_code=409, detail=error.code) from error

    record_id = uuid4()
    assessed_on = date.today()
    title = (
        f"{request.condition} reassessment "
        f"{request.current_severity}->{request.proposed_severity}"
    )
    transition = classify_severity_transition(
        request.current_severity, request.proposed_severity
    )
    async with database.connection() as conn:
        async with conn.transaction():
            await _require_owner(conn, request.owner_entity_id)
            await conn.fetchrow(
                """
                INSERT INTO health_records (
                    id, owner_entity_id, record_type, title, description,
                    institution, department, recorded_on, occurred_on,
                    partition, visibility, verification, mutability,
                    reality_mode, source_type, source_ref
                ) VALUES (
                    $1,$2,'FOLLOWUP',$3,$4,$5,$6,$7,$7,
                    'GROWTH',$8,$9,'APPEND_ONLY',$10,'PLUGIN_EVENT',$11
                )
                RETURNING id
                """,
                record_id, request.owner_entity_id, title, request.note,
                request.institution, request.department, assessed_on,
                request.visibility, request.verification, request.reality_mode,
                request.source_ref,
            )
            await _audit(
                conn, principal, "CREATE", "HEALTH_RECORD", record_id,
                {
                    "condition": request.condition,
                    "from": request.current_severity,
                    "to": request.proposed_severity,
                    "transition": transition,
                },
            )
    return ConditionAssessResponse(
        record_id=record_id,
        condition=request.condition,
        current_severity=request.current_severity,
        proposed_severity=request.proposed_severity,
        current_level=grade_severity(request.current_severity),
        proposed_level=grade_severity(request.proposed_severity),
        transition=transition,
    )


# ---------------------------------------------------------------------------
# Medication pricing (药价)
# ---------------------------------------------------------------------------
FREQUENCY_DOSES_PER_DAY: dict[str, int] = {
    "QD": 1,
    "BID": 2,
    "TID": 3,
    "QID": 4,
    "每日一次": 1,
    "每日两次": 2,
    "每日三次": 3,
    "每日四次": 4,
    "ONCE DAILY": 1,
    "ONCE A DAY": 1,
    "TWICE DAILY": 2,
    "TWICE A DAY": 2,
    "THREE TIMES DAILY": 3,
    "THREE TIMES A DAY": 3,
    "1 TIME DAILY": 1,
    "2 TIMES DAILY": 2,
    "3 TIMES DAILY": 3,
}
_CHINESE_NUMBERS = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4}


def parse_doses_per_day(frequency: str | None) -> int | None:
    """Parse an administration frequency into doses per day, or None."""
    if not frequency:
        return None
    cleaned = frequency.strip()
    normalized = " ".join(cleaned.upper().split())
    if normalized in FREQUENCY_DOSES_PER_DAY:
        return FREQUENCY_DOSES_PER_DAY[normalized]
    match = re.fullmatch(r"每日\s*([0-9一二三四两])\s*次", cleaned)
    if match:
        token = match.group(1)
        return int(token) if token.isdigit() else _CHINESE_NUMBERS.get(token)
    match = re.fullmatch(r"([0-9]+)\s*次\s*/\s*日", cleaned)
    if match:
        return int(match.group(1))
    return None


def compute_medication_cost_cents(
    price_per_dose_cents: int, doses_per_day: int, days: int
) -> int:
    if price_per_dose_cents < 0 or doses_per_day < 0 or days < 0:
        raise HealthDomainRuleError("negative_medication_cost_input")
    return price_per_dose_cents * doses_per_day * days


class MedicationCostEstimateRequest(BaseModel):
    medication_id: UUID | None = None
    frequency: str | None = Field(default=None, max_length=100)
    price_per_dose_cents: int = Field(ge=0, le=10_000_000)
    days: int = Field(ge=0, le=3650)


class MedicationCostEstimateResponse(BaseModel):
    medication_id: UUID | None
    frequency: str
    doses_per_day: int
    price_per_dose_cents: int
    days: int
    total_doses: int
    total_cost_cents: int


@router.post(
    "/medications/cost-estimates", response_model=MedicationCostEstimateResponse
)
async def estimate_medication_cost(
    request: MedicationCostEstimateRequest,
    principal: Annotated[Principal, Depends(require_scope(READ_SCOPE))],
) -> MedicationCostEstimateResponse:
    allowed_visibility = resolve_read_visibility(principal)
    medication_row = None
    if request.medication_id is not None:
        async with database.connection() as conn:
            medication_row = await conn.fetchrow(
                """
                SELECT name, frequency FROM medications
                WHERE id = $1 AND visibility = ANY($2::text[])
                """,
                request.medication_id, allowed_visibility,
            )
        if medication_row is None:
            raise HTTPException(status_code=404, detail="medication_not_found")
    frequency = request.frequency
    if frequency is None and medication_row is not None:
        frequency = medication_row["frequency"]
    if not frequency:
        raise HTTPException(status_code=422, detail="medication_frequency_required")
    doses_per_day = parse_doses_per_day(frequency)
    if doses_per_day is None:
        raise HTTPException(status_code=422, detail="unsupported_medication_frequency")
    return MedicationCostEstimateResponse(
        medication_id=request.medication_id,
        frequency=frequency,
        doses_per_day=doses_per_day,
        price_per_dose_cents=request.price_per_dose_cents,
        days=request.days,
        total_doses=doses_per_day * request.days,
        total_cost_cents=compute_medication_cost_cents(
            request.price_per_dose_cents, doses_per_day, request.days
        ),
    )


# ---------------------------------------------------------------------------
# Medical insurance (医保)
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class InsuranceAssessment:
    total_cost_cents: int
    coverage_ratio: float
    applied_deductible_cents: int
    reimbursable_cents: int
    out_of_pocket_cents: int
    remaining_cap_cents: int | None


def compute_insurance_reimbursement(
    total_cost_cents: int,
    coverage_ratio: float,
    deductible_cents: int = 0,
    cap_cents: int | None = None,
    used_cap_cents: int = 0,
) -> InsuranceAssessment:
    """Reimbursement = min((total - deductible) * ratio, remaining annual cap).

    ``remaining_cap_cents`` is the cap left AFTER this assessment
    (``None`` when no cap applies).
    """
    if total_cost_cents < 0 or deductible_cents < 0 or used_cap_cents < 0:
        raise HealthDomainRuleError("negative_insurance_input")
    if not 0.0 <= coverage_ratio <= 1.0:
        raise HealthDomainRuleError("coverage_ratio_out_of_range")
    if cap_cents is not None and cap_cents < 0:
        raise HealthDomainRuleError("negative_insurance_input")

    applied_deductible = min(total_cost_cents, deductible_cents)
    claimable = round((total_cost_cents - applied_deductible) * coverage_ratio)
    if cap_cents is None:
        reimbursable = claimable
        remaining_cap = None
    else:
        available = max(cap_cents - used_cap_cents, 0)
        reimbursable = min(claimable, available)
        remaining_cap = available - reimbursable
    return InsuranceAssessment(
        total_cost_cents=total_cost_cents,
        coverage_ratio=coverage_ratio,
        applied_deductible_cents=applied_deductible,
        reimbursable_cents=reimbursable,
        out_of_pocket_cents=total_cost_cents - reimbursable,
        remaining_cap_cents=remaining_cap,
    )


class InsuranceAssessRequest(BaseModel):
    total_cost_cents: int = Field(ge=0, le=1_000_000_000)
    coverage_ratio: float = Field(ge=0.0, le=1.0)
    deductible_cents: int = Field(default=0, ge=0)
    cap_cents: int | None = Field(default=None, ge=0)
    used_cap_cents: int = Field(default=0, ge=0)


class InsuranceAssessResponse(BaseModel):
    total_cost_cents: int
    coverage_ratio: float
    applied_deductible_cents: int
    reimbursable_cents: int
    out_of_pocket_cents: int
    remaining_cap_cents: int | None


@router.post("/insurance/assess", response_model=InsuranceAssessResponse)
async def assess_insurance_reimbursement(
    request: InsuranceAssessRequest,
    principal: Annotated[Principal, Depends(require_scope(READ_SCOPE))],
) -> InsuranceAssessResponse:
    assessment = compute_insurance_reimbursement(
        request.total_cost_cents,
        request.coverage_ratio,
        deductible_cents=request.deductible_cents,
        cap_cents=request.cap_cents,
        used_cap_cents=request.used_cap_cents,
    )
    return InsuranceAssessResponse(**vars(assessment))
