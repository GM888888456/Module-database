-- Strengthen provenance identity and knowledge-holder semantics.
-- Keep UNKNOWN permissive: missing identity/context must not be fabricated.

ALTER TABLE life_history_memory_acquisitions
    ADD CONSTRAINT life_history_acquisition_knowledge_scope_check
    CHECK (
        knowledge_holder = 'UNKNOWN'
        OR (knowledge_holder = 'SUBJECT' AND acquisition_context = 'SUBJECT_LEARNING')
        OR (knowledge_holder = 'PROJECT' AND acquisition_context = 'PROJECT_INGESTION')
        OR (knowledge_holder = 'INFORMANT' AND acquisition_context = 'INFORMANT_REPORT')
    );

CREATE OR REPLACE FUNCTION validate_life_history_source_identity()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    source_entity_type text;
    informant_entity_type text;
BEGIN
    IF TG_TABLE_NAME = 'life_history_knowledge_sources' THEN
        IF NEW.source_kind = 'PERSON' AND NEW.source_entity_id IS NULL THEN
            RAISE EXCEPTION 'PERSON knowledge source requires a resolved person entity';
        END IF;

        IF NEW.source_entity_id IS NOT NULL THEN
            SELECT entity_type INTO source_entity_type
              FROM entities
             WHERE id = NEW.source_entity_id
               AND deleted_at IS NULL;

            IF source_entity_type IS NULL THEN
                RAISE EXCEPTION 'knowledge source entity must reference an active entity';
            END IF;

            IF NEW.source_kind = 'PERSON' AND source_entity_type <> 'PERSON' THEN
                RAISE EXCEPTION 'PERSON knowledge source must reference a PERSON entity';
            END IF;
        END IF;
    ELSE
        IF NEW.acquisition_channel IN ('TOLD_BY_PERSON','WITNESSED_BY_OTHER')
           AND NEW.informant_entity_id IS NULL THEN
            RAISE EXCEPTION 'person-reported acquisition requires an informant identity';
        END IF;

        IF NEW.informant_entity_id IS NOT NULL THEN
            SELECT entity_type INTO informant_entity_type
              FROM entities
             WHERE id = NEW.informant_entity_id
               AND deleted_at IS NULL;

            IF informant_entity_type IS DISTINCT FROM 'PERSON' THEN
                RAISE EXCEPTION 'memory informant must reference an active PERSON entity';
            END IF;
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER validate_life_history_knowledge_source_identity
BEFORE INSERT OR UPDATE ON life_history_knowledge_sources
FOR EACH ROW EXECUTE FUNCTION validate_life_history_source_identity();

CREATE TRIGGER validate_life_history_acquisition_informant_identity
BEFORE INSERT OR UPDATE ON life_history_memory_acquisitions
FOR EACH ROW EXECUTE FUNCTION validate_life_history_source_identity();

COMMENT ON CONSTRAINT life_history_acquisition_knowledge_scope_check
ON life_history_memory_acquisitions IS
'Non-UNKNOWN knowledge holders must match the context in which the knowledge was acquired; project ingestion never implies subject learning.';
