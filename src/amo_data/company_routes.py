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
    lead_person, status, budget, parent_unit_id, partition, visibility,
    verification, mutability, reality_mode, source_type, source_ref,
    created_at, updated_at
"""
_RECORD_COLUMNS = """
    id, owner_entity_id, unit_id, record_type, title, description,
    recorded_on, amount, currency, partition, visibility, verification,
    mutability, reality_mode, source_type, source_ref, created_at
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
    budget: float | None = Field(default=None, ge=0)
    parent_unit_id: UUID | None = None
    visibility: _VISIBILITY = "PRIVATE"
    verification: _VERIFICATION = "UNCONFIRMED"
    reality_mode: _REALITY_MODE = "USER_ASSERTED"
    source_ref: str | None = Field(default=None, max_length=500)


class CompanyUnitUpdate(BaseModel):
    status: Literal["ACTIVE", "INACTIVE", "DISSOLVED"] | None = None
    lead_person: str | None = Field(default=None, max_length=200)
    unit_name: str | None = Field(default=None, min_length=1, max_length=200)
    budget: float | None = Field(default=None, ge=0)
    parent_unit_id: UUID | None = None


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
    amount: float | None = None
    currency: str = Field(default="CNY", max_length=8)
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
    # 062 运营层扩展：预算与上级单元（汇报链）。
    budget: float | None = None
    parent_unit_id: UUID | None = None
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
    amount: float | None
    currency: str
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
                    unit_type, lead_person, status, budget, parent_unit_id,
                    partition, visibility, verification, mutability,
                    reality_mode, source_type, source_ref
                ) VALUES (
                    $1,$2,$3,$4,$5,$6,$7,$8,$9,'GROWTH',$10,$11,'MUTABLE',$12,
                    'PLUGIN_EVENT',$13
                )
                RETURNING {_UNIT_COLUMNS}
                """,
                unit_id, request.owner_entity_id, request.organization_entity_id,
                request.unit_name, request.unit_type, request.lead_person,
                request.status, request.budget, request.parent_unit_id,
                request.visibility, request.verification,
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
                SET status = $2, lead_person = $3, unit_name = $4,
                    budget = $5, parent_unit_id = $6, updated_at = now()
                WHERE id = $1
                RETURNING {_UNIT_COLUMNS}
                """,
                unit_id, status, lead_person,
                changes.get("unit_name", current["unit_name"]),
                changes.get("budget", current["budget"]),
                changes.get("parent_unit_id", current["parent_unit_id"]),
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
                    description, recorded_on, amount, currency, partition,
                    visibility, verification, mutability, reality_mode,
                    source_type, source_ref
                ) VALUES (
                    $1,$2,$3,$4,$5,$6,$7,$8,$9,'GROWTH',$10,$11,'APPEND_ONLY',$12,
                    'PLUGIN_EVENT',$13
                )
                RETURNING {_RECORD_COLUMNS}
                """,
                record_id, request.owner_entity_id, request.unit_id,
                request.record_type, request.title, request.description,
                request.recorded_on, request.amount, request.currency,
                request.visibility, request.verification,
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

# ---------------------------------------------------------------------------
# Full company module (migration 059): profile / members / financials plus
# read-side aggregations the control panel consumes (one overview call).
# ---------------------------------------------------------------------------

PROFILE_COLUMNS = """
    id, owner_entity_id, company_name, industry, scale, headcount, status,
    founded_on, hq, description, partition, visibility, verification,
    mutability, reality_mode, source_type, source_ref, created_at, updated_at
"""
MEMBER_COLUMNS = """
    id, owner_entity_id, unit_id, person_entity_id, name, role, status,
    joined_on, note, salary, reports_to, partition, visibility,
    verification, mutability, reality_mode, source_type, source_ref,
    created_at, updated_at
"""
FINANCIAL_COLUMNS = """
    id, owner_entity_id, unit_id, period, revenue, cost, currency, note,
    partition, visibility, verification, mutability, reality_mode,
    source_type, source_ref, created_at
