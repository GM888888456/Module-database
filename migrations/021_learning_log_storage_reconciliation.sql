-- Reconcile logical byte accounting for the visibility column added to learning logs.
-- The delta is computed from the same JSONB row representation used by the storage trigger.

WITH measured AS (
    SELECT partition,
           coalesce(sum(
               pg_column_size(to_jsonb(l)) -
               pg_column_size(to_jsonb(l) - 'visibility')
           ), 0)::bigint AS delta_bytes
    FROM knowledge_learning_logs l
    GROUP BY partition
)
UPDATE knowledge_partition_usage u
SET used_bytes = u.used_bytes + measured.delta_bytes,
    updated_at = now()
FROM measured
WHERE u.partition = measured.partition
  AND measured.delta_bytes <> 0;

INSERT INTO knowledge_storage_events(partition, table_name, operation, delta_bytes)
SELECT partition, 'knowledge_learning_logs', 'MIGRATION_SNAPSHOT',
       coalesce(sum(
           pg_column_size(to_jsonb(l)) -
           pg_column_size(to_jsonb(l) - 'visibility')
       ), 0)::bigint
FROM knowledge_learning_logs l
GROUP BY partition
HAVING coalesce(sum(
    pg_column_size(to_jsonb(l)) -
    pg_column_size(to_jsonb(l) - 'visibility')
), 0) <> 0;
