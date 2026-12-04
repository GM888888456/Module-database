-- Allow initial participant edges for an append-only event, but forbid later edits.
CREATE OR REPLACE FUNCTION assert_timeline_event_mutable(
    target_event_id uuid,
    allow_append boolean DEFAULT false
) RETURNS void LANGUAGE plpgsql AS $$
DECLARE
    target_partition text;
    target_mutability text;
    is_bootstrap boolean;
BEGIN
    SELECT partition, mutability
      INTO target_partition, target_mutability
      FROM timeline_events
     WHERE id = target_event_id;

    IF target_partition IS NULL THEN
        RAISE EXCEPTION 'timeline event does not exist';
    END IF;

    is_bootstrap := pg_has_role(current_user, 'amo_data_bootstrap', 'member');

    IF target_partition = 'FOUNDATION' AND NOT is_bootstrap THEN
        RAISE EXCEPTION 'runtime role cannot mutate participants of foundation events';
    END IF;
    IF target_mutability IN ('IMMUTABLE','APPEND_ONLY') AND NOT allow_append THEN
        RAISE EXCEPTION 'parent timeline event is append-only';
    END IF;
    IF target_mutability = 'ADMIN_ONLY' AND NOT is_bootstrap THEN
        RAISE EXCEPTION 'parent timeline event requires admin capability';
    END IF;
END;
$$;

CREATE OR REPLACE FUNCTION protect_foundation_event_participants() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP IN ('UPDATE','DELETE') THEN
        PERFORM assert_timeline_event_mutable(OLD.event_id, false);
    END IF;
    IF TG_OP = 'INSERT' THEN
        PERFORM assert_timeline_event_mutable(NEW.event_id, true);
    ELSIF TG_OP = 'UPDATE' THEN
        PERFORM assert_timeline_event_mutable(NEW.event_id, false);
    END IF;

    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END;
$$;

DROP FUNCTION assert_timeline_event_mutable(uuid);
