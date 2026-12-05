-- Persist witness perspective and source independence separately from the
-- informant. A person who tells the project is not automatically the person
-- who witnessed the original event.

ALTER TABLE life_history_memory_acquisitions
    ADD COLUMN informant_label text NOT NULL DEFAULT '',
    ADD COLUMN original_witness_entity_id uuid REFERENCES entities(id),
    ADD COLUMN original_witness_label text NOT NULL DEFAULT '',
    ADD COLUMN original_witness_status text NOT NULL DEFAULT 'UNKNOWN'
        CHECK (original_witness_status IN ('RESOLVED','UNRESOLVED','UNKNOWN','NOT_APPLICABLE')),
    ADD COLUMN subject_witness_role text NOT NULL DEFAULT 'UNKNOWN'
        CHECK (subject_witness_role IN (
            'PARTICIPANT','DIRECT_WITNESS','INDIRECTLY_INFORMED','NOT_INVOLVED','UNKNOWN'
        )),
    ADD COLUMN source_independence text NOT NULL DEFAULT 'UNKNOWN'
        CHECK (source_independence IN (
            'INDEPENDENT_ORIGIN','PARTIALLY_DEPENDENT','DERIVED_FROM_SAME_SOURCE',
            'SAME_WITNESS_REPEAT','UNKNOWN'
        )),
    ADD COLUMN source_lineage_note text NOT NULL DEFAULT '',
    ADD CONSTRAINT life_history_original_witness_resolution_check
        CHECK (
            (original_witness_status = 'RESOLVED'
                AND original_witness_entity_id IS NOT NULL)
            OR (original_witness_status = 'UNRESOLVED'
                AND original_witness_entity_id IS NULL
                AND btrim(original_witness_label) <> '')
            OR (original_witness_status IN ('UNKNOWN','NOT_APPLICABLE')
                AND original_witness_entity_id IS NULL
                AND btrim(original_witness_label) = '')
        );

CREATE FUNCTION validate_life_history_original_witness_identity()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    witness_entity_type text;
BEGIN
    IF NEW.original_witness_entity_id IS NOT NULL THEN
        SELECT entity_type INTO witness_entity_type
          FROM entities
         WHERE id = NEW.original_witness_entity_id
           AND deleted_at IS NULL;

        IF witness_entity_type IS DISTINCT FROM 'PERSON' THEN
            RAISE EXCEPTION
                'original witness must reference an active PERSON entity';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER validate_life_history_original_witness_identity
BEFORE INSERT OR UPDATE ON life_history_memory_acquisitions
FOR EACH ROW EXECUTE FUNCTION validate_life_history_original_witness_identity();

CREATE INDEX idx_life_history_acquisitions_original_witness
    ON life_history_memory_acquisitions(owner_entity_id, original_witness_entity_id)
    WHERE original_witness_entity_id IS NOT NULL;

CREATE INDEX idx_life_history_acquisitions_source_independence
    ON life_history_memory_acquisitions(owner_entity_id, source_independence);

COMMENT ON COLUMN life_history_memory_acquisitions.informant_entity_id IS
'Resolved information provider; it is not assumed to be the original event witness.';

COMMENT ON COLUMN life_history_memory_acquisitions.original_witness_entity_id IS
'Resolved person who witnessed the original event, distinct from the informant; nullable when unresolved.';

COMMENT ON COLUMN life_history_memory_acquisitions.subject_witness_role IS
'Shen Xinmo role in the original event: participant, direct witness, indirectly informed, not involved, or unknown.';

COMMENT ON COLUMN life_history_memory_acquisitions.source_independence IS
'Independence assessment for this source acquisition; unknown is preserved rather than guessed.';
