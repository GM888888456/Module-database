import json
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException

from amo_data.auth import Principal, require_scope
from amo_data.db import database
from amo_data.permissions import check_write_labels, require_domain_scope
from amo_data.schemas import (
    CreatedRecordResponse,
    EntityCreateRequest,
    RelationshipCreateRequest,
    TimelineEventCreateRequest,
    MemoryCreateRequest,
    MemoryFoundationPromotionRequest,
)

router = APIRouter(prefix="/v1", tags=["cognitive-writes"])


async def _ensure_entities_exist(conn, entity_ids: list) -> None:
    rows = await conn.fetch(
        "SELECT id FROM entities WHERE id = ANY($1::uuid[]) AND deleted_at IS NULL",
        entity_ids,
    )
    if len(rows) != len(set(entity_ids)):
        raise HTTPException(status_code=404, detail="entity_not_found")


@router.post("/entities", response_model=CreatedRecordResponse)
async def create_entity(
    request: EntityCreateRequest,
    principal: Annotated[Principal, Depends(require_scope("data:write:entity"))],
) -> CreatedRecordResponse:
    check_write_labels(principal, request.visibility, request.verification)
    require_domain_scope(principal, 'write', request.domain)
    entity_id = uuid4()
    request_id = str(uuid4())

    async with database.connection() as conn:
        async with conn.transaction():
            row = await conn.fetchrow(
                """
                INSERT INTO entities (
                    id, entity_type, canonical_name, aliases, attributes, partition,
                    visibility, verification, confidence, source_type, source_ref,
                    mutability, created_by
                ) VALUES ($1,$2,$3,$4,$5::jsonb,'GROWTH',$6,$7,$8,
                          'PLUGIN_EVENT',$9,'APPEND_ONLY',$10)
                RETURNING recorded_at
                """,
                entity_id, request.entity_type, request.canonical_name, request.aliases,
                json.dumps(request.attributes), request.visibility, request.verification,
                request.confidence, request.source_ref, principal.id,
            )
            await conn.execute(
                """
                INSERT INTO retrieval_documents (
                    source_type, source_id, domain, title, body, partition, visibility,
                    verification, source_ref, entity_ids, confidence, mutability
                ) VALUES ('ENTITY',$1,$2,$3,$4,'GROWTH',$5,$6,$7,ARRAY[$1]::uuid[],$8,'APPEND_ONLY')
                """,
                entity_id, request.domain, request.canonical_name,
                " ".join([request.canonical_name, *request.aliases]),
                request.visibility, request.verification, request.source_ref, request.confidence,
            )
            await conn.execute(
                """
                INSERT INTO audit_events
                    (principal_id, action, resource_type, resource_id, outcome, request_id, metadata)
                VALUES ($1,'CREATE','ENTITY',$2,'ALLOW',$3,$4::jsonb)
                """,
                principal.id, str(entity_id), request_id,
                json.dumps({"entity_type": request.entity_type}),
            )

    return CreatedRecordResponse(
        id=entity_id, verification=request.verification, partition="GROWTH",
        created_at=row["recorded_at"],
    )


