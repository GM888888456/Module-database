import json
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException

from amo_data.auth import Principal, require_scope
from amo_data.config import get_settings
from amo_data.db import database
from amo_data.permissions import (
    SENSITIVE_DOMAIN_SCOPES,
    check_write_labels,
    require_domain_scope,
    sensitive_scope_for,
)
from amo_data.schemas import (
    ContextRetrieveRequest,
    ContextRetrieveResponse,
    CreatedRecordResponse,
    EvidenceItem,
    FactCreateRequest,
    MemoryCreateRequest,
)

router = APIRouter(prefix="/v1", tags=["cognitive-data"])


@router.post("/context/retrieve", response_model=ContextRetrieveResponse)
async def retrieve_context(
    request: ContextRetrieveRequest,
    principal: Annotated[Principal, Depends(require_scope("data:read"))],
) -> ContextRetrieveResponse:
    if request.include_proposed and "data:read:proposed" not in principal.scopes and "admin:*" not in principal.scopes:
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
        "d.visibility = ANY($2::text[])",
        "coalesce(v.new_status, d.verification) NOT IN ('REJECTED','SUPERSEDED')",
        "d.search_vector @@ plainto_tsquery('simple', $1)",
    ]
    args: list[object] = [request.query, allowed_visibility]
    next_arg = 3

    if not request.include_proposed:
        conditions.append("coalesce(v.new_status, d.verification) <> 'PROPOSED'")

    is_admin = "admin:*" in principal.scopes
    has_all_domains = "data:read:all" in principal.scopes
    allowed_domains = {
        scope.removeprefix("data:read:domain:")
        for scope in principal.scopes
        if scope.startswith("data:read:domain:")
    }

    if request.domains:
        # Explicit requests for sensitive domains are denied unless the principal
        # has both the domain grant (or read:all) and the additional restricted scope.
        for requested_domain in request.domains:
            require_domain_scope(principal, "read", requested_domain)
        domains_to_query = request.domains
    elif is_admin or has_all_domains:
        domains_to_query = []
    else:
        if not allowed_domains:
            raise HTTPException(status_code=403, detail="read_domain_scope_required")
        domains_to_query = sorted(
            domain for domain in allowed_domains
            if sensitive_scope_for("read", domain) is None
            or sensitive_scope_for("read", domain) in principal.scopes
        )
        if not domains_to_query:
            raise HTTPException(status_code=403, detail="read_domain_scope_required")

    if domains_to_query:
        conditions.append(f"d.domain = ANY(${next_arg}::text[])")
        args.append(domains_to_query)
        next_arg += 1
    elif not request.domains and not is_admin:
        # read:all is intentionally broad for ordinary domains, not for medical
        # charts or financial/account records. Exclude restricted domains unless
        # their separate capability is present.
        restricted_without_scope = [
            domain for domain in SENSITIVE_DOMAIN_SCOPES
            if (scope := sensitive_scope_for("read", domain)) not in principal.scopes
        ]
        if restricted_without_scope:
            conditions.append(f"d.domain <> ALL(${next_arg}::text[])")
            args.append(restricted_without_scope)
            next_arg += 1
    if request.entity_ids:
        conditions.append(f"d.entity_ids && ${next_arg}::uuid[]")
        args.append(list(request.entity_ids))
        next_arg += 1
    if request.product_key:
        conditions.append(f"d.product_key = ${next_arg}")
        args.append(request.product_key)
        next_arg += 1
    if request.time_from:
        conditions.append(f"(d.valid_to IS NULL OR d.valid_to >= ${next_arg})")
        args.append(request.time_from)
        next_arg += 1
    if request.time_to:
        conditions.append(f"(d.valid_from IS NULL OR d.valid_from <= ${next_arg})")
        args.append(request.time_to)
        next_arg += 1

    args.append(limit)
    sql = f"""
        SELECT d.id, d.source_type, d.source_id, d.domain, d.title, d.body,
               d.partition, d.visibility,
               coalesce(v.new_status, d.verification) AS verification,
               d.mutability, d.source_ref, d.confidence,
               d.valid_from, d.valid_to, d.recorded_at, d.updated_at,
               d.source_date, d.freshness, d.reality_mode, d.product_key, d.tags
        FROM retrieval_documents d
        LEFT JOIN LATERAL (
            SELECT new_status
            FROM record_verification_events e
            WHERE e.source_type = d.source_type AND e.source_id = d.source_id
            ORDER BY e.occurred_at DESC
            LIMIT 1
        ) v ON true
        WHERE {' AND '.join(conditions)}
        ORDER BY ts_rank(d.search_vector, plainto_tsquery('simple', $1)) DESC,
                 d.updated_at DESC
        LIMIT ${next_arg}
    """

    request_id = str(uuid4())
    async with database.connection() as conn:
        async with conn.transaction():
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
            mutability=row["mutability"],
            source_ref=row["source_ref"],
            confidence=float(row["confidence"]) if row["confidence"] is not None else None,
            valid_from=row["valid_from"],
            valid_to=row["valid_to"],
            recorded_at=row["recorded_at"],
            updated_at=row["updated_at"],
            source_date=row["source_date"],
            freshness=row["freshness"],
            reality_mode=row["reality_mode"],
            product_key=row["product_key"],
            tags=list(row["tags"] or []),
        )
        for row in rows
    ]
    return ContextRetrieveResponse(items=items, count=len(items), request_id=request_id)


