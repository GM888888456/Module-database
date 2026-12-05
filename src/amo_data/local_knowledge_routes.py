from __future__ import annotations

import asyncio
import json
from pathlib import PurePath
from urllib.parse import quote
from uuid import UUID
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field

from amo_data.auth import Principal, require_scope
from amo_data.db import database
from amo_data.local_document_ingest import MAX_DOCUMENT_BYTES, chunk_document, extract_document, tokenize_local_text
from amo_data.permissions import check_write_labels, require_domain_scope, resolve_read_visibility


router = APIRouter(prefix="/v1/knowledge", tags=["local-knowledge-corpus"])



class LocalTermCreate(BaseModel):
    domain: str = Field(min_length=1, max_length=100)
    canonical_term: str = Field(min_length=1, max_length=200)
    alias_term: str = Field(min_length=1, max_length=200)
    language_code: str = Field(default="zh", min_length=2, max_length=20)
    weight: float = Field(default=1.0, gt=0, le=1)
    visibility: str = Field(default="PRIVATE", pattern="^(PRIVATE|RELATIONSHIP|GROUP|PUBLIC)$")
    source_ref: str = Field(min_length=1, max_length=500)


@router.post("/local-documents", status_code=201)
async def import_local_document(
    request: Request,
    principal: Annotated[Principal, Depends(require_scope("data:write:knowledge"))],
    domain: str = Query(min_length=1, max_length=100),
    title: str = Query(min_length=1, max_length=500),
    file_name: str = Query(min_length=1, max_length=255),
    visibility: str = Query(default="PRIVATE", pattern="^(PRIVATE|RELATIONSHIP|GROUP|PUBLIC)$"),
    language_code: str | None = Query(default=None, max_length=20),
    jurisdiction: str | None = Query(default=None, max_length=100),
    edition: str | None = Query(default=None, max_length=200),
) -> dict[str, Any]:
    """Import a file into this self-hosted database; no remote fetch or LLM is called."""
    require_domain_scope(principal, "write", domain)
    check_write_labels(principal, visibility, "UNCONFIRMED")
    safe_name = PurePath(file_name.replace("\\", "/")).name
    if not safe_name or safe_name in {".", ".."}:
        raise HTTPException(status_code=422, detail="invalid_file_name")
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            declared_length = int(content_length)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="invalid_content_length") from exc
        if declared_length < 0:
            raise HTTPException(status_code=400, detail="invalid_content_length")
        if declared_length > MAX_DOCUMENT_BYTES:
            raise HTTPException(status_code=413, detail="document_exceeds_25_mib_limit")
    raw_parts: list[bytes] = []
    total = 0
    async for part in request.stream():
        total += len(part)
        if total > MAX_DOCUMENT_BYTES:
            raise HTTPException(status_code=413, detail="document_exceeds_25_mib_limit")
        raw_parts.append(part)
    raw = b"".join(raw_parts)
    try:
        extracted = await asyncio.to_thread(extract_document, safe_name, raw)
        chunks = await asyncio.to_thread(chunk_document, extracted)
    except Exception as exc:
        if isinstance(exc, HTTPException):
            raise
        raise HTTPException(status_code=422, detail=f"document_parse_failed:{type(exc).__name__}") from exc
    if not chunks:
        raise HTTPException(status_code=422, detail="document_has_no_searchable_text")

    media_type = request.headers.get("content-type", "application/octet-stream").split(";", 1)[0]
    source_ref = f"local://sha256/{extracted.sha256}"
    async with database.connection() as conn:
        async with conn.transaction():
            await conn.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended($1, 0))",
                f"{domain}:{extracted.sha256}:{visibility}",
            )
            existing = await conn.fetchrow(
                """
                SELECT d.id, d.source_id, d.title, d.content_sha256,
                       d.original_size_bytes, d.extracted_characters,
                       (SELECT count(*) FROM knowledge_document_chunks c WHERE c.document_id = d.id) AS chunk_count
                FROM knowledge_documents d
                WHERE d.domain = $1 AND d.content_sha256 = $2
                  AND d.visibility = $3
                """,
                domain, extracted.sha256, visibility,
            )
            if existing:
                return {**dict(existing), "duplicate": True, "llm_calls": 0, "remote_fetches": 0}
            source = await conn.fetchrow(
                """
                INSERT INTO knowledge_source_registry(
                    domain, source_type, title, publisher, canonical_uri,
                    language_code, jurisdiction, reliability, applicability,
                    checksum, source_ref, verification, visibility, metadata,
                    idempotency_key, created_by
                ) VALUES (
                    $1,'OTHER',$2,'LOCAL_IMPORT',NULL,$3,$4,'UNKNOWN',
                    $5::jsonb,$6,$7,'UNCONFIRMED',$8,$9::jsonb,$10,$11
                )
                RETURNING id
                """,
                domain, title, language_code, jurisdiction,
                json.dumps({"edition": edition} if edition else {}),
                extracted.sha256, source_ref, visibility,
                json.dumps({
                    "file_name": safe_name,
                    "media_type": media_type,
                    "parser": extracted.parser_name,
                    "parser_version": extracted.parser_version,
                    "local_only": True,
                }),
                f"local-document:{domain}:{extracted.sha256}:{visibility}", principal.id,
            )
            document = await conn.fetchrow(
                """
                INSERT INTO knowledge_documents(
                    source_id, domain, title, file_name, media_type, file_extension,
                    content_sha256, original_bytes, original_size_bytes,
                    extracted_characters, parser_name, parser_version,
                    language_code, jurisdiction, edition, visibility,
                    source_ref, imported_by
                ) VALUES (
                    $1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18
                )
                RETURNING id, source_id, title, content_sha256,
                          original_size_bytes, extracted_characters, imported_at
                """,
                source["id"], domain, title, safe_name, media_type,
                PurePath(safe_name).suffix.lower(), extracted.sha256, raw,
                extracted.byte_size, sum(len(section.text) for section in extracted.sections),
                extracted.parser_name, extracted.parser_version,
                language_code, jurisdiction, edition, visibility, source_ref, principal.id,
            )
            await conn.executemany(
                """
                INSERT INTO knowledge_document_chunks(
                    document_id, source_id, domain, chunk_index, section_title,
                    page_start, page_end, character_start, character_end,
                    content, search_text, visibility, source_ref
                ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13)
                """,
                [
                    (
                        document["id"], source["id"], domain, chunk["chunk_index"],
                        chunk["section_title"], chunk["page_start"], chunk["page_end"],
                        chunk["character_start"], chunk["character_end"],
                        chunk["content"], chunk["search_text"], visibility, source_ref,
                    )
                    for chunk in chunks
                ],
            )
    return {
        **dict(document),
        "chunk_count": len(chunks),
        "parser": extracted.parser_name,
        "duplicate": False,
        "llm_calls": 0,
        "remote_fetches": 0,
    }