@router.post("/relationships", response_model=CreatedRecordResponse)
async def create_relationship(
    request: RelationshipCreateRequest,
    principal: Annotated[Principal, Depends(require_scope("data:write:relationship_edge"))],
) -> CreatedRecordResponse:
    check_write_labels(principal, request.visibility, request.verification)
    require_domain_scope(principal, 'write', 'relationship')
    relationship_id = uuid4()
    request_id = str(uuid4())

    async with database.connection() as conn:
        async with conn.transaction():
            await _ensure_entities_exist(conn, [request.from_entity_id, request.to_entity_id])
            row = await conn.fetchrow(
                """
                INSERT INTO relationships (
                    id, from_entity_id, to_entity_id, relation_type, directionality,
                    status, partition, visibility, verification, source_type,
                    source_ref, valid_from, valid_to, attributes, mutability, created_by
                ) VALUES ($1,$2,$3,$4,$5,$6,'GROWTH',$7,$8,'PLUGIN_EVENT',
                          $9,$10,$11,$12::jsonb,'APPEND_ONLY',$13)
                RETURNING recorded_at
                """,
                relationship_id, request.from_entity_id, request.to_entity_id,
                request.relation_type, request.directionality, request.status,
                request.visibility, request.verification, request.source_ref,
                request.valid_from, request.valid_to, json.dumps(request.attributes),
                principal.id,
            )
            await conn.execute(
                """
                INSERT INTO retrieval_documents (
                    source_type, source_id, domain, title, body, partition, visibility,
                    verification, source_ref, entity_ids, valid_from, valid_to, mutability
                ) VALUES ('RELATIONSHIP',$1,'relationship',$2,$3,'GROWTH',$4,$5,$6,$7,$8,$9,'APPEND_ONLY')
                """,
                relationship_id, request.relation_type,
                f"{request.from_entity_id} {request.relation_type} {request.to_entity_id}",
                request.visibility, request.verification, request.source_ref,
                [request.from_entity_id, request.to_entity_id], request.valid_from, request.valid_to,
            )
            await conn.execute(
                """
                INSERT INTO audit_events
                    (principal_id, action, resource_type, resource_id, outcome, request_id, metadata)
                VALUES ($1,'CREATE','RELATIONSHIP',$2,'ALLOW',$3,$4::jsonb)
                """,
                principal.id, str(relationship_id), request_id,
                json.dumps({"relation_type": request.relation_type}),
            )

    return CreatedRecordResponse(
        id=relationship_id, verification=request.verification, partition="GROWTH",
        created_at=row["recorded_at"],
    )


@router.post("/timeline", response_model=CreatedRecordResponse)
async def create_timeline_event(
    request: TimelineEventCreateRequest,
    principal: Annotated[Principal, Depends(require_scope("data:write:timeline"))],
) -> CreatedRecordResponse:
    check_write_labels(principal, request.visibility, request.verification)
    require_domain_scope(principal, 'write', request.domain)
    event_id = uuid4()
    request_id = str(uuid4())
    participants = list(dict.fromkeys([request.owner_entity_id, *request.participants]))

    async with database.connection() as conn:
        async with conn.transaction():
            await _ensure_entities_exist(conn, participants)
            row = await conn.fetchrow(
                """
                INSERT INTO timeline_events (
                    id, owner_entity_id, title, narrative, domain, precision,
                    start_at, end_at, time_label, clarity, partition, visibility,
                    verification, confidence, source_type, source_ref, participants,
                    details, life_stage, life_track, event_category, age_start_month,
                    age_end_month, mutability, created_by
                ) VALUES (
                    $1,$2,$3,$4,$5,$6,$7,$8,$9,$10,'GROWTH',$11,$12,$13,
                    'PLUGIN_EVENT',$14,$15,$16::jsonb,$17,$18,$19,$20,$21,'APPEND_ONLY',$22
                )
                RETURNING recorded_at
                """,
                event_id, request.owner_entity_id, request.title, request.narrative,
                request.domain, request.precision, request.start_at, request.end_at,
                request.time_label, request.clarity, request.visibility,
                request.verification, request.confidence, request.source_ref,
                participants, json.dumps(request.details), request.life_stage, request.life_track,
                request.event_category, request.age_start_month, request.age_end_month, principal.id,
            )
            for entity_id in participants:
                await conn.execute(
                    """
                    INSERT INTO timeline_event_participants(event_id, entity_id, participation_role)
                    VALUES ($1,$2,$3)
                    """,
                    event_id, entity_id,
                    "OWNER" if entity_id == request.owner_entity_id else "PARTICIPANT",
                )
            await conn.execute(
                """
                INSERT INTO retrieval_documents (
                    source_type, source_id, domain, title, body, partition, visibility,
                    verification, source_ref, entity_ids, valid_from, valid_to,
                    confidence, mutability, life_stage, life_track, event_category,
                    age_start_month, age_end_month
                ) VALUES ('TIMELINE',$1,$2,$3,$4,'GROWTH',$5,$6,$7,$8,$9,$10,$11,'APPEND_ONLY',$12,$13,$14,$15,$16)
                """,
                event_id, request.domain, request.title, request.narrative,
                request.visibility, request.verification, request.source_ref,
                participants, request.start_at, request.end_at, request.confidence,
                request.life_stage, request.life_track, request.event_category,
                request.age_start_month, request.age_end_month,
            )
            await conn.execute(
                """
                INSERT INTO audit_events
                    (principal_id, action, resource_type, resource_id, outcome, request_id, metadata)
                VALUES ($1,'CREATE','TIMELINE_EVENT',$2,'ALLOW',$3,$4::jsonb)
                """,
                principal.id, str(event_id), request_id,
                json.dumps({"domain": request.domain, "precision": request.precision}),
            )

    return CreatedRecordResponse(
        id=event_id, verification=request.verification, partition="GROWTH",
        created_at=row["recorded_at"],
    )


