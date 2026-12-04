-- Canonical source records and chunked retrieval projections for product/company/world knowledge.
CREATE TABLE knowledge_sources (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    source_key text NOT NULL UNIQUE,
    title text NOT NULL,
    original_filename text NOT NULL,
    source_kind text NOT NULL,
    source_date timestamptz,
    reality_mode text NOT NULL CHECK (reality_mode IN (
        'REAL_WORLD_SOURCE','FICTIONAL_CANON','FICTIONAL_PROPOSAL',
        'USER_ASSERTED','TOOL_OBSERVED'
    )),
    verification text NOT NULL CHECK (verification IN (
        'CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN','OBSERVED','PROPOSED',
        'UNCONFIRMED','INFERRED','DISPUTED','SUPERSEDED','REJECTED'
    )),
    freshness text NOT NULL CHECK (freshness IN (
        'CURRENT','NEEDS_REVIEW','NEEDS_VERIFICATION','STALE','RETIRED'
    )),
    visibility text NOT NULL DEFAULT 'PUBLIC'
        CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    access_scope text NOT NULL DEFAULT 'GLOBAL',
    partition text NOT NULL CHECK (partition IN ('FOUNDATION','GROWTH')),
    mutability text NOT NULL DEFAULT 'APPEND_ONLY'
        CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
    content text NOT NULL,
    content_sha256 text NOT NULL,
    metadata jsonb NOT NULL DEFAULT '{}',
    source_ref text,
    created_by uuid REFERENCES principals(id),
    recorded_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX idx_knowledge_sources_date ON knowledge_sources(source_date DESC);
CREATE INDEX idx_knowledge_sources_freshness ON knowledge_sources(freshness, recorded_at DESC);

CREATE TABLE knowledge_chunks (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    source_id uuid NOT NULL REFERENCES knowledge_sources(id),
    chunk_index integer NOT NULL CHECK (chunk_index >= 0),
    heading text NOT NULL DEFAULT '',
    domain text NOT NULL,
    product_key text,
    title text NOT NULL DEFAULT '',
    body text NOT NULL,
    source_date timestamptz,
    reality_mode text NOT NULL CHECK (reality_mode IN (
        'REAL_WORLD_SOURCE','FICTIONAL_CANON','FICTIONAL_PROPOSAL',
        'USER_ASSERTED','TOOL_OBSERVED'
    )),
    verification text NOT NULL CHECK (verification IN (
        'CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN','OBSERVED','PROPOSED',
        'UNCONFIRMED','INFERRED','DISPUTED','SUPERSEDED','REJECTED'
    )),
    freshness text NOT NULL CHECK (freshness IN (
        'CURRENT','NEEDS_REVIEW','NEEDS_VERIFICATION','STALE','RETIRED'
    )),
    visibility text NOT NULL DEFAULT 'PUBLIC'
        CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    partition text NOT NULL CHECK (partition IN ('FOUNDATION','GROWTH')),
    mutability text NOT NULL DEFAULT 'APPEND_ONLY'
        CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
    tags text[] NOT NULL DEFAULT '{}',
    metadata jsonb NOT NULL DEFAULT '{}',
    created_by uuid REFERENCES principals(id),
    recorded_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(source_id, chunk_index)
);

CREATE INDEX idx_knowledge_chunks_source ON knowledge_chunks(source_id, chunk_index);
CREATE INDEX idx_knowledge_chunks_product ON knowledge_chunks(product_key, domain);
CREATE INDEX idx_knowledge_chunks_freshness ON knowledge_chunks(domain, freshness, verification);

ALTER TABLE retrieval_documents
    ADD COLUMN source_date timestamptz,
    ADD COLUMN freshness text NOT NULL DEFAULT 'NEEDS_REVIEW'
        CHECK (freshness IN ('CURRENT','NEEDS_REVIEW','NEEDS_VERIFICATION','STALE','RETIRED')),
    ADD COLUMN reality_mode text NOT NULL DEFAULT 'USER_ASSERTED'
        CHECK (reality_mode IN (
            'REAL_WORLD_SOURCE','FICTIONAL_CANON','FICTIONAL_PROPOSAL',
            'USER_ASSERTED','TOOL_OBSERVED'
        )),
    ADD COLUMN product_key text,
    ADD COLUMN tags text[] NOT NULL DEFAULT '{}';

CREATE INDEX idx_retrieval_product_freshness
    ON retrieval_documents(product_key, freshness, updated_at DESC);

CREATE TRIGGER protect_foundation_knowledge_sources
BEFORE INSERT OR UPDATE OR DELETE ON knowledge_sources
FOR EACH ROW EXECUTE FUNCTION reject_foundation_mutation();

CREATE TRIGGER protect_foundation_knowledge_chunks
BEFORE INSERT OR UPDATE OR DELETE ON knowledge_chunks
FOR EACH ROW EXECUTE FUNCTION reject_foundation_mutation();
