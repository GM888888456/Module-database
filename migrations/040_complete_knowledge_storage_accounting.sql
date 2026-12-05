-- Include provenance, conflict and relationship-audit rows in the logical 1 GB budget.
-- Operational queues/outbox/job attempts remain outside the knowledge partition budget.

ALTER TABLE knowledge_conflicts
    ADD COLUMN partition text NOT NULL DEFAULT 'GROWTH'
        CHECK (partition IN ('FOUNDATION','GROWTH')),
    ADD COLUMN mutability text NOT NULL DEFAULT 'MUTABLE'
        CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE'));

ALTER TABLE timeline_event_participants
    ADD COLUMN partition text NOT NULL DEFAULT 'GROWTH'
        CHECK (partition IN ('FOUNDATION','GROWTH')),
    ADD COLUMN mutability text NOT NULL DEFAULT 'APPEND_ONLY'
        CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE'));

ALTER TABLE record_verification_events
    ADD COLUMN partition text NOT NULL DEFAULT 'GROWTH'
        CHECK (partition IN ('FOUNDATION','GROWTH')),
    ADD COLUMN mutability text NOT NULL DEFAULT 'APPEND_ONLY'
        CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE'));

ALTER TABLE life_history_period_coverage_history
    ADD COLUMN partition text NOT NULL DEFAULT 'GROWTH'
        CHECK (partition IN ('FOUNDATION','GROWTH')),
    ADD COLUMN mutability text NOT NULL DEFAULT 'APPEND_ONLY'
        CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE'));

-- Backfill the natural owner partition where a parent record defines it.
UPDATE knowledge_conflicts c
   SET partition = e.partition
  FROM entities e
 WHERE c.subject_entity_id = e.id;

UPDATE timeline_event_participants p
   SET partition = e.partition
  FROM timeline_events e
 WHERE p.event_id = e.id;

UPDATE record_verification_events v
   SET partition = d.partition
  FROM retrieval_documents d
 WHERE v.source_type = d.source_type AND v.source_id = d.source_id;

-- The history table is append-only even for bootstrap credentials. Temporarily
-- remove only its mutation guard for this reviewed partition backfill.
DROP TRIGGER trg_immutable_life_history_period_coverage_history
    ON life_history_period_coverage_history;
UPDATE life_history_period_coverage_history h
   SET partition = c.partition
  FROM life_history_period_coverage c
 WHERE h.coverage_id = c.id;
CREATE TRIGGER trg_immutable_life_history_period_coverage_history
BEFORE UPDATE OR DELETE ON life_history_period_coverage_history
FOR EACH ROW EXECUTE FUNCTION reject_life_history_period_coverage_history_mutation();

-- UUID record IDs are retained; tables with bigint/composite/no ID use NULL record_id.
CREATE OR REPLACE FUNCTION account_knowledge_storage() RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    target_partition text;
    target_id uuid;
    raw_record_id text;
    old_bytes bigint := 0;
    new_bytes bigint := 0;
    current_used bigint;
    capacity bigint;
    projected bigint;
    operation_name text := TG_OP;
BEGIN
    IF TG_OP = 'DELETE' THEN
        target_partition := OLD.partition;
        raw_record_id := to_jsonb(OLD)->>'id';
        IF raw_record_id ~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$' THEN
            target_id := raw_record_id::uuid;
        END IF;
        old_bytes := pg_column_size(to_jsonb(OLD));
    ELSE
        target_partition := NEW.partition;
        raw_record_id := to_jsonb(NEW)->>'id';
        IF raw_record_id ~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$' THEN
            target_id := raw_record_id::uuid;
        END IF;
        new_bytes := pg_column_size(to_jsonb(NEW));
        IF TG_OP = 'UPDATE' THEN
            IF OLD.partition <> NEW.partition THEN
                RAISE EXCEPTION 'knowledge partition reassignment is forbidden';
            END IF;
            old_bytes := pg_column_size(to_jsonb(OLD));
        END IF;
    END IF;

    SELECT used_bytes, limit_bytes
      INTO current_used, capacity
      FROM knowledge_partition_usage
     WHERE partition = target_partition
     FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'knowledge storage policy missing for partition %', target_partition;
    END IF;

    projected := current_used - old_bytes + new_bytes;
    IF projected > capacity AND projected > current_used THEN
        RAISE EXCEPTION 'knowledge partition % capacity exceeded: projected %, limit %',
            target_partition, projected, capacity
            USING ERRCODE = '54000';
    END IF;

    UPDATE knowledge_partition_usage
       SET used_bytes = projected, updated_at = now()
     WHERE partition = target_partition;

    INSERT INTO knowledge_storage_events(
        partition, table_name, record_id, operation, delta_bytes
    ) VALUES (
        target_partition, TG_TABLE_NAME, target_id, operation_name,
        new_bytes - old_bytes
    );

    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END;
$$;

-- Keep denormalized partition values aligned with their authoritative parent.
CREATE FUNCTION sync_knowledge_conflict_partition()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE parent_partition text;
BEGIN
    IF NEW.subject_entity_id IS NOT NULL THEN
        SELECT partition INTO parent_partition FROM entities WHERE id = NEW.subject_entity_id;
        IF parent_partition IS NULL THEN
            RAISE EXCEPTION 'knowledge conflict subject entity does not exist';
        END IF;
        NEW.partition := parent_partition;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER a_sync_knowledge_conflict_partition
BEFORE INSERT OR UPDATE ON knowledge_conflicts
FOR EACH ROW EXECUTE FUNCTION sync_knowledge_conflict_partition();

