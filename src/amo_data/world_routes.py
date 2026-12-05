import json
from datetime import date
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator

from amo_data.auth import Principal, require_scope
from amo_data.db import database
from amo_data.permissions import check_write_labels, require_domain_scope, resolve_read_visibility


router = APIRouter(prefix="/v1", tags=["world-model-and-learning"])



_LINKABLE_VISIBILITY = {
    "PUBLIC": {"PUBLIC"},
    "RELATIONSHIP": {"PUBLIC", "RELATIONSHIP"},
    "GROUP": {"PUBLIC", "GROUP"},
    "PRIVATE": {"PUBLIC", "PRIVATE", "RELATIONSHIP"},
}


async def _ensure_linked_visibility(
    conn,
    table_name: str,
    record_ids: list[UUID],
    target_visibility: str,
    missing_detail: str,
) -> None:
    """Prevent a less-restricted record from exposing a more-restricted linked record."""
    if not record_ids:
        return
    if table_name not in {"knowledge_source_registry", "knowledge_claims"}:
        raise ValueError("unsupported knowledge link table")
    rows = await conn.fetch(
        f"SELECT id, visibility FROM {table_name} WHERE id = ANY($1::uuid[])",
        record_ids,
    )
    if len(rows) != len(set(record_ids)):
        raise HTTPException(status_code=422, detail=missing_detail)
    allowed = _LINKABLE_VISIBILITY[target_visibility]
    if any(row["visibility"] not in allowed for row in rows):
        raise HTTPException(status_code=403, detail="linked_record_visibility_too_restrictive")


class KnowledgeSourceCreate(BaseModel):
    domain: str = Field(min_length=1, max_length=100)
    source_type: Literal[
        "TEXTBOOK", "OFFICIAL_DOCUMENT", "PRIMARY_SOURCE", "ACADEMIC_PAPER",
        "BOOK", "MAP", "DATASET", "REFERENCE", "WEB_PAGE", "OTHER"
    ]
    title: str = Field(min_length=1, max_length=500)
    publisher: str | None = Field(default=None, max_length=300)
    canonical_uri: str | None = Field(default=None, max_length=2000)
    language_code: str | None = Field(default=None, max_length=20)
    jurisdiction: str | None = Field(default=None, max_length=100)
    published_at: date | None = None
    reliability: Literal["PRIMARY", "OFFICIAL", "PEER_REVIEWED", "EDITORIAL", "COMMUNITY", "UNKNOWN"] = "UNKNOWN"
    applicability: dict[str, Any] = Field(default_factory=dict)
    checksum: str | None = Field(default=None, max_length=256)
    source_ref: str = Field(min_length=1, max_length=500)
    verification: Literal["PROPOSED", "UNCONFIRMED", "OBSERVED", "INFERRED"] = "UNCONFIRMED"
    visibility: Literal["PRIVATE", "RELATIONSHIP", "GROUP", "PUBLIC"] = "PUBLIC"
    metadata: dict[str, Any] = Field(default_factory=dict)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=200)


class KnowledgeInterpretationCreate(BaseModel):
    learner_entity_id: UUID
    concept_id: UUID | None = None
    domain: str = Field(min_length=1, max_length=100)
    interpretation: str = Field(min_length=1, max_length=12000)
    reasoning_summary: str = Field(default="", max_length=4000)
    evidence_claim_ids: list[UUID] = Field(default_factory=list, max_length=100)
    epistemic_status: Literal["UNDERSTOOD", "TENTATIVE", "UNKNOWN", "DISPUTED"] = "TENTATIVE"
    confidence: float | None = Field(default=None, ge=0, le=1)
    uncertainty: str = Field(default="", max_length=2000)
    visibility: Literal["PRIVATE", "RELATIONSHIP", "GROUP", "PUBLIC"] = "PRIVATE"
    source_ref: str = Field(min_length=1, max_length=500)
    revision: int = Field(default=1, ge=1)
    supersedes_id: UUID | None = None


