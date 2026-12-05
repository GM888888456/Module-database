-- Separate event chronology/association from causal explanation.
-- Legacy non-causal relation rows are preserved in the dedicated relation table.

CREATE TABLE life_history_event_relations (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_entity_id uuid NOT NULL REFERENCES entities(id),
    from_event_id uuid NOT NULL REFERENCES timeline_events(id),
    to_event_id uuid NOT NULL REFERENCES timeline_events(id),
    relation_type text NOT NULL CHECK (relation_type IN (
        'BEFORE','AFTER','MEETS','PRECEDES','OVERLAPS','STARTS','STARTED_BY',
        'FINISHES','FINISHED_BY','DURING','CONTAINS','EQUALS','ALTERNATES_WITH',
        'REPEATS','INTERRUPTS','RESUMES','CONCURRENT_WITH','CO_OCCURS_WITH',
        'PART_OF','CONTEXT_FOR','CORRELATED_WITH','CORRELATES_WITH','CONTRADICTS','UNKNOWN'
    )),
    directionality text NOT NULL CHECK (directionality IN ('DIRECTED','UNDIRECTED','UNKNOWN')),
    source_refs text[] NOT NULL DEFAULT '{}',
    verification text NOT NULL DEFAULT 'UNKNOWN'
        CHECK (verification IN (
            'CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN','OBSERVED','PROPOSED',
            'UNCONFIRMED','INFERRED','DISPUTED','UNKNOWN'
        )),
    confidence numeric(4,3) CHECK (confidence IS NULL OR confidence BETWEEN 0 AND 1),
    partition text NOT NULL DEFAULT 'GROWTH'
        CHECK (partition IN ('FOUNDATION','GROWTH')),
    visibility text NOT NULL DEFAULT 'PRIVATE'
        CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    mutability text NOT NULL DEFAULT 'APPEND_ONLY'
        CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
    legacy_causality_id uuid UNIQUE,
    explanation text NOT NULL DEFAULT '',
    legacy_metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (from_event_id <> to_event_id),
    CHECK (
        (relation_type IN ('CO_OCCURS_WITH','CONCURRENT_WITH','OVERLAPS','EQUALS','CORRELATED_WITH','CORRELATES_WITH','CONTRADICTS')
            AND directionality = 'UNDIRECTED')
        OR (relation_type = 'UNKNOWN' AND directionality = 'UNKNOWN')
        OR
        (relation_type NOT IN ('CO_OCCURS_WITH','CONCURRENT_WITH','OVERLAPS','EQUALS','CORRELATED_WITH','CORRELATES_WITH','CONTRADICTS','UNKNOWN')
            AND directionality = 'DIRECTED')
    )
);

-- New edges are unique by semantic pair. Migrated legacy edges retain separate
-- rows so every original evidence record and legacy ID remains recoverable.
CREATE UNIQUE INDEX uq_life_history_event_relations_new_edge
    ON life_history_event_relations(owner_entity_id, from_event_id, to_event_id, relation_type)
    WHERE legacy_causality_id IS NULL;

-- Move legacy temporal/contextual/associative edges without losing their provenance.
INSERT INTO life_history_event_relations(
    owner_entity_id, from_event_id, to_event_id, relation_type,
    directionality, source_refs, verification, confidence, partition,
    visibility, mutability, legacy_causality_id, explanation, legacy_metadata, created_at
)
SELECT owner_entity_id,
       CASE WHEN relation_type IN (
           'CO_OCCURS_WITH','CONCURRENT_WITH','OVERLAPS','EQUALS','CORRELATED_WITH','CORRELATES_WITH','CONTRADICTS'
       ) THEN least(cause_event_id, effect_event_id) ELSE cause_event_id END,
       CASE WHEN relation_type IN (
           'CO_OCCURS_WITH','CONCURRENT_WITH','OVERLAPS','EQUALS','CORRELATED_WITH','CORRELATES_WITH','CONTRADICTS'
       ) THEN greatest(cause_event_id, effect_event_id) ELSE effect_event_id END,
       relation_type,
       CASE WHEN relation_type IN (
           'CO_OCCURS_WITH','CONCURRENT_WITH','OVERLAPS','EQUALS','CORRELATED_WITH','CORRELATES_WITH','CONTRADICTS'
       ) THEN 'UNDIRECTED' ELSE 'DIRECTED' END,
       source_refs, verification, confidence, partition, visibility,
       mutability, id, explanation,
       jsonb_build_object('legacy_causal_strength', causal_strength), created_at
FROM life_history_event_causality
WHERE relation_type NOT IN (
    'DIRECT_CAUSE','CONTRIBUTING_CAUSE','TRIGGERED','ENABLES',
    'PREVENTS','LEADS_TO','RESULTS_IN'
)
ON CONFLICT (legacy_causality_id) DO NOTHING;

DELETE FROM life_history_event_causality
WHERE relation_type NOT IN (
    'DIRECT_CAUSE','CONTRIBUTING_CAUSE','TRIGGERED','ENABLES',
    'PREVENTS','LEADS_TO','RESULTS_IN'
);

