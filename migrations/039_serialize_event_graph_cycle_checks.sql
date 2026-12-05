-- Serialize cycle checks per autobiographical owner.
-- Without a transaction-scoped owner lock, concurrent opposite-edge inserts can
-- both validate against a graph snapshot that does not contain the other insert.

CREATE OR REPLACE FUNCTION validate_life_history_event_relation()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    from_owner uuid;
    to_owner uuid;
    creates_cycle boolean := false;
    original_from uuid;
    original_to uuid;
BEGIN
    PERFORM pg_advisory_xact_lock(hashtextextended(NEW.owner_entity_id::text, 0));

    SELECT owner_entity_id INTO from_owner
      FROM timeline_events WHERE id = NEW.from_event_id;
    SELECT owner_entity_id INTO to_owner
      FROM timeline_events WHERE id = NEW.to_event_id;

    IF from_owner IS DISTINCT FROM NEW.owner_entity_id
       OR to_owner IS DISTINCT FROM NEW.owner_entity_id THEN
        RAISE EXCEPTION 'temporal event relations must share owner';
    END IF;

    IF NEW.directionality = 'UNDIRECTED' AND NEW.from_event_id > NEW.to_event_id THEN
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

CREATE OR REPLACE FUNCTION prevent_life_history_event_causal_cycle()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    creates_cycle boolean;
    old_link_id uuid := NULL;
BEGIN
    PERFORM pg_advisory_xact_lock(hashtextextended(NEW.owner_entity_id::text, 0));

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

COMMENT ON FUNCTION validate_life_history_event_relation() IS
'Serializes per-owner temporal edge writes before checking precedence cycles.';
COMMENT ON FUNCTION prevent_life_history_event_causal_cycle() IS
'Serializes per-owner causal edge writes before checking causal cycles.';