class KnowledgeLearningLogCreate(BaseModel):
    learner_entity_id: UUID
    query_text: str = Field(min_length=1, max_length=4000)
    topic: str = Field(min_length=1, max_length=300)
    subquestions: list[dict[str, Any]] = Field(default_factory=list, max_length=50)
    search_strategy: dict[str, Any] = Field(default_factory=dict)
    source_ids: list[UUID] = Field(default_factory=list, max_length=100)
    extracted_claim_ids: list[UUID] = Field(default_factory=list, max_length=200)
    synthesis: str = Field(default="", max_length=12000)
    unresolved_questions: list[dict[str, Any]] = Field(default_factory=list, max_length=50)
    outcome: Literal["IN_PROGRESS", "LEARNED", "PARTIAL", "UNRESOLVED", "REJECTED"] = "IN_PROGRESS"
    source_ref: str = Field(min_length=1, max_length=500)


@router.get("/knowledge/acquisition-routes")
async def list_acquisition_routes(
    domain: str,
    principal: Annotated[Principal, Depends(require_scope("data:read"))],
) -> dict[str, Any]:
    require_domain_scope(principal, "read", domain)
    allowed_visibility = resolve_read_visibility(principal, scope_type="PRIVATE")
    async with database.connection() as conn:
        rows = await conn.fetch(
            """
            SELECT id, domain, topic_pattern, source_class, recommended_sources,
                   search_strategy, verification_rules, jurisdiction,
                   language_codes, priority
            FROM knowledge_source_routes
            WHERE active = true
              AND visibility = ANY($2::text[])
              AND (domain = $1 OR domain LIKE $1 || '.%')
            ORDER BY priority DESC, topic_pattern
            LIMIT 100
            """,
            domain, allowed_visibility,
        )
    return {"items": [dict(row) for row in rows], "count": len(rows)}


@router.post("/knowledge/sources")
async def create_knowledge_source(
    request: KnowledgeSourceCreate,
    principal: Annotated[Principal, Depends(require_scope("data:write:knowledge"))],
) -> dict[str, Any]:
    check_write_labels(principal, request.visibility, request.verification)
    require_domain_scope(principal, "write", request.domain)
    async with database.connection() as conn:
        try:
            row = await conn.fetchrow(
                """
                INSERT INTO knowledge_source_registry(
                    domain, source_type, title, publisher, canonical_uri,
                    language_code, jurisdiction, published_at, reliability,
                    applicability, checksum, source_ref, verification,
                    visibility, metadata, idempotency_key, created_by
                ) VALUES (
                    $1,$2,$3,$4,$5,$6,$7,$8,$9,$10::jsonb,$11,$12,$13,
                    $14,$15::jsonb,$16,$17
                )
                RETURNING id, domain, source_type, title, canonical_uri,
                          reliability, verification, created_at
                """,
                request.domain, request.source_type, request.title, request.publisher,
                request.canonical_uri, request.language_code, request.jurisdiction,
                request.published_at, request.reliability,
                json.dumps(request.applicability), request.checksum, request.source_ref,
                request.verification, request.visibility, json.dumps(request.metadata),
                request.idempotency_key, principal.id,
            )
        except Exception as error:
            if error.__class__.__name__ == "UniqueViolationError":
                raise HTTPException(status_code=409, detail="knowledge_source_idempotency_conflict") from error
            raise
    return dict(row)


@router.post("/knowledge/interpretations")
async def create_knowledge_interpretation(
    request: KnowledgeInterpretationCreate,
    principal: Annotated[Principal, Depends(require_scope("data:write:knowledge"))],
) -> dict[str, Any]:
    check_write_labels(principal, request.visibility, "UNCONFIRMED")
    require_domain_scope(principal, "write", request.domain)
    async with database.connection() as conn:
        async with conn.transaction():
            if await conn.fetchval("SELECT 1 FROM entities WHERE id = $1", request.learner_entity_id) is None:
                raise HTTPException(status_code=404, detail="learner_entity_not_found")
            if request.concept_id and await conn.fetchval(
                "SELECT 1 FROM knowledge_concepts WHERE id = $1", request.concept_id
            ) is None:
                raise HTTPException(status_code=404, detail="concept_not_found")
            await _ensure_linked_visibility(
                conn, "knowledge_claims", request.evidence_claim_ids,
                request.visibility, "interpretation_evidence_claim_missing",
            )
            if request.supersedes_id:
                previous = await conn.fetchrow(
                    "SELECT learner_entity_id, domain, revision FROM knowledge_interpretations WHERE id = $1 FOR UPDATE",
                    request.supersedes_id,
                )
                if previous is None or previous["learner_entity_id"] != request.learner_entity_id or previous["domain"] != request.domain:
                    raise HTTPException(status_code=409, detail="interpretation_revision_scope_mismatch")
                if request.revision != previous["revision"] + 1:
                    raise HTTPException(status_code=409, detail="interpretation_revision_mismatch")
            row = await conn.fetchrow(
                """
                INSERT INTO knowledge_interpretations(
                    learner_entity_id, concept_id, domain, interpretation,
                    reasoning_summary, evidence_claim_ids, epistemic_status,
                    confidence, uncertainty, visibility, source_ref, revision,
                    supersedes_id, created_by
                ) VALUES (
                    $1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14
                )
                RETURNING id, learner_entity_id, concept_id, domain,
                          epistemic_status, confidence, revision, created_at
                """,
                request.learner_entity_id, request.concept_id, request.domain,
                request.interpretation, request.reasoning_summary,
                request.evidence_claim_ids, request.epistemic_status,
                request.confidence, request.uncertainty, request.visibility,
                request.source_ref, request.revision, request.supersedes_id,
                principal.id,
            )
    return dict(row)


