import json
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from fastapi.encoders import jsonable_encoder

from amo_data.auth import Principal, require_scope
from amo_data.db import database
from amo_data.permissions import check_write_labels, require_domain_scope
from amo_data.schemas import (
    ProfileIdentity,
    ProfileRetrieveRequest,
    ProfileRetrieveResponse,
    ProfileStyleExample,
    CreatedRecordResponse,
    PersonalityTraitCreateRequest,
    StyleExampleCreateRequest,
    ProfileTrait,
)

router = APIRouter(prefix="/v1", tags=["profile"])


def _allowed_visibility(principal: Principal) -> list[str]:
    if "admin:*" in principal.scopes:
        return ["PUBLIC", "GROUP", "RELATIONSHIP", "PRIVATE"]
    allowed = ["PUBLIC"]
    if "data:read:group" in principal.scopes:
        allowed.append("GROUP")
    if "data:read:relationship" in principal.scopes:
        allowed.append("RELATIONSHIP")
    if "data:read:private" in principal.scopes:
        allowed.append("PRIVATE")
    return allowed


@router.post("/profile/retrieve", response_model=ProfileRetrieveResponse)
async def retrieve_profile(
    request: ProfileRetrieveRequest,
    principal: Annotated[Principal, Depends(require_scope("data:read"))],
) -> ProfileRetrieveResponse:
    if request.include_identity:
        require_domain_scope(principal, "read", "identity")
    if request.include_traits or request.include_style_examples:
        require_domain_scope(principal, "read", "personality")
    if request.include_proposed and "data:read:proposed" not in principal.scopes and "admin:*" not in principal.scopes:
        raise HTTPException(status_code=403, detail="proposed_read_scope_required")

    visibility = _allowed_visibility(principal)
    confirmed_only = not request.include_proposed
    request_id = str(uuid4())
    identity = None
    traits: list[ProfileTrait] = []
    style_examples: list[ProfileStyleExample] = []

    async with database.connection() as conn:
        if request.include_identity:
            identity_status_filter = (
                "AND COALESCE(v.new_status, e.verification) IN "
                "('CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN','OBSERVED')"
                if not request.include_proposed
                else "AND COALESCE(v.new_status, e.verification) NOT IN ('REJECTED','SUPERSEDED')"
            )
            row = await conn.fetchrow(
                f"""
                SELECT e.id, e.entity_type, e.canonical_name, e.aliases, e.attributes,
                       e.partition, e.visibility,
                       COALESCE(v.new_status, e.verification) AS verification,
                       e.reality_mode, e.recorded_at
                FROM entities e
                LEFT JOIN LATERAL (
                    SELECT new_status
                    FROM record_verification_events
                    WHERE source_type = 'ENTITY' AND source_id = e.id
                    ORDER BY occurred_at DESC
                    LIMIT 1
                ) v ON true
                WHERE e.id = $1
                  AND e.deleted_at IS NULL
                  AND e.visibility = ANY($2::text[])
                  {identity_status_filter}
                """,
                request.entity_id,
                visibility,
            )
            if row is None:
                # Avoid confirming the existence of a profile the caller cannot see.
                raise HTTPException(status_code=404, detail="profile_not_found")
            identity = ProfileIdentity(
                id=row["id"],
                entity_type=row["entity_type"],
                canonical_name=row["canonical_name"],
                aliases=list(row["aliases"] or []),
                attributes=dict(row["attributes"] or {}),
                partition=row["partition"],
                visibility=row["visibility"],
                verification=row["verification"],
                reality_mode=row["reality_mode"],
                recorded_at=row["recorded_at"],
            )

        if request.include_traits:
            status_filter = (
                "AND COALESCE(v.new_status, p.verification) IN "
                "('CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN','OBSERVED')"
                if confirmed_only
                else "AND COALESCE(v.new_status, p.verification) NOT IN ('REJECTED','SUPERSEDED')"
            )
            rows = await conn.fetch(
                f"""
                SELECT DISTINCT ON (p.trait_domain, p.trait_key)
                       p.id, p.trait_domain, p.trait_key, p.trait_value,
                       p.expression_rules, p.context_conditions, p.mutability,
                       p.partition, p.visibility,
                       COALESCE(v.new_status, p.verification) AS verification,
                       p.reality_mode, p.source_ref, p.revision, p.recorded_at
                FROM personality_traits p
                LEFT JOIN LATERAL (
                    SELECT new_status
                    FROM record_verification_events
                    WHERE source_type = 'PERSONALITY_TRAIT' AND source_id = p.id
                    ORDER BY occurred_at DESC
                    LIMIT 1
                ) v ON true
                WHERE p.owner_entity_id = $1
                  AND p.deleted_at IS NULL
                  AND p.visibility = ANY($2::text[])
                  AND NOT EXISTS (
                      SELECT 1 FROM personality_traits newer
                      WHERE newer.owner_entity_id = p.owner_entity_id
                        AND newer.trait_domain = p.trait_domain
                        AND newer.trait_key = p.trait_key
                        AND newer.revision > p.revision
                        AND newer.deleted_at IS NULL
                  )
                  {status_filter}
                ORDER BY p.trait_domain, p.trait_key, p.revision DESC, p.recorded_at DESC
                LIMIT $3
                """,
                request.entity_id,
                visibility,
                request.trait_limit,
            )
            traits = [
                ProfileTrait(
                    id=row["id"],
                    trait_domain=row["trait_domain"],
                    trait_key=row["trait_key"],
                    trait_value=row["trait_value"],
                    expression_rules=dict(row["expression_rules"] or {}),
                    context_conditions=dict(row["context_conditions"] or {}),
                    mutability=row["mutability"],
                    partition=row["partition"],
                    visibility=row["visibility"],
                    verification=row["verification"],
                    reality_mode=row["reality_mode"],
                    source_ref=row["source_ref"],
                    revision=row["revision"],
                    recorded_at=row["recorded_at"],
                )
                for row in rows
            ]

        if request.include_style_examples:
            status_filter = (
                "AND COALESCE(v.new_status, s.verification) IN "
                "('CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN','OBSERVED')"
                if confirmed_only
                else "AND COALESCE(v.new_status, s.verification) NOT IN ('REJECTED','SUPERSEDED')"
            )
            rows = await conn.fetch(
                f"""
                SELECT s.id, s.situation, s.intent, s.emotional_state, s.example_text,
                       s.style_tags, s.avoid_patterns, s.quality_score, s.partition,
                       s.visibility,
                       COALESCE(v.new_status, s.verification) AS verification,
                       s.reality_mode, s.source_ref, s.recorded_at
                FROM style_examples s
                LEFT JOIN LATERAL (
                    SELECT new_status
                    FROM record_verification_events
                    WHERE source_type = 'STYLE_EXAMPLE' AND source_id = s.id
                    ORDER BY occurred_at DESC
                    LIMIT 1
                ) v ON true
                WHERE s.owner_entity_id = $1
                  AND s.deleted_at IS NULL
                  AND s.visibility = ANY($2::text[])
                  {status_filter}
                ORDER BY s.quality_score DESC NULLS LAST, s.recorded_at DESC
                LIMIT $3
                """,
                request.entity_id,
                visibility,
                request.style_limit,
            )
            style_examples = [
                ProfileStyleExample(
                    id=row["id"],
                    situation=row["situation"],
                    intent=row["intent"],
                    emotional_state=row["emotional_state"],
                    example_text=row["example_text"],
                    style_tags=list(row["style_tags"] or []),
                    avoid_patterns=list(row["avoid_patterns"] or []),
                    quality_score=float(row["quality_score"]) if row["quality_score"] is not None else None,
                    partition=row["partition"],
                    visibility=row["visibility"],
                    verification=row["verification"],
                    reality_mode=row["reality_mode"],
                    source_ref=row["source_ref"],
                    recorded_at=row["recorded_at"],
                )
                for row in rows
            ]

        await conn.execute(
            """
            INSERT INTO audit_events (
                principal_id, action, resource_type, resource_id, outcome, request_id, metadata
            ) VALUES ($1,'PROFILE_RETRIEVE','PROFILE',$2,'ALLOW',$3,$4::jsonb)
            """,
            principal.id,
            str(request.entity_id),
            request_id,
            json.dumps({
                "identity": identity is not None,
                "trait_count": len(traits),
                "style_example_count": len(style_examples),
            }),
        )

    return ProfileRetrieveResponse(
        entity_id=request.entity_id,
        identity=identity,
        traits=traits,
        style_examples=style_examples,
        request_id=request_id,
    )

