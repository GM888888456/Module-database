-- Complete append-only memory revision lifecycle.
-- A revision is a new row; the previous row remains auditable and is excluded from retrieval.
ALTER TABLE record_verification_events
    DROP CONSTRAINT IF EXISTS record_verification_events_new_status_check;
ALTER TABLE record_verification_events
    ADD CONSTRAINT record_verification_events_new_status_check
    CHECK (new_status IN (
        'CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN','DISPUTED','REJECTED','SUPERSEDED'
    ));

CREATE UNIQUE INDEX uq_memory_single_successor
    ON memory_items(supersedes_id)
    WHERE supersedes_id IS NOT NULL;

CREATE INDEX idx_memory_revision_chain
    ON memory_items(owner_entity_id, idempotency_key, revision DESC)
    WHERE deleted_at IS NULL;
