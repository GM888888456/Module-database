import json
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException

from amo_data.auth import Principal, require_scope
from amo_data.db import database
from amo_data.permissions import require_domain_scope
from amo_data.schemas import (
    LifeHistoryCoverageInitializeRequest,
    LifeHistoryCoverageItem,
    LifeHistoryCoverageResponse,
    LifeHistoryCoverageUpsertRequest,
)

router = APIRouter(prefix="/v1/life-history", tags=["life-history"])

AGE_BANDS = ["0_2", "3_5", "6_11", "12_14", "15_17", "18_22", "23_25"]
LIFE_TRACKS = [
    "FAMILY_HOME",
    "EDUCATION",
    "FRIENDS_SOCIAL",
    "INTERESTS_SKILLS",
    "WORK_INDEPENDENCE",
    "RELATIONSHIPS",
    "DAILY_LIFE",
    "HEALTH_DEVELOPMENT",
    "MAJOR_TURNING_POINTS",
]


def _require_private_read(principal: Principal) -> None:
    if "data:read:private" not in principal.scopes and "admin:*" not in principal.scopes:
        raise HTTPException(status_code=403, detail="private_read_scope_required")


@router.post("/coverage/initialize")
async def initialize_coverage(
    request: LifeHistoryCoverageInitializeRequest,
    principal: Annotated[Principal, Depends(require_scope("data:write:timeline"))],
) -> dict[str, int]:
    require_domain_scope(principal, "write", "life_history")
    async with database.connection() as conn:
        async with conn.transaction():
            exists = await conn.fetchval(
                "SELECT EXISTS(SELECT 1 FROM entities WHERE id = $1 AND deleted_at IS NULL)",
                request.owner_entity_id,
            )
            if not exists:
                raise HTTPException(status_code=404, detail="owner_entity_not_found")
            rows = await conn.fetch(
                """
                INSERT INTO life_history_coverage(owner_entity_id, age_band, life_track, updated_by)
                SELECT $1, bands.age_band, tracks.life_track, $4
                FROM unnest($2::text[]) AS bands(age_band)
                CROSS JOIN unnest($3::text[]) AS tracks(life_track)
                ON CONFLICT(owner_entity_id, age_band, life_track) DO NOTHING
                RETURNING id
                """,
                request.owner_entity_id,
                AGE_BANDS,
                LIFE_TRACKS,
                principal.id,
            )
            await conn.execute(
                """
                INSERT INTO audit_events
                    (principal_id, action, resource_type, resource_id, outcome, request_id, metadata)
                VALUES ($1,'INITIALIZE','LIFE_HISTORY_COVERAGE',$2,'ALLOW',$3,$4::jsonb)
                """,
                principal.id,
                str(request.owner_entity_id),
                str(uuid4()),
                json.dumps({"created_cells": len(rows), "total_cells": len(AGE_BANDS) * len(LIFE_TRACKS)}),
            )
    return {"created_cells": len(rows), "total_cells": len(AGE_BANDS) * len(LIFE_TRACKS)}


@router.get("/coverage/{owner_entity_id}", response_model=LifeHistoryCoverageResponse)
async def get_coverage(
    owner_entity_id: UUID,
    principal: Annotated[Principal, Depends(require_scope("data:read"))],
) -> LifeHistoryCoverageResponse:
    _require_private_read(principal)
    require_domain_scope(principal, "read", "life_history")
    async with database.connection() as conn:
        rows = await conn.fetch(
            """
            SELECT id, owner_entity_id, age_band, life_track, coverage_status,
                   evidence_refs, review_note, updated_at
            FROM life_history_coverage
            WHERE owner_entity_id = $1
            ORDER BY array_position($2::text[], age_band),
                     array_position($3::text[], life_track)
            """,
            owner_entity_id,
            AGE_BANDS,
            LIFE_TRACKS,
        )
    items = [
        LifeHistoryCoverageItem(
            id=row["id"],
            owner_entity_id=row["owner_entity_id"],
            age_band=row["age_band"],
            life_track=row["life_track"],
            coverage_status=row["coverage_status"],
            evidence_refs=row["evidence_refs"],
            review_note=row["review_note"],
            updated_at=row["updated_at"],
        )
        for row in rows
    ]
    return LifeHistoryCoverageResponse(items=items, count=len(items))


@router.put("/coverage", response_model=LifeHistoryCoverageItem)
async def upsert_coverage(
    request: LifeHistoryCoverageUpsertRequest,
    principal: Annotated[Principal, Depends(require_scope("data:write:timeline"))],
) -> LifeHistoryCoverageItem:
    require_domain_scope(principal, "write", "life_history")
    if request.coverage_status == "USER_CONFIRMED":
        if not {
            "data:verify:domain:life_history",
            "data:confirm:user",
        }.issubset(principal.scopes) and "admin:*" not in principal.scopes:
            raise HTTPException(status_code=403, detail="life_history_confirmation_scope_required")

    async with database.connection() as conn:
        async with conn.transaction():
            exists = await conn.fetchval(
                "SELECT EXISTS(SELECT 1 FROM entities WHERE id = $1 AND deleted_at IS NULL)",
                request.owner_entity_id,
            )
            if not exists:
                raise HTTPException(status_code=404, detail="owner_entity_not_found")
            current = await conn.fetchrow(
                """
                SELECT coverage_status FROM life_history_coverage
                WHERE owner_entity_id = $1 AND age_band = $2 AND life_track = $3
                """,
                request.owner_entity_id,
                request.age_band,
                request.life_track,
            )
            if (
                current
                and current["coverage_status"] == "USER_CONFIRMED"
                and request.coverage_status != "USER_CONFIRMED"
                and "admin:*" not in principal.scopes
            ):
                raise HTTPException(status_code=409, detail="confirmed_coverage_requires_admin_revision")

            row = await conn.fetchrow(
                """
                INSERT INTO life_history_coverage(
                    owner_entity_id, age_band, life_track, coverage_status,
                    evidence_refs, review_note, updated_by
                ) VALUES ($1,$2,$3,$4,$5,$6,$7)
                ON CONFLICT(owner_entity_id, age_band, life_track)
                DO UPDATE SET
                    coverage_status = EXCLUDED.coverage_status,
                    evidence_refs = EXCLUDED.evidence_refs,
                    review_note = EXCLUDED.review_note,
                    updated_by = EXCLUDED.updated_by,
                    updated_at = now()
                RETURNING id, owner_entity_id, age_band, life_track,
                          coverage_status, evidence_refs, review_note, updated_at
                """,
                request.owner_entity_id,
                request.age_band,
                request.life_track,
                request.coverage_status,
                request.evidence_refs,
                request.review_note,
                principal.id,
            )
            await conn.execute(
                """
                INSERT INTO audit_events
                    (principal_id, action, resource_type, resource_id, outcome, request_id, metadata)
                VALUES ($1,'UPSERT','LIFE_HISTORY_COVERAGE',$2,'ALLOW',$3,$4::jsonb)
                """,
                principal.id,
                str(row["id"]),
                str(uuid4()),
                json.dumps({
                    "age_band": request.age_band,
                    "life_track": request.life_track,
                    "coverage_status": request.coverage_status,
                }),
            )
    return LifeHistoryCoverageItem(**dict(row))
