import json
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException

from amo_data.auth import Principal, require_scope
from amo_data.db import database
from amo_data.schemas import (
    CreatedRecordResponse,
    EntityCreateRequest,
    RelationshipCreateRequest,
    TimelineEventCreateRequest,
)

router = APIRouter(prefix="/v1", tags=["cognitive-writes"])


def _check_labels(principal: Principal, visibility: str, verification: str) -> None:
    if visibility != "PRIVATE":
        scope = f"data:write:{visibility.lower()}"
        if scope not in principal.scopes and "admin:*" not in principal.scopes:
            raise HTTPException(status_code=403, detail="visibility_write_scope_required")
    if verification == "OBSERVED" and "data:write:observed" not in principal.scopes and "admin:*" not in principal.scopes:
        raise HTTPException(status_code=403, detail="observed_write_scope_required")
    if verification == "INFERRED" and "data:write:inferred" not in principal.scopes and "admin:*" not in principal.scopes:
        raise HTTPException(status_code=403, detail="inferred_write_scope_required")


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
    _check_labels(principal, request.visibility, request.verification)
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
    _check_labels(principal, request.visibility, request.verification)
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
    _check_labels(principal, request.visibility, request.verification)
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
                    details, mutability, created_by
                ) VALUES (
                    $1,$2,$3,$4,$5,$6,$7,$8,$9,$10,'GROWTH',$11,$12,$13,
                    'PLUGIN_EVENT',$14,$15,$16::jsonb,'APPEND_ONLY',$17
                )
                RETURNING recorded_at
                """,
                event_id, request.owner_entity_id, request.title, request.narrative,
                request.domain, request.precision, request.start_at, request.end_at,
                request.time_label, request.clarity, request.visibility,
                request.verification, request.confidence, request.source_ref,
                participants, json.dumps(request.details), principal.id,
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
                    confidence, mutability
                ) VALUES ('TIMELINE',$1,$2,$3,$4,'GROWTH',$5,$6,$7,$8,$9,$10,$11,'APPEND_ONLY')
                """,
                event_id, request.domain, request.title, request.narrative,
                request.visibility, request.verification, request.source_ref,
                participants, request.start_at, request.end_at, request.confidence,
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
