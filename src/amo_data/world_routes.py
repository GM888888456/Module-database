import json
from datetime import date
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from amo_data.auth import Principal, require_scope
from amo_data.db import database
from amo_data.permissions import check_write_labels, require_domain_scope


router = APIRouter(prefix="/v1", tags=["world-model-and-learning"])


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
    async with database.connection() as conn:
        rows = await conn.fetch(
            """
            SELECT id, domain, topic_pattern, source_class, recommended_sources,
                   search_strategy, verification_rules, jurisdiction,
                   language_codes, priority
            FROM knowledge_source_routes
            WHERE active = true
              AND (domain = $1 OR $1 LIKE domain || '.%')
            ORDER BY priority DESC, topic_pattern
            LIMIT 100
            """,
            domain,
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
            if request.evidence_claim_ids:
                count = await conn.fetchval(
                    "SELECT count(*) FROM knowledge_claims WHERE id = ANY($1::uuid[])",
                    request.evidence_claim_ids,
                )
                if count != len(set(request.evidence_claim_ids)):
                    raise HTTPException(status_code=422, detail="interpretation_evidence_claim_missing")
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
            if request.source_ids:
                count = await conn.fetchval(
                    "SELECT count(*) FROM knowledge_source_registry WHERE id = ANY($1::uuid[])",
                    request.source_ids,
                )
                if count != len(set(request.source_ids)):
                    raise HTTPException(status_code=422, detail="learning_source_missing")
            if request.extracted_claim_ids:
                count = await conn.fetchval(
                    "SELECT count(*) FROM knowledge_claims WHERE id = ANY($1::uuid[])",
                    request.extracted_claim_ids,
                )
                if count != len(set(request.extracted_claim_ids)):
                    raise HTTPException(status_code=422, detail="learning_claim_missing")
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