@router.post("/personality/traits", response_model=CreatedRecordResponse)
async def create_personality_trait(
    request: PersonalityTraitCreateRequest,
    principal: Annotated[Principal, Depends(require_scope("data:write:personality_trait"))],
) -> CreatedRecordResponse:
    check_write_labels(principal, request.visibility, request.verification)
    require_domain_scope(principal, "write", "personality")
    trait_id = uuid4()
    request_id = str(uuid4())
    lock_key = "%s|%s|%s" % (
        request.owner_entity_id, request.trait_domain, request.trait_key
    )

    async with database.connection() as conn:
        async with conn.transaction():
            exists = await conn.fetchval(
                "SELECT 1 FROM entities WHERE id = $1 AND deleted_at IS NULL",
                request.owner_entity_id,
            )
            if not exists:
                raise HTTPException(status_code=404, detail="owner_entity_not_found")
            await conn.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended($1, 0))",
                lock_key,
            )
            previous = await conn.fetchrow(
                """
                SELECT id, revision FROM personality_traits
                WHERE owner_entity_id = $1 AND trait_domain = $2 AND trait_key = $3
                ORDER BY revision DESC LIMIT 1
                """,
                request.owner_entity_id, request.trait_domain, request.trait_key,
            )
            revision = (int(previous["revision"]) + 1) if previous else 1
            supersedes_id = previous["id"] if previous else None
            row = await conn.fetchrow(
                """
                INSERT INTO personality_traits (
                    id, owner_entity_id, trait_domain, trait_key, trait_value,
                    expression_rules, context_conditions, mutability, partition,
                    visibility, verification, source_type, source_ref, revision,
                    supersedes_id, created_by, reality_mode
                ) VALUES (
                    $1,$2,$3,$4,$5::jsonb,$6::jsonb,$7::jsonb,$8,'GROWTH',
                    $9,$10,'PLUGIN_EVENT',$11,$12,$13,$14,$15
                )
                RETURNING recorded_at
                """,
                trait_id, request.owner_entity_id, request.trait_domain, request.trait_key,
                json.dumps(jsonable_encoder(request.trait_value), ensure_ascii=False),
                json.dumps(jsonable_encoder(request.expression_rules), ensure_ascii=False),
                json.dumps(jsonable_encoder(request.context_conditions), ensure_ascii=False),
                request.mutability, request.visibility, request.verification,
                request.source_ref, revision, supersedes_id, principal.id,
                request.reality_mode,
            )
            body = json.dumps(
                {
                    "trait_value": jsonable_encoder(request.trait_value),
                    "expression_rules": jsonable_encoder(request.expression_rules),
                    "context_conditions": jsonable_encoder(request.context_conditions),
                },
                ensure_ascii=False,
            )
            await conn.execute(
                """
                INSERT INTO retrieval_documents (
                    source_type, source_id, domain, title, body, partition,
                    visibility, verification, source_ref, entity_ids, mutability,
                    reality_mode
                ) VALUES (
                    'PERSONALITY_TRAIT',$1,'personality',$2,$3,'GROWTH',
                    $4,$5,$6,ARRAY[$7]::uuid[],$8,$9
                )
                """,
                trait_id, request.trait_key, body, request.visibility,
                request.verification, request.source_ref, request.owner_entity_id,
                request.mutability, request.reality_mode,
            )
            await conn.execute(
                """
                INSERT INTO audit_events (
                    principal_id, action, resource_type, resource_id,
                    outcome, request_id, metadata
                ) VALUES ($1,'CREATE','PERSONALITY_TRAIT',$2,'ALLOW',$3,$4::jsonb)
                """,
                principal.id, str(trait_id), request_id,
                json.dumps({
                    "trait_domain": request.trait_domain,
                    "trait_key": request.trait_key,
                    "revision": revision,
                }),
            )

    return CreatedRecordResponse(
        id=trait_id, verification=request.verification, partition="GROWTH",
        created_at=row["recorded_at"],
    )


