-- Extend the retrieval projection with entity and valid-time indexes.
BEGIN;
ALTER TABLE retrieval_documents
    ADD COLUMN entity_ids uuid[] NOT NULL DEFAULT '{}',
    ADD COLUMN valid_from timestamptz,
    ADD COLUMN valid_to timestamptz,
    ADD COLUMN confidence numeric(4,3),
    ADD COLUMN recorded_at timestamptz NOT NULL DEFAULT now(),
    ADD CONSTRAINT retrieval_valid_time_check
        CHECK (valid_to IS NULL OR valid_from IS NULL OR valid_to >= valid_from),
    ADD CONSTRAINT retrieval_confidence_check
        CHECK (confidence IS NULL OR confidence BETWEEN 0 AND 1);

CREATE INDEX idx_retrieval_entities ON retrieval_documents USING gin(entity_ids);
CREATE INDEX idx_retrieval_valid_time ON retrieval_documents(valid_from, valid_to);
COMMIT;