"""

MEMBER_STATUSES = ("ACTIVE", "INACTIVE", "LEFT")


class CompanyProfileCreate(BaseModel):
    owner_entity_id: UUID
    company_name: str = Field(min_length=1, max_length=200)
    industry: str | None = Field(default=None, max_length=120)
    scale: str | None = Field(default=None, max_length=120)
    headcount: int | None = Field(default=None, ge=0)
    status: Literal["ACTIVE", "INACTIVE", "DISSOLVED"] = "ACTIVE"
    founded_on: date | None = None
    hq: str | None = Field(default=None, max_length=200)
    description: str | None = None
    visibility: _VISIBILITY = "PRIVATE"
    verification: _VERIFICATION = "UNCONFIRMED"
    reality_mode: _REALITY_MODE = "USER_ASSERTED"
    source_ref: str | None = Field(default=None, max_length=500)


class CompanyProfileUpdate(BaseModel):
    company_name: str | None = Field(default=None, min_length=1, max_length=200)
    industry: str | None = Field(default=None, max_length=120)
    scale: str | None = Field(default=None, max_length=120)
    headcount: int | None = Field(default=None, ge=0)
    status: Literal["ACTIVE", "INACTIVE", "DISSOLVED"] | None = None
    founded_on: date | None = None
    hq: str | None = Field(default=None, max_length=200)
    description: str | None = None


class CompanyProfileResponse(BaseModel):
    id: UUID
    owner_entity_id: UUID
    company_name: str
    industry: str | None
    scale: str | None
    headcount: int | None
    status: str
    founded_on: date | None
    hq: str | None
    description: str | None
    partition: str
    visibility: str
    verification: str
    mutability: str
    reality_mode: str
    source_type: str
    source_ref: str | None
    created_at: datetime
    updated_at: datetime


class CompanyMemberCreate(BaseModel):
    owner_entity_id: UUID
    unit_id: UUID | None = None
    person_entity_id: UUID | None = None
    name: str = Field(min_length=1, max_length=200)
    salary: float | None = Field(default=None, ge=0)
    reports_to: UUID | None = None
    role: str | None = Field(default=None, max_length=120)
    status: Literal["ACTIVE", "INACTIVE", "LEFT"] = "ACTIVE"
    joined_on: date | None = None
    note: str | None = None
    visibility: _VISIBILITY = "PRIVATE"
    verification: _VERIFICATION = "UNCONFIRMED"
    reality_mode: _REALITY_MODE = "USER_ASSERTED"
    source_ref: str | None = Field(default=None, max_length=500)


class CompanyMemberUpdate(BaseModel):
    unit_id: UUID | None = None
    person_entity_id: UUID | None = None
    name: str | None = Field(default=None, min_length=1, max_length=200)
    role: str | None = Field(default=None, max_length=120)
    status: Literal["ACTIVE", "INACTIVE", "LEFT"] | None = None
    joined_on: date | None = None
    note: str | None = None
    salary: float | None = Field(default=None, ge=0)
    reports_to: UUID | None = None


class CompanyMemberResponse(BaseModel):
    id: UUID
    owner_entity_id: UUID
    unit_id: UUID | None
    person_entity_id: UUID | None
    name: str
    role: str | None
    status: str
    joined_on: date | None
    note: str | None
    salary: float | None
    reports_to: UUID | None
    partition: str
    visibility: str
    verification: str
    mutability: str
    reality_mode: str
    source_type: str
    source_ref: str | None
    created_at: datetime
    updated_at: datetime


class CompanyFinancialCreate(BaseModel):
    owner_entity_id: UUID
    unit_id: UUID | None = None
    period: str = Field(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$")
    revenue: float = 0.0
    cost: float = 0.0
    currency: str = Field(default="CNY", max_length=8)
    note: str | None = None
    visibility: _VISIBILITY = "PRIVATE"
    verification: _VERIFICATION = "UNCONFIRMED"
    reality_mode: _REALITY_MODE = "USER_ASSERTED"
    source_ref: str | None = Field(default=None, max_length=500)


class CompanyFinancialResponse(BaseModel):
    id: UUID
    owner_entity_id: UUID
    unit_id: UUID | None
    period: str
    revenue: float
    cost: float
    currency: str
    note: str | None
    partition: str
    visibility: str
    verification: str
    mutability: str
    reality_mode: str
    source_type: str
    source_ref: str | None
    created_at: datetime


async def _ensure_unit_same_owner(conn, unit_id: UUID, owner_entity_id: UUID) -> None:
    """Unit must exist and belong to the same owner (same rule as records)."""
    unit = await conn.fetchrow(
        "SELECT owner_entity_id FROM company_units WHERE id = $1", unit_id,
    )
    if unit is None:
        raise HTTPException(status_code=404, detail="record_unit_not_found")
    if unit["owner_entity_id"] != owner_entity_id:
        raise HTTPException(status_code=409, detail="record_unit_owner_mismatch")


# ---- company profile (公司详情：规模 / 行业 / 状态) ------------------------

@router.get("/profile", response_model=CompanyProfileResponse)
async def get_company_profile(
    principal: Annotated[Principal, Depends(require_scope("data:read:domain:company"))],
    owner_entity_id: UUID = Query(...),
) -> CompanyProfileResponse:
    require_domain_scope(principal, "read", "company")
    allowed_visibility = resolve_read_visibility(principal, scope_type="PRIVATE")
    async with database.connection() as conn:
        row = await conn.fetchrow(
            f"""
            SELECT {PROFILE_COLUMNS}
            FROM company_profiles
            WHERE owner_entity_id = $1 AND visibility = ANY($2::text[])
            ORDER BY updated_at DESC
            LIMIT 1
            """,
            owner_entity_id, allowed_visibility,
        )
    if row is None:
        raise HTTPException(status_code=404, detail="profile_not_found")
    return CompanyProfileResponse(**dict(row))


@router.post("/profile", response_model=CompanyProfileResponse)
async def upsert_company_profile(
    request: CompanyProfileCreate,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:company"))],
) -> CompanyProfileResponse:
    """One profile per owner entity: insert, or update the existing row."""
    check_write_labels(principal, request.visibility, request.verification)
    require_domain_scope(principal, "write", "company")
    async with database.connection() as conn:
        async with conn.transaction():
            await _ensure_entity_exists(conn, request.owner_entity_id, "owner_entity_not_found")
            row = await conn.fetchrow(
                f"""
                INSERT INTO company_profiles (
                    id, owner_entity_id, company_name, industry, scale,
                    headcount, status, founded_on, hq, description, partition,
                    visibility, verification, mutability, reality_mode,
                    source_type, source_ref
                ) VALUES (
                    $1,$2,$3,$4,$5,$6,$7,$8,$9,$10,'GROWTH',$11,$12,'MUTABLE',$13,
                    'PLUGIN_EVENT',$14
                )
                ON CONFLICT (owner_entity_id) DO UPDATE SET
                    company_name = EXCLUDED.company_name,
                    industry = EXCLUDED.industry,
                    scale = EXCLUDED.scale,
                    headcount = EXCLUDED.headcount,
                    status = EXCLUDED.status,
                    founded_on = EXCLUDED.founded_on,
                    hq = EXCLUDED.hq,
                    description = EXCLUDED.description,
                    updated_at = now()
                RETURNING {PROFILE_COLUMNS}
                """,
                uuid4(), request.owner_entity_id, request.company_name,
                request.industry, request.scale, request.headcount,
                request.status, request.founded_on, request.hq,
                request.description, request.visibility, request.verification,
                request.reality_mode, request.source_ref,
            )
            await conn.execute(
                """
                INSERT INTO audit_events
                    (principal_id, action, resource_type, resource_id, outcome, metadata)
                VALUES ($1,'UPSERT','COMPANY_PROFILE',$2,'ALLOW',$3::jsonb)
                """,
                principal.id, str(row["id"]),
                json.dumps({"company_name": request.company_name}),
            )
    return CompanyProfileResponse(**dict(row))


@router.patch("/profile/{profile_id}", response_model=CompanyProfileResponse)
async def update_company_profile(
    profile_id: UUID,
    request: CompanyProfileUpdate,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:company"))],
) -> CompanyProfileResponse:
    require_domain_scope(principal, "write", "company")
    changes = request.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(status_code=422, detail="no_fields_to_update")
    async with database.connection() as conn:
        async with conn.transaction():
            current = await conn.fetchrow(
                f"""
                SELECT {PROFILE_COLUMNS}
                FROM company_profiles WHERE id = $1
                FOR UPDATE
                """,
                profile_id,
            )
            if current is None:
                raise HTTPException(status_code=404, detail="profile_not_found")
            if current["mutability"] in {"IMMUTABLE", "APPEND_ONLY"}:
                raise HTTPException(status_code=409, detail="company_profile_not_mutable")
            row = await conn.fetchrow(
                f"""
                UPDATE company_profiles SET
                    company_name = $2, industry = $3, scale = $4, headcount = $5,
                    status = $6, founded_on = $7, hq = $8, description = $9,
                    updated_at = now()
                WHERE id = $1
                RETURNING {PROFILE_COLUMNS}
                """,
                profile_id,
                changes.get("company_name", current["company_name"]),
                changes.get("industry", current["industry"]),
                changes.get("scale", current["scale"]),
                changes.get("headcount", current["headcount"]),
                changes.get("status", current["status"]),
                changes.get("founded_on", current["founded_on"]),
                changes.get("hq", current["hq"]),
                changes.get("description", current["description"]),
            )
            await conn.execute(
                """
                INSERT INTO audit_events
                    (principal_id, action, resource_type, resource_id, outcome, metadata)
                VALUES ($1,'UPDATE','COMPANY_PROFILE',$2,'ALLOW',$3::jsonb)
                """,
                principal.id, str(profile_id),
                json.dumps({"changed": sorted(changes)}),
            )
    return CompanyProfileResponse(**dict(row))


# ---- company members (公司成员 / 角色) ------------------------------------

@router.get("/members")
async def list_company_members(
    principal: Annotated[Principal, Depends(require_scope("data:read:domain:company"))],
    owner_entity_id: UUID | None = None,
    unit_id: UUID | None = None,
    role: str | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    require_domain_scope(principal, "read", "company")
    allowed_visibility = resolve_read_visibility(principal, scope_type="PRIVATE")
    if status is not None and status not in MEMBER_STATUSES:
        raise HTTPException(status_code=422, detail="invalid_status_filter")
    async with database.connection() as conn:
        rows = await conn.fetch(
            f"""
            SELECT {MEMBER_COLUMNS}
            FROM company_members
            WHERE visibility = ANY($1::text[])
              AND ($2::uuid IS NULL OR owner_entity_id = $2)
              AND ($3::uuid IS NULL OR unit_id = $3)
              AND ($4::text IS NULL OR role = $4)
              AND ($5::text IS NULL OR status = $5)
            ORDER BY status ASC, created_at DESC
            LIMIT 500
            """,
            allowed_visibility, owner_entity_id, unit_id, role, status,
        )
    items = [CompanyMemberResponse(**dict(row)).model_dump(mode="json") for row in rows]
    return {"items": items, "count": len(items)}


@router.post("/members", response_model=CompanyMemberResponse)
async def create_company_member(
    request: CompanyMemberCreate,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:company"))],
) -> CompanyMemberResponse:
    check_write_labels(principal, request.visibility, request.verification)
    require_domain_scope(principal, "write", "company")
    member_id = uuid4()
    async with database.connection() as conn:
        async with conn.transaction():
            await _ensure_entity_exists(conn, request.owner_entity_id, "owner_entity_not_found")
            if request.unit_id is not None:
                await _ensure_unit_same_owner(conn, request.unit_id, request.owner_entity_id)
            if request.person_entity_id is not None:
                await _ensure_entity_exists(
                    conn, request.person_entity_id, "person_entity_not_found",
                )
            row = await conn.fetchrow(
                f"""
                INSERT INTO company_members (
                    id, owner_entity_id, unit_id, person_entity_id, name, role,
                    status, joined_on, note, salary, reports_to, partition,
                    visibility, verification, mutability, reality_mode,
                    source_type, source_ref
                ) VALUES (
                    $1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,'GROWTH',$12,$13,'MUTABLE',$14,
                    'PLUGIN_EVENT',$15
                )
                RETURNING {MEMBER_COLUMNS}
                """,
                member_id, request.owner_entity_id, request.unit_id,
                request.person_entity_id, request.name, request.role,
                request.status, request.joined_on, request.note,
                request.salary, request.reports_to,
                request.visibility, request.verification,
                request.reality_mode, request.source_ref,
            )
            await conn.execute(
                """
                INSERT INTO audit_events
                    (principal_id, action, resource_type, resource_id, outcome, metadata)
                VALUES ($1,'CREATE','COMPANY_MEMBER',$2,'ALLOW',$3::jsonb)
                """,
                principal.id, str(member_id),
                json.dumps({"name": request.name, "role": request.role}),
            )
    return CompanyMemberResponse(**dict(row))


@router.patch("/members/{member_id}", response_model=CompanyMemberResponse)
async def update_company_member(
    member_id: UUID,
    request: CompanyMemberUpdate,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:company"))],
) -> CompanyMemberResponse:
    """Role / status / unit changes. Removal = status LEFT (runtime keeps no
    DELETE grant; hard delete is owner-only ops, see delete endpoint below)."""
    require_domain_scope(principal, "write", "company")
    changes = request.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(status_code=422, detail="no_fields_to_update")
    async with database.connection() as conn:
        async with conn.transaction():
            current = await conn.fetchrow(
                f"""
                SELECT {MEMBER_COLUMNS}
                FROM company_members WHERE id = $1
                FOR UPDATE
                """,
                member_id,
            )
            if current is None:
                raise HTTPException(status_code=404, detail="member_not_found")
            if current["mutability"] in {"IMMUTABLE", "APPEND_ONLY"}:
                raise HTTPException(status_code=409, detail="company_member_not_mutable")
            row = await conn.fetchrow(
                f"""
                UPDATE company_members SET
                    unit_id = $2, person_entity_id = $3, name = $4, role = $5,
                    status = $6, joined_on = $7, note = $8, salary = $9,
                    reports_to = $10, updated_at = now()
                WHERE id = $1
                RETURNING {MEMBER_COLUMNS}
                """,
                member_id,
                changes.get("unit_id", current["unit_id"]),
                changes.get("person_entity_id", current["person_entity_id"]),
                changes.get("name", current["name"]),
                changes.get("role", current["role"]),
                changes.get("status", current["status"]),
                changes.get("joined_on", current["joined_on"]),
                changes.get("note", current["note"]),
                changes.get("salary", current["salary"]),
                changes.get("reports_to", current["reports_to"]),
            )
            await conn.execute(
                """
                INSERT INTO audit_events
                    (principal_id, action, resource_type, resource_id, outcome, metadata)
                VALUES ($1,'UPDATE','COMPANY_MEMBER',$2,'ALLOW',$3::jsonb)
                """,
                principal.id, str(member_id),
                json.dumps({"changed": sorted(changes)}),
            )
    return CompanyMemberResponse(**dict(row))


@router.delete("/members/{member_id}")
async def delete_company_member(
    member_id: UUID,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:company"))],
) -> dict[str, Any]:
    """Hard delete (owner-controlled ops). Runtime role has no DELETE grant,
    so day-to-day removal goes through PATCH status=LEFT."""
    require_domain_scope(principal, "write", "company")
    async with database.connection() as conn:
        async with conn.transaction():
            deleted = await conn.fetchval(
                "DELETE FROM company_members WHERE id = $1 RETURNING id", member_id,
            )
            if deleted is None:
                raise HTTPException(status_code=404, detail="member_not_found")
            await conn.execute(
                """
                INSERT INTO audit_events
                    (principal_id, action, resource_type, resource_id, outcome, metadata)
                VALUES ($1,'DELETE','COMPANY_MEMBER',$2,'ALLOW','{}'::jsonb)
                """,
                principal.id, str(member_id),
            )
    return {"ok": True, "deleted": str(deleted)}


# ---- company financials (经营数据：营收 / 成本 / 利润) ---------------------

@router.get("/financials")
async def list_company_financials(
    principal: Annotated[Principal, Depends(require_scope("data:read:domain:company"))],
    owner_entity_id: UUID | None = None,
    unit_id: UUID | None = None,
    period_from: str | None = None,
    period_to: str | None = None,
) -> dict[str, Any]:
    require_domain_scope(principal, "read", "company")
    allowed_visibility = resolve_read_visibility(principal, scope_type="PRIVATE")
    async with database.connection() as conn:
        rows = await conn.fetch(
            f"""
            SELECT {FINANCIAL_COLUMNS}
            FROM company_financials
            WHERE visibility = ANY($1::text[])
              AND ($2::uuid IS NULL OR owner_entity_id = $2)
              AND ($3::uuid IS NULL OR unit_id = $3)
              AND ($4::text IS NULL OR period >= $4)
              AND ($5::text IS NULL OR period <= $5)
            ORDER BY period DESC, created_at DESC
            LIMIT 200
            """,
            allowed_visibility, owner_entity_id, unit_id, period_from, period_to,
        )
    items = []
    for row in rows:
        item = CompanyFinancialResponse(**dict(row)).model_dump(mode="json")
        item["profit"] = round(float(item["revenue"]) - float(item["cost"]), 2)
        items.append(item)
    return {"items": items, "count": len(items)}


@router.post("/financials", response_model=CompanyFinancialResponse)
async def create_company_financial(
    request: CompanyFinancialCreate,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:company"))],
) -> CompanyFinancialResponse:
    check_write_labels(principal, request.visibility, request.verification)
    require_domain_scope(principal, "write", "company")
    fin_id = uuid4()
    async with database.connection() as conn:
        async with conn.transaction():
            await _ensure_entity_exists(conn, request.owner_entity_id, "owner_entity_not_found")
            if request.unit_id is not None:
                await _ensure_unit_same_owner(conn, request.unit_id, request.owner_entity_id)
            row = await conn.fetchrow(
                f"""
                INSERT INTO company_financials (
                    id, owner_entity_id, unit_id, period, revenue, cost,
                    currency, note, partition, visibility, verification,
                    mutability, reality_mode, source_type, source_ref
                ) VALUES (
                    $1,$2,$3,$4,$5,$6,$7,$8,'GROWTH',$9,$10,'APPEND_ONLY',$11,
                    'PLUGIN_EVENT',$12
                )
                RETURNING {FINANCIAL_COLUMNS}
                """,
                fin_id, request.owner_entity_id, request.unit_id, request.period,
                request.revenue, request.cost, request.currency, request.note,
                request.visibility, request.verification,
                request.reality_mode, request.source_ref,
            )
            await conn.execute(
                """
                INSERT INTO audit_events
                    (principal_id, action, resource_type, resource_id, outcome, metadata)
                VALUES ($1,'CREATE','COMPANY_FINANCIAL',$2,'ALLOW',$3::jsonb)
                """,
                principal.id, str(fin_id),
                json.dumps({"period": request.period, "unit_id": str(request.unit_id) if request.unit_id else None}),
            )
    return CompanyFinancialResponse(**dict(row))


@router.get("/financials/summary")
async def company_financials_summary(
    principal: Annotated[Principal, Depends(require_scope("data:read:domain:company"))],
    owner_entity_id: UUID | None = None,
    unit_id: UUID | None = None,
) -> dict[str, Any]:
    """Latest-row-per-period aggregation (append-only corrections win):
    totals + per-period breakdown + profit margin."""
    require_domain_scope(principal, "read", "company")
    allowed_visibility = resolve_read_visibility(principal, scope_type="PRIVATE")
    async with database.connection() as conn:
        rows = await conn.fetch(
            """
            SELECT DISTINCT ON (period)
                period, revenue, cost, currency
            FROM company_financials
            WHERE visibility = ANY($1::text[])
              AND ($2::uuid IS NULL OR owner_entity_id = $2)
              AND ($3::uuid IS NULL OR unit_id = $3)
            ORDER BY period, created_at DESC, id DESC
            """,
            allowed_visibility, owner_entity_id, unit_id,
        )
    periods = []
    revenue_total = 0.0
    cost_total = 0.0
    for row in rows:
        revenue = float(row["revenue"])
        cost = float(row["cost"])
        revenue_total += revenue
        cost_total += cost
        periods.append({
            "period": row["period"],
            "revenue": round(revenue, 2),
            "cost": round(cost, 2),
            "profit": round(revenue - cost, 2),
            "currency": row["currency"],
        })
    periods.reverse()
    profit_total = round(revenue_total - cost_total, 2)
    return {
        "periods": len(periods),
        "revenue_total": round(revenue_total, 2),
        "cost_total": round(cost_total, 2),
        "profit_total": profit_total,
        "margin": round(profit_total / revenue_total, 4) if revenue_total else None,
        "by_period": periods,
    }


# ---- market / business aggregation over the records ledger ----------------

@router.get("/market-summary")
async def company_market_summary(
    principal: Annotated[Principal, Depends(require_scope("data:read:domain:company"))],
    owner_entity_id: UUID | None = None,
    unit_id: UUID | None = None,
) -> dict[str, Any]:
    """Record counts + money sums by record_type (fundraising / partnership /
    finance ... amounts) plus the most recent records for panel cards."""
    require_domain_scope(principal, "read", "company")
    allowed_visibility = resolve_read_visibility(principal, scope_type="PRIVATE")
    async with database.connection() as conn:
        agg_rows = await conn.fetch(
            """
            SELECT record_type, count(*) AS n,
                   sum(amount) AS amount_total,
                   count(amount) AS amount_rows
            FROM company_records
            WHERE visibility = ANY($1::text[])
              AND ($2::uuid IS NULL OR owner_entity_id = $2)
              AND ($3::uuid IS NULL OR unit_id = $3)
            GROUP BY record_type
            ORDER BY record_type
            """,
            allowed_visibility, owner_entity_id, unit_id,
        )
        recent_rows = await conn.fetch(
            f"""
            SELECT {_RECORD_COLUMNS}
            FROM company_records
            WHERE visibility = ANY($1::text[])
              AND ($2::uuid IS NULL OR owner_entity_id = $2)
              AND ($3::uuid IS NULL OR unit_id = $3)
            ORDER BY recorded_on DESC NULLS LAST, created_at DESC
            LIMIT 8
            """,
            allowed_visibility, owner_entity_id, unit_id,
        )
    by_type = []
    total = 0
    amount_total = 0.0
    for row in agg_rows:
        entry = {
            "record_type": row["record_type"],
            "count": row["n"],
            "amount_total": round(float(row["amount_total"]), 2)
            if row["amount_total"] is not None else None,
            "amount_rows": row["amount_rows"],
        }
        by_type.append(entry)
        total += row["n"]
        if entry["amount_total"] is not None:
            amount_total += entry["amount_total"]
    return {
        "total": total,
        "amount_total": round(amount_total, 2),
        "by_type": by_type,
        "recent": [CompanyRecordResponse(**dict(r)).model_dump(mode="json") for r in recent_rows],
    }


# ---- one-shot overview for the control panel (fast first paint) -----------

@router.get("/overview")
async def company_overview(
    principal: Annotated[Principal, Depends(require_scope("data:read:domain:company"))],
    owner_entity_id: UUID | None = None,
) -> dict[str, Any]:
    """Bundle the panel needs in one round-trip: profile, unit/member/record
    counts, financial summary and the recent-activity cards."""
    require_domain_scope(principal, "read", "company")
    allowed_visibility = resolve_read_visibility(principal, scope_type="PRIVATE")
    async with database.connection() as conn:
        profile = await conn.fetchrow(
            f"""
            SELECT {PROFILE_COLUMNS}
            FROM company_profiles
            WHERE ($1::uuid IS NULL OR owner_entity_id = $1)
              AND visibility = ANY($2::text[])
            ORDER BY updated_at DESC
            LIMIT 1
            """,
            owner_entity_id, allowed_visibility,
        )
        unit_rows = await conn.fetch(
            """
            SELECT unit_type, status, count(*) AS n
            FROM company_units
            WHERE visibility = ANY($1::text[])
              AND ($2::uuid IS NULL OR owner_entity_id = $2)
            GROUP BY unit_type, status
            """,
            allowed_visibility, owner_entity_id,
        )
        member_counts = await conn.fetchrow(
            """
            SELECT count(*) AS total,
                   count(*) FILTER (WHERE status = 'ACTIVE') AS active,
                   count(*) FILTER (WHERE status = 'LEFT') AS left_count
            FROM company_members
            WHERE visibility = ANY($1::text[])
              AND ($2::uuid IS NULL OR owner_entity_id = $2)
            """,
            allowed_visibility, owner_entity_id,
        )
        record_agg = await conn.fetch(
            """
            SELECT count(*) AS total,
                   count(amount) AS amount_rows,
                   sum(amount) AS amount_total
            FROM company_records
            WHERE visibility = ANY($1::text[])
              AND ($2::uuid IS NULL OR owner_entity_id = $2)
            """,
            allowed_visibility, owner_entity_id,
        )
        fin_rows = await conn.fetch(
            """
            SELECT DISTINCT ON (period) period, revenue, cost, currency
            FROM company_financials
            WHERE visibility = ANY($1::text[])
              AND ($2::uuid IS NULL OR owner_entity_id = $2)
            ORDER BY period, created_at DESC, id DESC
            """,
            allowed_visibility, owner_entity_id,
        )
        recent_records = await conn.fetch(
            f"""
            SELECT {_RECORD_COLUMNS}
            FROM company_records
            WHERE visibility = ANY($1::text[])
              AND ($2::uuid IS NULL OR owner_entity_id = $2)
            ORDER BY recorded_on DESC NULLS LAST, created_at DESC
            LIMIT 5
            """,
            allowed_visibility, owner_entity_id,
        )
        recent_units = await conn.fetch(
            f"""
            SELECT {_UNIT_COLUMNS}
            FROM company_units
            WHERE visibility = ANY($1::text[])
              AND ($2::uuid IS NULL OR owner_entity_id = $2)
            ORDER BY created_at DESC
            LIMIT 5
            """,
            allowed_visibility, owner_entity_id,
        )
        ops_cash = await conn.fetchrow(
            """
            SELECT COALESCE(SUM(amount), 0) AS balance
            FROM company_cash_events
            WHERE visibility = ANY($1::text[])
              AND ($2::uuid IS NULL OR owner_entity_id = $2)
            """,
            allowed_visibility, owner_entity_id,
        )
        ops_receivable = await conn.fetchval(
            """
            SELECT COALESCE(SUM(amount), 0)
            FROM company_deals
            WHERE status = 'DELIVERED' AND visibility = ANY($1::text[])
              AND ($2::uuid IS NULL OR owner_entity_id = $2)
            """,
            allowed_visibility, owner_entity_id,
        )
        ops_pending = await conn.fetchval(
            """
            SELECT count(*)
            FROM company_deals
            WHERE status = 'DRAFT' AND visibility = ANY($1::text[])
              AND ($2::uuid IS NULL OR owner_entity_id = $2)
            """,
            allowed_visibility, owner_entity_id,
        )
        ops_active = await conn.fetchval(
            """
            SELECT count(*)
            FROM company_deals
            WHERE status IN ('APPROVED','IN_PROGRESS')
              AND visibility = ANY($1::text[])
              AND ($2::uuid IS NULL OR owner_entity_id = $2)
            """,
            allowed_visibility, owner_entity_id,
        )
        ops_debt = await conn.fetchval(
            """
            SELECT COALESCE(SUM(principal - repaid), 0)
            FROM company_financings
            WHERE status = 'ACTIVE' AND visibility = ANY($1::text[])
              AND ($2::uuid IS NULL OR owner_entity_id = $2)
            """,
            allowed_visibility, owner_entity_id,
        )


    units_total = 0
    units_active = 0
    units_by_type: dict[str, int] = {}
    units_by_status: dict[str, int] = {}
    for row in unit_rows:
        units_total += row["n"]
        if row["status"] == "ACTIVE":
            units_active += row["n"]
        units_by_type[row["unit_type"]] = units_by_type.get(row["unit_type"], 0) + row["n"]
        units_by_status[row["status"]] = units_by_status.get(row["status"], 0) + row["n"]

    revenue_total = 0.0
    cost_total = 0.0
    fin_periods = []
    for row in fin_rows:
        revenue = float(row["revenue"])
        cost = float(row["cost"])
        revenue_total += revenue
        cost_total += cost
        fin_periods.append(row["period"])
    fin_periods.sort()
    profit_total = round(revenue_total - cost_total, 2)

    return {
        "owner_entity_id": str(owner_entity_id) if owner_entity_id else None,
        "profile": CompanyProfileResponse(**dict(profile)).model_dump(mode="json")
        if profile is not None else None,
        "ops": {
            "cash_balance": round(float(ops_cash["balance"] or 0), 2),
            "receivable_deals": round(float(ops_receivable or 0), 2),
            "pending_decisions": ops_pending,
            "active_deals": ops_active,
            "debt": round(float(ops_debt or 0), 2),
        },
        "units": {
            "total": units_total,
            "active": units_active,
            "by_type": units_by_type,
            "by_status": units_by_status,
        },
        "members": {
            "total": member_counts["total"],
            "active": member_counts["active"],
            "left": member_counts["left_count"],
        },
        "records": {
            "total": record_agg["total"],
            "amount_rows": record_agg["amount_rows"],
            "amount_total": round(float(record_agg["amount_total"]), 2)
            if record_agg["amount_total"] is not None else None,
        },
        "financials": {
            "periods": len(fin_periods),
            "revenue_total": round(revenue_total, 2),
            "cost_total": round(cost_total, 2),
            "profit_total": profit_total,
            "margin": round(profit_total / revenue_total, 4) if revenue_total else None,
            "first_period": fin_periods[0] if fin_periods else None,
            "last_period": fin_periods[-1] if fin_periods else None,
        },
        "recent_records": [
            CompanyRecordResponse(**dict(r)).model_dump(mode="json") for r in recent_records
        ],
        "recent_units": [
            CompanyUnitResponse(**dict(r)).model_dump(mode="json") for r in recent_units
        ],
    }


# ---------------------------------------------------------------------------
# Operations layer (migration 062): 记录式 → 运营式.
#
# 经营决策流  deal: DRAFT →(decide)→ APPROVED|REJECTED →(start)→ IN_PROGRESS
#             →(deliver)→ DELIVERED(应收产生) →(collect)→ COLLECTED(现金真流入)
#             →(close)→ CLOSED；cancel: DRAFT|APPROVED → CANCELLED。
# 真实现金流  每笔真金白银动作写一条 company_cash_events（只追加），
#             余额 = SUM(amount)；回款/支出/发薪/放款/还款/应付付款都真扣真记。
# 市场/客户   customer → contract(可源自 deal) → invoice → payment 链条，
#             payment 同时核销发票/合同并产生 COLLECTION 现金流。
# 应收质押    financing 引用 DELIVERED 的 deal 作为质押；放款 LOAN_IN 进现金，
#             还款 LOAN_REPAY 扣现金，还清自动 CLOSED。
# 组织运作    unit 带 budget/parent_unit_id，member 带 salary/reports_to；
#             payroll 缺省金额 = 在职成员薪资合计（真实发薪口径）。
# ---------------------------------------------------------------------------

DEAL_STATUSES = (
    "DRAFT", "APPROVED", "REJECTED", "IN_PROGRESS", "DELIVERED", "COLLECTED",
    "CLOSED", "CANCELLED",
)
# action → {from_status: {decision: to_status}}；decision 为空串表示无子选择。
DEAL_TRANSITIONS: dict[str, dict[str, dict[str, str]]] = {
    "decide": {"DRAFT": {"APPROVE": "APPROVED", "REJECT": "REJECTED"}},
    "start": {"APPROVED": {"": "IN_PROGRESS"}},
    "deliver": {"IN_PROGRESS": {"": "DELIVERED"}},
    "collect": {"DELIVERED": {"": "COLLECTED"}},
    "cancel": {"DRAFT": {"": "CANCELLED"}, "APPROVED": {"": "CANCELLED"}},
    "close": {"COLLECTED": {"": "CLOSED"}, "REJECTED": {"": "CLOSED"},
              "CANCELLED": {"": "CLOSED"}},
}
CONTRACT_TRANSITIONS: dict[str, set[str]] = {
    "DRAFT": {"SIGNED", "CANCELLED"},
    "SIGNED": {"FULFILLED", "CANCELLED"},
    "FULFILLED": {"PAID"},
    "PAID": set(),
    "CANCELLED": set(),
}
INVOICE_TRANSITIONS: dict[str, set[str]] = {
    "ISSUED": {"PAID", "VOID"},
    "PAID": set(),
    "VOID": set(),
}
CASH_KINDS = (
    "COLLECTION", "EXPENSE", "PAYROLL", "LOAN_IN", "LOAN_REPAY",
    "PAYABLE_PAY", "OTHER",
)

DEAL_COLUMNS = """
    id, owner_entity_id, customer_id, unit_id, title, amount, status,
    decided_by, decided_at, decision_note, delivered_at, collected_at, note,
    partition, visibility, verification, mutability, reality_mode,
    source_type, source_ref, created_at, updated_at
