"""Hospital / health domain operation routes (migrations 052 + 059 + 062).

Tables served here:

- ``health_records``       append-only ledger (corrections are new records)
- ``medical_appointments`` mutable state (status transitions + reschedule)
- ``medications``          mutable state (status transitions)
- ``health_profiles``      per-owner health profile (migration 059, upsert;
                           062 adds family/surgical history + checkup reports)
- ``medical_visits``       visit episodes (migration 059; 062 adds the
                           REGISTERED→TRIAGED→IN_CONSULT→PRESCRIBED→
                           DISPENSED→FOLLOWUP_DUE→CLOSED flow state machine)
- ``medication_doses``     dose execution log for reminders (migration 059)
- ``prescriptions``        per-visit prescriptions (migration 062)
- ``prescription_items``   prescription line items (migration 062; dispensing
                           materialises them as ``medications`` rows)

Vitals (体征) need no new table: they are append-only ``health_records``
rows carrying a structured ``{"amo_vital": ...}`` marker in ``description``
(see ``POST/GET /vitals``). 062 adds threshold alerts (``/vitals/alerts``),
adherence reporting (``/medications/adherence``) and a doctor-facing
``/profile/{owner}/clinical-summary``.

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
from datetime import date, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator, model_validator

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


class HealthAppointmentUpdateRequest(BaseModel):
    """PATCH 全量改期/改信息：只更新显式给出的字段。"""

    appointment_at: datetime | None = None
    department: str | None = Field(default=None, max_length=200)
    doctor: str | None = Field(default=None, max_length=200)
    institution: str | None = Field(default=None, max_length=300)
    status: Literal["SCHEDULED", "CONFIRMED", "COMPLETED", "CANCELLED", "NO_SHOW"] | None = None
    note: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def validate_aware_timestamp(self):
        if self.appointment_at is not None and self.appointment_at.utcoffset() is None:
            raise ValueError("appointment_at must include a timezone offset")
        return self


class HealthAppointmentResponse(BaseModel):
    id: UUID
    owner_entity_id: UUID
    appointment_at: datetime
    department: str | None
    doctor: str | None
    institution: str | None
    status: str
    note: str | None
    time_slot: str | None = None
    partition: str
    visibility: str
    verification: str
    mutability: str
    reality_mode: str
    source_type: str
    source_ref: str | None
    created_at: datetime
    updated_at: datetime

    @model_validator(mode="after")
    def derive_time_slot(self):
        # 时段派生码（MORNING / AFTERNOON / EVENING），供面板直接展示。
        if self.time_slot is None:
            self.time_slot = appointment_time_slot(self.appointment_at)
        return self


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
async def update_medical_appointment(
    appointment_id: UUID,
    request: HealthAppointmentUpdateRequest,
    principal: Annotated[Principal, Depends(require_scope(WRITE_SCOPE))],
) -> HealthAppointmentResponse:
    require_domain_scope(principal, "write", DOMAIN)
    updates = request.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(status_code=422, detail="no_fields_to_update")
    assignments = ", ".join(f"{key} = ${idx}" for idx, key in enumerate(updates, start=2))
    args: list[object] = [appointment_id, *updates.values()]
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
                SET {assignments}, updated_at = now()
                WHERE id = $1
                RETURNING {_APPOINTMENT_COLUMNS}
                """,
                *args,
            )
            await _audit(
                conn, principal, "UPDATE", "MEDICAL_APPOINTMENT", appointment_id,
                {"fields": sorted(updates)},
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


# ---------------------------------------------------------------------------
# Vitals (体征)
#
# No dedicated table: vitals are append-only ``health_records`` rows with
# ``record_type='OTHER'`` and a machine marker in ``description``
# (``{"amo_vital": {...}}``), so the existing ledger / trigger / audit
# governance applies unchanged and no migration is required. ``GET /vitals``
# parses the marker back into structured items.
# ---------------------------------------------------------------------------
VITAL_MARKER = '{"amo_vital":'

VITAL_METRIC_LABELS: dict[str, str] = {
    "TEMPERATURE": "体温",
    "HEART_RATE": "心率",
    "RESPIRATORY_RATE": "呼吸",
    "BLOOD_OXYGEN": "血氧",
    "BLOOD_GLUCOSE": "血糖",
    "BLOOD_PRESSURE": "血压",
    "WEIGHT": "体重",
    "HEIGHT": "身高",
    "PAIN_SCALE": "疼痛评分",
    "OTHER": "其他",
}

VITAL_DEFAULT_UNITS: dict[str, str] = {
    "TEMPERATURE": "°C",
    "HEART_RATE": "次/分",
    "RESPIRATORY_RATE": "次/分",
    "BLOOD_OXYGEN": "%",
    "BLOOD_GLUCOSE": "mmol/L",
    "BLOOD_PRESSURE": "mmHg",
    "WEIGHT": "kg",
    "HEIGHT": "cm",
    "PAIN_SCALE": "分",
    "OTHER": "",
}

#: metrics whose reading needs both a primary and a secondary value
VITAL_TWO_VALUE_METRICS = frozenset({"BLOOD_PRESSURE"})


def vital_default_unit(metric: str) -> str:
    return VITAL_DEFAULT_UNITS.get(metric, "")


def vital_label(metric: str) -> str:
    return VITAL_METRIC_LABELS.get(metric, metric)


def format_vital_value(
    metric: str, value: float | None, secondary_value: float | None
) -> str:
    """Human-readable reading, e.g. ``120/80 mmHg`` or ``36.8°C``."""
    def _num(part: float | None) -> str:
        if part is None:
            return "—"
        return str(int(part)) if float(part).is_integer() else f"{part:g}"

    unit = vital_default_unit(metric)
    if metric in VITAL_TWO_VALUE_METRICS:
        text = f"{_num(value)}/{_num(secondary_value)}"
    elif value is not None:
        text = _num(value)
    else:
        text = _num(secondary_value)
    return f"{text} {unit}".strip()


def build_vital_payload(
    metric: str,
    value: float | None,
    secondary_value: float | None,
    unit: str | None,
    note: str | None,
    measured_on: datetime | None,
) -> tuple[str, str]:
    """Return ``(title, description)`` for the ledger row."""
    measured = measured_on or datetime.now().astimezone()
    display = format_vital_value(metric, value, secondary_value)
    if unit and unit.strip():
        display = f"{display.rsplit(' ', 1)[0]} {unit.strip()}".strip()
    title = f"体征 · {vital_label(metric)} {display}".strip()
    marker = {
        "metric": metric,
        "value": value,
        "secondary_value": secondary_value,
        "unit": (unit.strip() if unit and unit.strip() else None),
        "display": display,
        "measured_on": measured.isoformat(),
        "note": (note.strip() if note and note.strip() else None),
    }
    # wrap the marker object into one JSON document: {"amo_vital": {...}}
    return title, VITAL_MARKER + json.dumps(marker, ensure_ascii=False) + "}"


def parse_vital_record(row: dict) -> dict | None:
    """Parse a stored ledger row back into a vital item; None if not a vital."""
    if row.get("record_type") != "OTHER":
        return None
    description = row.get("description") or ""
    if not description.startswith(VITAL_MARKER):
        return None
    try:
        # the whole description is one JSON object: {"amo_vital": {...}}
        payload = json.loads(description)
    except (ValueError, TypeError):
        return None
    if not isinstance(payload, dict):
        return None
    marker = payload.get("amo_vital")
    if not isinstance(marker, dict):
        return None
    measured_on = marker.get("measured_on")
    return {
        "id": row.get("id"),
        "metric": marker.get("metric") or "OTHER",
        "label": vital_label(marker.get("metric") or "OTHER"),
        "value": marker.get("value"),
        "secondary_value": marker.get("secondary_value"),
        "unit": marker.get("unit") or vital_default_unit(marker.get("metric") or ""),
        "display": marker.get("display")
        or format_vital_value(
            marker.get("metric") or "OTHER",
            marker.get("value"),
            marker.get("secondary_value"),
        ),
        "measured_on": measured_on,
        "note": marker.get("note"),
        "title": row.get("title"),
        "created_at": row.get("created_at"),
    }


class VitalCreateRequest(BaseModel):
    owner_entity_id: UUID
    metric: Literal[
        "TEMPERATURE", "HEART_RATE", "RESPIRATORY_RATE", "BLOOD_OXYGEN",
        "BLOOD_GLUCOSE", "BLOOD_PRESSURE", "WEIGHT", "HEIGHT", "PAIN_SCALE",
        "OTHER",
    ]
    value: float | None = None
    secondary_value: float | None = None
    unit: str | None = Field(default=None, max_length=40)
    measured_on: datetime | None = None
    note: str | None = Field(default=None, max_length=1000)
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
    def validate_values(self):
        if self.metric in VITAL_TWO_VALUE_METRICS:
            if self.value is None or self.secondary_value is None:
                raise ValueError("vital_requires_both_values")
        elif self.value is None and self.secondary_value is None:
            raise ValueError("vital_requires_a_value")
        return self


class VitalItem(BaseModel):
    id: UUID | None
    metric: str
    label: str
    value: float | None
    secondary_value: float | None
    unit: str | None
    display: str
    measured_on: str | None
    note: str | None
    title: str | None
    created_at: datetime | None


class VitalListResponse(BaseModel):
    items: list[VitalItem]
    count: int


class VitalAlertItem(BaseModel):
    vital_id: UUID | None
    metric: str
    label: str
    display: str
    measured_on: str | None
    alerts: list[dict]


@router.post("/vitals", response_model=VitalItem)
async def create_vital(
    request: VitalCreateRequest,
    principal: Annotated[Principal, Depends(require_scope(WRITE_SCOPE))],
) -> VitalItem:
    check_write_labels(principal, request.visibility, request.verification)
    require_domain_scope(principal, "write", DOMAIN)
    title, description = build_vital_payload(
        request.metric, request.value, request.secondary_value,
        request.unit, request.note, request.measured_on,
    )
    measured_on = request.measured_on or datetime.now().astimezone()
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
                    $1,$2,'OTHER',$3,$4,NULL,NULL,$5,$5,
                    'GROWTH',$6,$7,'APPEND_ONLY',$8,'PLUGIN_EVENT',$9
                )
                RETURNING id
                """,
                record_id, request.owner_entity_id, title, description,
                measured_on.date(), request.visibility, request.verification,
                request.reality_mode, request.source_ref,
            )
            await _audit(
                conn, principal, "CREATE", "HEALTH_VITAL", record_id,
                {"metric": request.metric, "value": request.value,
                 "secondary_value": request.secondary_value},
            )
    return VitalItem(
        id=record_id,
        metric=request.metric,
        label=vital_label(request.metric),
        value=request.value,
        secondary_value=request.secondary_value,
        unit=(request.unit.strip() if request.unit and request.unit.strip()
              else vital_default_unit(request.metric)),
        display=format_vital_value(
            request.metric, request.value, request.secondary_value
        ),
        measured_on=measured_on.isoformat(),
        note=(request.note.strip() if request.note and request.note.strip() else None),
        title=title,
        created_at=measured_on,
    )


@router.get("/vitals", response_model=VitalListResponse)
async def list_vitals(
    principal: Annotated[Principal, Depends(require_scope(READ_SCOPE))],
    owner_entity_id: UUID | None = None,
    metric: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
) -> VitalListResponse:
    allowed_visibility = resolve_read_visibility(principal)
    conditions = [
        "visibility = ANY($1::text[])",
        "record_type = 'OTHER'",
        "description LIKE $2",
    ]
    args: list[object] = [allowed_visibility, VITAL_MARKER + "%"]
    next_arg = 3
    if owner_entity_id is not None:
        conditions.append(f"owner_entity_id = ${next_arg}")
        args.append(owner_entity_id)
        next_arg += 1
    args.append(limit)
    async with database.connection() as conn:
        rows = await conn.fetch(
            f"""
            SELECT {_RECORD_COLUMNS}
            FROM health_records
            WHERE {' AND '.join(conditions)}
            ORDER BY created_at DESC
            LIMIT ${next_arg}
            """,
            *args,
        )
    items: list[VitalItem] = []
    for row in rows:
        parsed = parse_vital_record(dict(row))
        if parsed is None:
            continue
        if metric is not None and parsed["metric"] != metric:
            continue
        try:
            items.append(VitalItem(**parsed))
        except Exception:
            continue
    return VitalListResponse(items=items, count=len(items))


# ---------------------------------------------------------------------------
# Medication reminders (用药提醒)
#
# Dose times are derived from the administration frequency (QD/BID/TID/QID
# and the Chinese equivalents already understood by ``parse_doses_per_day``).
# Pure computation over stored medication rows; nothing is persisted here —
# delivery (push / notification) is the caller's job.
# ---------------------------------------------------------------------------
DOSE_TIME_SLOTS: dict[int, list[str]] = {
    1: ["08:00"],
    2: ["08:00", "20:00"],
    3: ["08:00", "12:00", "18:00"],
    4: ["08:00", "12:00", "16:00", "20:00"],
}


def dose_schedule(frequency: str | None) -> list[str] | None:
    """Suggested clock times for a frequency, or None when unparsable."""
    doses = parse_doses_per_day(frequency)
    if doses is None:
        return None
    return list(DOSE_TIME_SLOTS.get(min(doses, 4), DOSE_TIME_SLOTS[4]))


def next_dose_time(
    frequency: str | None, now: datetime | None = None
) -> dict | None:
    """Next suggested dose at/after ``now``; ``{"time", "today"}`` or None."""
    schedule = dose_schedule(frequency)
    if not schedule:
        return None
    moment = now or datetime.now().astimezone()
    today = moment.strftime("%Y-%m-%d")
    for clock in schedule:
        hour, minute = (int(part) for part in clock.split(":", 1))
        candidate = moment.replace(hour=hour, minute=minute, second=0,
                                   microsecond=0)
        if candidate >= moment:
            return {"time": clock, "today": True, "date": today}
    # earliest slot tomorrow
    next_day = datetime.fromtimestamp(
        moment.timestamp() + 86400, tz=moment.tzinfo
    )
    return {"time": schedule[0], "today": False,
            "date": next_day.strftime("%Y-%m-%d")}


class DoseBrief(BaseModel):
    outcome: str
    scheduled_for: datetime | None
    taken_at: datetime | None
    note: str | None


class MedicationReminder(BaseModel):
    medication_id: UUID
    name: str
    dosage: str | None
    frequency: str | None
    route: str | None
    status: str
    started_on: date | None
    ended_on: date | None
    doses_per_day: int | None
    schedule: list[str]
    next_dose: dict | None
    days_remaining: int | None
    today_doses: list[DoseBrief] = Field(default_factory=list)


class MedicationReminderListResponse(BaseModel):
    items: list[MedicationReminder]
    count: int


@router.get(
    "/medications/reminders", response_model=MedicationReminderListResponse
)
async def list_medication_reminders(
    principal: Annotated[Principal, Depends(require_scope(READ_SCOPE))],
    owner_entity_id: UUID | None = None,
    status: str | None = "ACTIVE",
    limit: int = Query(default=50, ge=1, le=200),
) -> MedicationReminderListResponse:
    allowed_visibility = resolve_read_visibility(principal)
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
        # 今日服药记录（迁移 059 未应用时优雅降级为空）。
        doses_by_medication: dict[UUID, list[DoseBrief]] = {}
        if owner_entity_id is not None:
            try:
                dose_rows = await conn.fetch(
                    """
                    SELECT medication_id, outcome, scheduled_for, taken_at, note
                    FROM medication_doses
                    WHERE owner_entity_id = $1 AND created_at >= CURRENT_DATE
                    ORDER BY created_at
                    """,
                    owner_entity_id,
                )
                for dose in dose_rows:
                    doses_by_medication.setdefault(
                        dose["medication_id"], []
                    ).append(DoseBrief(
                        outcome=dose["outcome"],
                        scheduled_for=dose["scheduled_for"],
                        taken_at=dose["taken_at"],
                        note=dose["note"],
                    ))
            except Exception:
                doses_by_medication = {}
    today = date.today()
    items: list[MedicationReminder] = []
    for row in rows:
        meds = dict(row)
        frequency = meds.get("frequency")
        days_remaining = None
        ended_on = meds.get("ended_on")
        if ended_on is not None:
            days_remaining = max((ended_on - today).days, 0)
        items.append(MedicationReminder(
            medication_id=meds["id"],
            name=meds["name"],
            dosage=meds.get("dosage"),
            frequency=frequency,
            route=meds.get("route"),
            status=meds["status"],
            started_on=meds.get("started_on"),
            ended_on=ended_on,
            doses_per_day=parse_doses_per_day(frequency),
            schedule=dose_schedule(frequency) or [],
            next_dose=next_dose_time(frequency)
            if meds["status"] == "ACTIVE" else None,
            days_remaining=days_remaining,
            today_doses=doses_by_medication.get(meds["id"], []),
        ))
    return MedicationReminderListResponse(items=items, count=len(items))


# ---------------------------------------------------------------------------
# Appointment time slot (时段) — derived display code, pure function.
# ---------------------------------------------------------------------------
def appointment_time_slot(appointment_at: datetime) -> str:
    """MORNING / AFTERNOON / EVENING from the appointment hour."""
    hour = appointment_at.hour
    if hour < 12:
        return "MORNING"
    if hour < 18:
        return "AFTERNOON"
    return "EVENING"


# ---------------------------------------------------------------------------
# Health profile (健康档案) — one mutable row per owner (migration 059).
# ---------------------------------------------------------------------------
_PROFILE_COLUMNS = """
    owner_entity_id, blood_type, chronic_conditions, known_allergies,
    family_history, surgical_history, checkup_reports,
    primary_institution, primary_doctor, emergency_contact_name,
    emergency_contact_phone, notes, partition, visibility, verification,
    mutability, reality_mode, source_type, source_ref, created_at, updated_at
