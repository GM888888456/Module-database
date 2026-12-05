-- Persist the stable canonical FACT-* identity separately from retrieval
-- projections. Event facts resolve to timeline_events; context-only facts resolve
-- to structured facts rows. The complete canonical payload remains auditable.

CREATE TABLE life_history_canonical_fact_registry (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_entity_id uuid NOT NULL REFERENCES entities(id),
    canonical_fact_ref text NOT NULL CHECK (length(btrim(canonical_fact_ref)) > 0),
    source_event_ref text,
    timeline_event_id uuid REFERENCES timeline_events(id),
    fact_id uuid REFERENCES facts(id),
    fact_payload jsonb NOT NULL,
    source_refs text[] NOT NULL DEFAULT '{}',
    verification text NOT NULL DEFAULT 'UNKNOWN'
        CHECK (verification IN (
            'CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN','OBSERVED','PROPOSED',
            'UNCONFIRMED','INFERRED','DISPUTED','SUPERSEDED','REJECTED','UNKNOWN'
        )),
    knowledge_holder text NOT NULL DEFAULT 'UNKNOWN'
        CHECK (knowledge_holder IN ('SUBJECT','PROJECT','INFORMANT','UNKNOWN')),
    acquisition_context text NOT NULL DEFAULT 'UNKNOWN'
        CHECK (acquisition_context IN (
            'SUBJECT_LEARNING','PROJECT_INGESTION','INFORMANT_REPORT','OTHER','UNKNOWN'
        )),
    partition text NOT NULL DEFAULT 'GROWTH' CHECK (partition IN ('FOUNDATION','GROWTH')),
    visibility text NOT NULL DEFAULT 'PRIVATE'
        CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    mutability text NOT NULL DEFAULT 'APPEND_ONLY'
        CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(owner_entity_id, canonical_fact_ref),
    CHECK ((timeline_event_id IS NOT NULL)::integer + (fact_id IS NOT NULL)::integer = 1),
    CHECK (
        (knowledge_holder='SUBJECT' AND acquisition_context='SUBJECT_LEARNING')
        OR (knowledge_holder='PROJECT' AND acquisition_context='PROJECT_INGESTION')
        OR (knowledge_holder='INFORMANT' AND acquisition_context='INFORMANT_REPORT')
        OR (knowledge_holder='UNKNOWN' AND acquisition_context='UNKNOWN')
    )
);

CREATE INDEX idx_life_history_canonical_fact_event
    ON life_history_canonical_fact_registry(owner_entity_id, timeline_event_id)
    WHERE timeline_event_id IS NOT NULL;
CREATE INDEX idx_life_history_canonical_fact_structured_fact
    ON life_history_canonical_fact_registry(owner_entity_id, fact_id)
    WHERE fact_id IS NOT NULL;

CREATE FUNCTION validate_life_history_canonical_fact_owner()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE event_owner uuid; fact_owner uuid;
BEGIN
    IF NEW.timeline_event_id IS NOT NULL THEN
        SELECT owner_entity_id INTO event_owner
          FROM timeline_events WHERE id=NEW.timeline_event_id;
        IF event_owner IS DISTINCT FROM NEW.owner_entity_id THEN
            RAISE EXCEPTION 'canonical fact timeline event owner mismatch';
        END IF;
    END IF;
    IF NEW.fact_id IS NOT NULL THEN
        SELECT subject_id INTO fact_owner FROM facts WHERE id=NEW.fact_id;
        IF fact_owner IS DISTINCT FROM NEW.owner_entity_id THEN
            RAISE EXCEPTION 'canonical fact structured fact owner mismatch';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER validate_life_history_canonical_fact_owner
BEFORE INSERT OR UPDATE ON life_history_canonical_fact_registry
FOR EACH ROW EXECUTE FUNCTION validate_life_history_canonical_fact_owner();

CREATE FUNCTION reject_life_history_canonical_fact_registry_mutation()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'canonical fact registry is append-only; create a reviewed successor';
END;
$$;

CREATE TRIGGER protect_life_history_canonical_fact_registry_mutation
BEFORE UPDATE OR DELETE ON life_history_canonical_fact_registry
FOR EACH ROW EXECUTE FUNCTION reject_life_history_canonical_fact_registry_mutation();

CREATE TRIGGER account_knowledge_storage_life_history_canonical_fact_registry
BEFORE INSERT OR UPDATE OR DELETE ON life_history_canonical_fact_registry
FOR EACH ROW EXECUTE FUNCTION account_knowledge_storage();

CREATE TRIGGER protect_foundation_life_history_canonical_fact_registry
BEFORE UPDATE OR DELETE ON life_history_canonical_fact_registry
FOR EACH ROW EXECUTE FUNCTION reject_foundation_mutation();

COMMENT ON TABLE life_history_canonical_fact_registry IS
'Stable FACT-* identity map: event facts point to canonical timeline events; context-only facts point to structured facts rows. Retrieval documents are projections, not the identity authority.';
