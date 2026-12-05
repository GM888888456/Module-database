-- Validate event participants as people, without confusing a participant's
-- entity identity with the owner of the autobiographical event.
CREATE OR REPLACE FUNCTION validate_life_history_event_link_owners()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    event_owner uuid;
    participant_type text;
    other_event_owner uuid;
BEGIN
    IF TG_TABLE_NAME = 'life_history_event_people' THEN
        SELECT owner_entity_id INTO event_owner
        FROM timeline_events WHERE id = NEW.event_id;

        SELECT entity_type INTO participant_type
        FROM entities
        WHERE id = NEW.person_entity_id AND deleted_at IS NULL;

        IF event_owner IS DISTINCT FROM NEW.owner_entity_id THEN
            RAISE EXCEPTION 'event participant link must use the event owner';
        END IF;
        IF participant_type IS DISTINCT FROM 'PERSON' THEN
            RAISE EXCEPTION 'event participant must reference an active PERSON entity';
        END IF;
        IF NEW.role = 'SUBJECT' AND NEW.person_entity_id <> NEW.owner_entity_id THEN
            RAISE EXCEPTION 'SUBJECT role must reference the event owner entity';
        END IF;
    ELSE
        SELECT owner_entity_id INTO event_owner
        FROM timeline_events WHERE id = NEW.cause_event_id;
        SELECT owner_entity_id INTO other_event_owner
        FROM timeline_events WHERE id = NEW.effect_event_id;

        IF event_owner IS DISTINCT FROM NEW.owner_entity_id
           OR other_event_owner IS DISTINCT FROM NEW.owner_entity_id THEN
            RAISE EXCEPTION 'life history event causality links must share owner';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

COMMENT ON FUNCTION validate_life_history_event_link_owners() IS
'Event owner is the autobiographical subject; participant entities are independent people. SUBJECT must resolve to the owner, while other roles may reference any active PERSON entity.';