"""
CUSTOMER_COLUMNS = """
    id, owner_entity_id, name, sector, contact, note, status, partition,
    visibility, verification, mutability, reality_mode, source_type,
    source_ref, created_at, updated_at
"""
CONTRACT_COLUMNS = """
    id, owner_entity_id, customer_id, deal_id, title, amount, received,
    status, signed_at, note, partition, visibility, verification, mutability,
    reality_mode, source_type, source_ref, created_at, updated_at
"""
INVOICE_COLUMNS = """
    id, owner_entity_id, contract_id, deal_id, amount, status, issued_on,
    paid_on, note, partition, visibility, verification, mutability,
    reality_mode, source_type, source_ref, created_at
"""
PAYMENT_COLUMNS = """
    id, owner_entity_id, contract_id, invoice_id, amount, received_on, note,
    partition, visibility, verification, mutability, reality_mode,
    source_type, source_ref, created_at
"""
PAYABLE_COLUMNS = """
    id, owner_entity_id, vendor, amount, due_on, status, paid_on, note,
    partition, visibility, verification, mutability, reality_mode,
    source_type, source_ref, created_at, updated_at
"""
FINANCING_COLUMNS = """
    id, owner_entity_id, kind, lender, principal, repaid, status, deal_id,
    contract_id, taken_on, closed_on, note, partition, visibility,
    verification, mutability, reality_mode, source_type, source_ref,
    created_at