"""


class HealthProfileResponse(BaseModel):
    owner_entity_id: UUID
    blood_type: str | None
    chronic_conditions: list[str]
    known_allergies: list[str]
    family_history: list[str]
    surgical_history: list[str]
    checkup_reports: list
    primary_institution: str | None

    @field_validator("checkup_reports", mode="before")
    @classmethod
    def _decode_checkup_reports(cls, value):
        # jsonb 列：asyncpg 默认把 json/jsonb 解码成 str，这里还原成 list。
        if isinstance(value, str):
            return json.loads(value)
        return value
    primary_doctor: str | None
    emergency_contact_name: str | None
    emergency_contact_phone: str | None
    notes: str | None
    partition: str
    visibility: str
    verification: str
    mutability: str
    reality_mode: str
    source_type: str
    source_ref: str | None
    created_at: datetime
    updated_at: datetime


class HealthProfileUpsertRequest(BaseModel):
    owner_entity_id: UUID
    blood_type: str | None = Field(default=None, max_length=40)
    chronic_conditions: list[str] = Field(default_factory=list)
    known_allergies: list[str] = Field(default_factory=list)
    family_history: list[str] = Field(default_factory=list)
    surgical_history: list[str] = Field(default_factory=list)
    checkup_reports: list[dict] = Field(default_factory=list)
    primary_institution: str | None = Field(default=None, max_length=300)
    primary_doctor: str | None = Field(default=None, max_length=200)
    emergency_contact_name: str | None = Field(default=None, max_length=200)
    emergency_contact_phone: str | None = Field(default=None, max_length=60)
    notes: str | None = Field(default=None, max_length=2000)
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


@router.put("/profile", response_model=HealthProfileResponse)
async def upsert_health_profile(
    request: HealthProfileUpsertRequest,
    principal: Annotated[Principal, Depends(require_scope(WRITE_SCOPE))],
) -> HealthProfileResponse:
    check_write_labels(principal, request.visibility, request.verification)
    require_domain_scope(principal, "write", DOMAIN)
    async with database.connection() as conn:
        async with conn.transaction():
            await _require_owner(conn, request.owner_entity_id)
            row = await conn.fetchrow(
                f"""
                INSERT INTO health_profiles (
                    owner_entity_id, blood_type, chronic_conditions,
                    known_allergies, family_history, surgical_history,
                    checkup_reports, primary_institution, primary_doctor,
                    emergency_contact_name, emergency_contact_phone, notes,
                    partition, visibility, verification, mutability,
                    reality_mode, source_type, source_ref
                ) VALUES (
                    $1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,
                    'GROWTH',$13,$14,'MUTABLE',$15,'PLUGIN_EVENT',$16
                )
                ON CONFLICT (owner_entity_id) DO UPDATE SET
                    blood_type = EXCLUDED.blood_type,
                    chronic_conditions = EXCLUDED.chronic_conditions,
                    -- 过敏史是安全字段：空列表视为「未提供」，保留现值；
                    -- 更新过敏史必须显式传非空列表（防止部分更新抹掉过敏记录）。
                    known_allergies = CASE
                        WHEN $4 = '{{}}'::text[] THEN health_profiles.known_allergies
                        ELSE $4
                    END,
                    family_history = EXCLUDED.family_history,
                    surgical_history = EXCLUDED.surgical_history,
                    checkup_reports = EXCLUDED.checkup_reports,
                    primary_institution = EXCLUDED.primary_institution,
                    primary_doctor = EXCLUDED.primary_doctor,
                    emergency_contact_name = EXCLUDED.emergency_contact_name,
                    emergency_contact_phone = EXCLUDED.emergency_contact_phone,
                    notes = EXCLUDED.notes,
                    visibility = EXCLUDED.visibility,
                    verification = EXCLUDED.verification,
                    reality_mode = EXCLUDED.reality_mode,
                    source_ref = EXCLUDED.source_ref,
                    updated_at = now()
                RETURNING {_PROFILE_COLUMNS}
                """,
                request.owner_entity_id, request.blood_type,
                request.chronic_conditions, request.known_allergies,
                request.family_history, request.surgical_history,
                json.dumps(request.checkup_reports, ensure_ascii=False),
                request.primary_institution, request.primary_doctor,
                request.emergency_contact_name, request.emergency_contact_phone,
                request.notes, request.visibility, request.verification,
                request.reality_mode, request.source_ref,
            )
            await _audit(
                conn, principal, "UPSERT", "HEALTH_PROFILE",
                request.owner_entity_id,
                {"blood_type": request.blood_type,
                 "chronic_conditions": request.chronic_conditions},
            )
    return HealthProfileResponse(**dict(row))


@router.get(
    "/profile/{owner_entity_id}", response_model=HealthProfileResponse | None
)
async def get_health_profile(
    owner_entity_id: UUID,
    principal: Annotated[Principal, Depends(require_scope(READ_SCOPE))],
) -> HealthProfileResponse | None:
    allowed_visibility = resolve_read_visibility(principal)
    async with database.connection() as conn:
        row = await conn.fetchrow(
            f"""
            SELECT {_PROFILE_COLUMNS}
            FROM health_profiles
            WHERE owner_entity_id = $1 AND visibility = ANY($2::text[])
            """,
            owner_entity_id, allowed_visibility,
        )
    if row is None:
        return None
    return HealthProfileResponse(**dict(row))


# ---------------------------------------------------------------------------
# Visit history (就诊历史) — editable clinical episodes (migration 059).
# ---------------------------------------------------------------------------
_VISIT_COLUMNS = """
    id, owner_entity_id, visited_on, institution, department, doctor,
    complaint, diagnosis, treatment_plan, medicines, total_cost_cents,
    reimbursed_cents, self_pay_cents, note, visit_status, triage_note,
    triaged_at, followup_on, followup_note, closed_at, partition, visibility,
    verification, mutability, reality_mode, source_type, source_ref,
    created_at, updated_at
