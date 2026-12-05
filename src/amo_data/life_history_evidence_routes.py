import json
from datetime import date, datetime
from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator

from amo_data.auth import Principal, require_scope
from amo_data.db import database
from amo_data.permissions import require_domain_scope


router = APIRouter(prefix="/v1/life-history/evidence", tags=["life-history-evidence"])

SOURCE_KINDS = Literal[
    "PERSON", "WEBSITE", "WEB_PAGE", "BOOK", "PAPER", "NEWS", "OFFICIAL_RECORD",
    "PHOTO", "VIDEO", "AUDIO", "CHAT", "EMAIL", "SOCIAL_POST", "DATABASE",
    "DIRECT_OBSERVATION", "PERSONAL_EXPERIENCE", "OTHER", "UNKNOWN",
    "SUBJECT_RECOLLECTION", "FAMILY_ORAL_ACCOUNT", "FRIEND_ORAL_ACCOUNT",
    "OTHER_PERSON_ACCOUNT", "LETTER_OR_DIARY", "SCHOOL_OR_OFFICIAL_DOCUMENT",
    "PUBLIC_RECORD", "BOOK_OR_PUBLICATION", "THIRD_PARTY_MESSAGE",
    "PROJECT_EXISTING_RECORD", "INFERENCE_NOTE",
]
ACQUISITION_CHANNELS = Literal[
    "PERSONAL_EXPERIENCE", "DIRECT_OBSERVATION", "TOLD_BY_PERSON", "WITNESSED_BY_OTHER",
    "WEB_SEARCH", "READING", "NEWS_MEDIA", "OFFICIAL_DOCUMENT", "PHOTO_VIDEO_AUDIO",
    "CHAT_MESSAGE", "SOCIAL_MEDIA", "DATABASE_LOOKUP", "LLM_INFERENCE",
    "CROSS_SOURCE_SYNTHESIS", "UNKNOWN", "SELF_RECOLLECTION", "FRIEND_TOLD",
    "FAMILY_TOLD", "OTHER_PERSON_TOLD", "PHOTO_VIDEO_REVIEW", "AUDIO_REVIEW",
    "DOCUMENT_REVIEW", "PUBLIC_RECORD", "THIRD_PARTY_MESSAGE",
    "USER_SUPPLIED_ACCOUNT", "INFERENCE",
]
VERIFICATION = Literal[
    "PROPOSED", "UNCONFIRMED", "OBSERVED", "INFERRED", "DISPUTED", "UNKNOWN",
    "CONFIRMED_BY_USER", "CONFIRMED_BY_ADMIN", "SUPERSEDED", "REJECTED",
]