ALTER TABLE life_history_event_causality
    DROP CONSTRAINT IF EXISTS life_history_event_causality_relation_type_check;
ALTER TABLE life_history_event_causality
    ADD CONSTRAINT life_history_event_causality_relation_type_check
    CHECK (relation_type IN (
        'DIRECT_CAUSE','CONTRIBUTING_CAUSE','TRIGGERED','ENABLES',
        'PREVENTS','LEADS_TO','RESULTS_IN','CAUSES','CONTRIBUTES_TO',
        'TRIGGERS','MAINTAINS','MEDIATES'
    ));

CREATE FUNCTION validate_life_history_event_relation()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    from_owner uuid;
    to_owner uuid;
    creates_cycle boolean := false;
    original_from uuid;
    original_to uuid;
BEGIN
    SELECT owner_entity_id INTO from_owner
      FROM timeline_events WHERE id = NEW.from_event_id;
    SELECT owner_entity_id INTO to_owner
      FROM timeline_events WHERE id = NEW.to_event_id;

    IF from_owner IS DISTINCT FROM NEW.owner_entity_id
       OR to_owner IS DISTINCT FROM NEW.owner_entity_id THEN
        RAISE EXCEPTION 'temporal event relations must share owner';
    END IF;

    IF NEW.directionality = 'UNDIRECTED' AND NEW.from_event_id > NEW.to_event_id THEN
        -- Normalize undirected pairs so reverse duplicates cannot be stored.
        original_from := NEW.from_event_id;
        original_to := NEW.to_event_id;
        NEW.from_event_id := original_to;
        NEW.to_event_id := original_from;
    END IF;

    IF NEW.relation_type IN ('BEFORE','AFTER','MEETS','PRECEDES') THEN
        WITH RECURSIVE reachable(event_id) AS (
            SELECT CASE WHEN NEW.relation_type = 'AFTER' THEN NEW.from_event_id ELSE NEW.to_event_id END
            UNION
            SELECT CASE WHEN r.relation_type = 'AFTER' THEN r.from_event_id ELSE r.to_event_id END
              FROM life_history_event_relations r
              JOIN reachable x ON
                   (CASE WHEN r.relation_type = 'AFTER' THEN r.to_event_id ELSE r.from_event_id END) = x.event_id
             WHERE r.owner_entity_id = NEW.owner_entity_id
               AND r.relation_type IN ('BEFORE','AFTER','MEETS','PRECEDES')
               AND r.directionality = 'DIRECTED'
               AND (TG_OP <> 'UPDATE' OR r.id <> NEW.id)
        )
        SELECT EXISTS(
            SELECT 1 FROM reachable
             WHERE event_id = CASE WHEN NEW.relation_type = 'AFTER' THEN NEW.to_event_id ELSE NEW.from_event_id END
        ) INTO creates_cycle;

        IF creates_cycle THEN
            RAISE EXCEPTION 'temporal precedence graph cannot contain a directed cycle';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER validate_life_history_event_relation
BEFORE INSERT OR UPDATE ON life_history_event_relations
FOR EACH ROW EXECUTE FUNCTION validate_life_history_event_relation();

CREATE TRIGGER account_knowledge_storage_life_history_event_relations
BEFORE INSERT OR UPDATE OR DELETE ON life_history_event_relations
FOR EACH ROW EXECUTE FUNCTION account_knowledge_storage();

CREATE TRIGGER protect_foundation_life_history_event_relations
BEFORE UPDATE OR DELETE ON life_history_event_relations
FOR EACH ROW EXECUTE FUNCTION reject_foundation_mutation();

-- Causality is now restricted to explanatory/mechanistic edges only.
CREATE OR REPLACE FUNCTION prevent_life_history_event_causal_cycle()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    creates_cycle boolean;
    old_link_id uuid := NULL;
BEGIN
    IF TG_OP = 'UPDATE' THEN
        old_link_id := OLD.id;
    END IF;

    WITH RECURSIVE reachable(event_id) AS (
        SELECT NEW.effect_event_id
        UNION
        SELECT c.effect_event_id
          FROM life_history_event_causality c
          JOIN reachable r ON c.cause_event_id = r.event_id
         WHERE c.owner_entity_id = NEW.owner_entity_id
           AND (old_link_id IS NULL OR c.id <> old_link_id)
    )
    SELECT EXISTS(
        SELECT 1 FROM reachable WHERE event_id = NEW.cause_event_id
    ) INTO creates_cycle;

    IF creates_cycle THEN
        RAISE EXCEPTION 'causal event graph cannot contain a directed cycle';
    END IF;
    RETURN NEW;
END;
$$;

COMMENT ON TABLE life_history_event_causality IS
'Mechanistic/explanatory causal edges only; chronology and non-causal associations live in life_history_event_relations.';
COMMENT ON TABLE life_history_event_relations IS
'Allen interval relations and non-causal event associations; precedence is acyclic, undirected relations are explicitly symmetric, and association never implies causation.';

