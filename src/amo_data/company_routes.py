"""Company / organization domain operation routes (migration 052).

company_units is MUTABLE state (department / team / product / project ...);
company_records is an append-only ledger (milestones, decisions, fundraising,
...): corrections are new compensating records, never in-place edits.
"""

import json
from datetime import date, datetime
from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from amo_data.auth import Principal, require_scope
from amo_data.db import database
from amo_data.permissions import (
    check_write_labels,
    require_domain_scope,
    resolve_read_visibility,
)

router = APIRouter(prefix="/v1/company", tags=["domain-company"])

UNIT_TYPES = (
    "DEPARTMENT", "TEAM", "PRODUCT", "PROJECT", "BRANCH", "COMMITTEE", "OTHER",
)
UNIT_STATUSES = ("ACTIVE", "INACTIVE", "DISSOLVED")
RECORD_TYPES = (
    "MILESTONE", "DECISION", "FUNDRAISING", "PARTNERSHIP", "HIRING",
    "PRODUCT_RELEASE", "FINANCE", "LEGAL", "OTHER",
)

_VISIBILITY = Literal["PRIVATE", "RELATIONSHIP", "GROUP", "PUBLIC"]
_VERIFICATION = Literal[
    "CONFIRMED_BY_USER", "CONFIRMED_BY_ADMIN", "OBSERVED", "PROPOSED",
    "UNCONFIRMED", "INFERRED", "DISPUTED", "SUPERSEDED", "REJECTED",
]
_REALITY_MODE = Literal[
    "REAL_WORLD_SOURCE", "FICTIONAL_CANON", "FICTIONAL_PROPOSAL",
    "USER_ASSERTED", "TOOL_OBSERVED",
]

_UNIT_COLUMNS = """
    id, owner_entity_id, organization_entity_id, unit_name, unit_type,
    lead_person, status, partition, visibility, verification, mutability,
    reality_mode, source_type, source_ref, created_at, updated_at
"""
_RECORD_COLUMNS = """
    id, owner_entity_id, unit_id, record_type, title, description,
    recorded_on, partition, visibility, verification, mutability,
    reality_mode, source_type, source_ref, created_at
"""


class CompanyUnitCreate(BaseModel):
    owner_entity_id: UUID
    organization_entity_id: UUID | None = None
    unit_name: str = Field(min_length=1, max_length=200)
    unit_type: Literal[
        "DEPARTMENT", "TEAM", "PRODUCT", "PROJECT", "BRANCH", "COMMITTEE", "OTHER",
    ] = "DEPARTMENT"
    lead_person: str | None = Field(default=None, max_length=200)
    status: Literal["ACTIVE", "INACTIVE", "DISSOLVED"] = "ACTIVE"
    visibility: _VISIBILITY = "PRIVATE"
    verification: _VERIFICATION = "UNCONFIRMED"
    reality_mode: _REALITY_MODE = "USER_ASSERTED"
    source_ref: str | None = Field(default=None, max_length=500)


class CompanyUnitUpdate(BaseModel):
    status: Literal["ACTIVE", "INACTIVE", "DISSOLVED"] | None = None
    lead_person: str | None = Field(default=None, max_length=200)


class CompanyRecordCreate(BaseModel):
    owner_entity_id: UUID
    unit_id: UUID | None = None
    record_type: Literal[
        "MILESTONE", "DECISION", "FUNDRAISING", "PARTNERSHIP", "HIRING",
        "PRODUCT_RELEASE", "FINANCE", "LEGAL", "OTHER",
    ]
    title: str = Field(min_length=1, max_length=300)
    description: str | None = None
    recorded_on: date | None = None
    visibility: _VISIBILITY = "PRIVATE"
    verification: _VERIFICATION = "UNCONFIRMED"
    reality_mode: _REALITY_MODE = "USER_ASSERTED"
    source_ref: str | None = Field(default=None, max_length=500)


class CompanyUnitResponse(BaseModel):
    id: UUID
    owner_entity_id: UUID
    organization_entity_id: UUID | None
    unit_name: str
    unit_type: str
    lead_person: str | None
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


class CompanyRecordResponse(BaseModel):
    id: UUID
    owner_entity_id: UUID
    unit_id: UUID | None
    record_type: str
    title: str
    description: str | None
    recorded_on: date | None
    partition: str
    visibility: str
    verification: str
    mutability: str
    reality_mode: str
    source_type: str
    source_ref: str | None
    created_at: datetime


async def _ensure_entity_exists(conn, entity_id: UUID, detail: str) -> None:
    exists = await conn.fetchval(
        "SELECT EXISTS(SELECT 1 FROM entities WHERE id = $1 AND deleted_at IS NULL)",
        entity_id,
    )
    if not exists:
        raise HTTPException(status_code=404, detail=detail)