@router.post("/memories", response_model=CreatedRecordResponse)
async def create_memory(
    request: MemoryCreateRequest,
    principal: Annotated[Principal, Depends(require_scope("data:write:memory"))],
) -> CreatedRecordResponse:
    check_write_labels(principal, request.visibility, request.verification)
    require_domain_scope(principal, "write", request.domain)
    memory_id = uuid4()
    request_id = str(uuid4())
    participants = list(dict.fromkeys([request.owner_entity_id, *request.participants]))
    body = f"{request.summary}\n{request.content}" if request.summary else request.content

    async with database.connection() as conn:
        async with conn.transaction():
            row = await conn.fetchrow(
                """
                INSERT INTO memory_items (
                    id, owner_entity_id, memory_type, domain, title, summary, content,
                    event_precision, event_start, event_end, clarity, importance,
                    emotional_context, participants, partition, visibility, verification,
                    confidence, source_type, source_ref, mutability, created_by, reality_mode
                ) VALUES (
                    $1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13::jsonb,$14,
                    'GROWTH',$15,$16,$17,'PLUGIN_EVENT',$18,'APPEND_ONLY',$19,$20
                )
                RETURNING recorded_at
                """,
                memory_id, request.owner_entity_id, request.memory_type, request.domain,
                request.title, request.summary, request.content, request.event_precision,
                request.event_start, request.event_end, request.clarity, request.importance,
                json.dumps(request.emotional_context), participants, request.visibility,
                request.verification, request.confidence, request.source_ref, principal.id,
                request.reality_mode,
            )
            await conn.execute(
                """
                INSERT INTO retrieval_documents (
                    source_type, source_id, domain, title, body, partition, visibility,
                    verification, source_ref, entity_ids, valid_from, valid_to,
                    confidence, mutability, reality_mode
                ) VALUES ('MEMORY',$1,$2,$3,$4,'GROWTH',$5,$6,$7,$8,$9,$10,$11,'MUTABLE',$12)
                """,
                memory_id, request.domain, request.title, body, request.visibility,
                request.verification, request.source_ref, participants, request.event_start,
                request.event_end, request.confidence, request.reality_mode,
            )
            await conn.execute(
                """
                INSERT INTO audit_events
                    (principal_id, action, resource_type, resource_id, outcome, request_id, metadata)
                VALUES ($1,'CREATE','MEMORY',$2,'ALLOW',$3,$4::jsonb)
                """,
                principal.id, str(memory_id), request_id,
                json.dumps({"domain": request.domain, "verification": request.verification}),
            )

    return CreatedRecordResponse(
        id=memory_id, verification=request.verification, partition="GROWTH",
        created_at=row["recorded_at"],
    )


@router.post("/facts", response_model=CreatedRecordResponse)
async def create_fact(
    request: FactCreateRequest,
    principal: Annotated[Principal, Depends(require_scope("data:write:fact"))],
) -> CreatedRecordResponse:
    check_write_labels(principal, request.visibility, request.verification)
    require_domain_scope(principal, "write", request.domain)
    fact_id = uuid4()
    request_id = str(uuid4())
    object_json = json.dumps(request.object_value, ensure_ascii=False)
    body = f"{request.predicate}: {object_json}"

    async with database.connection() as conn:
        async with conn.transaction():
            row = await conn.fetchrow(
                """
                INSERT INTO facts (
                    id, subject_id, predicate, object_value, domain, partition,
                    visibility, mutability, verification, confidence, source_type,
                    source_ref, valid_from, valid_to, created_by, reality_mode
                ) VALUES ($1,$2,$3,$4::jsonb,$5,'GROWTH',$6,'APPEND_ONLY',$7,$8,
                          'PLUGIN_EVENT',$9,$10,$11,$12,$13)
                RETURNING recorded_at
                """,
                fact_id, request.subject_id, request.predicate, object_json, request.domain,
                request.visibility, request.verification, request.confidence,
                request.source_ref, request.valid_from, request.valid_to, principal.id, request.reality_mode,
            )
            await conn.execute(
                """
                INSERT INTO retrieval_documents (
                    source_type, source_id, domain, title, body, partition, visibility,
                    verification, source_ref, entity_ids, valid_from, valid_to,
                    confidence, mutability, reality_mode
                ) VALUES ('FACT',$1,$2,$3,$4,'GROWTH',$5,$6,$7,ARRAY[$8]::uuid[],$9,$10,$11,'MUTABLE',$12)
                """,
                fact_id, request.domain, request.predicate, body, request.visibility,
                request.verification, request.source_ref, request.subject_id,
                request.valid_from, request.valid_to, request.confidence, request.reality_mode,
            )
            await conn.execute(
                """
                INSERT INTO audit_events
                    (principal_id, action, resource_type, resource_id, outcome, request_id, metadata)
                VALUES ($1,'CREATE','FACT',$2,'ALLOW',$3,$4::jsonb)
                """,
                principal.id, str(fact_id), request_id,
                json.dumps({"domain": request.domain, "verification": request.verification}),
            )

    return CreatedRecordResponse(
        id=fact_id, verification=request.verification, partition="GROWTH",
        created_at=row["recorded_at"],
    )
