-- Append-only verification events allow confirmation without rewriting source records.
CREATE TABLE record_verification_events (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    source_type text NOT NULL,
    source_id uuid NOT NULL,
    previous_status text NOT NULL,
    new_status text NOT NULL CHECK (new_status IN (
        'CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN','DISPUTED','REJECTED'
    )),
    actor_id uuid NOT NULL REFERENCES principals(id),
    reason text NOT NULL DEFAULT '',
    source_ref text,
    occurred_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX idx_verification_events_latest
    ON record_verification_events(source_type, source_id, occurred_at DESC);

CREATE FUNCTION guard_verification_event_insert() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    target_partition text;
BEGIN
    SELECT partition INTO target_partition
    FROM retrieval_documents
    WHERE source_type = NEW.source_type AND source_id = NEW.source_id;

    IF target_partition IS NULL THEN
        RAISE EXCEPTION 'verification target does not exist in retrieval index';
    END IF;
    IF target_partition = 'FOUNDATION'
       AND NOT pg_has_role(current_user, 'amo_data_bootstrap', 'member') THEN
        RAISE EXCEPTION 'runtime role cannot verify foundation records';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER guard_verification_event_insert
BEFORE INSERT ON record_verification_events
FOR EACH ROW EXECUTE FUNCTION guard_verification_event_insert();

CREATE FUNCTION guard_verification_event_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT pg_has_role(current_user, 'amo_data_bootstrap', 'member') THEN
        RAISE EXCEPTION 'verification events are append-only';
    END IF;
    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER protect_verification_event_mutation
BEFORE UPDATE OR DELETE ON record_verification_events
FOR EACH ROW EXECUTE FUNCTION guard_verification_event_immutable();