@router.post("/knowledge/learning-logs")
async def create_knowledge_learning_log(
    request: KnowledgeLearningLogCreate,
    principal: Annotated[Principal, Depends(require_scope("data:write:knowledge"))],
) -> dict[str, Any]:
    require_domain_scope(principal, "write", "knowledge.learning")
    async with database.connection() as conn:
        async with conn.transaction():
            if await conn.fetchval("SELECT 1 FROM entities WHERE id = $1", request.learner_entity_id) is None:
                raise HTTPException(status_code=404, detail="learner_entity_not_found")
            await _ensure_linked_visibility(
                conn, "knowledge_source_registry", request.source_ids,
                "PRIVATE", "learning_source_missing",
            )
            await _ensure_linked_visibility(
                conn, "knowledge_claims", request.extracted_claim_ids,
                "PRIVATE", "learning_claim_missing",
            )
            row = await conn.fetchrow(
                """
                INSERT INTO knowledge_learning_logs(
                    learner_entity_id, query_text, topic, subquestions,
                    search_strategy, source_ids, extracted_claim_ids, synthesis,
                    unresolved_questions, outcome, source_ref, created_by
                ) VALUES ($1,$2,$3,$4::jsonb,$5::jsonb,$6,$7,$8,$9::jsonb,$10,$11,$12)
                RETURNING id, learner_entity_id, topic, outcome, created_at
                """,
                request.learner_entity_id, request.query_text, request.topic,
                json.dumps(request.subquestions), json.dumps(request.search_strategy),
                request.source_ids, request.extracted_claim_ids, request.synthesis,
                json.dumps(request.unresolved_questions), request.outcome,
                request.source_ref, principal.id,
            )
    return dict(row)


class WorldProfileCreate(BaseModel):
    entity_id: UUID
    entity_kind: Literal[
        "CONTINENT", "OCEAN", "COUNTRY", "ADMIN_REGION", "CITY", "SETTLEMENT",
        "MOUNTAIN", "RIVER", "LAKE", "SEA", "ISLAND", "CLIMATE_ZONE",
        "LANDMARK", "INSTITUTION", "INFRASTRUCTURE", "OTHER"
    ]
    parent_entity_id: UUID | None = None
    administrative_level: str | None = Field(default=None, max_length=100)
    country_code: str | None = Field(default=None, max_length=8)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    elevation_m: float | None = None
    timezone: str | None = Field(default=None, max_length=64)
    valid_from: date | None = None
    valid_to: date | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)
    source_ids: list[UUID] = Field(default_factory=list, max_length=100)
    verification: Literal["PROPOSED", "UNCONFIRMED", "OBSERVED", "INFERRED"] = "UNCONFIRMED"
    confidence: float | None = Field(default=None, ge=0, le=1)
    visibility: Literal["PRIVATE", "RELATIONSHIP", "GROUP", "PUBLIC"] = "PUBLIC"
    source_ref: str = Field(min_length=1, max_length=500)
    supersedes_id: UUID | None = None

    @model_validator(mode="after")
    def validate_validity(self):
        if self.valid_from and self.valid_to and self.valid_to < self.valid_from:
            raise ValueError("valid_to must be greater than or equal to valid_from")
        if self.verification in {"OBSERVED", "INFERRED"} and not self.source_ids:
            raise ValueError("observed_or_inferred_world_profile_requires_sources")
        return self


