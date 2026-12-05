-- Reconcile legacy SCHEDULE verification rows after migration 041 added
-- parent-aware routing. Migration 040 backfilled only retrieval_documents,
-- so pre-existing schedule verification history could otherwise remain in GROWTH.
--
-- Preserve append-only semantics for normal runtime operations. The three
-- guards are disabled only inside this migration transaction and recreated
-- before commit. The parent-routing trigger remains active during the update.

DO $$
BEGIN
    IF EXISTS (
        SELECT 1
          FROM record_verification_events v
          LEFT JOIN schedules s ON s.id = v.source_id
         WHERE v.source_type = 'SCHEDULE'
           AND s.id IS NULL
    ) THEN
        RAISE EXCEPTION
            'orphan SCHEDULE verification events require manual reconciliation';
    END IF;
END;
$$;

CREATE TEMP TABLE schedule_verification_partition_moves
ON COMMIT DROP AS
SELECT
    v.id,
    v.partition AS old_partition,
    s.partition AS new_partition,
    pg_column_size(to_jsonb(v))::bigint AS old_bytes
FROM record_verification_events v
JOIN schedules s ON s.id = v.source_id
WHERE v.source_type = 'SCHEDULE'
  AND v.partition IS DISTINCT FROM s.partition;

ALTER TABLE schedule_verification_partition_moves
    ADD COLUMN new_bytes bigint;

-- The accounting trigger forbids ordinary partition reassignment. The
-- foundation and append-only guards are also temporarily removed because this
-- is a reviewed metadata correction, not a content mutation.
DROP TRIGGER account_knowledge_storage_record_verification_events
    ON record_verification_events;
DROP TRIGGER protect_foundation_record_verification_events
    ON record_verification_events;
DROP TRIGGER protect_verification_event_mutation
    ON record_verification_events;

-- a_sync_verification_event_partition from migration 040/041 remains active
-- and obtains the authoritative partition from schedules for SCHEDULE rows.
UPDATE record_verification_events v
   SET partition = m.new_partition
  FROM schedule_verification_partition_moves m
 WHERE v.id = m.id;

UPDATE schedule_verification_partition_moves m
   SET new_bytes = pg_column_size(to_jsonb(v))::bigint
  FROM record_verification_events v
 WHERE v.id = m.id;

-- Reconcile the logical byte counters with the row's new partition and its
-- post-update serialized size. Refuse negative accounting or capacity overflow.
DO $$
DECLARE
    item record;
    current_used bigint;
    capacity bigint;
    projected bigint;
BEGIN
    FOR item IN
        SELECT partition, sum(delta_bytes)::bigint AS delta_bytes
        FROM (
            SELECT old_partition AS partition, -old_bytes AS delta_bytes
              FROM schedule_verification_partition_moves
            UNION ALL
            SELECT new_partition AS partition, new_bytes AS delta_bytes
              FROM schedule_verification_partition_moves
        ) deltas
        GROUP BY partition
    LOOP
        SELECT used_bytes, limit_bytes
          INTO current_used, capacity
          FROM knowledge_partition_usage
         WHERE partition = item.partition
         FOR UPDATE;

        IF NOT FOUND THEN
            RAISE EXCEPTION
                'knowledge storage policy missing for partition %',
                item.partition;
        END IF;

        projected := current_used + item.delta_bytes;
        IF projected < 0 OR projected > capacity THEN
            RAISE EXCEPTION
                'schedule verification partition reconciliation exceeds budget for %: projected %, limit %',
                item.partition, projected, capacity
                USING ERRCODE = '54000';
        END IF;

        UPDATE knowledge_partition_usage
           SET used_bytes = projected, updated_at = now()
         WHERE partition = item.partition;
    END LOOP;
END;
$$;

INSERT INTO knowledge_storage_events(
    partition, table_name, record_id, operation, delta_bytes
)
SELECT old_partition, 'record_verification_events', id,
       'MIGRATION_SNAPSHOT', -old_bytes
  FROM schedule_verification_partition_moves
UNION ALL
SELECT new_partition, 'record_verification_events', id,
       'MIGRATION_SNAPSHOT', new_bytes
  FROM schedule_verification_partition_moves;

-- Restore all runtime guards and write-time accounting before this migration
-- transaction commits.
CREATE TRIGGER protect_verification_event_mutation
BEFORE UPDATE OR DELETE ON record_verification_events
FOR EACH ROW EXECUTE FUNCTION guard_verification_event_immutable();

CREATE TRIGGER account_knowledge_storage_record_verification_events
BEFORE INSERT OR UPDATE OR DELETE ON record_verification_events
FOR EACH ROW EXECUTE FUNCTION account_knowledge_storage();

CREATE TRIGGER protect_foundation_record_verification_events
BEFORE INSERT OR UPDATE OR DELETE ON record_verification_events
FOR EACH ROW EXECUTE FUNCTION reject_foundation_mutation();
