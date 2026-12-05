from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from amo_data.auth import Principal, require_scope
from amo_data.db import database
from amo_data.local_semantic import (
    LocalSemanticUnavailable,
    get_local_semantic_encoder,
)
from amo_data.permissions import require_domain_scope, resolve_read_visibility


router = APIRouter(prefix="/v1/knowledge", tags=["local-semantic-retrieval"])


def _vector_literal(values: list[float]) -> str:
    # Numeric values come from the local encoder, never from user-provided SQL.
    return "[" + ",".join(format(value, ".8g") for value in values) + "]"


def _encoder():
    try:
        return get_local_semantic_encoder()
    except LocalSemanticUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/local-semantic-index")
async def index_local_chunks(
    principal: Annotated[Principal, Depends(require_scope("data:write:knowledge"))],
    domain: str = Query(min_length=1, max_length=100),
    batch_size: int = Query(default=32, ge=1, le=128),
) -> dict:
    """Index a batch of existing chunks using only the preinstalled local model."""
    require_domain_scope(principal, "write", domain)
    encoder = _encoder()
    async with database.connection() as conn:
        chunks = await conn.fetch(
            """
            SELECT c.id, c.content, c.visibility, c.partition, c.source_ref
            FROM knowledge_document_chunks c
            WHERE (c.domain = $1 OR c.domain LIKE $1 || '.%')
              AND NOT EXISTS (
                  SELECT 1 FROM knowledge_chunk_embeddings e
                  WHERE e.chunk_id = c.id AND e.model_id = $2
              )
            ORDER BY c.created_at, c.id
            LIMIT $3
            """,
            domain, encoder.model_id, batch_size,
        )
    if not chunks:
        return {
            "indexed": 0, "remaining_in_batch": False,
            "model": encoder.model_id, "llm_calls": 0, "remote_fetches": 0,
        }
    try:
        vectors = await __import__("asyncio").to_thread(
            encoder.encode, [row["content"] for row in chunks]
        )
    except LocalSemanticUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    async with database.connection() as conn:
        async with conn.transaction():
            await conn.executemany(
                """
                INSERT INTO knowledge_chunk_embeddings(
                    chunk_id, domain, visibility, partition, model_id,
                    dimensions, embedding, source_ref
                ) VALUES ($1,$2,$3,$4,$5,512,$6::vector,$7)
                ON CONFLICT (chunk_id, model_id) DO NOTHING
                """,
                [
                    (
                        row["id"], domain, row["visibility"], row["partition"],
                        encoder.model_id, _vector_literal(vector), row["source_ref"],
                    )
                    for row, vector in zip(chunks, vectors, strict=True)
                ],
            )
    return {
        "indexed": len(chunks),
        "model": encoder.model_id,
        "dimensions": 512,
        "llm_calls": 0,
        "remote_fetches": 0,
    }


@router.get("/local-semantic-search")
async def search_local_semantics(
    principal: Annotated[Principal, Depends(require_scope("data:read"))],
    q: str = Query(min_length=1, max_length=1000),
    domain: str = Query(min_length=1, max_length=100),
    limit: int = Query(default=8, ge=1, le=30),
) -> dict:
    """Nearest-neighbour search over vectors created on this server."""
    query = q.strip()
    if not query:
        raise HTTPException(status_code=422, detail="query_required")
    require_domain_scope(principal, "read", domain)
    allowed_visibility = resolve_read_visibility(principal, scope_type="PRIVATE")
    encoder = _encoder()
    try:
        vector = (await __import__("asyncio").to_thread(encoder.encode, [query]))[0]
    except LocalSemanticUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    async with database.connection() as conn:
        rows = await conn.fetch(
            """
            SELECT c.id AS chunk_id, d.id AS document_id, c.source_id,
                   d.title, d.file_name, s.reliability,
                   s.verification AS source_verification,
                   c.domain, c.chunk_index, c.section_title,
                   c.page_start, c.page_end, c.character_start, c.character_end,
                   c.content, c.source_ref,
                   1 - (e.embedding <=> $3::vector) AS semantic_score,
                   e.model_id
            FROM knowledge_chunk_embeddings e
            JOIN knowledge_document_chunks c ON c.id = e.chunk_id
            JOIN knowledge_documents d ON d.id = c.document_id
            JOIN knowledge_source_registry s ON s.id = c.source_id
            WHERE (e.domain = $1 OR e.domain LIKE $1 || '.%')
              AND e.visibility = ANY($2::text[])
              AND c.visibility = ANY($2::text[])
              AND d.visibility = ANY($2::text[])
              AND e.model_id = $4
            ORDER BY e.embedding <=> $3::vector
            LIMIT $5
            """,
            domain, allowed_visibility, _vector_literal(vector), encoder.model_id, limit,
        )
    return {
        "items": [dict(row) for row in rows],
        "count": len(rows),
        "retrieval": "LOCAL_SENTENCE_TRANSFORMERS_PGVECTOR_COSINE",
        "model": encoder.model_id,
        "dimensions": 512,
        "llm_calls": 0,
        "remote_fetches": 0,
    }