@router.post("/memories", response_model=CreatedRecordResponse)
async def create_memory(
    request: MemoryCreateRequest,
    principal: Annotated[Principal, Depends(require_scope("data:write:memory"))],
) -> CreatedRecordResponse:
    """Append a memory candidate; retries with the same key are idempotent."""
    import hashlib

    check_write_labels(principal, request.visibility, request.verification)
    require_domain_scope(principal, "write", request.domain)
    memory_id = uuid4()
    request_id = str(uuid4())
    participants = list(dict.fromkeys([request.owner_entity_id, *request.participants]))
    canonical = json.dumps(
        request.model_dump(mode="json", exclude={"idempotency_key"}),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    request_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    async with database.connection() as conn:
        async with conn.transaction():
            await _ensure_entities_exist(conn, participants)
            if request.idempotency_key:
                existing = await conn.fetchrow(
                    """
                    SELECT id, verification, recorded_at, request_hash
                    FROM memory_items
                    WHERE owner_entity_id = $1 AND idempotency_key = $2
                    """,
                    request.owner_entity_id, request.idempotency_key,
                )
                if existing:
                    if existing["request_hash"] != request_hash:
                        raise HTTPException(status_code=409, detail="idempotency_key_payload_mismatch")
                    return CreatedRecordResponse(
                        id=existing["id"], verification=existing["verification"],
                        partition="GROWTH", created_at=existing["recorded_at"],
                    )

            row = await conn.fetchrow(
                """
                INSERT INTO memory_items (
                    id, owner_entity_id, memory_type, domain, title, summary, content,
                    event_precision, event_start, event_end, clarity, importance,
                    emotional_context, participants, partition, visibility, verification,
                    confidence, source_type, source_ref, created_by, idempotency_key,
                    request_hash, revision, life_stage, life_track, event_category,
                    age_start_month, age_end_month, mutability
                ) VALUES (
                    $1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13::jsonb,$14,
                    'GROWTH',$15,$16,$17,'PLUGIN_EVENT',$18,$19,$20,$21,1,
                    $22,$23,$24,$25,$26,'APPEND_ONLY'
                )
                ON CONFLICT (owner_entity_id, idempotency_key)
                    WHERE idempotency_key IS NOT NULL
                DO NOTHING
                RETURNING id, recorded_at
                """,
                memory_id, request.owner_entity_id, request.memory_type, request.domain,
                request.title, request.summary, request.content, request.event_precision,
                request.event_start, request.event_end, request.clarity, request.importance,
                json.dumps(request.emotional_context), participants, request.visibility,
                request.verification, request.confidence, request.source_ref, principal.id,
                request.idempotency_key, request_hash, request.life_stage, request.life_track,
                request.event_category, request.age_start_month, request.age_end_month,
            )
            if row is None:
                existing = await conn.fetchrow(
                    """
                    SELECT id, verification, recorded_at, request_hash
                    FROM memory_items
                    WHERE owner_entity_id = $1 AND idempotency_key = $2
                    """,
                    request.owner_entity_id, request.idempotency_key,
                )
                if existing is None or existing["request_hash"] != request_hash:
                    raise HTTPException(status_code=409, detail="idempotency_key_payload_mismatch")
                return CreatedRecordResponse(
                    id=existing["id"], verification=existing["verification"],
                    partition="GROWTH", created_at=existing["recorded_at"],
                )

            await conn.execute(
                """
                INSERT INTO retrieval_documents (
                    source_type, source_id, domain, title, body, partition, visibility,
                    verification, source_ref, entity_ids, valid_from, valid_to,
                    confidence, mutability, life_stage, life_track, event_category,
                    age_start_month, age_end_month
                ) VALUES ('MEMORY',$1,$2,$3,$4,'GROWTH',$5,$6,$7,$8,$9,$10,$11,'APPEND_ONLY',$12,$13,$14,$15,$16)
                """,
                memory_id, request.domain, request.title or request.memory_type,
                " ".join([request.summary, request.content]).strip(),
                request.visibility, request.verification, request.source_ref,
                participants, request.event_start, request.event_end, request.confidence,
                request.life_stage, request.life_track, request.event_category,
                request.age_start_month, request.age_end_month,
            )
            await conn.execute(
                """
                INSERT INTO audit_events
                    (principal_id, action, resource_type, resource_id, outcome, request_id, metadata)
                VALUES ($1,'CREATE','MEMORY',$2,'ALLOW',$3,$4::jsonb)
                """,
                principal.id, str(memory_id), request_id,
                json.dumps({
                    "domain": request.domain,
                    "memory_type": request.memory_type,
                    "verification": request.verification,
                    "idempotent": bool(request.idempotency_key),
                }),
            )

    return CreatedRecordResponse(
        id=memory_id, verification=request.verification, partition="GROWTH",
        created_at=row["recorded_at"],
    )



@router.post("/memories/{memory_id}/promote-to-foundation", response_model=CreatedRecordResponse)
async def promote_memory_to_foundation(
    memory_id: UUID,
    request: MemoryFoundationPromotionRequest,
    principal: Annotated[Principal, Depends(require_scope("data:write:memory"))],
) -> CreatedRecordResponse:
    """Append an immutable Foundation copy of a user-confirmed Growth memory."""
    import hashlib

    if "data:promote:foundation" not in principal.scopes or "data:confirm:user" not in principal.scopes:
        raise HTTPException(status_code=403, detail="foundation_promotion_scope_required")
    require_domain_scope(principal, "write", "life_history")

    canonical = json.dumps({
        "source_memory_id": str(memory_id),
        "owner_entity_id": str(request.owner_entity_id),
        "slot_id": request.slot_id,
        "life_track": request.life_track,
        "source_ref": request.source_ref,
        "event_start": request.event_start.isoformat() if request.event_start else None,
        "event_end": request.event_end.isoformat() if request.event_end else None,
        "age_start_month": request.age_start_month,
        "age_end_month": request.age_end_month,
    }, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    request_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    async with database.connection() as conn:
        async with conn.transaction():
            existing = await conn.fetchrow(
                """
                SELECT id, request_hash, verification, recorded_at
                FROM memory_items
                WHERE owner_entity_id = $1 AND idempotency_key = $2
                """,
                request.owner_entity_id, request.idempotency_key,
            )
            if existing:
                if existing["request_hash"] != request_hash:
                    raise HTTPException(status_code=409, detail="idempotency_key_payload_mismatch")
                return CreatedRecordResponse(
                    id=existing["id"], verification=existing["verification"],
                    partition="FOUNDATION", created_at=existing["recorded_at"],
                )

            source = await conn.fetchrow(
                """
                SELECT m.*, coalesce(v.new_status, m.verification) AS effective_verification
                FROM memory_items m
                LEFT JOIN LATERAL (
                    SELECT new_status
                    FROM record_verification_events
                    WHERE source_type = 'MEMORY' AND source_id = m.id
                    ORDER BY occurred_at DESC LIMIT 1
                ) v ON true
                WHERE m.id = $1 AND m.owner_entity_id = $2
                  AND m.deleted_at IS NULL
                FOR UPDATE OF m
                """,
                memory_id, request.owner_entity_id,
            )
            if source is None:
                raise HTTPException(status_code=404, detail="source_memory_not_found")
            if source["partition"] != "GROWTH" or source["mutability"] not in {"APPEND_ONLY", "MUTABLE"}:
                raise HTTPException(status_code=409, detail="source_memory_not_promotable")
            if source["effective_verification"] not in {"CONFIRMED_BY_USER", "CONFIRMED_BY_ADMIN"}:
                raise HTTPException(status_code=409, detail="source_memory_not_user_confirmed")
            if source["visibility"] != "PRIVATE":
                raise HTTPException(status_code=409, detail="only_private_memories_can_be_promoted")
            if not (source["domain"] == "life_history" or source["domain"].startswith("life_history.")):
                raise HTTPException(status_code=403, detail="only_life_history_memories_can_be_promoted")

            period = await conn.fetchrow(
                """
                SELECT id, life_stage, precision, period_data, partition
                FROM life_history_periods
                WHERE owner_entity_id = $1 AND slot_id = $2
                """,
                request.owner_entity_id, request.slot_id,
            )
            if period is None:
                raise HTTPException(status_code=404, detail="life_history_period_not_found")
            if period["partition"] != "FOUNDATION":
                raise HTTPException(status_code=409, detail="target_period_is_not_foundation")
            if source["life_stage"] not in {"UNKNOWN", period["life_stage"]}:
                raise HTTPException(status_code=409, detail="source_memory_life_stage_conflicts_with_period")

            period_data = period["period_data"]
            if isinstance(period_data, str):
                period_data = json.loads(period_data)
            precision = period["precision"]
            if precision in {"UNSPECIFIED", "UNKNOWN"}:
                event_precision = "UNKNOWN"
            elif precision == "DAY" and request.event_start is None:
                event_precision = "UNKNOWN"
            else:
                event_precision = precision

            event_start = request.event_start if event_precision == "DAY" else None
            event_end = request.event_end if event_precision == "DAY" else None
            if event_precision == "DAY" and event_start is None:
                event_end = None

            age_start = request.age_start_month
            age_end = request.age_end_month
            if age_start is None and isinstance(period_data.get("age_year"), int):
                age_start = period_data["age_year"] * 12
            if age_end is None and age_start is not None and isinstance(period_data.get("age_year"), int):
                age_end = age_start + 11
            if age_start is not None and age_end is not None and age_end < age_start:
                raise HTTPException(status_code=422, detail="invalid_age_range")

            coverage = await conn.fetchrow(
                """
                SELECT id, coverage_status, evidence_refs, event_ids
                FROM life_history_period_coverage
                WHERE period_id = $1 AND life_track = $2
                FOR UPDATE
                """,
                period["id"], request.life_track,
            )
            if coverage is None:
                raise HTTPException(status_code=404, detail="life_history_period_track_not_found")
            if coverage["coverage_status"] == "NOT_APPLICABLE":
                raise HTTPException(status_code=409, detail="period_track_marked_not_applicable")

            new_id = uuid4()
            participants = list(dict.fromkeys([request.owner_entity_id, *source["participants"]]))
            await _ensure_entities_exist(conn, participants)
            await conn.execute(
                """
                INSERT INTO memory_items(
                    id, owner_entity_id, memory_type, domain, title, summary, content,
                    event_precision, event_start, event_end, clarity, importance,
                    emotional_context, participants, partition, visibility, verification,
                    confidence, source_type, source_ref, created_by, idempotency_key,
                    request_hash, revision, life_stage, life_track, event_category,
                    age_start_month, age_end_month, mutability
                ) VALUES (
                    $1,$2,$3,'life_history',$4,$5,$6,$7,$8,$9,$10,$11,
                    $12::jsonb,$13,'FOUNDATION','PRIVATE','CONFIRMED_BY_USER',
                    $14,'FOUNDATION_PROMOTION',$15,$16,$17,$18,1,$19,$20,$21,$22,$23,'IMMUTABLE'
                )
                """,
                new_id, request.owner_entity_id, source["memory_type"],
                source["title"], source["summary"], source["content"],
                event_precision, event_start, event_end, source["clarity"],
                source["importance"], source["emotional_context"], participants,
                source["confidence"], request.source_ref, principal.id,
                request.idempotency_key, request_hash, period["life_stage"],
                request.life_track, source["event_category"], age_start, age_end,
            )
            await conn.execute(
                """
                INSERT INTO retrieval_documents(
                    source_type, source_id, domain, title, body, partition, visibility,
                    verification, source_ref, entity_ids, valid_from, valid_to,
                    confidence, mutability, life_stage, life_track, event_category,
                    age_start_month, age_end_month
                ) VALUES (
                    'MEMORY',$1,'life_history',$2,$3,'FOUNDATION','PRIVATE',
                    'CONFIRMED_BY_USER',$4,$5,$6,$7,$8,'IMMUTABLE',$9,$10,$11,$12,$13
                )
                """,
                new_id, source["title"] or source["memory_type"],
                " ".join([source["summary"] or "", source["content"]]).strip(),
                request.source_ref, participants, event_start, event_end,
                source["confidence"], period["life_stage"], request.life_track,
                source["event_category"], age_start, age_end,
            )

            evidence_refs = list(dict.fromkeys([*(coverage["evidence_refs"] or []), request.source_ref]))
            event_ids = list(dict.fromkeys([*(coverage["event_ids"] or []), new_id]))
            await conn.execute(
                """
                UPDATE life_history_period_coverage
                SET coverage_status = 'USER_CONFIRMED',
                    evidence_refs = $2,
                    event_ids = $3,
                    review_note = $4,
                    updated_by = $5,
                    updated_at = now()
                WHERE id = $1
                """,
                coverage["id"], evidence_refs, event_ids, request.review_note, principal.id,
            )
            await conn.execute(
                """
                INSERT INTO audit_events(
                    principal_id, action, resource_type, resource_id,
                    outcome, request_id, metadata
                ) VALUES ($1,'PROMOTE','MEMORY',$2,'ALLOW',$3,$4::jsonb)
                """,
                principal.id, str(new_id), str(uuid4()),
                json.dumps({
                    "source_memory_id": str(memory_id),
                    "slot_id": request.slot_id,
                    "life_track": request.life_track,
                    "partition": "FOUNDATION",
                    "verification": "CONFIRMED_BY_USER",
                }),
            )
            created_at = await conn.fetchval(
                "SELECT recorded_at FROM memory_items WHERE id = $1", new_id
            )

    return CreatedRecordResponse(
        id=new_id, verification="CONFIRMED_BY_USER",
        partition="FOUNDATION", created_at=created_at,
    )


@router.post("/memories/{memory_id}/revisions", response_model=CreatedRecordResponse)
async def revise_memory(
    memory_id: str,
    request: MemoryCreateRequest,
    principal: Annotated[Principal, Depends(require_scope("data:write:memory"))],
) -> CreatedRecordResponse:
    """Append a proposed correction; activate it only after explicit verification."""
    import hashlib
    from uuid import UUID

    try:
        previous_id = UUID(memory_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="invalid_memory_id")

    if not request.idempotency_key:
        raise HTTPException(status_code=422, detail="revision_idempotency_key_required")
    if not request.source_ref:
        raise HTTPException(status_code=422, detail="revision_source_ref_required")
    if request.verification != "PROPOSED":
        raise HTTPException(status_code=422, detail="revision_must_start_proposed")

    check_write_labels(principal, request.visibility, request.verification)
    require_domain_scope(principal, "write", request.domain)
    canonical = json.dumps(
        request.model_dump(mode="json", exclude={"idempotency_key"}),
        ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    )
    request_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    new_id = uuid4()
    request_id = str(uuid4())

    async with database.connection() as conn:
        async with conn.transaction():
            old = await conn.fetchrow(
                """
                SELECT m.*, coalesce(v.new_status, m.verification) AS effective_verification
                FROM memory_items m
                LEFT JOIN LATERAL (
                    SELECT new_status FROM record_verification_events
                    WHERE source_type = 'MEMORY' AND source_id = m.id
                    ORDER BY occurred_at DESC LIMIT 1
                ) v ON true
                WHERE m.id = $1 AND m.deleted_at IS NULL
                FOR UPDATE OF m
                """,
                previous_id,
            )
            if old is None:
                raise HTTPException(status_code=404, detail="memory_not_found")
            if old["partition"] != "GROWTH":
                raise HTTPException(status_code=403, detail="foundation_revision_requires_bootstrap")
            if old["owner_entity_id"] != request.owner_entity_id:
                raise HTTPException(status_code=403, detail="memory_owner_mismatch")
            if old["domain"] != request.domain:
                raise HTTPException(status_code=409, detail="revision_domain_mismatch")
            existing = await conn.fetchrow(
                """
                SELECT id, verification, recorded_at, request_hash, supersedes_id
                FROM memory_items
                WHERE owner_entity_id = $1 AND idempotency_key = $2
                """,
                request.owner_entity_id, request.idempotency_key,
            )
            if existing:
                if existing["request_hash"] != request_hash or existing["supersedes_id"] != previous_id:
                    raise HTTPException(status_code=409, detail="idempotency_key_payload_mismatch")
                return CreatedRecordResponse(
                    id=existing["id"], verification=existing["verification"],
                    partition="GROWTH", created_at=existing["recorded_at"],
                )
            if old["effective_verification"] in {"SUPERSEDED", "DISPUTED"}:
                raise HTTPException(status_code=409, detail="memory_revision_not_active")
            if old["effective_verification"] == "REJECTED" and old["supersedes_id"] is None:
                raise HTTPException(status_code=409, detail="memory_revision_not_active")

            participants = list(dict.fromkeys([request.owner_entity_id, *request.participants]))
            await _ensure_entities_exist(conn, participants)
            row = await conn.fetchrow(
                """
                INSERT INTO memory_items (
                    id, owner_entity_id, memory_type, domain, title, summary, content,
                    event_precision, event_start, event_end, clarity, importance,
                    emotional_context, participants, partition, visibility, verification,
                    confidence, source_type, source_ref, created_by, idempotency_key,
                    request_hash, revision, supersedes_id, life_stage, life_track,
                    event_category, age_start_month, age_end_month, mutability
                ) VALUES (
                    $1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13::jsonb,$14,
                    'GROWTH',$15,$16,$17,'PLUGIN_EVENT',$18,$19,$20,$21,
                    $22,$23,$24,$25,$26,$27,$28,'APPEND_ONLY'
                )
                RETURNING id, recorded_at
                """,
                new_id, request.owner_entity_id, request.memory_type, request.domain,
                request.title, request.summary, request.content, request.event_precision,
                request.event_start, request.event_end, request.clarity, request.importance,
                json.dumps(request.emotional_context), participants, request.visibility,
                request.verification, request.confidence, request.source_ref, principal.id,
                request.idempotency_key, request_hash, old["revision"] + 1, previous_id,
                request.life_stage, request.life_track, request.event_category,
                request.age_start_month, request.age_end_month,
            )
            await conn.execute(
                """
                INSERT INTO retrieval_documents (
                    source_type, source_id, domain, title, body, partition, visibility,
                    verification, source_ref, entity_ids, valid_from, valid_to,
                    confidence, mutability, life_stage, life_track, event_category,
                    age_start_month, age_end_month
                ) VALUES ('MEMORY',$1,$2,$3,$4,'GROWTH',$5,$6,$7,$8,$9,$10,$11,
                          'APPEND_ONLY',$12,$13,$14,$15,$16)
                """,
                new_id, request.domain, request.title or request.memory_type,
                " ".join([request.summary, request.content]).strip(),
                request.visibility, request.verification, request.source_ref,
                participants, request.event_start, request.event_end, request.confidence,
                request.life_stage, request.life_track, request.event_category,
                request.age_start_month, request.age_end_month,
            )
            await conn.execute(
                """
                INSERT INTO audit_events
                    (principal_id, action, resource_type, resource_id, outcome, request_id, metadata)
                VALUES ($1,'REVISE','MEMORY',$2,'ALLOW',$3,$4::jsonb)
                """,
                principal.id, str(new_id), request_id,
                json.dumps({
                    "supersedes_id": str(previous_id),
                    "revision": old["revision"] + 1,
                    "activation": "PENDING_EXPLICIT_CONFIRMATION",
                }),
            )

    return CreatedRecordResponse(
        id=row["id"], verification=request.verification, partition="GROWTH",
        created_at=row["recorded_at"],
    )
