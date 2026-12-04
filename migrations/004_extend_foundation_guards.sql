-- Extend protected foundation enforcement to all cognitive and retrieval projections.
CREATE TRIGGER protect_foundation_memories
BEFORE INSERT OR UPDATE OR DELETE ON memory_items
FOR EACH ROW EXECUTE FUNCTION reject_foundation_mutation();

CREATE TRIGGER protect_foundation_personality
BEFORE INSERT OR UPDATE OR DELETE ON personality_traits
FOR EACH ROW EXECUTE FUNCTION reject_foundation_mutation();

CREATE TRIGGER protect_foundation_style_examples
BEFORE INSERT OR UPDATE OR DELETE ON style_examples
FOR EACH ROW EXECUTE FUNCTION reject_foundation_mutation();

CREATE TRIGGER protect_foundation_retrieval_documents
BEFORE INSERT OR UPDATE OR DELETE ON retrieval_documents
FOR EACH ROW EXECUTE FUNCTION reject_foundation_mutation();

CREATE FUNCTION protect_foundation_event_participants() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    target_event_id uuid;
    target_partition text;
BEGIN
    target_event_id := CASE WHEN TG_OP = 'DELETE' THEN OLD.event_id ELSE NEW.event_id END;
    SELECT partition INTO target_partition
    FROM timeline_events
    WHERE id = target_event_id;

    IF target_partition = 'FOUNDATION'
       AND NOT pg_has_role(current_user, 'amo_data_bootstrap', 'member') THEN
        RAISE EXCEPTION 'runtime role cannot mutate participants of foundation events';
    END IF;

    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER protect_foundation_event_participants
BEFORE INSERT OR UPDATE OR DELETE ON timeline_event_participants
FOR EACH ROW EXECUTE FUNCTION protect_foundation_event_participants();
