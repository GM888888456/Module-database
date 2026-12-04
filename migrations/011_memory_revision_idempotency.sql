-- Memory lifecycle foundations: stable revisions and safe retry semantics.
-- Existing records are preserved as revision 1; no backfill invents source data.
ALTER TABLE memory_items
    ADD COLUMN revision integer NOT NULL DEFAULT 1 CHECK (revision > 0),
    ADD COLUMN supersedes_id uuid REFERENCES memory_items(id),
    ADD COLUMN idempotency_key text,
    ADD COLUMN request_hash text;

CREATE UNIQUE INDEX uq_memory_owner_idempotency
    ON memory_items(owner_entity_id, idempotency_key)
    WHERE idempotency_key IS NOT NULL;

CREATE INDEX idx_memory_active_retrieval
    ON memory_items(owner_entity_id, domain, verification, importance DESC)
    WHERE deleted_at IS NULL;

CREATE INDEX idx_memory_supersedes
    ON memory_items(supersedes_id)
    WHERE supersedes_id IS NOT NULL;

ALTER TABLE memory_items
    ADD CONSTRAINT ck_memory_revision_root
    CHECK ((revision = 1 AND supersedes_id IS NULL) OR (revision > 1 AND supersedes_id IS NOT NULL));
