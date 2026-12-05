import json
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from amo_data.auth import Principal, require_scope
from amo_data.db import database
from amo_data.permissions import require_domain_scope
from amo_data.schemas import RecordVerificationRequest, RecordVerificationResponse

router = APIRouter(prefix="/v1/records", tags=["verification"])

SOURCE_TYPES = {
    "entity": "ENTITY",
    "fact": "FACT",
    "relationship": "RELATIONSHIP",
    "timeline": "TIMELINE",
    "memory": "MEMORY",
    "schedule": "SCHEDULE",
}

STATUS_SCOPES = {
    "CONFIRMED_BY_USER": "data:confirm:user",
    "CONFIRMED_BY_ADMIN": "data:confirm:admin",
    "DISPUTED": "data:review:dispute",
    "REJECTED": "data:review:reject",
}


@router.post("/{record_type}/{record_id}/verification", response_model=RecordVerificationResponse)
async def verify_record(
    record_type: str,
    record_id: UUID,
    request: RecordVerificationRequest,
    principal: Annotated[Principal, Depends(require_scope("data:verify"))],
) -> RecordVerificationResponse:
    source_type = SOURCE_TYPES.get(record_type.lower())
    if source_type is None:
        raise HTTPException(status_code=404, detail="unsupported_record_type")

    required_scope = STATUS_SCOPES[request.new_status]
    if required_scope not in principal.scopes and "admin:*" not in principal.scopes:
        raise HTTPException(status_code=403, detail="verification_scope_required")

    async with database.connection() as conn:
        async with conn.transaction():
            if source_type == "SCHEDULE":
                row = await conn.fetchrow(
                    """
                    SELECT s.partition, 'schedule' AS domain,
                           coalesce(v.new_status, s.verification) AS current_status
                    FROM schedules s
                    LEFT JOIN LATERAL (
                        SELECT new_status
                        FROM record_verification_events e
                        WHERE e.source_type = 'SCHEDULE' AND e.source_id = s.id
                        ORDER BY e.occurred_at DESC
                        LIMIT 1
                    ) v ON true
                    WHERE s.id = $1
                    FOR UPDATE OF s
                    """,
                    record_id,
                )
            else:
                row = await conn.fetchrow(
                    """
                    SELECT d.partition, d.domain,
                           coalesce(v.new_status, d.verification) AS current_status
                    FROM retrieval_documents d
                    LEFT JOIN LATERAL (
                        SELECT new_status
                        FROM record_verification_events e
                        WHERE e.source_type = d.source_type AND e.source_id = d.source_id
                        ORDER BY e.occurred_at DESC
                        LIMIT 1
                    ) v ON true
                    WHERE d.source_type = $1 AND d.source_id = $2
                    FOR UPDATE OF d
                    """,
                    source_type, record_id,
                )

            if row is None:
                raise HTTPException(status_code=404, detail="record_not_found")
            if row["partition"] != "GROWTH":
                raise HTTPException(status_code=403, detail="foundation_verification_requires_bootstrap")
            require_domain_scope(principal, "verify", row["domain"])
            if row["current_status"] in {"REJECTED", "SUPERSEDED"}:
                raise HTTPException(status_code=409, detail="record_is_not_verifiable")

            if row["current_status"] == request.new_status:
                existing = await conn.fetchrow(
                    """
                    SELECT id, occurred_at
                    FROM record_verification_events
                    WHERE source_type = $1 AND source_id = $2 AND new_status = $3
                    ORDER BY occurred_at DESC LIMIT 1
                    """,
                    source_type, record_id, request.new_status,
                )
                if existing:
                    return RecordVerificationResponse(
                        event_id=existing["id"],
                        source_type=source_type,
                        source_id=record_id,
                        previous_status=row["current_status"],
                        new_status=request.new_status,
                        occurred_at=existing["occurred_at"],
                    )

            if source_type == "MEMORY":
                await conn.fetchrow(
                    "SELECT id FROM memory_items WHERE id = $1 FOR UPDATE",
                    record_id,
                )

            event = await conn.fetchrow(
                """
                INSERT INTO record_verification_events(
                    source_type, source_id, previous_status, new_status,
                    actor_id, reason, source_ref
                ) VALUES ($1,$2,$3,$4,$5,$6,$7)
                RETURNING id, occurred_at
                """,
                source_type, record_id, row["current_status"], request.new_status,
                principal.id, request.reason, request.source_ref,
            )
            superseded_ancestors = []
            if source_type == "MEMORY" and request.new_status in {"CONFIRMED_BY_USER", "CONFIRMED_BY_ADMIN"}:
                ancestors = await conn.fetch(
                    """
                    WITH RECURSIVE ancestry(id) AS (
                        SELECT supersedes_id
                        FROM memory_items
                        WHERE id = $1 AND supersedes_id IS NOT NULL
                        UNION ALL
                        SELECT parent.supersedes_id
                        FROM memory_items parent
                        JOIN ancestry child ON parent.id = child.id
                        WHERE parent.supersedes_id IS NOT NULL
                    )
                    SELECT m.id,
                           coalesce(v.new_status, m.verification) AS current_status
                    FROM ancestry a
                    JOIN memory_items m ON m.id = a.id
                    LEFT JOIN LATERAL (
                        SELECT new_status
                        FROM record_verification_events
                        WHERE source_type = 'MEMORY' AND source_id = m.id
                        ORDER BY occurred_at DESC LIMIT 1
                    ) v ON true
                    FOR UPDATE OF m
                    """,
                    record_id,
                )
                for ancestor in ancestors:
                    if ancestor["current_status"] in {"SUPERSEDED", "REJECTED", "DISPUTED"}:
                        continue
                    await conn.execute(
                        """
                        INSERT INTO record_verification_events(
                            source_type, source_id, previous_status, new_status,
                            actor_id, reason, source_ref
                        ) VALUES ('MEMORY',$1,$2,'SUPERSEDED',$3,$4,$5)
                        """,
                        ancestor["id"], ancestor["current_status"], principal.id,
                        f"Superseded after confirmation of memory revision {record_id}",
                        request.source_ref,
                    )
                    superseded_ancestors.append(str(ancestor["id"]))

            await conn.execute(
                """
                INSERT INTO audit_events
                    (principal_id, action, resource_type, resource_id, outcome, metadata)
                VALUES ($1,'VERIFY',$2,$3,'ALLOW',$4::jsonb)
                """,
                principal.id, source_type, str(record_id),
                json.dumps({
                    "new_status": request.new_status,
                    "superseded_ancestor_ids": superseded_ancestors,
                }),
            )

    return RecordVerificationResponse(
        event_id=event["id"],
        source_type=source_type,
        source_id=record_id,
        previous_status=row["current_status"],
        new_status=request.new_status,
        occurred_at=event["occurred_at"],
    )