class LifeHistoryEvidenceIntakeRequest(BaseModel):
    owner_entity_id: UUID
    event_id: UUID | None = None
    fact_id: UUID | None = None
    source_ref: str = Field(min_length=1, max_length=1000)
    source_kind: SOURCE_KINDS
    source_entity_id: UUID | None = None
    display_name: str = Field(min_length=1, max_length=500)
    canonical_uri: str | None = Field(default=None, max_length=2000)
    publisher: str = Field(default="", max_length=300)
    author_label: str = Field(default="", max_length=300)
    source_date: date | None = None
    accessed_at: datetime | None = None
    captured_at: datetime | None = None
    content_hash: str | None = Field(default=None, max_length=200)
    excerpt_or_summary: str = Field(default="", max_length=10000)
    source_metadata: dict[str, Any] = Field(default_factory=dict)
    reliability_band: Literal["HIGH", "MEDIUM", "LOW", "UNKNOWN", "CONTESTED"] = "UNKNOWN"
    source_verification: VERIFICATION = "UNCONFIRMED"
    acquisition_channel: ACQUISITION_CHANNELS
    perspective: Literal[
        "FIRST_PERSON", "SECOND_HAND", "THIRD_PARTY_REPORT", "PUBLIC_INFORMATION",
        "DOCUMENTARY", "INFERRED", "MIXED", "UNKNOWN",
    ]
    learned_at: datetime | None = None
    learned_at_precision: Literal["DATETIME", "DAY", "MONTH", "YEAR", "RANGE", "UNKNOWN"] = "UNKNOWN"
    informant_entity_id: UUID | None = None
    informant_role: str = Field(default="", max_length=300)
    original_event_time_known: bool = False
    acquisition_note: str = Field(default="", max_length=5000)
    source_excerpt: str = Field(default="", max_length=10000)
    source_location: str = Field(default="", max_length=1000)
    source_refs: list[str] = Field(default_factory=list, max_length=30)
    acquisition_verification: VERIFICATION = "UNCONFIRMED"
    confidence: float | None = Field(default=None, ge=0, le=1)
    knowledge_holder: Literal["SUBJECT", "PROJECT", "INFORMANT", "UNKNOWN"]
    acquisition_context: Literal[
        "SUBJECT_LEARNING", "PROJECT_INGESTION", "INFORMANT_REPORT", "OTHER", "UNKNOWN",
    ]
    knowledge_holder_note: str = Field(default="", max_length=2000)
    support_role: Literal["SUPPORTS", "CONTRADICTS", "CONTEXT", "DERIVED_FROM", "CORROBORATES"] = "SUPPORTS"
    claim_scope: str = Field(default="", max_length=1000)
    link_notes: str = Field(default="", max_length=2000)

    @model_validator(mode="after")
    def validate_evidence_chain(self):
        if (self.event_id is None) == (self.fact_id is None):
            raise ValueError("exactly_one_event_id_or_fact_id_required")
        for value in (self.accessed_at, self.captured_at, self.learned_at):
            if value is not None and value.utcoffset() is None:
                raise ValueError("evidence timestamps must include timezone offsets")
        allowed_pairs = {
            ("SUBJECT", "SUBJECT_LEARNING"),
            ("PROJECT", "PROJECT_INGESTION"),
            ("INFORMANT", "INFORMANT_REPORT"),
            ("UNKNOWN", "UNKNOWN"),
        }
        if (self.knowledge_holder, self.acquisition_context) not in allowed_pairs:
            raise ValueError("knowledge_holder_acquisition_context_mismatch")
        if self.acquisition_channel == "TOLD_BY_PERSON" and self.informant_entity_id is None:
            raise ValueError("legacy_told_by_person_requires_informant_entity")
        if self.acquisition_channel not in {
            "TOLD_BY_PERSON", "FAMILY_TOLD", "FRIEND_TOLD", "OTHER_PERSON_TOLD"
        } and self.informant_entity_id is not None:
            raise ValueError("informant_entity_only_valid_for_person_told_channels")
        if self.acquisition_channel == "USER_SUPPLIED_ACCOUNT" and (
            self.knowledge_holder != "PROJECT" or self.acquisition_context != "PROJECT_INGESTION"
            or self.perspective != "SECOND_HAND"
        ):
            raise ValueError("user_supplied_account_must_be_project_second_hand_ingestion")
        if self.knowledge_holder == "INFORMANT" and self.informant_entity_id is None:
            raise ValueError("informant_knowledge_requires_informant_entity")
        if self.knowledge_holder == "SUBJECT" and self.perspective not in {"FIRST_PERSON", "DOCUMENTARY", "UNKNOWN"}:
            raise ValueError("subject_knowledge_requires_first_person_or_documentary_perspective")
        if self.learned_at_precision in {"DATETIME", "DAY", "MONTH", "YEAR"} and self.learned_at is None:
            raise ValueError("known_learning_precision_requires_learned_at")
        if self.learned_at is not None and self.learned_at_precision == "UNKNOWN":
            raise ValueError("unknown_learning_precision_cannot_have_learned_at")
        if self.source_entity_id == self.owner_entity_id:
            raise ValueError("source_entity_must_differ_from_owner")
        if self.source_refs and self.source_ref not in self.source_refs:
            raise ValueError("source_refs_must_include_primary_source_ref")
        return self