"""
CASH_EVENT_COLUMNS = """
    id, owner_entity_id, kind, amount, ref_type, ref_id, unit_id, note,
    created_at
"""


class CompanyDealCreate(BaseModel):
    owner_entity_id: UUID
    customer_id: UUID | None = None
    unit_id: UUID | None = None
    title: str = Field(min_length=1, max_length=300)
    amount: float = Field(default=0, ge=0)
    note: str | None = None
    visibility: _VISIBILITY = "PRIVATE"
    verification: _VERIFICATION = "UNCONFIRMED"
    reality_mode: _REALITY_MODE = "USER_ASSERTED"
    source_ref: str | None = Field(default=None, max_length=500)


class CompanyDealDecide(BaseModel):
    decision: Literal["APPROVE", "REJECT"]
    note: str | None = None
    decided_by: str | None = Field(default=None, max_length=120)


class CompanyDealResponse(BaseModel):
    id: UUID
    owner_entity_id: UUID
    customer_id: UUID | None
    unit_id: UUID | None
    title: str
    amount: float
    status: str
    decided_by: str | None
    decided_at: datetime | None
    decision_note: str | None
    delivered_at: datetime | None
    collected_at: datetime | None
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


class CompanyCustomerCreate(BaseModel):
    owner_entity_id: UUID
    name: str = Field(min_length=1, max_length=200)
    sector: str | None = Field(default=None, max_length=120)
    contact: str | None = Field(default=None, max_length=200)
    note: str | None = None
    visibility: _VISIBILITY = "PRIVATE"
    verification: _VERIFICATION = "UNCONFIRMED"
    reality_mode: _REALITY_MODE = "USER_ASSERTED"
    source_ref: str | None = Field(default=None, max_length=500)


class CompanyCustomerUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    sector: str | None = Field(default=None, max_length=120)
    contact: str | None = Field(default=None, max_length=200)
    note: str | None = None
    status: Literal["ACTIVE", "INACTIVE"] | None = None


class CompanyCustomerResponse(BaseModel):
    id: UUID
    owner_entity_id: UUID
    name: str
    sector: str | None
    contact: str | None
    note: str | None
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


class CompanyContractCreate(BaseModel):
    owner_entity_id: UUID
    customer_id: UUID
    deal_id: UUID | None = None
    title: str = Field(min_length=1, max_length=300)
    amount: float = Field(default=0, ge=0)
    note: str | None = None
    visibility: _VISIBILITY = "PRIVATE"
    verification: _VERIFICATION = "UNCONFIRMED"
    reality_mode: _REALITY_MODE = "USER_ASSERTED"
    source_ref: str | None = Field(default=None, max_length=500)


class CompanyContractUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    amount: float | None = Field(default=None, ge=0)
    status: Literal["DRAFT", "SIGNED", "FULFILLED", "PAID", "CANCELLED"] | None = None
    note: str | None = None


class CompanyContractResponse(BaseModel):
    id: UUID
    owner_entity_id: UUID
    customer_id: UUID
    deal_id: UUID | None
    title: str
    amount: float
    received: float
    status: str
    signed_at: datetime | None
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


class CompanyInvoiceCreate(BaseModel):
    owner_entity_id: UUID
    contract_id: UUID | None = None
    deal_id: UUID | None = None
    amount: float = Field(default=0, ge=0)
    note: str | None = None
    visibility: _VISIBILITY = "PRIVATE"
    verification: _VERIFICATION = "UNCONFIRMED"
    reality_mode: _REALITY_MODE = "USER_ASSERTED"
    source_ref: str | None = Field(default=None, max_length=500)


class CompanyInvoiceUpdate(BaseModel):
    status: Literal["ISSUED", "PAID", "VOID"] | None = None
    note: str | None = None


class CompanyInvoiceResponse(BaseModel):
    id: UUID
    owner_entity_id: UUID
    contract_id: UUID | None
    deal_id: UUID | None
    amount: float
    status: str
    issued_on: date
    paid_on: date | None
    note: str | None
    partition: str
    visibility: str
    verification: str
    mutability: str
    reality_mode: str
    source_type: str
    source_ref: str | None
    created_at: datetime


class CompanyPaymentCreate(BaseModel):
    owner_entity_id: UUID
    contract_id: UUID | None = None
    invoice_id: UUID | None = None
    amount: float = Field(gt=0)
    received_on: date | None = None
    note: str | None = None
    visibility: _VISIBILITY = "PRIVATE"
    verification: _VERIFICATION = "UNCONFIRMED"
    reality_mode: _REALITY_MODE = "USER_ASSERTED"
    source_ref: str | None = Field(default=None, max_length=500)


class CompanyPaymentResponse(BaseModel):
    id: UUID
    owner_entity_id: UUID
    contract_id: UUID | None
    invoice_id: UUID | None
    amount: float
    received_on: date
    note: str | None
    partition: str
    visibility: str
    verification: str
    mutability: str
    reality_mode: str
    source_type: str
    source_ref: str | None
    created_at: datetime


class CompanyPayableCreate(BaseModel):
    owner_entity_id: UUID
    vendor: str = Field(min_length=1, max_length=200)
    amount: float = Field(default=0, ge=0)
    due_on: date | None = None
    note: str | None = None
    visibility: _VISIBILITY = "PRIVATE"
    verification: _VERIFICATION = "UNCONFIRMED"
    reality_mode: _REALITY_MODE = "USER_ASSERTED"
    source_ref: str | None = Field(default=None, max_length=500)


class CompanyPayableResponse(BaseModel):
    id: UUID
    owner_entity_id: UUID
    vendor: str
    amount: float
    due_on: date | None
    status: str
    paid_on: date | None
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


class CompanyFinancingCreate(BaseModel):
    owner_entity_id: UUID
    kind: Literal["PLEDGE_LOAN", "CREDIT_LOAN", "OTHER"] = "PLEDGE_LOAN"
    lender: str | None = Field(default=None, max_length=200)
    principal: float = Field(gt=0)
    deal_id: UUID | None = None
    contract_id: UUID | None = None
    note: str | None = None
    visibility: _VISIBILITY = "PRIVATE"
    verification: _VERIFICATION = "UNCONFIRMED"
    reality_mode: _REALITY_MODE = "USER_ASSERTED"
    source_ref: str | None = Field(default=None, max_length=500)


class CompanyFinancingRepay(BaseModel):
    amount: float = Field(gt=0)


class CompanyExpenseCreate(BaseModel):
    owner_entity_id: UUID
    amount: float = Field(gt=0)
    note: str | None = Field(default=None, max_length=500)
    unit_id: UUID | None = None
    visibility: _VISIBILITY = "PRIVATE"


class CompanyPayrollCreate(BaseModel):
    owner_entity_id: UUID
    amount: float | None = Field(default=None, gt=0)
    month: str | None = Field(default=None, max_length=16)
    visibility: _VISIBILITY = "PRIVATE"


async def _insert_cash_event(
    conn,
    owner_entity_id: UUID,
    kind: str,
    amount: float,
    ref_type: str | None = None,
    ref_id: UUID | None = None,
    unit_id: UUID | None = None,
    note: str | None = None,
    visibility: str = "PRIVATE",
) -> None:
    """一条真实现金移动（只追加）。余额 = SUM(amount)，由调用方事务保证原子。"""
    await conn.execute(
        """
        INSERT INTO company_cash_events (
            id, owner_entity_id, kind, amount, ref_type, ref_id, unit_id,
            note, partition, visibility, verification, mutability,
            reality_mode, source_type
        ) VALUES (
            $1,$2,$3,$4,$5,$6,$7,$8,'GROWTH',$9,'UNCONFIRMED','APPEND_ONLY',
            'USER_ASSERTED','PLUGIN_EVENT'
        )
        """,
        uuid4(), owner_entity_id, kind, round(float(amount), 2), ref_type,
        ref_id, unit_id, note, visibility,
    )


async def _cash_balance(conn, owner_entity_id: UUID | None, visibility: list[str]) -> float:
    row = await conn.fetchrow(
        """
        SELECT COALESCE(SUM(amount), 0) AS balance
        FROM company_cash_events
        WHERE visibility = ANY($1::text[])
          AND ($2::uuid IS NULL OR owner_entity_id = $2)
        """,
        visibility, owner_entity_id,
    )
    return float(row["balance"] or 0)


async def _audit(
    conn, principal: Principal, action: str, resource_type: str,
    resource_id: str, metadata: dict,
) -> None:
    await conn.execute(
        """
        INSERT INTO audit_events
            (principal_id, action, resource_type, resource_id, outcome, metadata)
        VALUES ($1,$2,$3,$4,'ALLOW',$5::jsonb)
        """,
        principal.id, action, resource_type, resource_id, json.dumps(metadata),
    )


# ---- 经营决策流（立项 / 接单 / 交付 / 回款） ----

@router.post("/deals", response_model=CompanyDealResponse)
async def create_company_deal(
    request: CompanyDealCreate,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:company"))],
) -> CompanyDealResponse:
    """立项：新建一笔经营决策（DRAFT），等总裁批预算（decide）。"""
    check_write_labels(principal, request.visibility, request.verification)
    require_domain_scope(principal, "write", "company")
    deal_id = uuid4()
    async with database.connection() as conn:
        async with conn.transaction():
            await _ensure_entity_exists(conn, request.owner_entity_id, "owner_entity_not_found")
            if request.customer_id is not None:
                cust = await conn.fetchval(
                    "SELECT EXISTS(SELECT 1 FROM company_customers WHERE id = $1)",
                    request.customer_id,
                )
                if not cust:
                    raise HTTPException(status_code=404, detail="customer_not_found")
            if request.unit_id is not None:
                await _ensure_unit_same_owner(conn, request.unit_id, request.owner_entity_id)
            row = await conn.fetchrow(
                f"""
                INSERT INTO company_deals (
                    id, owner_entity_id, customer_id, unit_id, title, amount,
                    status, note, partition, visibility, verification,
                    mutability, reality_mode, source_type, source_ref
                ) VALUES (
                    $1,$2,$3,$4,$5,$6,'DRAFT',$7,'GROWTH',$8,$9,'MUTABLE',$10,
                    'PLUGIN_EVENT',$11
                )
                RETURNING {DEAL_COLUMNS}
                """,
                deal_id, request.owner_entity_id, request.customer_id,
                request.unit_id, request.title, request.amount, request.note,
                request.visibility, request.verification, request.reality_mode,
                request.source_ref,
            )
            await _audit(conn, principal, "CREATE", "COMPANY_DEAL", str(deal_id),
                         {"title": request.title, "amount": request.amount})
    return CompanyDealResponse(**dict(row))


@router.get("/deals")
async def list_company_deals(
    principal: Annotated[Principal, Depends(require_scope("data:read:domain:company"))],
    owner_entity_id: UUID | None = None,
    status: str | None = None,
    customer_id: UUID | None = None,
    unit_id: UUID | None = None,
) -> dict[str, Any]:
    require_domain_scope(principal, "read", "company")
    allowed_visibility = resolve_read_visibility(principal, scope_type="PRIVATE")
    if status is not None and status not in DEAL_STATUSES:
        raise HTTPException(status_code=422, detail="invalid_status_filter")
    async with database.connection() as conn:
        rows = await conn.fetch(
            f"""
            SELECT {DEAL_COLUMNS}
            FROM company_deals
            WHERE visibility = ANY($1::text[])
              AND ($2::uuid IS NULL OR owner_entity_id = $2)
              AND ($3::text IS NULL OR status = $3)
              AND ($4::uuid IS NULL OR customer_id = $4)
              AND ($5::uuid IS NULL OR unit_id = $5)
            ORDER BY created_at DESC
            LIMIT 200
            """,
            allowed_visibility, owner_entity_id, status, customer_id, unit_id,
        )
    items = [CompanyDealResponse(**dict(row)).model_dump(mode="json") for row in rows]
    return {"items": items, "count": len(items)}


@router.get("/deals/{deal_id}", response_model=CompanyDealResponse)
async def get_company_deal(
    deal_id: UUID,
    principal: Annotated[Principal, Depends(require_scope("data:read:domain:company"))],
) -> CompanyDealResponse:
    require_domain_scope(principal, "read", "company")
    allowed_visibility = resolve_read_visibility(principal, scope_type="PRIVATE")
    async with database.connection() as conn:
        row = await conn.fetchrow(
            f"""
            SELECT {DEAL_COLUMNS}
            FROM company_deals
            WHERE id = $1 AND visibility = ANY($2::text[])
            """,
            deal_id, allowed_visibility,
        )
    if row is None:
        raise HTTPException(status_code=404, detail="deal_not_found")
    return CompanyDealResponse(**dict(row))


async def _transition_deal(
    deal_id: UUID, action: str, decision: str, principal: Principal,
    extra: dict[str, Any] | None = None,
) -> CompanyDealResponse:
    """状态机推进：校验当前状态 → 目标状态合法 → 落库 + 审计（+现金流）。"""
    extra = extra or {}
    async with database.connection() as conn:
        async with conn.transaction():
            current = await conn.fetchrow(
                f"SELECT {DEAL_COLUMNS} FROM company_deals WHERE id = $1 FOR UPDATE",
                deal_id,
            )
            if current is None:
                raise HTTPException(status_code=404, detail="deal_not_found")
            require_domain_scope(principal, "write", "company")
            allowed = DEAL_TRANSITIONS.get(action, {}).get(current["status"])
            if allowed is None:
                raise HTTPException(
                    status_code=409,
                    detail=f"deal_transition_not_allowed:{action}:{current['status']}",
                )
            target = allowed.get(decision, allowed.get(""))
            if target is None:
                raise HTTPException(
                    status_code=422,
                    detail=f"invalid_decision:{decision}:{current['status']}",
                )
            sets = ["status = $2", "updated_at = now()"]
            params: list[Any] = [deal_id, target]
            if action == "decide":
                sets += ["decided_by = $3", "decided_at = now()", "decision_note = $4"]
                params += [
                    extra.get("decided_by") or "总裁",
                    extra.get("note"),
                ]
            if action == "deliver":
                sets += ["delivered_at = now()"]
            if action == "collect":
                sets += ["collected_at = now()"]
                # 真实现金流入：回款进现金流总账（只追加）
                await _insert_cash_event(
                    conn, current["owner_entity_id"], "COLLECTION",
                    float(current["amount"]), ref_type="deal", ref_id=deal_id,
                    unit_id=current["unit_id"], note=f"回款：{current['title']}",
                    visibility=current["visibility"],
                )
            row = await conn.fetchrow(
                f"""
                UPDATE company_deals SET {", ".join(sets)}
                WHERE id = $1
                RETURNING {DEAL_COLUMNS}
                """,
                *params,
            )
            await _audit(conn, principal, "TRANSITION", "COMPANY_DEAL", str(deal_id),
                         {"action": action, "decision": decision or None,
                          "from": current["status"], "to": target})
    return CompanyDealResponse(**dict(row))


@router.post("/deals/{deal_id}/decide", response_model=CompanyDealResponse)
async def decide_company_deal(
    deal_id: UUID,
    request: CompanyDealDecide,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:company"))],
) -> CompanyDealResponse:
    """接单 / 批预算：APPROVE → APPROVED，REJECT → REJECTED（留决策痕迹）。"""
    return await _transition_deal(
        deal_id, "decide", request.decision, principal,
        {"note": request.note, "decided_by": request.decided_by},
    )


@router.post("/deals/{deal_id}/start", response_model=CompanyDealResponse)
async def start_company_deal(
    deal_id: UUID,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:company"))],
) -> CompanyDealResponse:
    """开工：APPROVED → IN_PROGRESS。"""
    return await _transition_deal(deal_id, "start", "", principal)


@router.post("/deals/{deal_id}/deliver", response_model=CompanyDealResponse)
async def deliver_company_deal(
    deal_id: UUID,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:company"))],
) -> CompanyDealResponse:
    """交付：IN_PROGRESS → DELIVERED；应收由此产生（DELIVERED 金额合计）。"""
    return await _transition_deal(deal_id, "deliver", "", principal)


@router.post("/deals/{deal_id}/collect", response_model=CompanyDealResponse)
async def collect_company_deal(
    deal_id: UUID,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:company"))],
) -> CompanyDealResponse:
    """回款：DELIVERED → COLLECTED；全额真实现金流入（COLLECTION 现金流）。"""
    return await _transition_deal(deal_id, "collect", "", principal)


@router.post("/deals/{deal_id}/cancel", response_model=CompanyDealResponse)
async def cancel_company_deal(
    deal_id: UUID,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:company"))],
) -> CompanyDealResponse:
    """取消：DRAFT|APPROVED → CANCELLED（开工后不可取消，只能交付/回款）。"""
    return await _transition_deal(deal_id, "cancel", "", principal)


@router.post("/deals/{deal_id}/close", response_model=CompanyDealResponse)
async def close_company_deal(
    deal_id: UUID,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:company"))],
) -> CompanyDealResponse:
    """结案：COLLECTED|REJECTED|CANCELLED → CLOSED。"""
    return await _transition_deal(deal_id, "close", "", principal)


# ---- 市场 / 客户（customer → contract → invoice → payment） ----

@router.post("/customers", response_model=CompanyCustomerResponse)
async def create_company_customer(
    request: CompanyCustomerCreate,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:company"))],
) -> CompanyCustomerResponse:
    check_write_labels(principal, request.visibility, request.verification)
    require_domain_scope(principal, "write", "company")
    customer_id = uuid4()
    async with database.connection() as conn:
        async with conn.transaction():
            await _ensure_entity_exists(conn, request.owner_entity_id, "owner_entity_not_found")
            row = await conn.fetchrow(
                f"""
                INSERT INTO company_customers (
                    id, owner_entity_id, name, sector, contact, note, status,
                    partition, visibility, verification, mutability,
                    reality_mode, source_type, source_ref
                ) VALUES (
                    $1,$2,$3,$4,$5,$6,'ACTIVE','GROWTH',$7,$8,'MUTABLE',$9,
                    'PLUGIN_EVENT',$10
                )
                RETURNING {CUSTOMER_COLUMNS}
                """,
                customer_id, request.owner_entity_id, request.name,
                request.sector, request.contact, request.note,
                request.visibility, request.verification, request.reality_mode,
                request.source_ref,
            )
            await _audit(conn, principal, "CREATE", "COMPANY_CUSTOMER", str(customer_id),
                         {"name": request.name, "sector": request.sector})
    return CompanyCustomerResponse(**dict(row))


@router.get("/customers")
async def list_company_customers(
    principal: Annotated[Principal, Depends(require_scope("data:read:domain:company"))],
    owner_entity_id: UUID | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    require_domain_scope(principal, "read", "company")
    allowed_visibility = resolve_read_visibility(principal, scope_type="PRIVATE")
    async with database.connection() as conn:
        rows = await conn.fetch(
            f"""
            SELECT {CUSTOMER_COLUMNS}
            FROM company_customers
            WHERE visibility = ANY($1::text[])
              AND ($2::uuid IS NULL OR owner_entity_id = $2)
              AND ($3::text IS NULL OR status = $3)
            ORDER BY created_at DESC
            LIMIT 200
            """,
            allowed_visibility, owner_entity_id, status,
        )
    items = [CompanyCustomerResponse(**dict(row)).model_dump(mode="json") for row in rows]
    return {"items": items, "count": len(items)}


@router.patch("/customers/{customer_id}", response_model=CompanyCustomerResponse)
async def update_company_customer(
    customer_id: UUID,
    request: CompanyCustomerUpdate,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:company"))],
) -> CompanyCustomerResponse:
    require_domain_scope(principal, "write", "company")
    changes = request.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(status_code=422, detail="no_fields_to_update")
    async with database.connection() as conn:
        async with conn.transaction():
            current = await conn.fetchrow(
                f"SELECT {CUSTOMER_COLUMNS} FROM company_customers WHERE id = $1 FOR UPDATE",
                customer_id,
            )
            if current is None:
                raise HTTPException(status_code=404, detail="customer_not_found")
            row = await conn.fetchrow(
                f"""
                UPDATE company_customers SET
                    name = $2, sector = $3, contact = $4, note = $5,
                    status = $6, updated_at = now()
                WHERE id = $1
                RETURNING {CUSTOMER_COLUMNS}
                """,
                customer_id,
                changes.get("name", current["name"]),
                changes.get("sector", current["sector"]),
                changes.get("contact", current["contact"]),
                changes.get("note", current["note"]),
                changes.get("status", current["status"]),
            )
            await _audit(conn, principal, "UPDATE", "COMPANY_CUSTOMER", str(customer_id),
                         {"changed": sorted(changes)})
    return CompanyCustomerResponse(**dict(row))


@router.post("/contracts", response_model=CompanyContractResponse)
async def create_company_contract(
    request: CompanyContractCreate,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:company"))],
) -> CompanyContractResponse:
    check_write_labels(principal, request.visibility, request.verification)
    require_domain_scope(principal, "write", "company")
    contract_id = uuid4()
    async with database.connection() as conn:
        async with conn.transaction():
            await _ensure_entity_exists(conn, request.owner_entity_id, "owner_entity_not_found")
            cust = await conn.fetchval(
                "SELECT owner_entity_id FROM company_customers WHERE id = $1",
                request.customer_id,
            )
            if cust is None:
                raise HTTPException(status_code=404, detail="customer_not_found")
            if cust != request.owner_entity_id:
                raise HTTPException(status_code=409, detail="customer_owner_mismatch")
            if request.deal_id is not None:
                deal = await conn.fetchrow(
                    "SELECT owner_entity_id FROM company_deals WHERE id = $1",
                    request.deal_id,
                )
                if deal is None:
                    raise HTTPException(status_code=404, detail="deal_not_found")
                if deal["owner_entity_id"] != request.owner_entity_id:
                    raise HTTPException(status_code=409, detail="deal_owner_mismatch")
            row = await conn.fetchrow(
                f"""
                INSERT INTO company_contracts (
                    id, owner_entity_id, customer_id, deal_id, title, amount,
                    received, status, note, partition, visibility, verification,
                    mutability, reality_mode, source_type, source_ref
                ) VALUES (
                    $1,$2,$3,$4,$5,$6,0,'DRAFT',$7,'GROWTH',$8,$9,'MUTABLE',$10,
                    'PLUGIN_EVENT',$11
                )
                RETURNING {CONTRACT_COLUMNS}
                """,
                contract_id, request.owner_entity_id, request.customer_id,
                request.deal_id, request.title, request.amount, request.note,
                request.visibility, request.verification, request.reality_mode,
                request.source_ref,
            )
            await _audit(conn, principal, "CREATE", "COMPANY_CONTRACT", str(contract_id),
                         {"title": request.title, "amount": request.amount})
    return CompanyContractResponse(**dict(row))


@router.get("/contracts")
async def list_company_contracts(
    principal: Annotated[Principal, Depends(require_scope("data:read:domain:company"))],
    owner_entity_id: UUID | None = None,
    customer_id: UUID | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    require_domain_scope(principal, "read", "company")
    allowed_visibility = resolve_read_visibility(principal, scope_type="PRIVATE")
    async with database.connection() as conn:
        rows = await conn.fetch(
            f"""
            SELECT {CONTRACT_COLUMNS}
            FROM company_contracts
            WHERE visibility = ANY($1::text[])
              AND ($2::uuid IS NULL OR owner_entity_id = $2)
              AND ($3::uuid IS NULL OR customer_id = $3)
              AND ($4::text IS NULL OR status = $4)
            ORDER BY created_at DESC
            LIMIT 200
            """,
            allowed_visibility, owner_entity_id, customer_id, status,
        )
    items = [CompanyContractResponse(**dict(row)).model_dump(mode="json") for row in rows]
    return {"items": items, "count": len(items)}


@router.patch("/contracts/{contract_id}", response_model=CompanyContractResponse)
async def update_company_contract(
    contract_id: UUID,
    request: CompanyContractUpdate,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:company"))],
) -> CompanyContractResponse:
    """签署/履行/结案状态机：DRAFT→SIGNED→FULFILLED→PAID；DRAFT|SIGNED→CANCELLED。"""
    require_domain_scope(principal, "write", "company")
    changes = request.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(status_code=422, detail="no_fields_to_update")
    async with database.connection() as conn:
        async with conn.transaction():
            current = await conn.fetchrow(
                f"SELECT {CONTRACT_COLUMNS} FROM company_contracts WHERE id = $1 FOR UPDATE",
                contract_id,
            )
            if current is None:
                raise HTTPException(status_code=404, detail="contract_not_found")
            new_status = changes.get("status")
            if new_status is not None:
                if new_status not in CONTRACT_TRANSITIONS.get(current["status"], set()):
                    raise HTTPException(
                        status_code=409,
                        detail=f"contract_transition_not_allowed:{current['status']}:{new_status}",
                    )
            row = await conn.fetchrow(
                f"""
                UPDATE company_contracts SET
                    title = $2, amount = $3, status = $4, note = $5,
                    signed_at = CASE WHEN $4 = 'SIGNED' AND signed_at IS NULL
                                     THEN now() ELSE signed_at END,
                    updated_at = now()
                WHERE id = $1
                RETURNING {CONTRACT_COLUMNS}
                """,
                contract_id,
                changes.get("title", current["title"]),
                changes.get("amount", current["amount"]),
                new_status or current["status"],
                changes.get("note", current["note"]),
            )
            await _audit(conn, principal, "UPDATE", "COMPANY_CONTRACT", str(contract_id),
                         {"changed": sorted(changes)})
    return CompanyContractResponse(**dict(row))


@router.post("/invoices", response_model=CompanyInvoiceResponse)
async def create_company_invoice(
    request: CompanyInvoiceCreate,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:company"))],
) -> CompanyInvoiceResponse:
    """开票：挂合同或 deal（二选一或都不挂=临时票）；状态 ISSUED。"""
    check_write_labels(principal, request.visibility, request.verification)
    require_domain_scope(principal, "write", "company")
    invoice_id = uuid4()
    async with database.connection() as conn:
        async with conn.transaction():
            await _ensure_entity_exists(conn, request.owner_entity_id, "owner_entity_not_found")
            if request.contract_id is not None:
                c = await conn.fetchrow(
                    "SELECT owner_entity_id FROM company_contracts WHERE id = $1",
                    request.contract_id,
                )
                if c is None:
                    raise HTTPException(status_code=404, detail="contract_not_found")
                if c["owner_entity_id"] != request.owner_entity_id:
                    raise HTTPException(status_code=409, detail="contract_owner_mismatch")
            if request.deal_id is not None:
                d = await conn.fetchrow(
                    "SELECT owner_entity_id FROM company_deals WHERE id = $1",
                    request.deal_id,
                )
                if d is None:
                    raise HTTPException(status_code=404, detail="deal_not_found")
                if d["owner_entity_id"] != request.owner_entity_id:
                    raise HTTPException(status_code=409, detail="deal_owner_mismatch")
            row = await conn.fetchrow(
                f"""
                INSERT INTO company_invoices (
                    id, owner_entity_id, contract_id, deal_id, amount, status,
                    issued_on, note, partition, visibility, verification,
                    mutability, reality_mode, source_type, source_ref
                ) VALUES (
                    $1,$2,$3,$4,$5,'ISSUED',CURRENT_DATE,$6,'GROWTH',$7,$8,
                    'MUTABLE',$9,'PLUGIN_EVENT',$10
                )
                RETURNING {INVOICE_COLUMNS}
                """,
                invoice_id, request.owner_entity_id, request.contract_id,
                request.deal_id, request.amount, request.note,
                request.visibility, request.verification, request.reality_mode,
                request.source_ref,
            )
            await _audit(conn, principal, "CREATE", "COMPANY_INVOICE", str(invoice_id),
                         {"amount": request.amount,
                          "contract_id": str(request.contract_id) if request.contract_id else None})
    return CompanyInvoiceResponse(**dict(row))


@router.get("/invoices")
async def list_company_invoices(
    principal: Annotated[Principal, Depends(require_scope("data:read:domain:company"))],
    owner_entity_id: UUID | None = None,
    contract_id: UUID | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    require_domain_scope(principal, "read", "company")
    allowed_visibility = resolve_read_visibility(principal, scope_type="PRIVATE")
    async with database.connection() as conn:
        rows = await conn.fetch(
            f"""
            SELECT {INVOICE_COLUMNS}
            FROM company_invoices
            WHERE visibility = ANY($1::text[])
              AND ($2::uuid IS NULL OR owner_entity_id = $2)
              AND ($3::uuid IS NULL OR contract_id = $3)
              AND ($4::text IS NULL OR status = $4)
            ORDER BY created_at DESC
            LIMIT 200
            """,
            allowed_visibility, owner_entity_id, contract_id, status,
        )
    items = [CompanyInvoiceResponse(**dict(row)).model_dump(mode="json") for row in rows]
    return {"items": items, "count": len(items)}


@router.patch("/invoices/{invoice_id}", response_model=CompanyInvoiceResponse)
async def update_company_invoice(
    invoice_id: UUID,
    request: CompanyInvoiceUpdate,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:company"))],
) -> CompanyInvoiceResponse:
    require_domain_scope(principal, "write", "company")
    changes = request.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(status_code=422, detail="no_fields_to_update")
    async with database.connection() as conn:
        async with conn.transaction():
            current = await conn.fetchrow(
                f"SELECT {INVOICE_COLUMNS} FROM company_invoices WHERE id = $1 FOR UPDATE",
                invoice_id,
            )
            if current is None:
                raise HTTPException(status_code=404, detail="invoice_not_found")
            new_status = changes.get("status")
            if new_status is not None:
                if new_status not in INVOICE_TRANSITIONS.get(current["status"], set()):
                    raise HTTPException(
                        status_code=409,
                        detail=f"invoice_transition_not_allowed:{current['status']}:{new_status}",
                    )
            row = await conn.fetchrow(
                f"""
                UPDATE company_invoices SET
                    status = $2, note = $3,
                    paid_on = CASE WHEN $2 = 'PAID' AND paid_on IS NULL
                                   THEN CURRENT_DATE ELSE paid_on END
                WHERE id = $1
                RETURNING {INVOICE_COLUMNS}
                """,
                invoice_id,
                new_status or current["status"],
                changes.get("note", current["note"]),
            )
            await _audit(conn, principal, "UPDATE", "COMPANY_INVOICE", str(invoice_id),
                         {"changed": sorted(changes)})
    return CompanyInvoiceResponse(**dict(row))


@router.post("/payments", response_model=CompanyPaymentResponse)
async def create_company_payment(
    request: CompanyPaymentCreate,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:company"))],
) -> CompanyPaymentResponse:
    """回款（真金白银）：流水只追加 + COLLECTION 现金流 + 核销发票/合同。"""
    check_write_labels(principal, request.visibility, request.verification)
    require_domain_scope(principal, "write", "company")
    payment_id = uuid4()
    async with database.connection() as conn:
        async with conn.transaction():
            await _ensure_entity_exists(conn, request.owner_entity_id, "owner_entity_not_found")
            if request.invoice_id is not None:
                inv = await conn.fetchrow(
                    "SELECT owner_entity_id, status FROM company_invoices WHERE id = $1",
                    request.invoice_id,
                )
                if inv is None:
                    raise HTTPException(status_code=404, detail="invoice_not_found")
                if inv["owner_entity_id"] != request.owner_entity_id:
                    raise HTTPException(status_code=409, detail="invoice_owner_mismatch")
                if inv["status"] != "ISSUED":
                    raise HTTPException(
                        status_code=409, detail=f"invoice_not_payable:{inv['status']}")
            if request.contract_id is not None:
                con = await conn.fetchrow(
                    "SELECT owner_entity_id, status, amount, received FROM company_contracts WHERE id = $1",
                    request.contract_id,
                )
                if con is None:
                    raise HTTPException(status_code=404, detail="contract_not_found")
                if con["owner_entity_id"] != request.owner_entity_id:
                    raise HTTPException(status_code=409, detail="contract_owner_mismatch")
                if con["status"] not in {"SIGNED", "FULFILLED"}:
                    raise HTTPException(
                        status_code=409, detail=f"contract_not_receiving:{con['status']}")
            row = await conn.fetchrow(
                f"""
                INSERT INTO company_payments (
                    id, owner_entity_id, contract_id, invoice_id, amount,
                    received_on, note, partition, visibility, verification,
                    mutability, reality_mode, source_type, source_ref
                ) VALUES (
                    $1,$2,$3,$4,$5,COALESCE($6, CURRENT_DATE),$7,'GROWTH',$8,$9,
                    'APPEND_ONLY',$10,'PLUGIN_EVENT',$11
                )
                RETURNING {PAYMENT_COLUMNS}
                """,
                payment_id, request.owner_entity_id, request.contract_id,
                request.invoice_id, request.amount, request.received_on,
                request.note, request.visibility, request.verification,
                request.reality_mode, request.source_ref,
            )
            # 真实现金流入
            await _insert_cash_event(
                conn, request.owner_entity_id, "COLLECTION", request.amount,
                ref_type="payment", ref_id=payment_id, note=request.note,
                visibility=request.visibility,
            )
            # 核销发票
            if request.invoice_id is not None:
                await conn.execute(
                    """
                    UPDATE company_invoices
                    SET status = 'PAID', paid_on = COALESCE(paid_on, CURRENT_DATE)
                    WHERE id = $1 AND status = 'ISSUED'
                    """,
                    request.invoice_id,
                )
            # 核销合同（累计回款；回满 → PAID）
            if request.contract_id is not None:
                await conn.execute(
                    """
                    UPDATE company_contracts SET
                        received = received + $2,
                        status = CASE WHEN received + $2 >= amount THEN 'PAID'
                                      ELSE 'FULFILLED' END,
                        updated_at = now()
                    WHERE id = $1
                    """,
                    request.contract_id, request.amount,
                )
            await _audit(conn, principal, "CREATE", "COMPANY_PAYMENT", str(payment_id),
                         {"amount": request.amount,
                          "contract_id": str(request.contract_id) if request.contract_id else None,
                          "invoice_id": str(request.invoice_id) if request.invoice_id else None})
    return CompanyPaymentResponse(**dict(row))


@router.get("/payments")
async def list_company_payments(
    principal: Annotated[Principal, Depends(require_scope("data:read:domain:company"))],
    owner_entity_id: UUID | None = None,
    contract_id: UUID | None = None,
) -> dict[str, Any]:
    require_domain_scope(principal, "read", "company")
    allowed_visibility = resolve_read_visibility(principal, scope_type="PRIVATE")
    async with database.connection() as conn:
        rows = await conn.fetch(
            f"""
            SELECT {PAYMENT_COLUMNS}
            FROM company_payments
            WHERE visibility = ANY($1::text[])
              AND ($2::uuid IS NULL OR owner_entity_id = $2)
              AND ($3::uuid IS NULL OR contract_id = $3)
            ORDER BY received_on DESC, created_at DESC
            LIMIT 200
            """,
            allowed_visibility, owner_entity_id, contract_id,
        )
    items = [CompanyPaymentResponse(**dict(row)).model_dump(mode="json") for row in rows]
    return {"items": items, "count": len(items)}


# ---- 现金流（真扣真记）+ 日常经营动作 ----

@router.get("/cash")
async def company_cash_overview(
    principal: Annotated[Principal, Depends(require_scope("data:read:domain:company"))],
    owner_entity_id: UUID | None = None,
) -> dict[str, Any]:
    """现金流总览：余额（SUM 现金流）+ 按类汇总 + 应收（deal/发票）+ 负债 +
    待付应付 + 在还融资 + 最近现金流。"""
    require_domain_scope(principal, "read", "company")
    allowed_visibility = resolve_read_visibility(principal, scope_type="PRIVATE")
    async with database.connection() as conn:
        balance = await _cash_balance(conn, owner_entity_id, allowed_visibility)
        kind_rows = await conn.fetch(
            """
            SELECT kind, count(*) AS n, SUM(amount) AS total
            FROM company_cash_events
            WHERE visibility = ANY($1::text[])
              AND ($2::uuid IS NULL OR owner_entity_id = $2)
            GROUP BY kind
            """,
            allowed_visibility, owner_entity_id,
        )
        receivable_deals = await conn.fetchval(
            """
            SELECT COALESCE(SUM(amount), 0)
            FROM company_deals
            WHERE status = 'DELIVERED' AND visibility = ANY($1::text[])
              AND ($2::uuid IS NULL OR owner_entity_id = $2)
            """,
            allowed_visibility, owner_entity_id,
        )
        receivable_invoices = await conn.fetchval(
            """
            SELECT COALESCE(SUM(amount), 0)
            FROM company_invoices
            WHERE status = 'ISSUED' AND visibility = ANY($1::text[])
              AND ($2::uuid IS NULL OR owner_entity_id = $2)
            """,
            allowed_visibility, owner_entity_id,
        )
        debt = await conn.fetchval(
            """
            SELECT COALESCE(SUM(principal - repaid), 0)
            FROM company_financings
            WHERE status = 'ACTIVE' AND visibility = ANY($1::text[])
              AND ($2::uuid IS NULL OR owner_entity_id = $2)
            """,
            allowed_visibility, owner_entity_id,
        )
        pending_payables = await conn.fetchrow(
            """
            SELECT count(*) AS n, COALESCE(SUM(amount), 0) AS total
            FROM company_payables
            WHERE status = 'PENDING' AND visibility = ANY($1::text[])
              AND ($2::uuid IS NULL OR owner_entity_id = $2)
            """,
            allowed_visibility, owner_entity_id,
        )
        event_rows = await conn.fetch(
            f"""
            SELECT {CASH_EVENT_COLUMNS}
            FROM company_cash_events
            WHERE visibility = ANY($1::text[])
              AND ($2::uuid IS NULL OR owner_entity_id = $2)
            ORDER BY created_at DESC
            LIMIT 20
            """,
            allowed_visibility, owner_entity_id,
        )
        financing_rows = await conn.fetch(
            f"""
            SELECT {FINANCING_COLUMNS}
            FROM company_financings
            WHERE status = 'ACTIVE' AND visibility = ANY($1::text[])
              AND ($2::uuid IS NULL OR owner_entity_id = $2)
            ORDER BY created_at DESC
            LIMIT 20
            """,
            allowed_visibility, owner_entity_id,
        )
    by_kind = {}
    for row in kind_rows:
        by_kind[row["kind"]] = {"count": row["n"], "total": float(row["total"] or 0)}
    rd = float(receivable_deals or 0)
    ri = float(receivable_invoices or 0)
    return {
        "balance": round(balance, 2),
        "by_kind": by_kind,
        "receivable": {
            "deals": round(rd, 2),
            "invoices": round(ri, 2),
            "total": round(rd + ri, 2),
        },
        "debt": round(float(debt or 0), 2),
        "pending_payables": {
            "count": pending_payables["n"],
            "total": round(float(pending_payables["total"] or 0), 2),
        },
        "active_financings": [dict(r) for r in financing_rows],
        "recent_events": [dict(r) for r in event_rows],
    }


@router.post("/ops/expense")
async def company_ops_expense(
    request: CompanyExpenseCreate,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:company"))],
) -> dict[str, Any]:
    """记支出（真扣）：现金 −amount，写一条 EXPENSE 现金流。"""
    require_domain_scope(principal, "write", "company")
    async with database.connection() as conn:
        async with conn.transaction():
            await _ensure_entity_exists(conn, request.owner_entity_id, "owner_entity_not_found")
            if request.unit_id is not None:
                await _ensure_unit_same_owner(conn, request.unit_id, request.owner_entity_id)
            await _insert_cash_event(
                conn, request.owner_entity_id, "EXPENSE", -abs(request.amount),
                unit_id=request.unit_id, note=request.note,
                visibility=request.visibility,
            )
            balance = await _cash_balance(conn, request.owner_entity_id, [request.visibility])
            await _audit(conn, principal, "CREATE", "COMPANY_CASH", "expense",
                         {"amount": request.amount, "note": request.note})
    return {"ok": True, "kind": "EXPENSE", "amount": request.amount,
            "balance": round(balance, 2)}


@router.post("/ops/payroll")
async def company_ops_payroll(
    request: CompanyPayrollCreate,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:company"))],
) -> dict[str, Any]:
    """发薪（真扣）：缺省金额 = 在职成员薪资合计；写一条 PAYROLL 现金流。"""
    require_domain_scope(principal, "write", "company")
    async with database.connection() as conn:
        async with conn.transaction():
            await _ensure_entity_exists(conn, request.owner_entity_id, "owner_entity_not_found")
            amount = request.amount
            employees = None
            if amount is None:
                row = await conn.fetchrow(
                    """
                    SELECT count(*) AS n, COALESCE(SUM(salary), 0) AS total
                    FROM company_members
                    WHERE owner_entity_id = $1 AND status = 'ACTIVE'
                      AND salary IS NOT NULL
                    """,
                    request.owner_entity_id,
                )
                employees = row["n"]
                amount = float(row["total"] or 0)
            if amount <= 0:
                raise HTTPException(
                    status_code=422,
                    detail="no_payroll_amount:成员没有薪资数据时请显式给出 amount",
                )
            await _insert_cash_event(
                conn, request.owner_entity_id, "PAYROLL", -abs(amount),
                note=("月度发薪 " + request.month) if request.month else "月度发薪",
                visibility=request.visibility,
            )
            balance = await _cash_balance(conn, request.owner_entity_id, [request.visibility])
            await _audit(conn, principal, "CREATE", "COMPANY_CASH", "payroll",
                         {"amount": amount, "month": request.month,
                          "employees": employees})
    return {"ok": True, "kind": "PAYROLL", "amount": round(amount, 2),
            "employees": employees, "balance": round(balance, 2)}


@router.post("/ops/close-day")
async def company_ops_close_day(
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:company"))],
    owner_entity_id: UUID | None = None,
) -> dict[str, Any]:
    """日结（真汇总）：当日现金进出、deal 流转、应收、负债、待批决策一页清。
    汇总落审计（audit_events CLOSE_DAY），不污染只追加账本；总裁动作，需写 scope。"""
    require_domain_scope(principal, "write", "company")
    allowed_visibility = resolve_read_visibility(principal, scope_type="PRIVATE")
    async with database.connection() as conn:
        today = await conn.fetchrow(
            """
            SELECT
                COALESCE(SUM(amount) FILTER (WHERE amount > 0), 0) AS cash_in,
                COALESCE(SUM(-amount) FILTER (WHERE amount < 0), 0) AS cash_out
            FROM company_cash_events
            WHERE created_at::date = CURRENT_DATE
              AND visibility = ANY($1::text[])
              AND ($2::uuid IS NULL OR owner_entity_id = $2)
            """,
            allowed_visibility, owner_entity_id,
        )
        deals_today = await conn.fetchrow(
            """
            SELECT
                count(*) FILTER (WHERE decided_at::date = CURRENT_DATE) AS decided,
                count(*) FILTER (WHERE delivered_at::date = CURRENT_DATE) AS delivered,
                count(*) FILTER (WHERE collected_at::date = CURRENT_DATE) AS collected
            FROM company_deals
            WHERE visibility = ANY($1::text[])
              AND ($2::uuid IS NULL OR owner_entity_id = $2)
            """,
            allowed_visibility, owner_entity_id,
        )
        pending = await conn.fetchval(
            """
            SELECT count(*)
            FROM company_deals
            WHERE status = 'DRAFT' AND visibility = ANY($1::text[])
              AND ($2::uuid IS NULL OR owner_entity_id = $2)
            """,
            allowed_visibility, owner_entity_id,
        )
        balance = await _cash_balance(conn, owner_entity_id, allowed_visibility)
        receivable = await conn.fetchval(
            """
            SELECT COALESCE(SUM(amount), 0)
            FROM company_deals
            WHERE status = 'DELIVERED' AND visibility = ANY($1::text[])
              AND ($2::uuid IS NULL OR owner_entity_id = $2)
            """,
            allowed_visibility, owner_entity_id,
        )
        debt = await conn.fetchval(
            """
            SELECT COALESCE(SUM(principal - repaid), 0)
            FROM company_financings
            WHERE status = 'ACTIVE' AND visibility = ANY($1::text[])
              AND ($2::uuid IS NULL OR owner_entity_id = $2)
            """,
            allowed_visibility, owner_entity_id,
        )
    async with database.connection() as conn:
        await _audit(
            conn, principal, "CLOSE_DAY", "COMPANY_OPS", str(owner_entity_id or "all"),
            {"cash_in": summary["cash_in"], "cash_out": summary["cash_out"],
             "balance": summary["balance"], "pending_decisions": summary["pending_decisions"]},
        )
    summary = {
        "date": "CURRENT_DATE",
        "cash_in": round(float(today["cash_in"] or 0), 2),
        "cash_out": round(float(today["cash_out"] or 0), 2),
        "balance": round(balance, 2),
        "deals_today": {
            "decided": deals_today["decided"],
            "delivered": deals_today["delivered"],
            "collected": deals_today["collected"],
        },
        "pending_decisions": pending,
        "receivable_deals": round(float(receivable or 0), 2),
        "debt": round(float(debt or 0), 2),
    }
    return {"ok": True, "summary": summary}


# ---- 应付 / 融资（应收质押） ----

@router.post("/payables", response_model=CompanyPayableResponse)
async def create_company_payable(
    request: CompanyPayableCreate,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:company"))],
) -> CompanyPayableResponse:
    check_write_labels(principal, request.visibility, request.verification)
    require_domain_scope(principal, "write", "company")
    payable_id = uuid4()
    async with database.connection() as conn:
        async with conn.transaction():
            await _ensure_entity_exists(conn, request.owner_entity_id, "owner_entity_not_found")
            row = await conn.fetchrow(
                f"""
                INSERT INTO company_payables (
                    id, owner_entity_id, vendor, amount, due_on, status, note,
                    partition, visibility, verification, mutability,
                    reality_mode, source_type, source_ref
                ) VALUES (
                    $1,$2,$3,$4,$5,'PENDING',$6,'GROWTH',$7,$8,'MUTABLE',$9,
                    'PLUGIN_EVENT',$10
                )
                RETURNING {PAYABLE_COLUMNS}
                """,
                payable_id, request.owner_entity_id, request.vendor,
                request.amount, request.due_on, request.note,
                request.visibility, request.verification, request.reality_mode,
                request.source_ref,
            )
            await _audit(conn, principal, "CREATE", "COMPANY_PAYABLE", str(payable_id),
                         {"vendor": request.vendor, "amount": request.amount})
    return CompanyPayableResponse(**dict(row))


@router.get("/payables")
async def list_company_payables(
    principal: Annotated[Principal, Depends(require_scope("data:read:domain:company"))],
    owner_entity_id: UUID | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    require_domain_scope(principal, "read", "company")
    allowed_visibility = resolve_read_visibility(principal, scope_type="PRIVATE")
    async with database.connection() as conn:
        rows = await conn.fetch(
            f"""
            SELECT {PAYABLE_COLUMNS}
            FROM company_payables
            WHERE visibility = ANY($1::text[])
              AND ($2::uuid IS NULL OR owner_entity_id = $2)
              AND ($3::text IS NULL OR status = $3)
            ORDER BY (due_on IS NULL), due_on, created_at DESC
            LIMIT 200
            """,
            allowed_visibility, owner_entity_id, status,
        )
    items = [CompanyPayableResponse(**dict(row)).model_dump(mode="json") for row in rows]
    return {"items": items, "count": len(items)}


@router.post("/payables/{payable_id}/pay", response_model=CompanyPayableResponse)
async def pay_company_payable(
    payable_id: UUID,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:company"))],
) -> CompanyPayableResponse:
    """付应付（真扣）：PENDING → PAID + PAYABLE_PAY 现金流 −amount。"""
    require_domain_scope(principal, "write", "company")
    async with database.connection() as conn:
        async with conn.transaction():
            current = await conn.fetchrow(
                f"SELECT {PAYABLE_COLUMNS} FROM company_payables WHERE id = $1 FOR UPDATE",
                payable_id,
            )
            if current is None:
                raise HTTPException(status_code=404, detail="payable_not_found")
            if current["status"] != "PENDING":
                raise HTTPException(
                    status_code=409, detail=f"payable_not_payable:{current['status']}")
            await _insert_cash_event(
                conn, current["owner_entity_id"], "PAYABLE_PAY",
                -abs(float(current["amount"])), ref_type="payable", ref_id=payable_id,
                note=f"付款：{current['vendor']}", visibility=current["visibility"],
            )
            row = await conn.fetchrow(
                f"""
                UPDATE company_payables
                SET status = 'PAID', paid_on = CURRENT_DATE, updated_at = now()
                WHERE id = $1
                RETURNING {PAYABLE_COLUMNS}
                """,
                payable_id,
            )
            await _audit(conn, principal, "PAY", "COMPANY_PAYABLE", str(payable_id),
                         {"amount": float(current["amount"]), "vendor": current["vendor"]})
    return CompanyPayableResponse(**dict(row))


class CompanyFinancingResponse(BaseModel):
    id: UUID
    owner_entity_id: UUID
    kind: str
    lender: str | None
    principal: float
    repaid: float
    status: str
    deal_id: UUID | None
    contract_id: UUID | None
    taken_on: date
    closed_on: date | None
    note: str | None
    partition: str
    visibility: str
    verification: str
    mutability: str
    reality_mode: str
    source_type: str
    source_ref: str | None
    created_at: datetime


@router.post("/financings", response_model=CompanyFinancingResponse)
async def create_company_financing(
    request: CompanyFinancingCreate,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:company"))],
) -> "CompanyFinancingResponse":
    """融资到账（真进现金）：挂 deal = 应收质押（deal 必须 DELIVERED 且未被
    其他 ACTIVE 融资质押）；LOAN_IN 现金流 +principal，负债增加。"""
    check_write_labels(principal, request.visibility, request.verification)
    require_domain_scope(principal, "write", "company")
    financing_id = uuid4()
    async with database.connection() as conn:
        async with conn.transaction():
            await _ensure_entity_exists(conn, request.owner_entity_id, "owner_entity_not_found")
            if request.deal_id is not None:
                deal = await conn.fetchrow(
                    "SELECT owner_entity_id, status, amount FROM company_deals WHERE id = $1",
                    request.deal_id,
                )
                if deal is None:
                    raise HTTPException(status_code=404, detail="deal_not_found")
                if deal["owner_entity_id"] != request.owner_entity_id:
                    raise HTTPException(status_code=409, detail="deal_owner_mismatch")
                if deal["status"] != "DELIVERED":
                    raise HTTPException(
                        status_code=409,
                        detail=f"deal_not_pledgeable:{deal['status']}（需已交付的应收）",
                    )
                pledged = await conn.fetchval(
                    """
                    SELECT EXISTS(SELECT 1 FROM company_financings
                                  WHERE deal_id = $1 AND status = 'ACTIVE')
                    """,
                    request.deal_id,
                )
                if pledged:
                    raise HTTPException(status_code=409, detail="deal_already_pledged")
            row = await conn.fetchrow(
                f"""
                INSERT INTO company_financings (
                    id, owner_entity_id, kind, lender, principal, repaid,
                    status, deal_id, contract_id, taken_on, note, partition,
                    visibility, verification, mutability, reality_mode,
                    source_type, source_ref
                ) VALUES (
                    $1,$2,$3,$4,$5,0,'ACTIVE',$6,$7,CURRENT_DATE,$8,'GROWTH',$9,$10,
                    'MUTABLE',$11,'PLUGIN_EVENT',$12
                )
                RETURNING {FINANCING_COLUMNS}
                """,
                financing_id, request.owner_entity_id, request.kind,
                request.lender, request.principal, request.deal_id,
                request.contract_id, request.note, request.visibility,
                request.verification, request.reality_mode, request.source_ref,
            )
            await _insert_cash_event(
                conn, request.owner_entity_id, "LOAN_IN", request.principal,
                ref_type="financing", ref_id=financing_id,
                note=f"融资到账：{request.lender or '银行'}", visibility=request.visibility,
            )
            await _audit(conn, principal, "CREATE", "COMPANY_FINANCING", str(financing_id),
                         {"kind": request.kind, "principal": request.principal,
                          "pledged_deal": str(request.deal_id) if request.deal_id else None})
    return CompanyFinancingResponse(**dict(row))


@router.get("/financings")
async def list_company_financings(
    principal: Annotated[Principal, Depends(require_scope("data:read:domain:company"))],
    owner_entity_id: UUID | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    require_domain_scope(principal, "read", "company")
    allowed_visibility = resolve_read_visibility(principal, scope_type="PRIVATE")
    async with database.connection() as conn:
        rows = await conn.fetch(
            f"""
            SELECT {FINANCING_COLUMNS}
            FROM company_financings
            WHERE visibility = ANY($1::text[])
              AND ($2::uuid IS NULL OR owner_entity_id = $2)
              AND ($3::text IS NULL OR status = $3)
            ORDER BY created_at DESC
            LIMIT 200
            """,
            allowed_visibility, owner_entity_id, status,
        )
    items = [CompanyFinancingResponse(**dict(row)).model_dump(mode="json") for row in rows]
    return {"items": items, "count": len(items)}


@router.post("/financings/{financing_id}/repay", response_model=CompanyFinancingResponse)
async def repay_company_financing(
    financing_id: UUID,
    request: CompanyFinancingRepay,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:company"))],
) -> CompanyFinancingResponse:
    """还款（真扣）：LOAN_REPAY 现金流 −paid；还清自动 CLOSED（质押释放）。"""
    require_domain_scope(principal, "write", "company")
    async with database.connection() as conn:
        async with conn.transaction():
            current = await conn.fetchrow(
                f"SELECT {FINANCING_COLUMNS} FROM company_financings WHERE id = $1 FOR UPDATE",
                financing_id,
            )
            if current is None:
                raise HTTPException(status_code=404, detail="financing_not_found")
            if current["status"] != "ACTIVE":
                raise HTTPException(status_code=409, detail="financing_not_active")
            outstanding = float(current["principal"]) - float(current["repaid"])
            paid = min(request.amount, outstanding)
            repaid = float(current["repaid"]) + paid
            closed = repaid >= float(current["principal"]) - 0.005
            row = await conn.fetchrow(
                f"""
                UPDATE company_financings
                SET repaid = $2,
                    status = CASE WHEN $3 THEN 'CLOSED' ELSE status END,
                    closed_on = CASE WHEN $3 THEN CURRENT_DATE ELSE closed_on END
                WHERE id = $1
                RETURNING {FINANCING_COLUMNS}
                """,
                financing_id, round(repaid, 2), closed,
            )
            await _insert_cash_event(
                conn, current["owner_entity_id"], "LOAN_REPAY", -paid,
                ref_type="financing", ref_id=financing_id,
                note=f"偿还融资：{current['lender'] or '银行'}", visibility=current["visibility"],
            )
            await _audit(conn, principal, "REPAY", "COMPANY_FINANCING", str(financing_id),
                         {"paid": paid, "outstanding_before": outstanding, "closed": closed})
    return CompanyFinancingResponse(**dict(row))


# ---- 市场一页拉全 / 组织汇报链 ----

@router.get("/market")
async def company_market_bundle(
    principal: Annotated[Principal, Depends(require_scope("data:read:domain:company"))],
    owner_entity_id: UUID | None = None,
) -> dict[str, Any]:
    """市场/客户一页拉全：customers + contracts + invoices + payments。"""
    require_domain_scope(principal, "read", "company")
    allowed_visibility = resolve_read_visibility(principal, scope_type="PRIVATE")
    async with database.connection() as conn:
        customers = await conn.fetch(
            f"SELECT {CUSTOMER_COLUMNS} FROM company_customers "
            f"WHERE visibility = ANY($1::text[]) AND ($2::uuid IS NULL OR owner_entity_id = $2) "
            f"ORDER BY created_at DESC LIMIT 100",
            allowed_visibility, owner_entity_id,
        )
        contracts = await conn.fetch(
            f"SELECT {CONTRACT_COLUMNS} FROM company_contracts "
            f"WHERE visibility = ANY($1::text[]) AND ($2::uuid IS NULL OR owner_entity_id = $2) "
            f"ORDER BY created_at DESC LIMIT 100",
            allowed_visibility, owner_entity_id,
        )
        invoices = await conn.fetch(
            f"SELECT {INVOICE_COLUMNS} FROM company_invoices "
            f"WHERE visibility = ANY($1::text[]) AND ($2::uuid IS NULL OR owner_entity_id = $2) "
            f"ORDER BY created_at DESC LIMIT 100",
            allowed_visibility, owner_entity_id,
        )
        payments = await conn.fetch(
            f"SELECT {PAYMENT_COLUMNS} FROM company_payments "
            f"WHERE visibility = ANY($1::text[]) AND ($2::uuid IS NULL OR owner_entity_id = $2) "
            f"ORDER BY received_on DESC, created_at DESC LIMIT 100",
            allowed_visibility, owner_entity_id,
        )
    return {
        "customers": [CompanyCustomerResponse(**dict(r)).model_dump(mode="json") for r in customers],
        "contracts": [CompanyContractResponse(**dict(r)).model_dump(mode="json") for r in contracts],
        "invoices": [CompanyInvoiceResponse(**dict(r)).model_dump(mode="json") for r in invoices],
        "payments": [CompanyPaymentResponse(**dict(r)).model_dump(mode="json") for r in payments],
    }


@router.get("/org")
async def company_org_chart(
    principal: Annotated[Principal, Depends(require_scope("data:read:domain:company"))],
    owner_entity_id: UUID | None = None,
) -> dict[str, Any]:
    """组织汇报链：单元树（parent_unit_id）+ 成员（unit/reports_to/salary）。"""
    require_domain_scope(principal, "read", "company")
    allowed_visibility = resolve_read_visibility(principal, scope_type="PRIVATE")
    async with database.connection() as conn:
        unit_rows = await conn.fetch(
            f"""
            SELECT id, unit_name, unit_type, status, lead_person, budget,
                   parent_unit_id, organization_entity_id
            FROM company_units
            WHERE visibility = ANY($1::text[])
              AND ($2::uuid IS NULL OR owner_entity_id = $2)
            ORDER BY created_at
            LIMIT 500
            """,
            allowed_visibility, owner_entity_id,
        )
        member_rows = await conn.fetch(
            f"""
            SELECT id, name, role, status, unit_id, salary, reports_to,
                   person_entity_id
            FROM company_members
            WHERE visibility = ANY($1::text[])
              AND ($2::uuid IS NULL OR owner_entity_id = $2)
            ORDER BY status, name
            LIMIT 500
            """,
            allowed_visibility, owner_entity_id,
        )
    units = [dict(r) for r in unit_rows]
    members = [dict(r) for r in member_rows]
    by_parent: dict[Any, list[dict]] = {}
    for u in units:
        by_parent.setdefault(u["parent_unit_id"], []).append(u)

    def node(u: dict) -> dict:
        return {
            "id": str(u["id"]),
            "name": u["unit_name"],
            "type": u["unit_type"],
            "status": u["status"],
            "lead": u["lead_person"],
            "budget": float(u["budget"]) if u["budget"] is not None else None,
            "children": [node(c) for c in by_parent.get(u["id"], [])],
        }

    return {
        "unit_tree": [node(u) for u in by_parent.get(None, [])],
        "units": units,
        "members": members,
    }


# ---- 企业文化（智慧幻方科技集团 canon：可检索 / 可展示 / 总裁可修订） ----

CULTURE_COLUMNS = """
    id, owner_entity_id, section, title, content, sort, partition,
    visibility, verification, mutability, reality_mode, source_type,
    source_ref, created_at, updated_at