@router.post("/units", response_model=CompanyUnitResponse)
async def create_company_unit(
    request: CompanyUnitCreate,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:company"))],
) -> CompanyUnitResponse:
    check_write_labels(principal, request.visibility, request.verification)
    require_domain_scope(principal, "write", "company")
    unit_id = uuid4()
    async with database.connection() as conn:
        async with conn.transaction():
            await _ensure_entity_exists(conn, request.owner_entity_id, "owner_entity_not_found")
            if request.organization_entity_id is not None:
                await _ensure_entity_exists(
                    conn, request.organization_entity_id, "organization_entity_not_found",
                )
            row = await conn.fetchrow(
                f"""
                INSERT INTO company_units (
                    id, owner_entity_id, organization_entity_id, unit_name,
                    unit_type, lead_person, status, partition, visibility,
                    verification, mutability, reality_mode, source_type, source_ref
                ) VALUES (
                    $1,$2,$3,$4,$5,$6,$7,'GROWTH',$8,$9,'MUTABLE',$10,
                    'PLUGIN_EVENT',$11
                )
                RETURNING {_UNIT_COLUMNS}
                """,
                unit_id, request.owner_entity_id, request.organization_entity_id,
                request.unit_name, request.unit_type, request.lead_person,
                request.status, request.visibility, request.verification,
                request.reality_mode, request.source_ref,
            )
            await conn.execute(
                """
                INSERT INTO audit_events
                    (principal_id, action, resource_type, resource_id, outcome, metadata)
                VALUES ($1,'CREATE','COMPANY_UNIT',$2,'ALLOW',$3::jsonb)
                """,
                principal.id, str(unit_id),
                json.dumps({"unit_name": request.unit_name, "unit_type": request.unit_type}),
            )
    return CompanyUnitResponse(**dict(row))


