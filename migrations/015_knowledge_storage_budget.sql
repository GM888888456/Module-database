-- Enforce the agreed 1 GB knowledge allocation: 300 MB Foundation + 700 MB Growth.
-- Decimal units are intentional: 1 GB = 1,000,000,000 bytes.
-- This counts PostgreSQL knowledge rows (including retrieval projections), not external object-store blobs.

CREATE TABLE knowledge_partition_usage (
    partition text PRIMARY KEY CHECK (partition IN ('FOUNDATION','GROWTH')),
    limit_bytes bigint NOT NULL CHECK (limit_bytes > 0),
    used_bytes bigint NOT NULL DEFAULT 0 CHECK (used_bytes >= 0),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CHECK (used_bytes >= 0)
);

INSERT INTO knowledge_partition_usage(partition, limit_bytes, used_bytes)
VALUES
    ('FOUNDATION', 300000000, 0),
    ('GROWTH', 700000000, 0);

CREATE TABLE knowledge_storage_events (
    id bigserial PRIMARY KEY,
    partition text NOT NULL CHECK (partition IN ('FOUNDATION','GROWTH')),
    table_name text NOT NULL,
    record_id uuid,
    operation text NOT NULL CHECK (operation IN ('INSERT','UPDATE','DELETE','MIGRATION_SNAPSHOT')),
    delta_bytes bigint NOT NULL,
    occurred_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX idx_knowledge_storage_events_partition_time
    ON knowledge_storage_events(partition, occurred_at DESC);

CREATE FUNCTION account_knowledge_storage() RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    target_partition text;
    target_id uuid;
    old_bytes bigint := 0;
    new_bytes bigint := 0;
    current_used bigint;
    capacity bigint;
    projected bigint;
    operation_name text := TG_OP;
BEGIN
    IF TG_OP = 'DELETE' THEN
        target_partition := OLD.partition;
        target_id := OLD.id;
        old_bytes := pg_column_size(to_jsonb(OLD));
    ELSE
        target_partition := NEW.partition;
        target_id := NEW.id;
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

-- Bootstrap-time baseline accounting. Existing rows are counted before triggers are enabled.
DO $$
DECLARE
    table_name text;
    partition_name text;
    bytes_used bigint;
    tracked_tables text[] := ARRAY[
        'entities','facts','relationships','timeline_events','memory_items',
        'personality_traits','style_examples','retrieval_documents'
    ];
BEGIN
    FOREACH partition_name IN ARRAY ARRAY['FOUNDATION','GROWTH'] LOOP
        bytes_used := 0;
        FOREACH table_name IN ARRAY tracked_tables LOOP
            EXECUTE format(
                'SELECT coalesce(sum(pg_column_size(to_jsonb(t))), 0)::bigint FROM %I t WHERE partition = %L',
                table_name, partition_name
            ) INTO bytes_used;
            UPDATE knowledge_partition_usage
               SET used_bytes = used_bytes + bytes_used, updated_at = now()
             WHERE partition = partition_name;
        END LOOP;
    END LOOP;
END;
$$;

INSERT INTO knowledge_storage_events(
    partition, table_name, operation, delta_bytes
)
SELECT partition, 'MIGRATION_BACKFILL', 'MIGRATION_SNAPSHOT', used_bytes
FROM knowledge_partition_usage;

DO $$
DECLARE
    table_name text;
    tracked_tables text[] := ARRAY[
        'entities','facts','relationships','timeline_events','memory_items',
        'personality_traits','style_examples','retrieval_documents'
    ];
BEGIN
    FOREACH table_name IN ARRAY tracked_tables LOOP
        EXECUTE format(
            'CREATE TRIGGER account_knowledge_storage_%I
             BEFORE INSERT OR UPDATE OR DELETE ON %I
             FOR EACH ROW EXECUTE FUNCTION account_knowledge_storage()',
            table_name, table_name
        );
    END LOOP;
END;
$$;

CREATE FUNCTION protect_knowledge_storage_policy() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NOT pg_has_role(current_user, 'amo_data_bootstrap', 'member') THEN
        RAISE EXCEPTION 'knowledge storage policy is bootstrap-managed';
    END IF;
    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER protect_knowledge_partition_usage
BEFORE INSERT OR UPDATE OR DELETE ON knowledge_partition_usage
FOR EACH ROW EXECUTE FUNCTION protect_knowledge_storage_policy();


CREATE FUNCTION protect_knowledge_storage_event_insert() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NOT pg_has_role(current_user, 'amo_data_bootstrap', 'member') THEN
        RAISE EXCEPTION 'knowledge storage events are written only by the accounting trigger';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER protect_knowledge_storage_event_insert
BEFORE INSERT ON knowledge_storage_events
FOR EACH ROW EXECUTE FUNCTION protect_knowledge_storage_event_insert();

CREATE FUNCTION reject_knowledge_storage_event_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'knowledge storage events are append-only';
END;
$$;

CREATE TRIGGER immutable_knowledge_storage_events
BEFORE UPDATE OR DELETE ON knowledge_storage_events
FOR EACH ROW EXECUTE FUNCTION reject_knowledge_storage_event_mutation();
