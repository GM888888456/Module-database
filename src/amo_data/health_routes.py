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
"""

import json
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