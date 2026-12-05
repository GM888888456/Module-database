-- Optional on-box semantic vectors for local knowledge retrieval.
-- Requires the PostgreSQL pgvector extension package on the database host.
CREATE EXTENSION IF NOT EXISTS vector;

ALTER TABLE knowledge_document_chunks
    ADD COLUMN semantic_embedding vector(512),
    ADD COLUMN semantic_model text,
    ADD COLUMN semantic_indexed_at timestamptz;

CREATE INDEX idx_knowledge_chunks_semantic_hnsw
    ON knowledge_document_chunks
    USING hnsw (semantic_embedding vector_cosine_ops)
    WHERE semantic_embedding IS NOT NULL;

COMMENT ON COLUMN knowledge_document_chunks.semantic_embedding IS
    '512-dimensional embedding produced only by the configured local sentence-transformers model.';
