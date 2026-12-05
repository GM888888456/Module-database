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



@router.post("/memories/{memory_id}/revisions", response_model=CreatedRecordResponse)
async def revise_memory(
    memory_id: str,
    request: MemoryCreateRequest,
    principal: Annotated[Principal, Depends(require_scope("data:write:memory"))],
) -> CreatedRecordResponse:
    """Append a corrected memory revision and retire the previous revision atomically."""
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
            if old["effective_verification"] in {"SUPERSEDED", "REJECTED", "DISPUTED"}:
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
                INSERT INTO record_verification_events(
                    source_type, source_id, previous_status, new_status,
                    actor_id, reason, source_ref
                ) VALUES ('MEMORY',$1,$2,'SUPERSEDED',$3,$4,$5)
                """,
                previous_id, old["effective_verification"], principal.id,
                f"Superseded by memory revision {new_id}", request.source_ref,
            )
            await conn.execute(
                """
                INSERT INTO audit_events
                    (principal_id, action, resource_type, resource_id, outcome, request_id, metadata)
                VALUES ($1,'REVISE','MEMORY',$2,'ALLOW',$3,$4::jsonb)
                """,
                principal.id, str(new_id), request_id,
                json.dumps({"supersedes_id": str(previous_id), "revision": old["revision"] + 1}),
            )

    return CreatedRecordResponse(
        id=row["id"], verification=request.verification, partition="GROWTH",
        created_at=row["recorded_at"],
    )