class KnowledgeConceptCreate(BaseModel):
    domain: str = Field(min_length=1, max_length=100)
    subject: str = Field(min_length=1, max_length=100)
    concept_key: str = Field(min_length=1, max_length=160)
    title: str = Field(min_length=1, max_length=300)
    definition: str = Field(min_length=1, max_length=8000)
    aliases: list[str] = Field(default_factory=list, max_length=100)
    prerequisites: list[str] = Field(default_factory=list, max_length=100)
    education_level: str | None = Field(default=None, max_length=100)
    parent_concept_id: UUID | None = None
    source_ids: list[UUID] = Field(default_factory=list, max_length=100)
    verification: Literal["PROPOSED", "UNCONFIRMED", "OBSERVED", "INFERRED"] = "UNCONFIRMED"
    visibility: Literal["PRIVATE", "RELATIONSHIP", "GROUP", "PUBLIC"] = "PUBLIC"
    source_ref: str = Field(min_length=1, max_length=500)
    supersedes_id: UUID | None = None
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=200)

    @model_validator(mode="after")
    def validate_evidence(self):
        if self.verification in {"OBSERVED", "INFERRED"} and not self.source_ids:
            raise ValueError("observed_or_inferred_concept_requires_sources")
        return self


class KnowledgeClaimCreate(BaseModel):
    domain: str = Field(min_length=1, max_length=100)
    concept_id: UUID | None = None
    claim_kind: Literal["FACT", "DEFINITION", "DATE", "STATISTIC", "CAUSAL", "INTERPRETATION", "CONTESTED"]
    claim_text: str = Field(min_length=1, max_length=8000)
    normalized_key: str | None = Field(default=None, max_length=300)
    source_ids: list[UUID] = Field(default_factory=list, max_length=100)
    valid_from: date | None = None
    valid_to: date | None = None
    verification: Literal["PROPOSED", "UNCONFIRMED", "OBSERVED", "INFERRED"] = "UNCONFIRMED"
    confidence: float | None = Field(default=None, ge=0, le=1)
    conflict_key: str | None = Field(default=None, max_length=300)
    visibility: Literal["PRIVATE", "RELATIONSHIP", "GROUP", "PUBLIC"] = "PUBLIC"
    source_ref: str = Field(min_length=1, max_length=500)
    supersedes_id: UUID | None = None

    @model_validator(mode="after")
    def validate_evidence(self):
        if self.valid_from and self.valid_to and self.valid_to < self.valid_from:
            raise ValueError("valid_to must be greater than or equal to valid_from")
        if self.verification in {"OBSERVED", "INFERRED"} and not self.source_ids:
            raise ValueError("observed_or_inferred_claim_requires_sources")
        return self


@router.post("/world/profiles")
async def create_world_profile(
    request: WorldProfileCreate,
    principal: Annotated[Principal, Depends(require_scope("data:write:knowledge"))],
) -> dict[str, Any]:
    check_write_labels(principal, request.visibility, request.verification)
    require_domain_scope(principal, "write", "world.geography")
    if request.valid_from and request.valid_to and request.valid_to < request.valid_from:
        raise HTTPException(status_code=422, detail="world_profile_validity_range_invalid")
    async with database.connection() as conn:
        async with conn.transaction():
            ids = [request.entity_id] + ([request.parent_entity_id] if request.parent_entity_id else [])
            found = await conn.fetchval("SELECT count(*) FROM entities WHERE id = ANY($1::uuid[]) AND deleted_at IS NULL", ids)
            if found != len(set(ids)):
                raise HTTPException(status_code=404, detail="world_profile_entity_missing")
            if request.source_ids:
                await _ensure_linked_visibility(
                    conn, "knowledge_source_registry", request.source_ids,
                    request.visibility, "world_profile_source_missing",
                )
            row = await conn.fetchrow(
                """
                INSERT INTO world_entity_profiles(
                    entity_id, entity_kind, parent_entity_id, administrative_level,
                    country_code, latitude, longitude, elevation_m, timezone,
                    valid_from, valid_to, attributes, source_ids, verification,
                    confidence, visibility, source_ref, supersedes_id, created_by
                ) VALUES (
                    $1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12::jsonb,$13,$14,
                    $15,$16,$17,$18,$19
                )
                RETURNING id, entity_id, entity_kind, parent_entity_id,
                          country_code, verification, created_at
                """,
                request.entity_id, request.entity_kind, request.parent_entity_id,
                request.administrative_level, request.country_code, request.latitude,
                request.longitude, request.elevation_m, request.timezone,
                request.valid_from, request.valid_to, json.dumps(request.attributes),
                request.source_ids, request.verification, request.confidence,
                request.visibility, request.source_ref, request.supersedes_id,
                principal.id,
            )
    return dict(row)