@router.get("/units")
async def list_company_units(
    principal: Annotated[Principal, Depends(require_scope("data:read:domain:company"))],
    owner_entity_id: UUID | None = None,
    unit_type: str | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    require_domain_scope(principal, "read", "company")
    allowed_visibility = resolve_read_visibility(principal, scope_type="PRIVATE")
    if unit_type is not None and unit_type not in UNIT_TYPES:
        raise HTTPException(status_code=422, detail="invalid_unit_type_filter")
    if status is not None and status not in UNIT_STATUSES:
        raise HTTPException(status_code=422, detail="invalid_status_filter")
    async with database.connection() as conn:
        rows = await conn.fetch(
            f"""
            SELECT {_UNIT_COLUMNS}
            FROM company_units
            WHERE visibility = ANY($1::text[])
              AND ($2::uuid IS NULL OR owner_entity_id = $2)
              AND ($3::text IS NULL OR unit_type = $3)
              AND ($4::text IS NULL OR status = $4)
            ORDER BY created_at DESC
            LIMIT 200
            """,
            allowed_visibility, owner_entity_id, unit_type, status,
        )
    items = [CompanyUnitResponse(**dict(row)).model_dump(mode="json") for row in rows]
    return {"items": items, "count": len(items)}


@router.patch("/units/{unit_id}", response_model=CompanyUnitResponse)
async def update_company_unit(
    unit_id: UUID,
    request: CompanyUnitUpdate,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:company"))],
) -> CompanyUnitResponse:
    require_domain_scope(principal, "write", "company")
    changes = request.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(status_code=422, detail="no_fields_to_update")
    async with database.connection() as conn:
        async with conn.transaction():
            current = await conn.fetchrow(
                f"""
                SELECT {_UNIT_COLUMNS}
                FROM company_units WHERE id = $1
                FOR UPDATE
                """,
                unit_id,
            )
            if current is None:
                raise HTTPException(status_code=404, detail="company_unit_not_found")
            if current["mutability"] in {"IMMUTABLE", "APPEND_ONLY"}:
                raise HTTPException(status_code=409, detail="company_unit_not_mutable")
            status = changes.get("status", current["status"])
            lead_person = changes.get("lead_person", current["lead_person"])
            row = await conn.fetchrow(
                f"""
                UPDATE company_units
                SET status = $2, lead_person = $3, updated_at = now()
                WHERE id = $1
                RETURNING {_UNIT_COLUMNS}
                """,
                unit_id, status, lead_person,
            )
            await conn.execute(
                """
                INSERT INTO audit_events
                    (principal_id, action, resource_type, resource_id, outcome, metadata)
                VALUES ($1,'UPDATE','COMPANY_UNIT',$2,'ALLOW',$3::jsonb)
                """,
                principal.id, str(unit_id),
                json.dumps({"changed": sorted(changes)}),
            )
    return CompanyUnitResponse(**dict(row))


@router.post("/records", response_model=CompanyRecordResponse)
async def create_company_record(
    request: CompanyRecordCreate,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:company"))],
) -> CompanyRecordResponse:
    check_write_labels(principal, request.visibility, request.verification)
    require_domain_scope(principal, "write", "company")
    record_id = uuid4()
    async with database.connection() as conn:
        async with conn.transaction():
            await _ensure_entity_exists(conn, request.owner_entity_id, "owner_entity_not_found")
            if request.unit_id is not None:
                unit = await conn.fetchrow(
                    "SELECT owner_entity_id FROM company_units WHERE id = $1",
                    request.unit_id,
                )
                if unit is None:
                    raise HTTPException(status_code=404, detail="record_unit_not_found")
                if unit["owner_entity_id"] != request.owner_entity_id:
                    raise HTTPException(status_code=409, detail="record_unit_owner_mismatch")
            row = await conn.fetchrow(
                f"""
                INSERT INTO company_records (
                    id, owner_entity_id, unit_id, record_type, title,
                    description, recorded_on, partition, visibility,
                    verification, mutability, reality_mode, source_type, source_ref
                ) VALUES (
                    $1,$2,$3,$4,$5,$6,$7,'GROWTH',$8,$9,'APPEND_ONLY',$10,
                    'PLUGIN_EVENT',$11
                )
                RETURNING {_RECORD_COLUMNS}
                """,
                record_id, request.owner_entity_id, request.unit_id,
                request.record_type, request.title, request.description,
                request.recorded_on, request.visibility, request.verification,
                request.reality_mode, request.source_ref,
            )
            await conn.execute(
                """
                INSERT INTO audit_events
                    (principal_id, action, resource_type, resource_id, outcome, metadata)
                VALUES ($1,'CREATE','COMPANY_RECORD',$2,'ALLOW',$3::jsonb)
                """,
                principal.id, str(record_id),
                json.dumps({
                    "record_type": request.record_type,
                    "unit_id": str(request.unit_id) if request.unit_id else None,
                }),
            )
    return CompanyRecordResponse(**dict(row))


@router.get("/records")
async def list_company_records(
    principal: Annotated[Principal, Depends(require_scope("data:read:domain:company"))],
    owner_entity_id: UUID | None = None,
    unit_id: UUID | None = None,
    record_type: str | None = None,
    recorded_on_from: date | None = None,
    recorded_on_to: date | None = None,
) -> dict[str, Any]:
    require_domain_scope(principal, "read", "company")
    allowed_visibility = resolve_read_visibility(principal, scope_type="PRIVATE")
    if record_type is not None and record_type not in RECORD_TYPES:
        raise HTTPException(status_code=422, detail="invalid_record_type_filter")
    if (
        recorded_on_from is not None
        and recorded_on_to is not None
        and recorded_on_from > recorded_on_to
    ):
        raise HTTPException(status_code=422, detail="invalid_recorded_on_range")
    async with database.connection() as conn:
        rows = await conn.fetch(
            f"""
            SELECT {_RECORD_COLUMNS}
            FROM company_records
            WHERE visibility = ANY($1::text[])
              AND ($2::uuid IS NULL OR owner_entity_id = $2)
              AND ($3::uuid IS NULL OR unit_id = $3)
              AND ($4::text IS NULL OR record_type = $4)
              AND ($5::date IS NULL OR recorded_on >= $5)
              AND ($6::date IS NULL OR recorded_on <= $6)
            ORDER BY recorded_on DESC NULLS LAST, created_at DESC
            LIMIT 200
            """,
            allowed_visibility, owner_entity_id, unit_id, record_type,
            recorded_on_from, recorded_on_to,
        )
    items = [CompanyRecordResponse(**dict(row)).model_dump(mode="json") for row in rows]
    return {"items": items, "count": len(items)}


@router.get("/records/{record_id}", response_model=CompanyRecordResponse)
async def get_company_record(
    record_id: UUID,
    principal: Annotated[Principal, Depends(require_scope("data:read:domain:company"))],
) -> CompanyRecordResponse:
    require_domain_scope(principal, "read", "company")
    allowed_visibility = resolve_read_visibility(principal, scope_type="PRIVATE")
    async with database.connection() as conn:
        row = await conn.fetchrow(
            f"""
            SELECT {_RECORD_COLUMNS}
            FROM company_records
            WHERE id = $1 AND visibility = ANY($2::text[])
            """,
            record_id, allowed_visibility,
        )
    if row is None:
        raise HTTPException(status_code=404, detail="record_not_found")
    return CompanyRecordResponse(**dict(row))