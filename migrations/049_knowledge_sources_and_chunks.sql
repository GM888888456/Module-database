-- Mainline DB merge: port of akc/48h-unification 012_knowledge_sources.sql.
--
-- The akc branch created two brand-new tables, knowledge_sources and
-- knowledge_chunks. The world-model mainline already owns the same concepts
-- under different names:
--
--   akc knowledge_sources  -> knowledge_source_registry (metadata)
--                             + knowledge_documents (original bytes, checksum, file)
--   akc knowledge_chunks   -> knowledge_document_chunks (content, locators, FTS/trigram)
--
-- To avoid two parallel stores of the same knowledge (and two truth sources for
-- the 300 MB / 700 MB storage budget) this migration does NOT create duplicate
-- tables. It adds the akc-specific provenance/retrieval fields that the
-- mainline tables were missing, so akc consumers can read one canonical store.
--
-- Runtime foundation protection and append-only/enforcement triggers already
-- exist on the mainline tables (019 protect_world_knowledge_foundation; 024
-- immutable + account_knowledge_storage), so the akc copies of those triggers
-- are intentionally not duplicated here.
--
-- Every statement below is idempotent (ADD COLUMN IF NOT EXISTS).

-- Product/freshness retrieval surface carried by akc on retrieval_documents.
ALTER TABLE retrieval_documents
    ADD COLUMN IF NOT EXISTS source_date timestamptz,
    ADD COLUMN IF NOT EXISTS freshness text NOT NULL DEFAULT 'NEEDS_REVIEW'
        CHECK (freshness IN ('CURRENT','NEEDS_REVIEW','NEEDS_VERIFICATION','STALE','RETIRED')),
    ADD COLUMN IF NOT EXISTS reality_mode text NOT NULL DEFAULT 'USER_ASSERTED'
        CHECK (reality_mode IN (
            'REAL_WORLD_SOURCE','FICTIONAL_CANON','FICTIONAL_PROPOSAL',
            'USER_ASSERTED','TOOL_OBSERVED'
        )),
    ADD COLUMN IF NOT EXISTS product_key text,
    ADD COLUMN IF NOT EXISTS tags text[] NOT NULL DEFAULT '{}';

CREATE INDEX IF NOT EXISTS idx_retrieval_product_freshness
    ON retrieval_documents(product_key, freshness, updated_at DESC);

-- akc knowledge_sources.metadata -> knowledge_source_registry: only the
-- provenance fields missing from the mainline registry are added. source_key is
-- mapped onto the existing source_ref, source_kind onto source_type,
-- original_filename onto knowledge_documents.file_name, published source_date
-- onto published_at, and content/content_sha256 live on knowledge_documents.
ALTER TABLE knowledge_source_registry
    ADD COLUMN IF NOT EXISTS reality_mode text NOT NULL DEFAULT 'USER_ASSERTED'
        CHECK (reality_mode IN (
            'REAL_WORLD_SOURCE','FICTIONAL_CANON','FICTIONAL_PROPOSAL',
            'USER_ASSERTED','TOOL_OBSERVED'
        )),
    ADD COLUMN IF NOT EXISTS freshness text NOT NULL DEFAULT 'NEEDS_REVIEW'
        CHECK (freshness IN ('CURRENT','NEEDS_REVIEW','NEEDS_VERIFICATION','STALE','RETIRED'));

-- akc knowledge_chunks.heading/title -> section_title; body -> content;
-- tags/reality_mode/freshness/product_key are net-new provenance fields.
ALTER TABLE knowledge_document_chunks
    ADD COLUMN IF NOT EXISTS reality_mode text NOT NULL DEFAULT 'USER_ASSERTED'
        CHECK (reality_mode IN (
            'REAL_WORLD_SOURCE','FICTIONAL_CANON','FICTIONAL_PROPOSAL',
            'USER_ASSERTED','TOOL_OBSERVED'
        )),
    ADD COLUMN IF NOT EXISTS freshness text NOT NULL DEFAULT 'NEEDS_REVIEW'
        CHECK (freshness IN ('CURRENT','NEEDS_REVIEW','NEEDS_VERIFICATION','STALE','RETIRED')),
    ADD COLUMN IF NOT EXISTS product_key text,
    ADD COLUMN IF NOT EXISTS tags text[] NOT NULL DEFAULT '{}';

COMMENT ON COLUMN retrieval_documents.reality_mode IS
'Mainline merge of akc reality provenance: REAL_WORLD_SOURCE vs FICTIONAL_CANON/proposal, tool-observed or user-asserted.';
COMMENT ON COLUMN knowledge_source_registry.reality_mode IS
'Mainline merge mapping akc knowledge_sources.reality_mode; FOUNDATION protection and append-only semantics stay on this table.';
COMMENT ON COLUMN knowledge_document_chunks.reality_mode IS
'Mainline merge mapping akc knowledge_chunks.reality_mode. knowledge_document_chunks is the single chunk store.';
COMMENT ON TABLE knowledge_source_registry IS
'Canonical knowledge source records (mainline name for akc knowledge_sources metadata).';
COMMENT ON TABLE knowledge_document_chunks IS
'Canonical chunked retrieval projections (mainline name for akc knowledge_chunks).';