@router.post("/knowledge/concepts")
async def create_knowledge_concept(
    request: KnowledgeConceptCreate,
    principal: Annotated[Principal, Depends(require_scope("data:write:knowledge"))],
) -> dict[str, Any]:
    check_write_labels(principal, request.visibility, request.verification)
    require_domain_scope(principal, "write", request.domain)
    async with database.connection() as conn:
        async with conn.transaction():
            if request.parent_concept_id and await conn.fetchval(
                "SELECT 1 FROM knowledge_concepts WHERE id = $1", request.parent_concept_id
            ) is None:
                raise HTTPException(status_code=404, detail="parent_concept_not_found")
            if request.source_ids:
                await _ensure_linked_visibility(
                    conn, "knowledge_source_registry", request.source_ids,
                    request.visibility, "concept_source_missing",
                )
            if request.supersedes_id:
                previous = await conn.fetchrow(
                    "SELECT domain, concept_key FROM knowledge_concepts WHERE id = $1 FOR UPDATE",
                    request.supersedes_id,
                )
                if previous is None or previous["domain"] != request.domain or previous["concept_key"] != request.concept_key:
                    raise HTTPException(status_code=409, detail="concept_revision_scope_mismatch")
            row = await conn.fetchrow(
                """
                INSERT INTO knowledge_concepts(
                    domain, subject, concept_key, title, definition, aliases,
                    prerequisites, education_level, parent_concept_id, source_ids,
                    verification, visibility, source_ref, supersedes_id,
                    idempotency_key, created_by
                ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16)
                RETURNING id, domain, subject, concept_key, title, verification, created_at
                """,
                request.domain, request.subject, request.concept_key, request.title,
                request.definition, request.aliases, request.prerequisites,
                request.education_level, request.parent_concept_id, request.source_ids,
                request.verification, request.visibility, request.source_ref,
                request.supersedes_id, request.idempotency_key, principal.id,
            )
    return dict(row)


@router.post("/knowledge/claims")
async def create_knowledge_claim(
    request: KnowledgeClaimCreate,
    principal: Annotated[Principal, Depends(require_scope("data:write:knowledge"))],
) -> dict[str, Any]:
    check_write_labels(principal, request.visibility, request.verification)
    require_domain_scope(principal, "write", request.domain)
    if request.valid_from and request.valid_to and request.valid_to < request.valid_from:
        raise HTTPException(status_code=422, detail="claim_validity_range_invalid")
    async with database.connection() as conn:
        async with conn.transaction():
            if request.concept_id and await conn.fetchval(
                "SELECT 1 FROM knowledge_concepts WHERE id = $1", request.concept_id
            ) is None:
                raise HTTPException(status_code=404, detail="claim_concept_not_found")
            if request.source_ids:
                await _ensure_linked_visibility(
                    conn, "knowledge_source_registry", request.source_ids,
                    request.visibility, "claim_source_missing",
                )
            if request.supersedes_id:
                previous = await conn.fetchrow(
                    "SELECT domain, conflict_key FROM knowledge_claims WHERE id = $1 FOR UPDATE",
                    request.supersedes_id,
                )
                if previous is None or previous["domain"] != request.domain:
                    raise HTTPException(status_code=409, detail="claim_revision_scope_mismatch")
            row = await conn.fetchrow(
                """
                INSERT INTO knowledge_claims(
                    domain, concept_id, claim_kind, claim_text, normalized_key,
                    source_ids, valid_from, valid_to, verification, confidence,
                    conflict_key, visibility, source_ref, supersedes_id, created_by
                ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15)
                RETURNING id, domain, concept_id, claim_kind, claim_text,
                          verification, confidence, conflict_key, created_at
                """,
                request.domain, request.concept_id, request.claim_kind,
                request.claim_text, request.normalized_key, request.source_ids,
                request.valid_from, request.valid_to, request.verification,
                request.confidence, request.conflict_key, request.visibility,
                request.source_ref, request.supersedes_id, principal.id,
            )
    return dict(row)


