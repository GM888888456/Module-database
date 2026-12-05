-- Make causal-cycle validation safe for both INSERT and UPDATE triggers.
-- OLD is not assigned during INSERT, so never dereference it in the INSERT branch.
CREATE OR REPLACE FUNCTION prevent_life_history_event_causal_cycle()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    creates_cycle boolean;
    old_link_id uuid := NULL;
BEGIN
    IF TG_OP = 'UPDATE' THEN
        old_link_id := OLD.id;
    END IF;

    IF NEW.relation_type NOT IN (
        'DIRECT_CAUSE','CONTRIBUTING_CAUSE','TRIGGERED','ENABLES',
        'PREVENTS','LEADS_TO','RESULTS_IN','PRECEDES'
    ) THEN
        RETURN NEW;
    END IF;

    WITH RECURSIVE reachable(event_id) AS (
        SELECT NEW.effect_event_id
        UNION
        SELECT c.effect_event_id
        FROM life_history_event_causality c
        JOIN reachable r ON c.cause_event_id = r.event_id
        WHERE c.owner_entity_id = NEW.owner_entity_id
          AND c.relation_type IN (
              'DIRECT_CAUSE','CONTRIBUTING_CAUSE','TRIGGERED','ENABLES',
              'PREVENTS','LEADS_TO','RESULTS_IN','PRECEDES'
          )
          AND (old_link_id IS NULL OR c.id <> old_link_id)
    )
    SELECT EXISTS(
        SELECT 1 FROM reachable WHERE event_id = NEW.cause_event_id
    ) INTO creates_cycle;

    IF creates_cycle THEN
        RAISE EXCEPTION 'causal or temporal event graph cannot contain a directed cycle';
    END IF;
    RETURN NEW;
END;
$$;