"""


def _jsonb_to_dict(value: object) -> dict:
    """asyncpg returns jsonb as str (no codec registered); tolerate both."""
    if value is None:
        return {}
    if isinstance(value, dict):
        return value
    if isinstance(value, (bytes, bytearray)):
        value = value.decode("utf-8", "replace")
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except (TypeError, ValueError):
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


class CompanyCultureUpsert(BaseModel):
    section: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=200)
    content: dict[str, Any]
    sort: int = 0
    owner_entity_id: UUID | None = None
    visibility: _VISIBILITY = "PRIVATE"


class CompanyCultureResponse(BaseModel):
    id: UUID
    owner_entity_id: UUID | None
    section: str
    title: str
    content: dict[str, Any]
    sort: int
    partition: str
    visibility: str
    verification: str
    mutability: str
    reality_mode: str
    source_type: str
    source_ref: str | None
    created_at: datetime
    updated_at: datetime


@router.get("/culture")
async def list_company_culture(
    principal: Annotated[Principal, Depends(require_scope("data:read:domain:company"))],
    owner_entity_id: UUID | None = None,
) -> dict[str, Any]:
    """企业文化 canon：三级口号 / 六大支柱 / 使命愿景价值观 / 内部精神 /
    视觉方向 / AI 融入组织。按 sort 排序，供面板与回复层检索展示。"""
    require_domain_scope(principal, "read", "company")
    allowed_visibility = resolve_read_visibility(principal, scope_type="PRIVATE")
    async with database.connection() as conn:
        rows = await conn.fetch(
            f"""
            SELECT {CULTURE_COLUMNS}
            FROM company_culture
            WHERE visibility = ANY($1::text[])
              AND ($2::uuid IS NULL OR owner_entity_id = $2 OR owner_entity_id IS NULL)
            ORDER BY sort, section
            LIMIT 100
            """,
            allowed_visibility, owner_entity_id,
        )
    items = []
    for row in rows:
        data = dict(row)
        data["content"] = _jsonb_to_dict(data.get("content"))
        items.append(CompanyCultureResponse(**data).model_dump(mode="json"))
    return {"items": items, "count": len(items)}


@router.post("/culture", response_model=CompanyCultureResponse)
async def upsert_company_culture(
    request: CompanyCultureUpsert,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:company"))],
) -> CompanyCultureResponse:
    """修订企业文化 canon：按 section upsert（总裁改口径走这里，审计留痕）。"""
    require_domain_scope(principal, "write", "company")
    async with database.connection() as conn:
        async with conn.transaction():
            row = await conn.fetchrow(
                f"""
                INSERT INTO company_culture (
                    id, owner_entity_id, section, title, content, sort,
                    partition, visibility, verification, mutability,
                    reality_mode, source_type, source_ref
                ) VALUES (
                    $1,$2,$3,$4,$5::jsonb,$6,'GROWTH',$7,'CONFIRMED_BY_USER',
                    'MUTABLE','USER_ASSERTED','PLUGIN_EVENT',$8
                )
                ON CONFLICT (section) DO UPDATE SET
                    title = EXCLUDED.title,
                    content = EXCLUDED.content,
                    sort = EXCLUDED.sort,
                    updated_at = now()
                RETURNING {CULTURE_COLUMNS}
                """,
                uuid4(), request.owner_entity_id, request.section,
                request.title, json.dumps(request.content, ensure_ascii=False),
                request.sort, request.visibility, None,
            )
            await _audit(conn, principal, "UPSERT", "COMPANY_CULTURE",
                         request.section, {"title": request.title})
    data = dict(row)
    data["content"] = _jsonb_to_dict(data.get("content"))
    return CompanyCultureResponse(**data)
