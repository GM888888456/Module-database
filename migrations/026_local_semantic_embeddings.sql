-- Optional on-box semantic vectors for local knowledge retrieval.
-- A separate append-only table is intentional: source chunks remain immutable.
-- Requires the PostgreSQL pgvector extension package on the database host.
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE knowledge_chunk_embeddings (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    chunk_id uuid NOT NULL REFERENCES knowledge_document_chunks(id),
    domain text NOT NULL,
    visibility text NOT NULL
        CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    partition text NOT NULL
        CHECK (partition IN ('FOUNDATION','GROWTH')),
    model_id text NOT NULL,
    dimensions integer NOT NULL CHECK (dimensions = 512),
    embedding vector(512) NOT NULL,
    source_ref text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(chunk_id, model_id)
);

CREATE INDEX idx_knowledge_chunk_embeddings_scope
    ON knowledge_chunk_embeddings(domain, visibility, model_id);
CREATE INDEX idx_knowledge_chunk_embeddings_hnsw
    ON knowledge_chunk_embeddings
    USING hnsw (embedding vector_cosine_ops);

CREATE TRIGGER account_knowledge_storage_embeddings
BEFORE INSERT OR UPDATE OR DELETE ON knowledge_chunk_embeddings
FOR EACH ROW EXECUTE FUNCTION account_knowledge_storage();

CREATE TRIGGER immutable_knowledge_chunk_embeddings
BEFORE UPDATE OR DELETE ON knowledge_chunk_embeddings
FOR EACH ROW EXECUTE FUNCTION reject_knowledge_append_only_mutation();

CREATE TRIGGER protect_foundation_knowledge_chunk_embeddings
BEFORE INSERT OR UPDATE OR DELETE ON knowledge_chunk_embeddings
FOR EACH ROW EXECUTE FUNCTION protect_world_knowledge_foundation();

COMMENT ON TABLE knowledge_chunk_embeddings IS
    'Append-only 512d semantic vectors generated locally from immutable source chunks; no hosted embedding calls.';
