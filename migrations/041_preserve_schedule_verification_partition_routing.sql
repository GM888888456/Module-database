-- Keep storage partition routing aligned with verification target routing.
-- SCHEDULE verification targets live in schedules, not retrieval_documents.

CREATE OR REPLACE FUNCTION sync_verification_event_partition()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE target_partition text;
BEGIN
    IF NEW.source_type = 'SCHEDULE' THEN
        SELECT partition INTO target_partition
          FROM schedules WHERE id = NEW.source_id;
    ELSE
        SELECT partition INTO target_partition
          FROM retrieval_documents
         WHERE source_type = NEW.source_type AND source_id = NEW.source_id;
    END IF;

    IF target_partition IS NULL THEN
        RAISE EXCEPTION 'verification target does not exist';
    END IF;
    NEW.partition := target_partition;
    RETURN NEW;
END;
$$;

-- Parent coverage writes create history rows in an AFTER trigger. Ensure the
-- partition synchronizer runs before storage accounting on that history row.
DROP TRIGGER sync_period_coverage_history_partition
    ON life_history_period_coverage_history;
CREATE TRIGGER a_sync_period_coverage_history_partition
BEFORE INSERT OR UPDATE ON life_history_period_coverage_history
FOR EACH ROW EXECUTE FUNCTION sync_period_coverage_history_partition();