@router.get("/local-search")
async def search_local_documents(
    principal: Annotated[Principal, Depends(require_scope("data:read"))],
    q: str = Query(min_length=1, max_length=300),
    domain: str = Query(min_length=1, max_length=100),
    limit: int = Query(default=8, ge=1, le=30),
) -> dict[str, Any]:
    """Deterministic PostgreSQL FTS/trigram search over locally imported documents."""
    query = q.strip()
    if not query:
        raise HTTPException(status_code=422, detail="query_required")
    require_domain_scope(principal, "read", domain)
    allowed_visibility = resolve_read_visibility(principal, scope_type="PRIVATE")
    async with database.connection() as conn:
        query_terms = tokenize_local_text(query) or [query]
        alias_rows = await conn.fetch(
            """
            SELECT DISTINCT canonical_term, alias_term, weight
            FROM knowledge_local_terms
            WHERE (domain = $1 OR domain LIKE $1 || '.%')
              AND visibility = ANY($2::text[])
              AND (
                  lower(alias_term) = ANY($3::text[])
                  OR lower(canonical_term) = ANY($3::text[])
              )
            ORDER BY weight DESC
            LIMIT 24
            """,
            domain, allowed_visibility, [term.lower() for term in query_terms],
        )
        search_terms = list(dict.fromkeys(
            [query] + query_terms + [
                term
                for row in alias_rows
                for term in (row["canonical_term"], row["alias_term"])
            ]
        ))
        patterns = [f"%{term}%" for term in search_terms]
        fts_query = " ".join(query_terms)
        rows = await conn.fetch(
            """
            SELECT c.id AS chunk_id, d.id AS document_id, c.source_id,
                   d.title, d.file_name, d.media_type, d.content_sha256,
                   d.parser_name, d.parser_version, s.reliability,
                   s.verification AS source_verification,
                   c.domain, c.chunk_index, c.section_title,
                   c.page_start, c.page_end, c.character_start, c.character_end,
                   c.content, c.source_ref,
                   CASE WHEN c.search_vector @@ plainto_tsquery('simple',$3)
                        THEN ts_rank_cd(c.search_vector, plainto_tsquery('simple',$3))
                        ELSE 0 END
                   + similarity(c.content, $5)
                   + CASE WHEN c.content ILIKE ANY($4::text[]) THEN 0.25 ELSE 0 END
                   AS local_score
            FROM knowledge_document_chunks c
            JOIN knowledge_documents d ON d.id = c.document_id
            JOIN knowledge_source_registry s ON s.id = c.source_id
            WHERE (c.domain = $1 OR c.domain LIKE $1 || '.%')
              AND c.visibility = ANY($2::text[])
              AND d.visibility = ANY($2::text[])
              AND (c.content ILIKE ANY($4::text[])
                   OR c.search_vector @@ plainto_tsquery('simple',$3))
            ORDER BY local_score DESC, d.imported_at DESC, c.chunk_index
            LIMIT $6
            """,
            domain, allowed_visibility, fts_query, patterns, query, limit,
        )
    return {
        "items": [dict(row) for row in rows],
        "count": len(rows),
        "retrieval": "LOCAL_POSTGRES_FTS_TRIGRAM_JIEBA_LEXICON",
        "query_terms": query_terms,
        "expanded_terms": search_terms,
        "llm_calls": 0,
        "remote_fetches": 0,
    }