"""


class MedicalVisitCreateRequest(BaseModel):
    owner_entity_id: UUID
    visited_on: date | None = None
    institution: str | None = Field(default=None, max_length=300)
    department: str | None = Field(default=None, max_length=200)
    doctor: str | None = Field(default=None, max_length=200)
    complaint: str | None = Field(default=None, max_length=1000)
    diagnosis: str | None = Field(default=None, max_length=1000)
    treatment_plan: str | None = Field(default=None, max_length=2000)
    medicines: list[dict] = Field(default_factory=list)
    total_cost_cents: int = Field(default=0, ge=0, le=1_000_000_000)
    reimbursed_cents: int = Field(default=0, ge=0, le=1_000_000_000)
    self_pay_cents: int = Field(default=0, ge=0, le=1_000_000_000)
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


class MedicalVisitUpdateRequest(BaseModel):
    visited_on: date | None = None
    institution: str | None = Field(default=None, max_length=300)
    department: str | None = Field(default=None, max_length=200)
    doctor: str | None = Field(default=None, max_length=200)
    complaint: str | None = Field(default=None, max_length=1000)
    diagnosis: str | None = Field(default=None, max_length=1000)
    treatment_plan: str | None = Field(default=None, max_length=2000)
    medicines: list[dict] | None = None
    total_cost_cents: int | None = Field(default=None, ge=0, le=1_000_000_000)
    reimbursed_cents: int | None = Field(default=None, ge=0, le=1_000_000_000)
    self_pay_cents: int | None = Field(default=None, ge=0, le=1_000_000_000)
    note: str | None = Field(default=None, max_length=2000)


class MedicalVisitResponse(BaseModel):
    id: UUID
    owner_entity_id: UUID
    visited_on: date
    institution: str | None
    department: str | None
    doctor: str | None
    complaint: str | None
    diagnosis: str | None
    treatment_plan: str | None
    medicines: list
    total_cost_cents: int
    reimbursed_cents: int
    self_pay_cents: int
    note: str | None
    visit_status: str
    triage_note: str | None
    triaged_at: datetime | None
    followup_on: date | None
    followup_note: str | None
    closed_at: datetime | None
    partition: str
    visibility: str
    verification: str
    mutability: str
    reality_mode: str
    source_type: str
    source_ref: str | None
    created_at: datetime
    updated_at: datetime

    @field_validator("medicines", mode="before")
    @classmethod
    def _decode_medicines(cls, value):
        # jsonb 列：asyncpg 默认把 json/jsonb 解码成 str，这里还原成 list。
        if isinstance(value, str):
            return json.loads(value)
        return value


class MedicalVisitListResponse(BaseModel):
    items: list[MedicalVisitResponse]
    count: int


@router.post("/visits", response_model=MedicalVisitResponse)
async def create_medical_visit(
    request: MedicalVisitCreateRequest,
    principal: Annotated[Principal, Depends(require_scope(WRITE_SCOPE))],
) -> MedicalVisitResponse:
    check_write_labels(principal, request.visibility, request.verification)
    require_domain_scope(principal, "write", DOMAIN)
    visit_id = uuid4()
    visited_on = request.visited_on or date.today()
    async with database.connection() as conn:
        async with conn.transaction():
            await _require_owner(conn, request.owner_entity_id)
            row = await conn.fetchrow(
                f"""
                INSERT INTO medical_visits (
                    id, owner_entity_id, visited_on, institution, department,
                    doctor, complaint, diagnosis, treatment_plan, medicines,
                    total_cost_cents, reimbursed_cents, self_pay_cents, note,
                    partition, visibility, verification, mutability,
                    reality_mode, source_type, source_ref
                ) VALUES (
                    $1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,
                    'GROWTH',$15,$16,'MUTABLE',$17,'PLUGIN_EVENT',$18
                )
                RETURNING {_VISIT_COLUMNS}
                """,
                visit_id, request.owner_entity_id, visited_on,
                request.institution, request.department, request.doctor,
                request.complaint, request.diagnosis, request.treatment_plan,
                json.dumps(request.medicines, ensure_ascii=False),
                request.total_cost_cents, request.reimbursed_cents,
                request.self_pay_cents, request.note, request.visibility,
                request.verification, request.reality_mode, request.source_ref,
            )
            await _audit(
                conn, principal, "CREATE", "MEDICAL_VISIT", visit_id,
                {"visited_on": visited_on.isoformat(),
                 "institution": request.institution,
                 "diagnosis": request.diagnosis},
            )
    return MedicalVisitResponse(**dict(row))


@router.get("/visits", response_model=MedicalVisitListResponse)
async def list_medical_visits(
    principal: Annotated[Principal, Depends(require_scope(READ_SCOPE))],
    owner_entity_id: UUID | None = None,
    institution: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = Query(default=50, ge=1, le=200),
) -> MedicalVisitListResponse:
    allowed_visibility = resolve_read_visibility(principal)
    conditions = ["visibility = ANY($1::text[])"]
    args: list[object] = [allowed_visibility]
    next_arg = 2
    if owner_entity_id is not None:
        conditions.append(f"owner_entity_id = ${next_arg}")
        args.append(owner_entity_id)
        next_arg += 1
    if institution is not None:
        conditions.append(f"institution = ${next_arg}")
        args.append(institution)
        next_arg += 1
    if date_from is not None:
        conditions.append(f"visited_on >= ${next_arg}")
        args.append(date_from)
        next_arg += 1
    if date_to is not None:
        conditions.append(f"visited_on <= ${next_arg}")
        args.append(date_to)
        next_arg += 1
    args.append(limit)
    async with database.connection() as conn:
        rows = await conn.fetch(
            f"""
            SELECT {_VISIT_COLUMNS}
            FROM medical_visits
            WHERE {' AND '.join(conditions)}
            ORDER BY visited_on DESC, created_at DESC
            LIMIT ${next_arg}
            """,
            *args,
        )
    return MedicalVisitListResponse(
        items=[MedicalVisitResponse(**dict(row)) for row in rows],
        count=len(rows),
    )


@router.get("/visits/{visit_id}", response_model=MedicalVisitResponse)
async def get_medical_visit(
    visit_id: UUID,
    principal: Annotated[Principal, Depends(require_scope(READ_SCOPE))],
) -> MedicalVisitResponse:
    allowed_visibility = resolve_read_visibility(principal)
    async with database.connection() as conn:
        row = await conn.fetchrow(
            f"""
            SELECT {_VISIT_COLUMNS}
            FROM medical_visits
            WHERE id = $1 AND visibility = ANY($2::text[])
            """,
            visit_id, allowed_visibility,
        )
    if row is None:
        raise HTTPException(status_code=404, detail="medical_visit_not_found")
    return MedicalVisitResponse(**dict(row))


@router.patch("/visits/{visit_id}", response_model=MedicalVisitResponse)
async def update_medical_visit(
    visit_id: UUID,
    request: MedicalVisitUpdateRequest,
    principal: Annotated[Principal, Depends(require_scope(WRITE_SCOPE))],
) -> MedicalVisitResponse:
    require_domain_scope(principal, "write", DOMAIN)
    updates = request.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(status_code=422, detail="no_fields_to_update")
    assignments = ", ".join(f"{key} = ${idx}" for idx, key in enumerate(updates, start=2))
    values: list[object] = []
    for key, value in updates.items():
        # medicines 是 jsonb：asyncpg 会把 list 编成数组，必须显式转 JSON 文本。
        if key == "medicines" and isinstance(value, list):
            value = json.dumps(value, ensure_ascii=False)
        values.append(value)
    args: list[object] = [visit_id, *values]
    async with database.connection() as conn:
        async with conn.transaction():
            current = await conn.fetchrow(
                "SELECT mutability FROM medical_visits WHERE id = $1 FOR UPDATE",
                visit_id,
            )
            if current is None:
                raise HTTPException(status_code=404, detail="medical_visit_not_found")
            if current["mutability"] in {"IMMUTABLE", "APPEND_ONLY"}:
                raise HTTPException(status_code=409, detail="visit_is_not_mutable")
            row = await conn.fetchrow(
                f"""
                UPDATE medical_visits
                SET {assignments}, updated_at = now()
                WHERE id = $1
                RETURNING {_VISIT_COLUMNS}
                """,
                *args,
            )
            await _audit(
                conn, principal, "UPDATE", "MEDICAL_VISIT", visit_id,
                {"fields": sorted(updates)},
            )
    return MedicalVisitResponse(**dict(row))


# ---------------------------------------------------------------------------
# Medication doses (服药记录) — closes the reminder loop (migration 059).
# ---------------------------------------------------------------------------
_DOSE_COLUMNS = """
    id, medication_id, owner_entity_id, scheduled_for, taken_at, outcome,
    note, partition, visibility, verification, mutability, reality_mode,
    source_type, source_ref, created_at, updated_at
