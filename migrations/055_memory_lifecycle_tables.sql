-- 055: Memory lifecycle tables — G1 dedicated consolidation store + L5 self memory.
-- Purely additive and idempotent: CREATE TABLE / CREATE INDEX ... IF NOT EXISTS only.
-- Depends only on 001 objects (entities, principals). Never touches production rows.
CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- G1: dedicated store for derived long-term memories (§2.3 consolidation).
-- A summary keeps the full SourcePointer chain twice: as a jsonb snapshot
-- (source_pointers) for cheap serialization, and as normalized rows in
-- memory_consolidation_sources for relational back-tracing. Consolidation
-- only ever INSERTs here; original episodic rows stay append-only (§6) and
-- summaries are soft-deleted (deleted_at), so pointers outlive retention.
CREATE TABLE IF NOT EXISTS memory_consolidated_summaries (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_entity_id uuid REFERENCES entities(id),
    target text NOT NULL CHECK (target IN (
        'USER_LONG_TERM_MEMORY','PROJECT_STATE_SNAPSHOT','DECISION_LOG',
        'TIMELINE','TOPIC_DOCUMENT','EXPERIENCE_MANUAL'
    )),
    domain text,
    title text NOT NULL CHECK (length(btrim(title)) > 0),
    summary text NOT NULL DEFAULT '',
    body text NOT NULL,
    visibility text NOT NULL DEFAULT 'PRIVATE'
        CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    partition text NOT NULL DEFAULT 'GROWTH'
        CHECK (partition IN ('FOUNDATION','GROWTH')),
    verification text NOT NULL
        CHECK (verification IN (
            'CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN','OBSERVED','PROPOSED',
            'UNCONFIRMED','INFERRED','DISPUTED','SUPERSEDED','REJECTED'
        )),
    confidence numeric(4,3) CHECK (confidence BETWEEN 0 AND 1),
    event_start timestamptz,
    event_end timestamptz,
    conflict_group text,
    supersedes uuid[] NOT NULL DEFAULT '{}',
    fingerprint text NOT NULL UNIQUE,
    source_pointers jsonb NOT NULL DEFAULT '[]',
    fragment_count integer NOT NULL DEFAULT 0 CHECK (fragment_count >= 0),
    generated_at timestamptz NOT NULL DEFAULT now(),
    created_by uuid REFERENCES principals(id),
    deleted_at timestamptz,
    CHECK (event_end IS NULL OR event_start IS NULL OR event_end >= event_start)
);
CREATE INDEX IF NOT EXISTS idx_consolidated_summaries_target
    ON memory_consolidated_summaries(target, generated_at DESC);
CREATE INDEX IF NOT EXISTS idx_consolidated_summaries_owner
    ON memory_consolidated_summaries(owner_entity_id, generated_at DESC);

-- Normalized SourcePointer chain: one row per original fragment, in recorded
-- order (ordinal). Polymorphic across the two episodic tables, so there is no
-- single foreign key; the CHECK allow-list mirrors
-- memory_lifecycle.TRACEABLE_SOURCE_TABLES and application code validates it.
-- No ON DELETE CASCADE: a summary with sources cannot be hard-deleted while
-- its pointers exist, which keeps §6 "agents may not delete raw evidence"
-- enforceable at the storage layer.
CREATE TABLE IF NOT EXISTS memory_consolidation_sources (
    summary_id uuid NOT NULL
        REFERENCES memory_consolidated_summaries(id),
    ordinal integer NOT NULL CHECK (ordinal >= 0),
    source_table text NOT NULL
        CHECK (source_table IN ('memory_items','timeline_events')),
    source_id uuid NOT NULL,
    source_label text,
    source_recorded_at timestamptz,
    PRIMARY KEY (summary_id, ordinal)
);
CREATE INDEX IF NOT EXISTS idx_consolidation_sources_original
    ON memory_consolidation_sources(source_table, source_id);

-- L5 Self Memory: Amo's own capability / tool / limitation / version /
-- runbook knowledge (ACTIVE_MEMORY_ARCHITECTURE.md §4). Updates are
-- supersede-only: a new row points at supersedes_id and the old row is
-- retired via status, never hard-deleted by background workers (§6).
CREATE TABLE IF NOT EXISTS self_knowledge_entries (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    entry_type text NOT NULL CHECK (entry_type IN (
        'CAPABILITY','TOOL','LIMITATION','VERSION','RUNBOOK','CONSTRAINT'
    )),
    subject_key text NOT NULL CHECK (length(btrim(subject_key)) > 0),
    title text NOT NULL CHECK (length(btrim(title)) > 0),
    body text NOT NULL,
    status text NOT NULL DEFAULT 'ACTIVE'
        CHECK (status IN ('ACTIVE','DEPRECATED','RETIRED')),
    version_semantic text,
    valid_from timestamptz,
    valid_until timestamptz,
    supersedes_id uuid REFERENCES self_knowledge_entries(id),
    source_type text NOT NULL DEFAULT 'SYSTEM',
    source_ref text,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    created_by uuid REFERENCES principals(id),
    updated_at timestamptz NOT NULL DEFAULT now(),
    deleted_at timestamptz,
    CHECK (valid_until IS NULL OR valid_from IS NULL OR valid_until >= valid_from),
    CHECK (id <> supersedes_id)
);
CREATE INDEX IF NOT EXISTS idx_self_knowledge_subject
    ON self_knowledge_entries(entry_type, subject_key, status);
CREATE INDEX IF NOT EXISTS idx_self_knowledge_active
    ON self_knowledge_entries(status) WHERE deleted_at IS NULL;

COMMENT ON TABLE memory_consolidated_summaries IS
    'G1: derived long-term memory summaries (§2.3). Source pointers preserved; originals never deleted (§6).';
COMMENT ON TABLE memory_consolidation_sources IS
    'Normalized SourcePointer chain for consolidation summaries; back-trace ("从摘要回溯原文") support.';
COMMENT ON TABLE self_knowledge_entries IS
    'L5 Self Memory: Amo capability/tool/limitation/version/runbook knowledge; supersede-only updates.';