@router.get("/knowledge/search")
async def search_knowledge(
    q: str,
    domain: str,
    principal: Annotated[Principal, Depends(require_scope("data:read"))],
    limit: int = 12,
) -> dict[str, Any]:
    """Search evidence, world profiles and learner synthesis without mixing epistemic layers."""
    query = q.strip()
    if not query:
        raise HTTPException(status_code=422, detail="query_required")
    limit = max(1, min(limit, 50))
    require_domain_scope(principal, "read", domain)
    allowed_visibility = resolve_read_visibility(principal, scope_type="PRIVATE")

    # Unconfirmed/proposed candidates are not factual retrieval results.
    # Disputed and inferred records remain visible, but retain their epistemic labels.
    eligible = ("OBSERVED", "INFERRED", "CONFIRMED_BY_USER", "CONFIRMED_BY_ADMIN", "DISPUTED")
    pattern = "%" + query + "%"

    async with database.connection() as conn:
        concepts = await conn.fetch(
            """
            SELECT id, 'CONCEPT' AS record_type, domain, subject, title AS label,
                   definition AS body, aliases, prerequisites, education_level,
                   parent_concept_id, source_ids, verification,
                   CASE WHEN verification = 'DISPUTED' THEN 'DISPUTED'
                        WHEN verification = 'INFERRED' THEN 'INFERENCE'
                        ELSE 'EVIDENCE_BACKED' END AS epistemic_status,
                   source_ref, created_at
            FROM knowledge_concepts
            WHERE (domain = $1 OR domain LIKE $1 || '.%')
              AND visibility = ANY($2::text[])
              AND verification = ANY($3::text[])
              AND (
                  to_tsvector('simple', coalesce(title,'') || ' ' || coalesce(definition,'') || ' ' || array_to_string(aliases,' '))
                  @@ plainto_tsquery('simple',$4)
                  OR title ILIKE $5 OR definition ILIKE $5
              )
            ORDER BY created_at DESC LIMIT $6
            """,
            domain, allowed_visibility, list(eligible), query, pattern, limit,
        )
        claims = await conn.fetch(
            """
            SELECT id, 'CLAIM' AS record_type, domain, concept_id, claim_kind AS label,
                   claim_text AS body, source_ids, valid_from, valid_to,
                   confidence, conflict_key, verification,
                   CASE WHEN verification = 'DISPUTED' THEN 'DISPUTED'
                        WHEN verification = 'INFERRED' THEN 'INFERENCE'
                        ELSE 'EVIDENCE_BACKED' END AS epistemic_status,
                   source_ref, created_at
            FROM knowledge_claims
            WHERE (domain = $1 OR domain LIKE $1 || '.%')
              AND visibility = ANY($2::text[])
              AND verification = ANY($3::text[])
              AND (
                  to_tsvector('simple', claim_text) @@ plainto_tsquery('simple',$4)
                  OR claim_text ILIKE $5
              )
            ORDER BY created_at DESC LIMIT $6
            """,
            domain, allowed_visibility, list(eligible), query, pattern, limit,
        )
        sources = await conn.fetch(
            """
            SELECT id, 'SOURCE' AS record_type, domain, source_type AS label,
                   title AS body, publisher, canonical_uri, language_code,
                   jurisdiction, published_at, reliability, applicability,
                   verification,
                   CASE WHEN verification = 'DISPUTED' THEN 'DISPUTED'
                        WHEN verification = 'INFERRED' THEN 'INFERENCE'
                        WHEN verification = 'UNCONFIRMED' THEN 'SOURCE_METADATA_UNVERIFIED'
                        ELSE 'SOURCE_METADATA' END AS epistemic_status,
                   source_ref, created_at
            FROM knowledge_source_registry
            WHERE (domain = $1 OR domain LIKE $1 || '.%')
              AND visibility = ANY($2::text[])
              AND verification NOT IN ('PROPOSED','REJECTED','SUPERSEDED')
              AND (
                  to_tsvector('simple', coalesce(title,'') || ' ' || coalesce(publisher,'')) @@ plainto_tsquery('simple',$3)
                  OR title ILIKE $4 OR coalesce(publisher,'') ILIKE $5
              )
            ORDER BY accessed_at DESC LIMIT $5
            """,
            domain, allowed_visibility, query, pattern, limit,
        )
        world_profiles = await conn.fetch(
            """
            SELECT w.id, 'WORLD_PROFILE' AS record_type, 'world.geography' AS domain,
                   w.entity_kind AS label, e.canonical_name AS body,
                   w.parent_entity_id, parent.canonical_name AS parent_name,
                   w.administrative_level, w.country_code, w.latitude, w.longitude,
                   w.elevation_m, w.timezone, w.attributes, w.source_ids,
                   w.valid_from, w.valid_to, w.verification,
                   CASE WHEN w.verification = 'DISPUTED' THEN 'DISPUTED'
                        WHEN w.verification = 'INFERRED' THEN 'INFERENCE'
                        ELSE 'EVIDENCE_BACKED' END AS epistemic_status,
                   w.source_ref, w.created_at
            FROM world_entity_profiles w
            JOIN entities e ON e.id = w.entity_id
            LEFT JOIN entities parent ON parent.id = w.parent_entity_id
            WHERE ('world.geography' = $1 OR 'world.geography' LIKE $1 || '.%')
              AND w.visibility = ANY($2::text[])
              AND w.verification = ANY($3::text[])
              AND (
                  to_tsvector('simple', coalesce(e.canonical_name,'') || ' ' ||
                              coalesce(w.attributes::text,'') || ' ' ||
                              coalesce(w.entity_kind,''))
                  @@ plainto_tsquery('simple',$4)
                  OR e.canonical_name ILIKE $5
                  OR w.attributes::text ILIKE $5
              )
            ORDER BY w.created_at DESC LIMIT $6
            """,
            domain, allowed_visibility, list(eligible), query, pattern, limit,
        )
        interpretations = await conn.fetch(
            """
            SELECT i.id, 'INTERPRETATION' AS record_type, i.domain,
                   i.epistemic_status AS label, i.interpretation AS body,
                   i.learner_entity_id, i.concept_id, i.reasoning_summary,
                   i.evidence_claim_ids, i.confidence, i.uncertainty,
                   i.revision, i.supersedes_id, i.source_ref, i.created_at
            FROM knowledge_interpretations i
            WHERE (i.domain = $1 OR i.domain LIKE $1 || '.%')
              AND i.visibility = ANY($2::text[])
              AND i.epistemic_status <> 'UNKNOWN'
              AND (
                  to_tsvector('simple', coalesce(i.interpretation,'') || ' ' ||
                              coalesce(i.reasoning_summary,''))
                  @@ plainto_tsquery('simple',$3)
                  OR i.interpretation ILIKE $4
              )
            ORDER BY i.created_at DESC LIMIT $5
            """,
            domain, allowed_visibility, query, pattern, limit,
        )
        routes = await conn.fetch(
            """
            SELECT id, 'ACQUISITION_ROUTE' AS record_type, domain,
                   topic_pattern AS label, source_class, recommended_sources,
                   search_strategy, verification_rules, jurisdiction,
                   language_codes, priority, source_ref, created_at
            FROM knowledge_source_routes
            WHERE active = true
              AND visibility = ANY($2::text[])
              AND (domain = $1 OR domain LIKE $1 || '.%')
              AND (
                  topic_pattern ILIKE $3
                  OR domain ILIKE $3
                  OR source_class ILIKE $3
              )
            ORDER BY priority DESC, created_at DESC LIMIT $4
            """,
            domain, allowed_visibility, pattern, limit,
        )

    items = (
        [dict(row) for row in concepts]
        + [dict(row) for row in claims]
        + [dict(row) for row in sources]
        + [dict(row) for row in world_profiles]
        + [dict(row) for row in interpretations]
        + [dict(row) for row in routes]
    )
    items.sort(key=lambda item: item.get("created_at"), reverse=True)
    return {"items": items[:limit], "count": min(len(items), limit)}