@router.post("/intake")
async def intake_life_history_evidence(
    request: LifeHistoryEvidenceIntakeRequest,
    principal: Annotated[Principal, Depends(require_scope("data:write:timeline"))],
) -> dict[str, str]:
    """Append one source/acquisition pair and link it to exactly one event or fact."""
    require_domain_scope(principal, "write", "life_history")
    if "CONFIRMED_BY_USER" in {request.source_verification, request.acquisition_verification}:
        if not {
            "data:verify:domain:life_history", "data:confirm:user"
        }.issubset(principal.scopes) and "admin:*" not in principal.scopes:
            raise HTTPException(status_code=403, detail="life_history_confirmation_scope_required")
    if "CONFIRMED_BY_ADMIN" in {request.source_verification, request.acquisition_verification}:
        if "admin:*" not in principal.scopes:
            raise HTTPException(status_code=403, detail="admin_confirmation_scope_required")

    source_id = uuid4()
    acquisition_id = uuid4()
    request_id = str(uuid4())
    source_created = False
    acquisition_created = False
    link_created = False
    source_refs = list(dict.fromkeys(request.source_refs or [request.source_ref]))
    source_metadata = dict(request.source_metadata)
    source_metadata.setdefault("intake_api", "life_history_evidence_v1")

    async with database.connection() as conn:
        async with conn.transaction():
            # Serialize retries for this owner/source key; never silently overwrite a source.
            await conn.execute(
                "SELECT pg_advisory_xact_lock(hashtext($1), hashtext($2))",
                str(request.owner_entity_id), request.source_ref,
            )
            owner_exists = await conn.fetchval(
                "SELECT EXISTS(SELECT 1 FROM entities WHERE id=$1 AND deleted_at IS NULL)",
                request.owner_entity_id,
            )
            if not owner_exists:
                raise HTTPException(status_code=404, detail="owner_entity_not_found")
            if request.source_entity_id or request.informant_entity_id:
                ids = [x for x in (request.source_entity_id, request.informant_entity_id) if x]
                count = await conn.fetchval(
                    "SELECT count(*) FROM entities WHERE id=ANY($1::uuid[]) AND deleted_at IS NULL",
                    ids,
                )
                if count != len(set(ids)):
                    raise HTTPException(status_code=404, detail="source_or_informant_entity_not_found")

            if request.event_id:
                linked = await conn.fetchval(
                    "SELECT EXISTS(SELECT 1 FROM timeline_events WHERE id=$1 AND owner_entity_id=$2)",
                    request.event_id, request.owner_entity_id,
                )
                if not linked:
                    raise HTTPException(status_code=404, detail="life_history_event_not_found")
            else:
                linked = await conn.fetchval(
                    "SELECT EXISTS(SELECT 1 FROM facts WHERE id=$1 AND subject_id=$2)",
                    request.fact_id, request.owner_entity_id,
                )
                if not linked:
                    raise HTTPException(status_code=404, detail="life_history_fact_not_found")

            existing_source = await conn.fetchrow(
                """
                SELECT id,source_kind,source_entity_id,display_name,canonical_uri,publisher,
                       author_label,source_date,accessed_at,captured_at,content_hash,
                       excerpt_or_summary,source_metadata,reliability_band,verification,source_ref
                FROM life_history_knowledge_sources
                WHERE owner_entity_id=$1 AND source_ref=$2
                """,
                request.owner_entity_id, request.source_ref,
            )
            expected_source = {
                "source_kind": request.source_kind,
                "source_entity_id": request.source_entity_id,
                "display_name": request.display_name,
                "canonical_uri": request.canonical_uri,
                "publisher": request.publisher,
                "author_label": request.author_label,
                "source_date": request.source_date,
                "accessed_at": request.accessed_at,
                "captured_at": request.captured_at,
                "content_hash": request.content_hash,
                "excerpt_or_summary": request.excerpt_or_summary,
                "source_metadata": source_metadata,
                "reliability_band": request.reliability_band,
                "verification": request.source_verification,
                "source_ref": request.source_ref,
            }
            if existing_source:
                stored_metadata = existing_source["source_metadata"]
                if isinstance(stored_metadata, str):
                    stored_metadata = json.loads(stored_metadata)
                if any(
                    (stored_metadata if key == "source_metadata" else existing_source[key]) != value
                    for key, value in expected_source.items()
                ):
                    raise HTTPException(status_code=409, detail="source_ref_payload_mismatch")
                source_id = existing_source["id"]
            else:
                await conn.execute(
                    """
                    INSERT INTO life_history_knowledge_sources(
                        id,owner_entity_id,source_kind,source_entity_id,display_name,canonical_uri,
                        publisher,author_label,source_date,accessed_at,captured_at,content_hash,
                        excerpt_or_summary,source_metadata,reliability_band,verification,source_ref,
                        partition,visibility,mutability
                    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14::jsonb,$15,$16,$17,
                              'GROWTH','PRIVATE','APPEND_ONLY')
                    """,
                    source_id, request.owner_entity_id, request.source_kind, request.source_entity_id,
                    request.display_name, request.canonical_uri, request.publisher, request.author_label,
                    request.source_date, request.accessed_at, request.captured_at, request.content_hash,
                    request.excerpt_or_summary, json.dumps(source_metadata, ensure_ascii=False),
                    request.reliability_band, request.source_verification, request.source_ref,
                )
                source_created = True

            existing_acquisition = await conn.fetchrow(
                """
                SELECT id,learned_at,learned_at_precision,informant_entity_id,informant_role,
                       original_event_time_known,acquisition_note,source_excerpt,source_location,
                       source_refs,verification,confidence,perspective,knowledge_holder,
                       acquisition_context,knowledge_holder_note
                FROM life_history_memory_acquisitions
                WHERE owner_entity_id=$1 AND source_id=$2 AND acquisition_channel=$3
                  AND source_refs=$4::text[] AND acquisition_note=$5
                  AND perspective=$6 AND knowledge_holder=$7 AND acquisition_context=$8
                  AND informant_entity_id IS NOT DISTINCT FROM $9
                  AND learned_at IS NOT DISTINCT FROM $10
                  AND learned_at_precision=$11
                  AND source_excerpt=$12 AND source_location=$13
                """,
                request.owner_entity_id, source_id, request.acquisition_channel,
                source_refs, request.acquisition_note, request.perspective,
                request.knowledge_holder, request.acquisition_context,
                request.informant_entity_id, request.learned_at,
                request.learned_at_precision, request.source_excerpt, request.source_location,
            )
            expected_acquisition = {
                "learned_at": request.learned_at,
                "learned_at_precision": request.learned_at_precision,
                "informant_entity_id": request.informant_entity_id,
                "informant_role": request.informant_role,
                "original_event_time_known": request.original_event_time_known,
                "acquisition_note": request.acquisition_note,
                "source_excerpt": request.source_excerpt,
                "source_location": request.source_location,
                "source_refs": source_refs,
                "verification": request.acquisition_verification,
                "confidence": request.confidence,
                "perspective": request.perspective,
                "knowledge_holder": request.knowledge_holder,
                "acquisition_context": request.acquisition_context,
                "knowledge_holder_note": request.knowledge_holder_note,
            }
            if existing_acquisition:
                if any(
                    (list(existing_acquisition[key]) if key == "source_refs" else existing_acquisition[key]) != value
                    for key, value in expected_acquisition.items()
                ):
                    raise HTTPException(status_code=409, detail="acquisition_payload_mismatch")
                acquisition_id = existing_acquisition["id"]
            else:
                await conn.execute(
                    """
                    INSERT INTO life_history_memory_acquisitions(
                        id,owner_entity_id,source_id,acquisition_channel,perspective,learned_at,
                        learned_at_precision,informant_entity_id,informant_role,original_event_time_known,
                        acquisition_note,source_excerpt,source_location,source_refs,verification,
                        confidence,partition,visibility,mutability,knowledge_holder,
                        acquisition_context,knowledge_holder_note
                    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,
                              'GROWTH','PRIVATE','APPEND_ONLY',$17,$18,$19)
                    """,
                    acquisition_id, request.owner_entity_id, source_id, request.acquisition_channel,
                    request.perspective, request.learned_at, request.learned_at_precision,
                    request.informant_entity_id, request.informant_role, request.original_event_time_known,
                    request.acquisition_note, request.source_excerpt, request.source_location,
                    source_refs, request.acquisition_verification, request.confidence,
                    request.knowledge_holder, request.acquisition_context, request.knowledge_holder_note,
                )
                acquisition_created = True

            if request.event_id:
                link_row = await conn.fetchrow(
                    """
                    INSERT INTO life_history_event_source_links(
                        owner_entity_id,event_id,acquisition_id,support_role,claim_scope,notes,
                        partition,visibility,mutability
                    ) VALUES ($1,$2,$3,$4,$5,$6,'GROWTH','PRIVATE','APPEND_ONLY')
                    ON CONFLICT(event_id,acquisition_id,support_role) DO NOTHING
                    RETURNING id
                    """,
                    request.owner_entity_id, request.event_id, acquisition_id,
                    request.support_role, request.claim_scope, request.link_notes,
                )
                link_created = link_row is not None
            else:
                link_row = await conn.fetchrow(
                    """
                    INSERT INTO life_history_fact_source_links(
                        owner_entity_id,fact_id,acquisition_id,support_role,claim_scope,notes,
                        partition,visibility,mutability
                    ) VALUES ($1,$2,$3,$4,$5,$6,'GROWTH','PRIVATE','APPEND_ONLY')
                    ON CONFLICT(fact_id,acquisition_id,support_role) DO NOTHING
                    RETURNING id
                    """,
                    request.owner_entity_id, request.fact_id, acquisition_id,
                    request.support_role, request.claim_scope, request.link_notes,
                )
                link_created = link_row is not None

            if source_created or acquisition_created or link_created:
                await conn.execute(
                    """
                    INSERT INTO audit_events(principal_id,action,resource_type,resource_id,outcome,request_id,metadata)
                VALUES ($1,'CREATE','LIFE_HISTORY_EVIDENCE',$2,'ALLOW',$3,$4::jsonb)
                """,
                principal.id, str(acquisition_id), request_id,
                json.dumps({
                    "source_id": str(source_id), "event_id": str(request.event_id) if request.event_id else None,
                    "fact_id": str(request.fact_id) if request.fact_id else None,
                    "acquisition_channel": request.acquisition_channel,
                    "knowledge_holder": request.knowledge_holder,
                    "acquisition_context": request.acquisition_context,
                }),
            )

    return {
        "source_id": str(source_id),
        "acquisition_id": str(acquisition_id),
        "event_id": str(request.event_id) if request.event_id else "",
        "fact_id": str(request.fact_id) if request.fact_id else "",
        "status": "created" if source_created or acquisition_created or link_created else "reused",
    }
