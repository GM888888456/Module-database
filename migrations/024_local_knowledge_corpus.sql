-- Fully local, source-backed document corpus. No external search or model calls are
-- performed by these tables or their retrieval indexes.
CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE TABLE knowledge_documents (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    source_id uuid NOT NULL UNIQUE REFERENCES knowledge_source_registry(id),
    domain text NOT NULL,
    title text NOT NULL,
    file_name text NOT NULL,
    media_type text NOT NULL,
    file_extension text NOT NULL,
    content_sha256 char(64) NOT NULL,
    original_bytes bytea NOT NULL,
    original_size_bytes bigint NOT NULL CHECK (original_size_bytes >= 0),
    extracted_characters bigint NOT NULL CHECK (extracted_characters >= 0),
    parser_name text NOT NULL,
    parser_version text NOT NULL,
    language_code text,
    jurisdiction text,
    edition text,
    published_at date,
    visibility text NOT NULL DEFAULT 'PRIVATE'
        CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    partition text NOT NULL DEFAULT 'GROWTH'
        CHECK (partition IN ('FOUNDATION','GROWTH')),
    source_ref text NOT NULL,
    imported_by uuid REFERENCES principals(id),
    imported_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(domain, content_sha256, visibility)
);
CREATE INDEX idx_knowledge_documents_domain ON knowledge_documents(domain, imported_at DESC);
CREATE INDEX idx_knowledge_documents_checksum ON knowledge_documents(content_sha256);

CREATE TABLE knowledge_document_chunks (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id uuid NOT NULL REFERENCES knowledge_documents(id),
    source_id uuid NOT NULL REFERENCES knowledge_source_registry(id),
    domain text NOT NULL,
    chunk_index integer NOT NULL CHECK (chunk_index >= 0),
    section_title text,
    page_start integer CHECK (page_start IS NULL OR page_start > 0),
    page_end integer CHECK (page_end IS NULL OR page_end >= page_start),
    character_start bigint NOT NULL CHECK (character_start >= 0),
    character_end bigint NOT NULL CHECK (character_end >= character_start),
    content text NOT NULL CHECK (length(content) > 0),
    search_text text NOT NULL,
    search_vector tsvector GENERATED ALWAYS AS (to_tsvector('simple', search_text)) STORED,
    visibility text NOT NULL DEFAULT 'PRIVATE'
        CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    partition text NOT NULL DEFAULT 'GROWTH'
        CHECK (partition IN ('FOUNDATION','GROWTH')),
    source_ref text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(document_id, chunk_index)
);
CREATE INDEX idx_knowledge_chunks_domain ON knowledge_document_chunks(domain, document_id);
CREATE INDEX idx_knowledge_chunks_fts ON knowledge_document_chunks USING gin(search_vector);
CREATE INDEX idx_knowledge_chunks_trgm ON knowledge_document_chunks USING gin(content gin_trgm_ops);
CREATE INDEX idx_knowledge_chunks_source ON knowledge_document_chunks(source_id);

DO $$
DECLARE table_name text;
BEGIN
    FOREACH table_name IN ARRAY ARRAY['knowledge_documents','knowledge_document_chunks'] LOOP
        EXECUTE format(
            'CREATE TRIGGER account_knowledge_storage_%I
             BEFORE INSERT OR UPDATE OR DELETE ON %I
             FOR EACH ROW EXECUTE FUNCTION account_knowledge_storage()',
            table_name, table_name
        );
        EXECUTE format(
            'CREATE TRIGGER immutable_%I
             BEFORE UPDATE OR DELETE ON %I
             FOR EACH ROW EXECUTE FUNCTION reject_knowledge_append_only_mutation()',
            table_name, table_name
        );
        EXECUTE format(
            'CREATE TRIGGER protect_foundation_%I
             BEFORE INSERT OR UPDATE OR DELETE ON %I
             FOR EACH ROW EXECUTE FUNCTION protect_world_knowledge_foundation()',
            table_name, table_name
        );
    END LOOP;
END;
$$;

COMMENT ON TABLE knowledge_documents IS
    'Original source files imported into the self-hosted local knowledge corpus; no per-query cloud fetch.';
COMMENT ON TABLE knowledge_document_chunks IS
    'Deterministic local text chunks with page/section locators and PostgreSQL full-text/trigram indexes.';