"""


class MedicationDoseCreateRequest(BaseModel):
    scheduled_for: datetime | None = None
    taken_at: datetime | None = None
    outcome: Literal["TAKEN", "SKIPPED", "MISSED", "LATE"] = "TAKEN"
    note: str | None = Field(default=None, max_length=1000)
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


class MedicationDoseResponse(BaseModel):
    id: UUID
    medication_id: UUID
    owner_entity_id: UUID
    scheduled_for: datetime | None
    taken_at: datetime | None
    outcome: str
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


class MedicationDoseListResponse(BaseModel):
    items: list[MedicationDoseResponse]
    count: int


@router.post(
    "/medications/{medication_id}/doses", response_model=MedicationDoseResponse
)
async def create_medication_dose(
    medication_id: UUID,
    request: MedicationDoseCreateRequest,
    principal: Annotated[Principal, Depends(require_scope(WRITE_SCOPE))],
) -> MedicationDoseResponse:
    check_write_labels(principal, request.visibility, request.verification)
    require_domain_scope(principal, "write", DOMAIN)
    allowed_visibility = resolve_read_visibility(principal)
    dose_id = uuid4()
    async with database.connection() as conn:
        async with conn.transaction():
            medication = await conn.fetchrow(
                """
                SELECT owner_entity_id FROM medications
                WHERE id = $1 AND visibility = ANY($2::text[])
                """,
                medication_id, allowed_visibility,
            )
            if medication is None:
                raise HTTPException(status_code=404, detail="medication_not_found")
            row = await conn.fetchrow(
                f"""
                INSERT INTO medication_doses (
                    id, medication_id, owner_entity_id, scheduled_for, taken_at,
                    outcome, note, partition, visibility, verification,
                    mutability, reality_mode, source_type, source_ref
                ) VALUES (
                    $1,$2,$3,$4,$5,$6,$7,
                    'GROWTH',$8,$9,'MUTABLE',$10,'PLUGIN_EVENT',$11
                )
                RETURNING {_DOSE_COLUMNS}
                """,
                dose_id, medication_id, medication["owner_entity_id"],
                request.scheduled_for, request.taken_at, request.outcome,
                request.note, request.visibility, request.verification,
                request.reality_mode, request.source_ref,
            )
            await _audit(
                conn, principal, "CREATE", "MEDICATION_DOSE", dose_id,
                {"medication_id": str(medication_id), "outcome": request.outcome},
            )
    return MedicationDoseResponse(**dict(row))


@router.get("/doses", response_model=MedicationDoseListResponse)
async def list_medication_doses(
    principal: Annotated[Principal, Depends(require_scope(READ_SCOPE))],
    owner_entity_id: UUID | None = None,
    medication_id: UUID | None = None,
    limit: int = Query(default=50, ge=1, le=200),
) -> MedicationDoseListResponse:
    allowed_visibility = resolve_read_visibility(principal)
    conditions = ["visibility = ANY($1::text[])"]
    args: list[object] = [allowed_visibility]
    next_arg = 2
    if owner_entity_id is not None:
        conditions.append(f"owner_entity_id = ${next_arg}")
        args.append(owner_entity_id)
        next_arg += 1
    if medication_id is not None:
        conditions.append(f"medication_id = ${next_arg}")
        args.append(medication_id)
        next_arg += 1
    args.append(limit)
    async with database.connection() as conn:
        rows = await conn.fetch(
            f"""
            SELECT {_DOSE_COLUMNS}
            FROM medication_doses
            WHERE {' AND '.join(conditions)}
            ORDER BY created_at DESC
            LIMIT ${next_arg}
            """,
            *args,
        )
    return MedicationDoseListResponse(
        items=[MedicationDoseResponse(**dict(row)) for row in rows],
        count=len(rows),
    )


# ---------------------------------------------------------------------------
# Module summary (总览) — one round-trip aggregation for dashboards.
# Degrades gracefully when migration 059 objects are not present yet.
# ---------------------------------------------------------------------------
class UpcomingAppointmentBrief(BaseModel):
    id: UUID
    appointment_at: datetime
    department: str | None
    doctor: str | None
    institution: str | None
    status: str
    time_slot: str


class ActiveMedicationBrief(BaseModel):
    id: UUID
    name: str
    dosage: str | None
    frequency: str | None
    status: str
    doses_per_day: int | None
    next_dose: dict | None


class RecentVisitBrief(BaseModel):
    id: UUID
    visited_on: date
    institution: str | None
    department: str | None
    diagnosis: str | None
    total_cost_cents: int
    self_pay_cents: int


class HealthSummaryResponse(BaseModel):
    owner_entity_id: UUID | None
    record_count: int
    upcoming_appointment_count: int
    active_medication_count: int
    visit_count: int | None
    upcoming_appointments: list[UpcomingAppointmentBrief]
    active_medications: list[ActiveMedicationBrief]
    recent_visits: list[RecentVisitBrief]
    latest_vitals: list[VitalItem]
    profile: HealthProfileResponse | None
    degraded: list[str]
    # --- 062 运营式扩展（迁移未应用时降级为空/0） ---
    visit_pipeline: dict[str, int]
    active_prescriptions: int | None
    vital_alerts: list[VitalAlertItem]
    adherence_average: float | None


@router.get("/summary", response_model=HealthSummaryResponse)
async def health_summary(
    principal: Annotated[Principal, Depends(require_scope(READ_SCOPE))],
    owner_entity_id: UUID | None = None,
) -> HealthSummaryResponse:
    allowed_visibility = resolve_read_visibility(principal)
    degraded: list[str] = []
    # parameter convention for every query below:
    #   $1 = allowed_visibility, $2 = owner_entity_id (only when provided),
    #   vitals add $2 = marker so owner shifts to $3 there.
    owner_filter = " AND owner_entity_id = $2" if owner_entity_id is not None else ""
    owner_args: list[object] = (
        [owner_entity_id] if owner_entity_id is not None else []
    )

    async with database.connection() as conn:
        record_count = await conn.fetchval(
            f"SELECT count(*) FROM health_records "
            f"WHERE visibility = ANY($1::text[]){owner_filter}",
            allowed_visibility, *owner_args,
        )
        upcoming_count = await conn.fetchval(
            f"SELECT count(*) FROM medical_appointments "
            f"WHERE visibility = ANY($1::text[]) "
            f"AND status IN ('SCHEDULED','CONFIRMED') "
            f"AND appointment_at >= now(){owner_filter}",
            allowed_visibility, *owner_args,
        )
        active_med_count = await conn.fetchval(
            f"SELECT count(*) FROM medications "
            f"WHERE visibility = ANY($1::text[]) AND status = 'ACTIVE'"
            f"{owner_filter}",
            allowed_visibility, *owner_args,
        )
        upcoming = await conn.fetch(
            f"""
            SELECT id, appointment_at, department, doctor, institution, status
            FROM medical_appointments
            WHERE visibility = ANY($1::text[])
              AND status IN ('SCHEDULED','CONFIRMED')
              AND appointment_at >= now()
              {owner_filter}
            ORDER BY appointment_at ASC
            LIMIT 5
            """,
            allowed_visibility, *owner_args,
        )
        active_meds = await conn.fetch(
            f"""
            SELECT id, name, dosage, frequency, status
            FROM medications
            WHERE visibility = ANY($1::text[]) AND status = 'ACTIVE'
              {owner_filter}
            ORDER BY created_at DESC
            LIMIT 5
            """,
            allowed_visibility, *owner_args,
        )
        visit_count: int | None = None
        recent_visits: list[dict] = []
        try:
            visit_count = await conn.fetchval(
                f"SELECT count(*) FROM medical_visits "
                f"WHERE visibility = ANY($1::text[]){owner_filter}",
                allowed_visibility, *owner_args,
            )
            visit_rows = await conn.fetch(
                f"""
                SELECT id, visited_on, institution, department, diagnosis,
                       total_cost_cents, self_pay_cents
                FROM medical_visits
                WHERE visibility = ANY($1::text[]){owner_filter}
                ORDER BY visited_on DESC, created_at DESC
                LIMIT 3
                """,
                allowed_visibility, *owner_args,
            )
            recent_visits = [dict(row) for row in visit_rows]
        except Exception:
            degraded.append("medical_visits")

        vital_owner_filter = (
            " AND owner_entity_id = $3" if owner_entity_id is not None else ""
        )
        vital_rows = await conn.fetch(
            f"""
            SELECT {_RECORD_COLUMNS}
            FROM health_records
            WHERE visibility = ANY($1::text[])
              AND record_type = 'OTHER'
              AND description LIKE $2
              {vital_owner_filter}
            ORDER BY created_at DESC
            LIMIT 5
            """,
            allowed_visibility, VITAL_MARKER + "%", *owner_args,
        )
        profile_row = None
        try:
            if owner_entity_id is not None:
                profile_row = await conn.fetchrow(
                    f"""
                    SELECT {_PROFILE_COLUMNS}
                    FROM health_profiles
                    WHERE owner_entity_id = $1
                      AND visibility = ANY($2::text[])
                    """,
                    owner_entity_id, allowed_visibility,
                )
            else:
                profile_row = await conn.fetchrow(
                    f"""
                    SELECT {_PROFILE_COLUMNS}
                    FROM health_profiles
                    WHERE visibility = ANY($1::text[])
                    LIMIT 1
                    """,
                    allowed_visibility,
                )
        except Exception:
            degraded.append("health_profiles")

        # --- 062 运营式扩展：流程管道 / 处方 / 体征预警 / 依从性 ---
        visit_pipeline: dict[str, int] = {}
        active_prescriptions: int | None = None
        vital_alerts: list[VitalAlertItem] = []
        adherence_average: float | None = None
        try:
            pipeline_rows = await conn.fetch(
                f"""
                SELECT visit_status, count(*) AS n
                FROM medical_visits
                WHERE visibility = ANY($1::text[]){owner_filter}
                GROUP BY visit_status
                """,
                allowed_visibility, *owner_args,
            )
            visit_pipeline = {row["visit_status"]: int(row["n"]) for row in pipeline_rows}
        except Exception:
            degraded.append("visit_pipeline")
        try:
            active_prescriptions = await conn.fetchval(
                f"""
                SELECT count(*) FROM prescriptions
                WHERE status = 'ACTIVE'
                  AND visibility = ANY($1::text[]){owner_filter}
                """,
                allowed_visibility, *owner_args,
            )
        except Exception:
            degraded.append("prescriptions")
        try:
            vital_alerts = await _collect_vital_alerts(
                conn, allowed_visibility, owner_entity_id, 7
            )
        except Exception:
            degraded.append("vital_alerts")
        try:
            today = date.today()
            rate_rows: list[float] = []
            med_rows = await conn.fetch(
                f"""
                SELECT id, frequency, started_on
                FROM medications
                WHERE visibility = ANY($1::text[]) AND status = 'ACTIVE'
                  {owner_filter}
                LIMIT 20
                """,
                allowed_visibility, *owner_args,
            )
            for med in med_rows:
                started_on = med["started_on"]
                window_days = 30
                if started_on is not None:
                    window_days = min(30, max((today - started_on).days + 1, 1))
                dose_rows = await conn.fetch(
                    """
                    SELECT outcome, count(*) AS n
                    FROM medication_doses
                    WHERE medication_id = $1
                      AND created_at >= CURRENT_DATE - ($2::int * interval '1 day')
                    GROUP BY outcome
                    """,
                    med["id"], window_days - 1,
                )
                counts = {row["outcome"]: int(row["n"]) for row in dose_rows}
                stats = compute_adherence(
                    parse_doses_per_day(med["frequency"]), window_days,
                    counts.get("TAKEN", 0), counts.get("LATE", 0),
                    counts.get("SKIPPED", 0), counts.get("MISSED", 0),
                )
                if stats["adherence_rate"] is not None:
                    rate_rows.append(stats["adherence_rate"])
            adherence_average = (
                round(sum(rate_rows) / len(rate_rows), 4) if rate_rows else None
            )
        except Exception:
            degraded.append("adherence")

    latest_vitals = [
        item for item in (parse_vital_record(dict(row)) for row in vital_rows)
        if item is not None
    ]
    return HealthSummaryResponse(
        owner_entity_id=owner_entity_id,
        record_count=int(record_count or 0),
        upcoming_appointment_count=int(upcoming_count or 0),
        active_medication_count=int(active_med_count or 0),
        visit_count=visit_count,
        upcoming_appointments=[
            UpcomingAppointmentBrief(
                id=row["id"], appointment_at=row["appointment_at"],
                department=row["department"], doctor=row["doctor"],
                institution=row["institution"], status=row["status"],
                time_slot=appointment_time_slot(row["appointment_at"]),
            )
            for row in upcoming
        ],
        active_medications=[
            ActiveMedicationBrief(
                id=row["id"], name=row["name"], dosage=row["dosage"],
                frequency=row["frequency"], status=row["status"],
                doses_per_day=parse_doses_per_day(row["frequency"]),
                next_dose=next_dose_time(row["frequency"]),
            )
            for row in active_meds
        ],
        recent_visits=[RecentVisitBrief(**visit) for visit in recent_visits],
        latest_vitals=[VitalItem(**item) for item in latest_vitals],
        profile=(HealthProfileResponse(**dict(profile_row))
                 if profile_row is not None else None),
        degraded=degraded,
        visit_pipeline=visit_pipeline,
        active_prescriptions=active_prescriptions,
        vital_alerts=vital_alerts,
        adherence_average=adherence_average,
    )


# ---------------------------------------------------------------------------
# Visit flow state machine (就诊流程：挂号→分诊→就诊→开方→取药→复查→关闭)
#
# Pure transition table; endpoints below enforce it row-by-row under
# ``SELECT ... FOR UPDATE`` so concurrent operators cannot fork an episode.
# ---------------------------------------------------------------------------
VISIT_STAGES: tuple[str, ...] = (
    "REGISTERED", "TRIAGED", "IN_CONSULT", "PRESCRIBED",
    "DISPENSED", "FOLLOWUP_DUE", "CLOSED",
)

VISIT_TRANSITIONS: dict[str, set[str]] = {
    "REGISTERED": {"TRIAGED"},
    "TRIAGED": {"IN_CONSULT"},
    "IN_CONSULT": {"PRESCRIBED", "CLOSED"},          # 无需处方也可直接关闭
    "PRESCRIBED": {"DISPENSED", "FOLLOWUP_DUE", "CLOSED"},
    "DISPENSED": {"FOLLOWUP_DUE", "CLOSED"},
    "FOLLOWUP_DUE": {"CLOSED"},
    "CLOSED": set(),
}


def validate_visit_transition(current: str, target: str) -> bool:
    """Forward-only stage transitions; unknown stages are rejected."""
    return target in VISIT_TRANSITIONS.get(current, set())


def next_visit_stages(current: str) -> list[str]:
    return sorted(VISIT_TRANSITIONS.get(current, set()), key=VISIT_STAGES.index)


class VisitActionError(HealthDomainRuleError):
    """Visit stage violation carrying a machine-readable code."""


async def _load_visit_for_update(conn, visit_id: UUID) -> dict:
    row = await conn.fetchrow(
        """
        SELECT id, owner_entity_id, visit_status, mutability
        FROM medical_visits
        WHERE id = $1
        FOR UPDATE
        """,
        visit_id,
    )
    if row is None:
        raise HTTPException(status_code=404, detail="medical_visit_not_found")
    if row["mutability"] in {"IMMUTABLE", "APPEND_ONLY"}:
        raise HTTPException(status_code=409, detail="visit_is_not_mutable")
    return dict(row)


class VisitTriageRequest(BaseModel):
    note: str | None = Field(default=None, max_length=2000)


class VisitConsultRequest(BaseModel):
    complaint: str | None = Field(default=None, max_length=1000)
    diagnosis: str | None = Field(default=None, max_length=1000)
    treatment_plan: str | None = Field(default=None, max_length=2000)


class PrescriptionItemCreate(BaseModel):
    name: str = Field(min_length=1, max_length=300)
    dosage: str | None = Field(default=None, max_length=200)
    frequency: str | None = Field(default=None, max_length=200)
    route: str | None = Field(default=None, max_length=100)
    quantity: int = Field(default=1, ge=0, le=999)
    medication_id: UUID | None = None


class VisitPrescribeRequest(BaseModel):
    diagnosis: str | None = Field(default=None, max_length=1000)
    treatment_plan: str | None = Field(default=None, max_length=2000)
    note: str | None = Field(default=None, max_length=2000)
    items: list[PrescriptionItemCreate] = Field(min_length=1)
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
    def validate_items_not_blank(self):
        for item in self.items:
            if not item.name.strip():
                raise ValueError("prescription_item_name_blank")
        return self


class VisitFollowupRequest(BaseModel):
    followup_on: date | None = None
    note: str | None = Field(default=None, max_length=2000)


class PrescriptionItemResponse(BaseModel):
    id: UUID
    prescription_id: UUID
    medication_id: UUID | None
    name: str
    dosage: str | None
    frequency: str | None
    route: str | None
    quantity: int
    dispensed: bool
    dispensed_at: datetime | None


class PrescriptionResponse(BaseModel):
    id: UUID
    visit_id: UUID | None
    owner_entity_id: UUID
    status: str
    prescribed_on: date
    note: str | None
    items: list[PrescriptionItemResponse]
    created_at: datetime
    updated_at: datetime


class PrescriptionListResponse(BaseModel):
    items: list[PrescriptionResponse]
    count: int


_PRESCRIPTION_COLUMNS = """
    id, visit_id, owner_entity_id, status, prescribed_on, note,
    partition, visibility, verification, mutability, reality_mode,
    source_type, source_ref, created_at, updated_at