@router.post("/personality/style-examples", response_model=CreatedRecordResponse)
async def create_style_example(
    request: StyleExampleCreateRequest,
    principal: Annotated[Principal, Depends(require_scope("data:write:style_example"))],
) -> CreatedRecordResponse:
    check_write_labels(principal, request.visibility, request.verification)
    require_domain_scope(principal, "write", "personality")
    style_id = uuid4()
    request_id = str(uuid4())

    async with database.connection() as conn:
        async with conn.transaction():
            exists = await conn.fetchval(
                "SELECT 1 FROM entities WHERE id = $1 AND deleted_at IS NULL",
                request.owner_entity_id,
            )
            if not exists:
                raise HTTPException(status_code=404, detail="owner_entity_not_found")
            row = await conn.fetchrow(
                """
                INSERT INTO style_examples (
                    id, owner_entity_id, situation, intent, emotional_state,
                    example_text, style_tags, avoid_patterns, quality_score,
                    partition, visibility, verification, source_type, source_ref,
                    created_by, reality_mode
                ) VALUES (
                    $1,$2,$3,$4,$5,$6,$7,$8,$9,'GROWTH',$10,$11,
                    'PLUGIN_EVENT',$12,$13,$14
                )
                RETURNING recorded_at
                """,
                style_id, request.owner_entity_id, request.situation, request.intent,
                request.emotional_state, request.example_text, request.style_tags,
                request.avoid_patterns, request.quality_score, request.visibility,
                request.verification, request.source_ref, principal.id, request.reality_mode,
            )
            await conn.execute(
                """
                INSERT INTO retrieval_documents (
                    source_type, source_id, domain, title, body, partition,
                    visibility, verification, source_ref, entity_ids, mutability,
                    reality_mode
                ) VALUES (
                    'STYLE_EXAMPLE',$1,'personality',$2,$3,'GROWTH',
                    $4,$5,$6,ARRAY[$7]::uuid[],'APPEND_ONLY',$8
                )
                """,
                style_id, request.situation, request.example_text, request.visibility,
                request.verification, request.source_ref, request.owner_entity_id,
                request.reality_mode,
            )
            await conn.execute(
                """
                INSERT INTO audit_events (
                    principal_id, action, resource_type, resource_id,
                    outcome, request_id, metadata
                ) VALUES ($1,'CREATE','STYLE_EXAMPLE',$2,'ALLOW',$3,$4::jsonb)
                """,
                principal.id, str(style_id), request_id,
                json.dumps({"situation": request.situation, "intent": request.intent}),
            )

    return CreatedRecordResponse(
        id=style_id, verification=request.verification, partition="GROWTH",
        created_at=row["recorded_at"],
    )