CREATE FUNCTION sync_timeline_event_participant_partition()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE parent_partition text;
BEGIN
    SELECT partition INTO parent_partition FROM timeline_events WHERE id = NEW.event_id;
    IF parent_partition IS NULL THEN
        RAISE EXCEPTION 'timeline event participant parent event does not exist';
    END IF;
    NEW.partition := parent_partition;
    RETURN NEW;
END;
$$;

CREATE TRIGGER a_sync_timeline_event_participant_partition
BEFORE INSERT OR UPDATE ON timeline_event_participants
FOR EACH ROW EXECUTE FUNCTION sync_timeline_event_participant_partition();

CREATE FUNCTION sync_verification_event_partition()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE target_partition text;
BEGIN
    SELECT partition INTO target_partition
      FROM retrieval_documents
     WHERE source_type = NEW.source_type AND source_id = NEW.source_id;
    IF target_partition IS NULL THEN
        RAISE EXCEPTION 'verification target does not exist in retrieval index';
    END IF;
    NEW.partition := target_partition;
    RETURN NEW;
END;
$$;

CREATE TRIGGER a_sync_verification_event_partition
BEFORE INSERT OR UPDATE ON record_verification_events
FOR EACH ROW EXECUTE FUNCTION sync_verification_event_partition();

CREATE FUNCTION sync_period_coverage_history_partition()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE parent_partition text;
BEGIN
    SELECT partition INTO parent_partition
      FROM life_history_period_coverage WHERE id = NEW.coverage_id;
    IF parent_partition IS NULL THEN
        RAISE EXCEPTION 'period coverage history parent does not exist';
    END IF;
    NEW.partition := parent_partition;
    RETURN NEW;
END;
$$;

CREATE TRIGGER a_sync_period_coverage_history_partition
BEFORE INSERT OR UPDATE ON life_history_period_coverage_history
FOR EACH ROW EXECUTE FUNCTION sync_period_coverage_history_partition();

-- Account existing rows before enabling write-time accounting.
DO $$
DECLARE
    target_table text;
    target_partition text;
    bytes_used bigint;
    tracked_tables text[] := ARRAY[
        'knowledge_conflicts',
        'timeline_event_participants',
        'record_verification_events',
        'life_history_period_coverage_history'
    ];
BEGIN
    FOREACH target_partition IN ARRAY ARRAY['FOUNDATION','GROWTH'] LOOP
        FOREACH target_table IN ARRAY tracked_tables LOOP
            EXECUTE format(
                'SELECT coalesce(sum(pg_column_size(to_jsonb(t))), 0)::bigint FROM %I t WHERE partition = %L',
                target_table, target_partition
            ) INTO bytes_used;
            IF bytes_used > 0 THEN
                UPDATE knowledge_partition_usage
                   SET used_bytes = used_bytes + bytes_used, updated_at = now()
                 WHERE partition = target_partition;
                INSERT INTO knowledge_storage_events(
                    partition, table_name, operation, delta_bytes
                ) VALUES (
                    target_partition, target_table, 'MIGRATION_SNAPSHOT', bytes_used
                );
            END IF;
        END LOOP;
    END LOOP;
END;
$$;

CREATE TRIGGER account_knowledge_storage_knowledge_conflicts
BEFORE INSERT OR UPDATE OR DELETE ON knowledge_conflicts
FOR EACH ROW EXECUTE FUNCTION account_knowledge_storage();

CREATE TRIGGER account_knowledge_storage_timeline_event_participants
BEFORE INSERT OR UPDATE OR DELETE ON timeline_event_participants
FOR EACH ROW EXECUTE FUNCTION account_knowledge_storage();

CREATE TRIGGER account_knowledge_storage_record_verification_events
BEFORE INSERT OR UPDATE OR DELETE ON record_verification_events
FOR EACH ROW EXECUTE FUNCTION account_knowledge_storage();

CREATE TRIGGER account_knowledge_storage_life_history_period_coverage_history
BEFORE INSERT OR UPDATE OR DELETE ON life_history_period_coverage_history
FOR EACH ROW EXECUTE FUNCTION account_knowledge_storage();

CREATE TRIGGER protect_foundation_knowledge_conflicts
BEFORE INSERT OR UPDATE OR DELETE ON knowledge_conflicts
FOR EACH ROW EXECUTE FUNCTION reject_foundation_mutation();

CREATE TRIGGER protect_foundation_timeline_event_participants
BEFORE INSERT OR UPDATE OR DELETE ON timeline_event_participants
FOR EACH ROW EXECUTE FUNCTION reject_foundation_mutation();

CREATE TRIGGER protect_foundation_record_verification_events
BEFORE INSERT OR UPDATE OR DELETE ON record_verification_events
FOR EACH ROW EXECUTE FUNCTION reject_foundation_mutation();

CREATE TRIGGER protect_foundation_period_coverage_history
BEFORE INSERT OR UPDATE OR DELETE ON life_history_period_coverage_history
FOR EACH ROW EXECUTE FUNCTION reject_foundation_mutation();

COMMENT ON TABLE knowledge_conflicts IS
'Conflicting knowledge claims; included in the Foundation/Growth logical storage budget.';
COMMENT ON TABLE record_verification_events IS
'Append-only verification history; partition follows the verified retrieval record and is included in storage accounting.';
COMMENT ON TABLE life_history_period_coverage_history IS
'Append-only coverage audit history; partition follows its coverage record and is included in storage accounting.';
COMMENT ON TABLE timeline_event_participants IS
'Legacy generic event participant links; partition follows the parent timeline event and is included in storage accounting.';