"""
_PRESCRIPTION_ITEM_COLUMNS = """
    id, prescription_id, medication_id, name, dosage, frequency, route,
    quantity, dispensed, dispensed_at
"""


async def _fetch_prescriptions(conn, where: str, args: list, order: str) -> list[PrescriptionResponse]:
    # 约定：where 由调用方拼好（含 WHERE 关键字），这里不再重复添加。
    rows = await conn.fetch(
        f"SELECT {_PRESCRIPTION_COLUMNS} FROM prescriptions {where} {order}",
        *args,
    )
    if not rows:
        return []
    rx_ids = [row["id"] for row in rows]
    item_rows = await conn.fetch(
        f"""
        SELECT {_PRESCRIPTION_ITEM_COLUMNS}
        FROM prescription_items
        WHERE prescription_id = ANY($1::uuid[])
        ORDER BY created_at
        """,
        rx_ids,
    )
    by_rx: dict[UUID, list[PrescriptionItemResponse]] = {}
    for item in item_rows:
        by_rx.setdefault(item["prescription_id"], []).append(
            PrescriptionItemResponse(**dict(item))
        )
    return [
        PrescriptionResponse(
            **{**dict(row), "items": by_rx.get(row["id"], [])}
        )
        for row in rows
    ]


@router.post("/visits/{visit_id}/triage", response_model=MedicalVisitResponse)
async def triage_visit(
    visit_id: UUID,
    request: VisitTriageRequest,
    principal: Annotated[Principal, Depends(require_scope(WRITE_SCOPE))],
) -> MedicalVisitResponse:
    require_domain_scope(principal, "write", DOMAIN)
    async with database.connection() as conn:
        async with conn.transaction():
            visit = await _load_visit_for_update(conn, visit_id)
            if not validate_visit_transition(visit["visit_status"], "TRIAGED"):
                raise HTTPException(
                    status_code=409,
                    detail=f"invalid_visit_transition:{visit['visit_status']}->TRIAGED",
                )
            row = await conn.fetchrow(
                f"""
                UPDATE medical_visits
                SET visit_status = 'TRIAGED', triage_note = $2,
                    triaged_at = now(), updated_at = now()
                WHERE id = $1
                RETURNING {_VISIT_COLUMNS}
                """,
                visit_id, request.note,
            )
            await _audit(
                conn, principal, "TRIAGE", "MEDICAL_VISIT", visit_id,
                {"note": request.note},
            )
    return MedicalVisitResponse(**dict(row))


@router.post("/visits/{visit_id}/consult", response_model=MedicalVisitResponse)
async def consult_visit(
    visit_id: UUID,
    request: VisitConsultRequest,
    principal: Annotated[Principal, Depends(require_scope(WRITE_SCOPE))],
) -> MedicalVisitResponse:
    require_domain_scope(principal, "write", DOMAIN)
    async with database.connection() as conn:
        async with conn.transaction():
            visit = await _load_visit_for_update(conn, visit_id)
            if not validate_visit_transition(visit["visit_status"], "IN_CONSULT"):
                raise HTTPException(
                    status_code=409,
                    detail=f"invalid_visit_transition:{visit['visit_status']}->IN_CONSULT",
                )
            row = await conn.fetchrow(
                f"""
                UPDATE medical_visits
                SET visit_status = 'IN_CONSULT',
                    complaint = COALESCE($2, complaint),
                    diagnosis = COALESCE($3, diagnosis),
                    treatment_plan = COALESCE($4, treatment_plan),
                    updated_at = now()
                WHERE id = $1
                RETURNING {_VISIT_COLUMNS}
                """,
                visit_id, request.complaint, request.diagnosis,
                request.treatment_plan,
            )
            await _audit(
                conn, principal, "CONSULT", "MEDICAL_VISIT", visit_id,
                {"diagnosis": request.diagnosis},
            )
    return MedicalVisitResponse(**dict(row))


class VisitPrescribeResponse(BaseModel):
    visit: MedicalVisitResponse
    prescription: PrescriptionResponse


@router.post("/visits/{visit_id}/prescribe", response_model=VisitPrescribeResponse)
async def prescribe_visit(
    visit_id: UUID,
    request: VisitPrescribeRequest,
    principal: Annotated[Principal, Depends(require_scope(WRITE_SCOPE))],
) -> VisitPrescribeResponse:
    check_write_labels(principal, request.visibility, request.verification)
    require_domain_scope(principal, "write", DOMAIN)
    async with database.connection() as conn:
        async with conn.transaction():
            visit = await _load_visit_for_update(conn, visit_id)
            if not validate_visit_transition(visit["visit_status"], "PRESCRIBED"):
                raise HTTPException(
                    status_code=409,
                    detail=f"invalid_visit_transition:{visit['visit_status']}->PRESCRIBED",
                )
            prescription_id = uuid4()
            await conn.execute(
                """
                INSERT INTO prescriptions (
                    id, visit_id, owner_entity_id, status, prescribed_on, note,
                    partition, visibility, verification, mutability,
                    reality_mode, source_type, source_ref
                ) VALUES (
                    $1,$2,$3,'ACTIVE',CURRENT_DATE,$4,
                    'GROWTH',$5,$6,'MUTABLE',$7,'PLUGIN_EVENT',$8
                )
                """,
                prescription_id, visit_id, visit["owner_entity_id"],
                request.note, request.visibility, request.verification,
                request.reality_mode, request.source_ref,
            )
            for item in request.items:
                await conn.execute(
                    """
                    INSERT INTO prescription_items (
                        prescription_id, medication_id, name, dosage, frequency,
                        route, quantity, partition, visibility, verification,
                        mutability, reality_mode, source_type
                    ) VALUES (
                        $1,$2,$3,$4,$5,$6,$7,
                        'GROWTH',$8,$9,'MUTABLE',$10,'PLUGIN_EVENT'
                    )
                    """,
                    prescription_id, item.medication_id, item.name,
                    item.dosage, item.frequency, item.route, item.quantity,
                    request.visibility, request.verification,
                    request.reality_mode,
                )
            row = await conn.fetchrow(
                f"""
                UPDATE medical_visits
                SET visit_status = 'PRESCRIBED',
                    diagnosis = COALESCE($2, diagnosis),
                    treatment_plan = COALESCE($3, treatment_plan),
                    updated_at = now()
                WHERE id = $1
                RETURNING {_VISIT_COLUMNS}
                """,
                visit_id, request.diagnosis, request.treatment_plan,
            )
            await _audit(
                conn, principal, "PRESCRIBE", "MEDICAL_VISIT", visit_id,
                {"prescription_id": str(prescription_id),
                 "items": len(request.items)},
            )
            prescriptions = await _fetch_prescriptions(
                conn, "WHERE id = $1", [prescription_id], "LIMIT 1"
            )
    return VisitPrescribeResponse(
        visit=MedicalVisitResponse(**dict(row)),
        prescription=prescriptions[0],
    )


class DispenseResponse(BaseModel):
    visit: MedicalVisitResponse
    prescription_id: UUID
    dispensed_count: int
    medication_ids: list[UUID]


@router.post("/visits/{visit_id}/dispense", response_model=DispenseResponse)
async def dispense_visit(
    visit_id: UUID,
    principal: Annotated[Principal, Depends(require_scope(WRITE_SCOPE))],
) -> DispenseResponse:
    """药房取药：发药＋把处方明细落成在用药物（打通提醒/依从性）。"""
    require_domain_scope(principal, "write", DOMAIN)
    async with database.connection() as conn:
        async with conn.transaction():
            visit = await _load_visit_for_update(conn, visit_id)
            if not validate_visit_transition(visit["visit_status"], "DISPENSED"):
                raise HTTPException(
                    status_code=409,
                    detail=f"invalid_visit_transition:{visit['visit_status']}->DISPENSED",
                )
            prescription = await conn.fetchrow(
                """
                SELECT id, status, visibility, reality_mode
                FROM prescriptions
                WHERE visit_id = $1 AND status = 'ACTIVE'
                ORDER BY created_at DESC
                LIMIT 1
                FOR UPDATE
                """,
                visit_id,
            )
            if prescription is None:
                raise HTTPException(status_code=409, detail="no_active_prescription")
            items = await conn.fetch(
                """
                SELECT id, name, dosage, frequency, route, dispensed
                FROM prescription_items
                WHERE prescription_id = $1
                ORDER BY created_at
                FOR UPDATE
                """,
                prescription["id"],
            )
            if not items or all(item["dispensed"] for item in items):
                raise HTTPException(
                    status_code=409, detail="prescription_already_dispensed"
                )
            await conn.execute(
                """
                UPDATE prescriptions
                SET status = 'DISPENSED', updated_at = now()
                WHERE id = $1
                """,
                prescription["id"],
            )
            medication_ids: list[UUID] = []
            for item in items:
                if item["dispensed"]:
                    continue
                medication_id = uuid4()
                # 先落 medications 行，再回填明细外键（medication_id FK 约束）。
                await conn.execute(
                    """
                    INSERT INTO medications (
                        id, owner_entity_id, name, dosage, frequency, route,
                        started_on, status, partition, visibility, verification,
                        mutability, reality_mode, source_type, source_ref
                    ) VALUES (
                        $1,$2,$3,$4,$5,$6,CURRENT_DATE,'ACTIVE',
                        'GROWTH',$7,'CONFIRMED_BY_ADMIN','MUTABLE',$8,
                        'PLUGIN_EVENT',$9
                    )
                    """,
                    medication_id, visit["owner_entity_id"], item["name"],
                    item["dosage"], item["frequency"], item["route"],
                    prescription["visibility"], prescription["reality_mode"],
                    f"prescription:{prescription['id']}",
                )
                await conn.execute(
                    """
                    UPDATE prescription_items
                    SET dispensed = true, dispensed_at = now(),
                        medication_id = $2, updated_at = now()
                    WHERE id = $1
                    """,
                    item["id"], medication_id,
                )
                medication_ids.append(medication_id)
            row = await conn.fetchrow(
                f"""
                UPDATE medical_visits
                SET visit_status = 'DISPENSED', updated_at = now()
                WHERE id = $1
                RETURNING {_VISIT_COLUMNS}
                """,
                visit_id,
            )
            await _audit(
                conn, principal, "DISPENSE", "MEDICAL_VISIT", visit_id,
                {"prescription_id": str(prescription["id"]),
                 "dispensed_count": len(medication_ids)},
            )
    return DispenseResponse(
        visit=MedicalVisitResponse(**dict(row)),
        prescription_id=prescription["id"],
        dispensed_count=len(medication_ids),
        medication_ids=medication_ids,
    )


@router.post("/visits/{visit_id}/followup", response_model=MedicalVisitResponse)
async def schedule_visit_followup(
    visit_id: UUID,
    request: VisitFollowupRequest,
    principal: Annotated[Principal, Depends(require_scope(WRITE_SCOPE))],
) -> MedicalVisitResponse:
    require_domain_scope(principal, "write", DOMAIN)
    followup_on = request.followup_on or date.today()
    async with database.connection() as conn:
        async with conn.transaction():
            visit = await _load_visit_for_update(conn, visit_id)
            if not validate_visit_transition(visit["visit_status"], "FOLLOWUP_DUE"):
                raise HTTPException(
                    status_code=409,
                    detail=f"invalid_visit_transition:{visit['visit_status']}->FOLLOWUP_DUE",
                )
            row = await conn.fetchrow(
                f"""
                UPDATE medical_visits
                SET visit_status = 'FOLLOWUP_DUE', followup_on = $2,
                    followup_note = $3, updated_at = now()
                WHERE id = $1
                RETURNING {_VISIT_COLUMNS}
                """,
                visit_id, followup_on, request.note,
            )
            await _audit(
                conn, principal, "FOLLOWUP", "MEDICAL_VISIT", visit_id,
                {"followup_on": followup_on.isoformat()},
            )
    return MedicalVisitResponse(**dict(row))


@router.post("/visits/{visit_id}/close", response_model=MedicalVisitResponse)
async def close_visit(
    visit_id: UUID,
    principal: Annotated[Principal, Depends(require_scope(WRITE_SCOPE))],
) -> MedicalVisitResponse:
    require_domain_scope(principal, "write", DOMAIN)
    async with database.connection() as conn:
        async with conn.transaction():
            visit = await _load_visit_for_update(conn, visit_id)
            if not validate_visit_transition(visit["visit_status"], "CLOSED"):
                raise HTTPException(
                    status_code=409,
                    detail=f"invalid_visit_transition:{visit['visit_status']}->CLOSED",
                )
            row = await conn.fetchrow(
                f"""
                UPDATE medical_visits
                SET visit_status = 'CLOSED', closed_at = now(), updated_at = now()
                WHERE id = $1
                RETURNING {_VISIT_COLUMNS}
                """,
                visit_id,
            )
            await _audit(
                conn, principal, "CLOSE", "MEDICAL_VISIT", visit_id,
                {"closed_from": visit["visit_status"]},
            )
    return MedicalVisitResponse(**dict(row))


class JourneyTimelineEvent(BaseModel):
    action: str
    resource_type: str
    outcome: str
    metadata: dict | None
    created_at: datetime

    @field_validator("metadata", mode="before")
    @classmethod
    def _decode_metadata(cls, value):
        # audit_events.metadata 是 jsonb：asyncpg 默认解码成 str。
        if isinstance(value, str):
            return json.loads(value)
        return value


class VisitJourneyResponse(BaseModel):
    visit: MedicalVisitResponse
    prescriptions: list[PrescriptionResponse]
    timeline: list[JourneyTimelineEvent]


@router.get("/visits/{visit_id}/journey", response_model=VisitJourneyResponse)
async def visit_journey(
    visit_id: UUID,
    principal: Annotated[Principal, Depends(require_scope(READ_SCOPE))],
) -> VisitJourneyResponse:
    """完整就医链：就诊单＋处方明细＋审计时间线。"""
    allowed_visibility = resolve_read_visibility(principal)
    async with database.connection() as conn:
        visit_row = await conn.fetchrow(
            f"""
            SELECT {_VISIT_COLUMNS}
            FROM medical_visits
            WHERE id = $1 AND visibility = ANY($2::text[])
            """,
            visit_id, allowed_visibility,
        )
        if visit_row is None:
            raise HTTPException(status_code=404, detail="medical_visit_not_found")
        prescriptions = await _fetch_prescriptions(
            conn, "WHERE visit_id = $1", [visit_id], "ORDER BY created_at"
        )
        timeline_rows = await conn.fetch(
            """
            SELECT action, resource_type, outcome, metadata,
                   occurred_at AS created_at
            FROM audit_events
            WHERE resource_id = $1 AND resource_type = 'MEDICAL_VISIT'
            ORDER BY occurred_at
            """,
            str(visit_id),
        )
    return VisitJourneyResponse(
        visit=MedicalVisitResponse(**dict(visit_row)),
        prescriptions=prescriptions,
        timeline=[
            JourneyTimelineEvent(
                action=row["action"], resource_type=row["resource_type"],
                outcome=row["outcome"], metadata=row["metadata"],
                created_at=row["created_at"],
            )
            for row in timeline_rows
        ],
    )


@router.get("/prescriptions", response_model=PrescriptionListResponse)
async def list_prescriptions(
    principal: Annotated[Principal, Depends(require_scope(READ_SCOPE))],
    owner_entity_id: UUID | None = None,
    status: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
) -> PrescriptionListResponse:
    conditions = ["1 = 1"]
    args: list[object] = []
    next_arg = 1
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
        items = await _fetch_prescriptions(
            conn,
            "WHERE " + " AND ".join(conditions),
            args,
            f"ORDER BY created_at DESC LIMIT ${next_arg}",
        )
    return PrescriptionListResponse(items=items, count=len(items))


@router.post("/prescriptions/{prescription_id}/cancel", response_model=PrescriptionResponse)
async def cancel_prescription(
    prescription_id: UUID,
    principal: Annotated[Principal, Depends(require_scope(WRITE_SCOPE))],
) -> PrescriptionResponse:
    require_domain_scope(principal, "write", DOMAIN)
    async with database.connection() as conn:
        async with conn.transaction():
            row = await conn.fetchrow(
                """
                SELECT id, status FROM prescriptions
                WHERE id = $1 FOR UPDATE
                """,
                prescription_id,
            )
            if row is None:
                raise HTTPException(status_code=404, detail="prescription_not_found")
            if row["status"] != "ACTIVE":
                raise HTTPException(
                    status_code=409, detail="prescription_not_cancellable"
                )
            await conn.execute(
                """
                UPDATE prescriptions
                SET status = 'CANCELLED', updated_at = now()
                WHERE id = $1
                """,
                prescription_id,
            )
            await _audit(
                conn, principal, "CANCEL", "PRESCRIPTION", prescription_id, {}
            )
            prescriptions = await _fetch_prescriptions(
                conn, "WHERE id = $1", [prescription_id], "LIMIT 1"
            )
    return prescriptions[0]


# ---------------------------------------------------------------------------
# Vital alerts (体征异常预警) — pure threshold evaluation.
# ---------------------------------------------------------------------------
def evaluate_vital_alerts(
    metric: str, value: float | None, secondary_value: float | None = None
) -> list[dict]:
    """Return [{code, level, message}] for abnormal readings; [] when normal."""
    alerts: list[dict] = []

    def add(code: str, level: str, message: str) -> None:
        alerts.append({"code": code, "level": level, "message": message})

    if metric == "TEMPERATURE" and value is not None:
        if value >= 41.0:
            add("fever_critical", "CRITICAL", "超高热（≥41°C），立即就医")
        elif value >= 38.0:
            add("fever", "WARN", "发热（≥38°C），注意监测")
        elif value <= 35.0:
            add("hypothermia", "CRITICAL", "低体温（≤35°C），尽快就医")
    elif metric == "HEART_RATE" and value is not None:
        if value >= 120.0:
            add("tachycardia_severe", "CRITICAL", "心动过速（≥120），尽快就医")
        elif value >= 100.0:
            add("tachycardia", "WARN", "心率偏快（≥100）")
        elif value <= 45.0:
            add("bradycardia_severe", "CRITICAL", "心动过缓（≤45），尽快就医")
        elif value <= 50.0:
            add("bradycardia", "WARN", "心率偏缓（≤50）")
    elif metric == "BLOOD_OXYGEN" and value is not None:
        if value < 90.0:
            add("hypoxemia_severe", "CRITICAL", "低氧血症（<90%），立即就医")
        elif value < 94.0:
            add("hypoxemia", "WARN", "血氧偏低（<94%）")
    elif metric == "BLOOD_GLUCOSE" and value is not None:
        if value >= 13.9:
            add("hyperglycemia_severe", "CRITICAL", "血糖过高（≥13.9），尽快就医")
        elif value >= 7.0:
            add("hyperglycemia", "WARN", "血糖偏高（≥7.0）")
        elif value <= 3.0:
            add("hypoglycemia_severe", "CRITICAL", "重度低血糖（≤3.0），立即补糖")
        elif value <= 3.9:
            add("hypoglycemia", "WARN", "血糖偏低（≤3.9）")
    elif metric == "BLOOD_PRESSURE" and value is not None:
        systolic, diastolic = value, secondary_value
        if systolic >= 180.0 or (diastolic is not None and diastolic >= 120.0):
            add("hypertensive_crisis", "CRITICAL", "高血压危象（≥180/120），立即就医")
        elif systolic >= 140.0 or (diastolic is not None and diastolic >= 90.0):
            add("hypertension", "WARN", "血压偏高（≥140/90）")
        elif systolic <= 80.0 or (diastolic is not None and diastolic <= 50.0):
            add("hypotension_severe", "CRITICAL", "低血压（≤80/50），尽快就医")
        elif systolic <= 90.0 or (diastolic is not None and diastolic <= 60.0):
            add("hypotension", "WARN", "血压偏低（≤90/60）")
    elif metric == "RESPIRATORY_RATE" and value is not None:
        if value >= 30.0:
            add("tachypnea_severe", "CRITICAL", "呼吸急促（≥30），尽快就医")
        elif value >= 24.0:
            add("tachypnea", "WARN", "呼吸偏快（≥24）")
        elif value <= 8.0:
            add("bradypnea_severe", "CRITICAL", "呼吸过缓（≤8），立即就医")
        elif value <= 12.0:
            add("bradypnea", "WARN", "呼吸偏缓（≤12）")
    elif metric == "PAIN_SCALE" and value is not None:
        if value >= 7.0:
            add("severe_pain", "CRITICAL", "重度疼痛（≥7），及时就诊")
        elif value >= 4.0:
            add("moderate_pain", "WARN", "中度疼痛（≥4）")
    return alerts


class VitalAlertListResponse(BaseModel):
    items: list[VitalAlertItem]
    count: int
    critical_count: int
    warn_count: int


async def _collect_vital_alerts(
    conn, allowed_visibility: list[str], owner_entity_id: UUID | None,
    days: int,
) -> list[VitalAlertItem]:
    """Latest abnormal reading per metric within the window."""
    conditions = [
        "visibility = ANY($1::text[])",
        "record_type = 'OTHER'",
        "description LIKE $2",
        "created_at >= now() - ($3::int * interval '1 day')",
    ]
    args: list[object] = [allowed_visibility, VITAL_MARKER + "%", days]
    next_arg = 4
    if owner_entity_id is not None:
        conditions.append(f"owner_entity_id = ${next_arg}")
        args.append(owner_entity_id)
    rows = await conn.fetch(
        f"""
        SELECT {_RECORD_COLUMNS}
        FROM health_records
        WHERE {' AND '.join(conditions)}
        ORDER BY created_at DESC
        LIMIT 200
        """,
        *args,
    )
    latest_by_metric: dict[str, VitalAlertItem] = {}
    for row in rows:
        parsed = parse_vital_record(dict(row))
        if parsed is None:
            continue
        metric = parsed["metric"]
        if metric in latest_by_metric:
            continue
        item_alerts = evaluate_vital_alerts(
            metric, parsed["value"], parsed["secondary_value"]
        )
        if not item_alerts:
            continue
        latest_by_metric[metric] = VitalAlertItem(
            vital_id=parsed["id"],
            metric=metric,
            label=parsed["label"],
            display=parsed["display"],
            measured_on=parsed["measured_on"],
            alerts=item_alerts,
        )
    return list(latest_by_metric.values())


@router.get("/vitals/alerts", response_model=VitalAlertListResponse)
async def list_vital_alerts(
    principal: Annotated[Principal, Depends(require_scope(READ_SCOPE))],
    owner_entity_id: UUID | None = None,
    days: int = Query(default=7, ge=1, le=90),
) -> VitalAlertListResponse:
    allowed_visibility = resolve_read_visibility(principal)
    async with database.connection() as conn:
        items = await _collect_vital_alerts(
            conn, allowed_visibility, owner_entity_id, days
        )
    critical = sum(
        1 for item in items if any(a["level"] == "CRITICAL" for a in item.alerts)
    )
    warn = len(items) - critical
    return VitalAlertListResponse(
        items=items, count=len(items), critical_count=critical, warn_count=warn
    )


# ---------------------------------------------------------------------------
# Medication adherence (服药依从性) — pure computation over dose logs.
# ---------------------------------------------------------------------------
def compute_adherence(
    doses_per_day: int | None,
    window_days: int,
    taken: int,
    late: int,
    skipped: int,
    missed: int,
) -> dict:
    """Expected/taken rates over a window; rate is None when frequency unknown."""
    expected = (doses_per_day * window_days) if doses_per_day else None
    logged = taken + late + skipped + missed
    adherence_rate = round(taken / expected, 4) if expected else None
    coverage_rate = round(logged / expected, 4) if expected else None
    return {
        "window_days": max(window_days, 0),
        "expected_doses": expected,
        "taken": taken,
        "late": late,
        "skipped": skipped,
        "missed": missed,
        "logged": logged,
        "adherence_rate": adherence_rate,
        "coverage_rate": coverage_rate,
    }


class MedicationAdherenceResponse(BaseModel):
    medication_id: UUID
    name: str
    frequency: str | None
    status: str
    started_on: date | None
    doses_per_day: int | None
    window_days: int
    expected_doses: int | None
    taken: int
    late: int
    skipped: int
    missed: int
    logged: int
    adherence_rate: float | None
    coverage_rate: float | None


class MedicationAdherenceListResponse(BaseModel):
    items: list[MedicationAdherenceResponse]
    count: int
    average_rate: float | None


@router.get("/medications/adherence", response_model=MedicationAdherenceListResponse)
async def list_medication_adherence(
    principal: Annotated[Principal, Depends(require_scope(READ_SCOPE))],
    owner_entity_id: UUID | None = None,
    status: str | None = "ACTIVE",
    days: int = Query(default=30, ge=1, le=365),
    limit: int = Query(default=50, ge=1, le=200),
) -> MedicationAdherenceListResponse:
    allowed_visibility = resolve_read_visibility(principal)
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
    today = date.today()
    items: list[MedicationAdherenceResponse] = []
    for row in rows:
        med = dict(row)
        started_on = med.get("started_on")
        window_days = days
        if started_on is not None:
            window_days = min(days, max((today - started_on).days + 1, 1))
        async with database.connection() as dose_conn:
            dose_rows = await dose_conn.fetch(
                """
                SELECT outcome, count(*) AS n
                FROM medication_doses
                WHERE medication_id = $1
                  AND created_at >= CURRENT_DATE - ($2::int * interval '1 day')
                GROUP BY outcome
                """,
                med["id"],
                window_days - 1,
            )
        counts = {dose["outcome"]: int(dose["n"]) for dose in dose_rows}
        stats = compute_adherence(
            parse_doses_per_day(med.get("frequency")),
            window_days,
            counts.get("TAKEN", 0),
            counts.get("LATE", 0),
            counts.get("SKIPPED", 0),
            counts.get("MISSED", 0),
        )
        items.append(MedicationAdherenceResponse(
            medication_id=med["id"],
            name=med["name"],
            frequency=med.get("frequency"),
            status=med["status"],
            started_on=started_on,
            doses_per_day=parse_doses_per_day(med.get("frequency")),
            window_days=stats["window_days"],
            expected_doses=stats["expected_doses"],
            taken=stats["taken"],
            late=stats["late"],
            skipped=stats["skipped"],
            missed=stats["missed"],
            logged=stats["logged"],
            adherence_rate=stats["adherence_rate"],
            coverage_rate=stats["coverage_rate"],
        ))
    rates = [item.adherence_rate for item in items if item.adherence_rate is not None]
    average = round(sum(rates) / len(rates), 4) if rates else None
    return MedicationAdherenceListResponse(
        items=items, count=len(items), average_rate=average
    )


# ---------------------------------------------------------------------------
# Clinical summary (医生调用档案) — one GET for a consultation brief.
# ---------------------------------------------------------------------------
class ClinicalSummaryResponse(BaseModel):
    owner_entity_id: UUID
    profile: HealthProfileResponse | None
    allergies: list[str]
    chronic_conditions: list[str]
    recent_diagnoses: list[dict]
    active_medications: list[dict]
    vital_alerts: list[VitalAlertItem]
    upcoming_appointments: list[dict]
    degraded: list[str]


@router.get(
    "/profile/{owner_entity_id}/clinical-summary",
    response_model=ClinicalSummaryResponse,
)
async def clinical_summary(
    owner_entity_id: UUID,
    principal: Annotated[Principal, Depends(require_scope(READ_SCOPE))],
) -> ClinicalSummaryResponse:
    allowed_visibility = resolve_read_visibility(principal)
    degraded: list[str] = []
    async with database.connection() as conn:
        profile_row = await conn.fetchrow(
            f"""
            SELECT {_PROFILE_COLUMNS}
            FROM health_profiles
            WHERE owner_entity_id = $1 AND visibility = ANY($2::text[])
            """,
            owner_entity_id, allowed_visibility,
        )
        diagnosis_rows = await conn.fetch(
            """
            SELECT title, recorded_on, institution, department
            FROM health_records
            WHERE owner_entity_id = $1 AND record_type = 'DIAGNOSIS'
              AND visibility = ANY($2::text[])
            ORDER BY recorded_on DESC NULLS LAST, created_at DESC
            LIMIT 5
            """,
            owner_entity_id, allowed_visibility,
        )
        medication_rows = await conn.fetch(
            """
            SELECT name, dosage, frequency, route, started_on
            FROM medications
            WHERE owner_entity_id = $1 AND status = 'ACTIVE'
              AND visibility = ANY($2::text[])
            ORDER BY created_at DESC
            LIMIT 10
            """,
            owner_entity_id, allowed_visibility,
        )
        appointment_rows = await conn.fetch(
            """
            SELECT appointment_at, department, doctor, institution, status
            FROM medical_appointments
            WHERE owner_entity_id = $1
              AND status IN ('SCHEDULED','CONFIRMED')
              AND appointment_at >= now()
              AND visibility = ANY($2::text[])
            ORDER BY appointment_at ASC
            LIMIT 3
            """,
            owner_entity_id, allowed_visibility,
        )
        try:
            vital_alerts = await _collect_vital_alerts(
                conn, allowed_visibility, owner_entity_id, 7
            )
        except Exception:
            vital_alerts = []
            degraded.append("vital_alerts")
    profile = (
        HealthProfileResponse(**dict(profile_row)) if profile_row else None
    )
    return ClinicalSummaryResponse(
        owner_entity_id=owner_entity_id,
        profile=profile,
        allergies=(profile.known_allergies if profile else []),
        chronic_conditions=(profile.chronic_conditions if profile else []),
        recent_diagnoses=[dict(row) for row in diagnosis_rows],
        active_medications=[dict(row) for row in medication_rows],
        vital_alerts=vital_alerts,
        upcoming_appointments=[dict(row) for row in appointment_rows],
        degraded=degraded,
    )
