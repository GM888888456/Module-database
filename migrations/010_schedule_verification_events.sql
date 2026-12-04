-- Allow append-only verification history for schedules, which are not retrieval documents.
CREATE OR REPLACE FUNCTION guard_verification_event_insert() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    target_partition text;
BEGIN
    IF NEW.source_type = 'SCHEDULE' THEN
        SELECT partition INTO target_partition
        FROM schedules
        WHERE id = NEW.source_id;
    ELSE
        SELECT partition INTO target_partition
        FROM retrieval_documents
        WHERE source_type = NEW.source_type AND source_id = NEW.source_id;
    END IF;

    IF target_partition IS NULL THEN
        RAISE EXCEPTION 'verification target does not exist';
    END IF;
    IF target_partition = 'FOUNDATION'
       AND NOT pg_has_role(current_user, 'amo_data_bootstrap', 'member') THEN
        RAISE EXCEPTION 'runtime role cannot verify foundation records';
    END IF;
    RETURN NEW;
END;
$$;