@router.get("/local-documents/{document_id}")
async def get_local_document_metadata(
    document_id: UUID,
    principal: Annotated[Principal, Depends(require_scope("data:read"))],
) -> dict[str, Any]:
    async with database.connection() as conn:
        row = await conn.fetchrow(
            """
            SELECT d.id, d.source_id, d.domain, d.title, d.file_name, d.media_type,
                   d.file_extension, d.content_sha256, d.original_size_bytes,
                   d.extracted_characters, d.parser_name, d.parser_version,
                   d.language_code, d.jurisdiction, d.edition, d.visibility,
                   d.imported_at,
                   (SELECT count(*) FROM knowledge_document_chunks c WHERE c.document_id=d.id) AS chunk_count
            FROM knowledge_documents d
            WHERE d.id = $1
              AND d.visibility = ANY($2::text[])
            """,
            document_id, resolve_read_visibility(principal, scope_type="PRIVATE"),
        )
    if row is None:
        raise HTTPException(status_code=404, detail="local_document_not_found")
    require_domain_scope(principal, "read", row["domain"])
    return dict(row)



@router.get("/local-documents/{document_id}/chunks")
async def list_local_document_chunks(
    document_id: UUID,
    principal: Annotated[Principal, Depends(require_scope("data:read"))],
    offset: int = Query(default=0, ge=0, le=1000000),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    """Read source chunks with their original page/section locators."""
    allowed_visibility = resolve_read_visibility(principal, scope_type="PRIVATE")
    async with database.connection() as conn:
        document = await conn.fetchrow(
            """
            SELECT id, domain, title, source_id, content_sha256, visibility
            FROM knowledge_documents
            WHERE id = $1 AND visibility = ANY($2::text[])
            """,
            document_id, allowed_visibility,
        )
        if document is None:
            raise HTTPException(status_code=404, detail="local_document_not_found")
        require_domain_scope(principal, "read", document["domain"])
        rows = await conn.fetch(
            """
            SELECT id, chunk_index, section_title, page_start, page_end,
                   character_start, character_end, content, source_ref
            FROM knowledge_document_chunks
            WHERE document_id = $1 AND visibility = ANY($2::text[])
            ORDER BY chunk_index
            OFFSET $3 LIMIT $4
            """,
            document_id, allowed_visibility, offset, limit,
        )
        total = await conn.fetchval(
            "SELECT count(*) FROM knowledge_document_chunks WHERE document_id=$1 AND visibility=ANY($2::text[])",
            document_id, allowed_visibility,
        )
    return {
        "document": dict(document),
        "items": [dict(row) for row in rows],
        "offset": offset,
        "limit": limit,
        "total": total,
        "llm_calls": 0,
        "remote_fetches": 0,
    }



@router.post("/local-terms", status_code=201)
async def create_local_term(
    request: LocalTermCreate,
    principal: Annotated[Principal, Depends(require_scope("data:write:knowledge"))],
) -> dict[str, Any]:
    """Add a sourced local synonym; no remote lookup or model call is performed."""
    require_domain_scope(principal, "write", request.domain)
    check_write_labels(principal, request.visibility, "UNCONFIRMED")
    if request.canonical_term.strip().casefold() == request.alias_term.strip().casefold():
        raise HTTPException(status_code=422, detail="canonical_and_alias_must_differ")
    async with database.connection() as conn:
        try:
            row = await conn.fetchrow(
                """
                INSERT INTO knowledge_local_terms(
                    domain, canonical_term, alias_term, language_code,
                    weight, visibility, partition, source_ref
                ) VALUES ($1,$2,$3,$4,$5,$6,'GROWTH',$7)
                RETURNING id, domain, canonical_term, alias_term,
                          language_code, weight, visibility, source_ref, created_at
                """,
                request.domain, request.canonical_term.strip(),
                request.alias_term.strip(), request.language_code,
                request.weight, request.visibility, request.source_ref,
            )
        except Exception as exc:
            if exc.__class__.__name__ == "UniqueViolationError":
                raise HTTPException(status_code=409, detail="local_term_already_exists") from exc
            raise
    return {**dict(row), "llm_calls": 0, "remote_fetches": 0}



@router.get("/local-documents/{document_id}/download")
async def download_local_document(
    document_id: UUID,
    principal: Annotated[Principal, Depends(require_scope("data:read"))],
) -> Response:
    """Return the exact locally stored original bytes with visibility enforcement."""
    async with database.connection() as conn:
        row = await conn.fetchrow(
            """
            SELECT original_bytes, media_type, file_name, domain
            FROM knowledge_documents
            WHERE id = $1 AND visibility = ANY($2::text[])
            """,
            document_id, resolve_read_visibility(principal, scope_type="PRIVATE"),
        )
    if row is None:
        raise HTTPException(status_code=404, detail="local_document_not_found")
    require_domain_scope(principal, "read", row["domain"])
    filename = quote(row["file_name"], safe="")
    return Response(
        content=bytes(row["original_bytes"]),
        media_type=row["media_type"],
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}"},
    )
