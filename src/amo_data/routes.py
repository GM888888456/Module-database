from typing import Annotated
from uuid import uuid4
import json

from fastapi import APIRouter, Depends

from amo_data.auth import Principal, require_scope
from amo_data.config import get_settings
from amo_data.db import database
from amo_data.schemas import ContextRetrieveRequest, ContextRetrieveResponse, EvidenceItem

router = APIRouter(prefix="/v1", tags=["retrieval"])


@router.post("/context/retrieve", response_model=ContextRetrieveResponse)
async def retrieve_context(
    request: ContextRetrieveRequest,
    principal: Annotated[Principal, Depends(require_scope("data:read"))],
) -> ContextRetrieveResponse:
    if request.include_proposed and "data:read:proposed" not in principal.scopes and "admin:*" not in principal.scopes:
        from fastapi import HTTPException
        raise HTTPException(status_code=403, detail="proposed_records_scope_required")

    settings = get_settings()
    limit = min(request.limit, settings.retrieval_max_limit)
    allowed_visibility = ["PUBLIC"]
    for visibility, scope in (
        ("PRIVATE", "data:read:private"),
        ("RELATIONSHIP", "data:read:relationship"),
        ("GROUP", "data:read:group"),
    ):
        if scope in principal.scopes or "admin:*" in principal.scopes:
            allowed_visibility.append(visibility)

    conditions = [
        "visibility = ANY($2::text[])",
        "verification NOT IN ('REJECTED','SUPERSEDED')",
        "search_vector @@ plainto_tsquery('simple', $1)",
    ]
    args: list[object] = [request.query, allowed_visibility]
    next_arg = 3

    if not request.include_proposed:
        conditions.append("verification <> 'PROPOSED'")

    if request.domains:
        conditions.append(f"domain = ANY(${next_arg}::text[])")
        args.append(request.domains)
        next_arg += 1

    if request.entity_ids:
        conditions.append(f"entity_ids && ${next_arg}::uuid[]")
        args.append([str(value) for value in request.entity_ids])
        next_arg += 1

    if request.time_from:
        conditions.append(f"(valid_to IS NULL OR valid_to >= ${next_arg})")
        args.append(request.time_from)
        next_arg += 1

    if request.time_to:
        conditions.append(f"(valid_from IS NULL OR valid_from <= ${next_arg})")
        args.append(request.time_to)
        next_arg += 1

    args.append(limit)
    sql = f"""
        SELECT id, source_type, source_id, domain, title, body,
               partition, visibility, verification, source_ref, confidence,
               valid_from, valid_to, recorded_at, updated_at
        FROM retrieval_documents
        WHERE {' AND '.join(conditions)}
        ORDER BY ts_rank(search_vector, plainto_tsquery('simple', $1)) DESC,
                 updated_at DESC
        LIMIT ${next_arg}
    """

    request_id = str(uuid4())
    async with database.connection() as conn:
        rows = await conn.fetch(sql, *args)
        await conn.execute(
            """
            INSERT INTO audit_events
                (principal_id, action, resource_type, outcome, request_id, metadata)
            VALUES ($1, 'RETRIEVE', 'CONTEXT', 'ALLOW', $2, $3::jsonb)
            """,
            principal.id,
            request_id,
            json.dumps({"result_count": len(rows), "domains": request.domains}),
        )

    items = [
        EvidenceItem(
            id=str(row["id"]),
            source_type=row["source_type"],
            source_id=str(row["source_id"]),
            domain=row["domain"],
            title=row["title"],
            body=row["body"],
            partition=row["partition"],
            visibility=row["visibility"],
            verification=row["verification"],
            source_ref=row["source_ref"],
            confidence=float(row["confidence"]) if row["confidence"] is not None else None,
            valid_from=row["valid_from"],
            valid_to=row["valid_to"],
            recorded_at=row["recorded_at"],
            updated_at=row["updated_at"],
        )
        for row in rows
    ]
    return ContextRetrieveResponse(items=items, count=len(items), request_id=request_id)
