-- Persist the complete 0-25 capture grid: 81 periods x 9 parallel life tracks.
-- The period scaffold is fixed Foundation structure; its progress cells are audited Growth metadata.

ALTER TABLE life_history_coverage
    ADD COLUMN partition text NOT NULL DEFAULT 'GROWTH'
        CHECK (partition IN ('FOUNDATION','GROWTH')),
    ADD COLUMN mutability text NOT NULL DEFAULT 'MUTABLE'
        CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE'));

-- Include any pre-existing coarse coverage rows in the Growth allocation before enabling triggers.
UPDATE knowledge_partition_usage AS u
SET used_bytes = u.used_bytes + measured.bytes,
    updated_at = now()
FROM (
    SELECT partition, coalesce(sum(pg_column_size(to_jsonb(c))), 0)::bigint AS bytes
    FROM life_history_coverage c
    GROUP BY partition
) measured
WHERE u.partition = measured.partition;

INSERT INTO knowledge_storage_events(partition, table_name, operation, delta_bytes)
SELECT partition, 'life_history_coverage', 'MIGRATION_SNAPSHOT',
       coalesce(sum(pg_column_size(c)), 0)::bigint
FROM life_history_coverage c
GROUP BY partition;

CREATE TABLE life_history_periods (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_entity_id uuid NOT NULL REFERENCES entities(id),
    slot_id text NOT NULL,
    period_order integer NOT NULL CHECK (period_order >= 0),
    life_stage text NOT NULL CHECK (life_stage IN (
        'PRE_PRIMARY','PRIMARY','MIDDLE','HIGH','UNIVERSITY','EARLY_ADULT','POST_25','UNKNOWN'
    )),
    precision text NOT NULL CHECK (precision IN ('YEAR','TERM','MONTH','DAY','UNSPECIFIED','UNKNOWN')),
    label text NOT NULL,
    period_data jsonb NOT NULL DEFAULT '{}',
    institution text,
    capture_note text NOT NULL DEFAULT '',
    partition text NOT NULL DEFAULT 'FOUNDATION' CHECK (partition IN ('FOUNDATION','GROWTH')),
    visibility text NOT NULL DEFAULT 'PRIVATE'
        CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    mutability text NOT NULL DEFAULT 'IMMUTABLE'
        CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
    source_ref text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(owner_entity_id, slot_id),
    UNIQUE(owner_entity_id, period_order)
);

CREATE INDEX idx_life_history_period_owner_order
    ON life_history_periods(owner_entity_id, period_order);

CREATE TABLE life_history_period_coverage (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    period_id uuid NOT NULL REFERENCES life_history_periods(id),
    life_track text NOT NULL CHECK (life_track IN (
        'FAMILY_HOME','EDUCATION','FRIENDS_SOCIAL','INTERESTS_SKILLS',
        'WORK_INDEPENDENCE','RELATIONSHIPS','DAILY_LIFE',
        'HEALTH_DEVELOPMENT','MAJOR_TURNING_POINTS'
    )),
    coverage_status text NOT NULL DEFAULT 'UNKNOWN'
        CHECK (coverage_status IN ('UNKNOWN','NOT_APPLICABLE','PARTIAL','SOURCED','USER_CONFIRMED')),
    evidence_refs text[] NOT NULL DEFAULT '{}',
    event_ids uuid[] NOT NULL DEFAULT '{}',
    review_note text NOT NULL DEFAULT '',
    partition text NOT NULL DEFAULT 'GROWTH' CHECK (partition IN ('FOUNDATION','GROWTH')),
    visibility text NOT NULL DEFAULT 'PRIVATE'
        CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    mutability text NOT NULL DEFAULT 'MUTABLE'
        CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
    updated_by uuid REFERENCES principals(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(period_id, life_track)
);

CREATE INDEX idx_life_history_period_coverage_status
    ON life_history_period_coverage(period_id, coverage_status, life_track);

CREATE TABLE life_history_period_coverage_history (
    id bigserial PRIMARY KEY,
    coverage_id uuid NOT NULL,
    operation text NOT NULL CHECK (operation IN ('INSERT','UPDATE')),
    old_record jsonb,
    new_record jsonb NOT NULL,
    changed_by uuid REFERENCES principals(id),
    changed_at timestamptz NOT NULL DEFAULT now()
);

CREATE FUNCTION audit_life_history_period_coverage() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'UPDATE' THEN
        INSERT INTO life_history_period_coverage_history(
            coverage_id, operation, old_record, new_record, changed_by
        ) VALUES (OLD.id, 'UPDATE', to_jsonb(OLD), to_jsonb(NEW), NEW.updated_by);
        RETURN NEW;
    END IF;
    INSERT INTO life_history_period_coverage_history(
        coverage_id, operation, old_record, new_record, changed_by
    ) VALUES (NEW.id, 'INSERT', NULL, to_jsonb(NEW), NEW.updated_by);
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_audit_life_history_period_coverage
AFTER INSERT OR UPDATE ON life_history_period_coverage
FOR EACH ROW EXECUTE FUNCTION audit_life_history_period_coverage();

CREATE FUNCTION reject_life_history_period_coverage_history_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'life history period coverage history is append-only';
END;
$$;

CREATE TRIGGER trg_immutable_life_history_period_coverage_history
BEFORE UPDATE OR DELETE ON life_history_period_coverage_history
FOR EACH ROW EXECUTE FUNCTION reject_life_history_period_coverage_history_mutation();

-- Extend the 1 GB partition accounting to the period scaffold and coverage metadata.
CREATE TRIGGER account_knowledge_storage_life_history_coverage
BEFORE INSERT OR UPDATE OR DELETE ON life_history_coverage
FOR EACH ROW EXECUTE FUNCTION account_knowledge_storage();

CREATE TRIGGER account_knowledge_storage_life_history_periods
BEFORE INSERT OR UPDATE OR DELETE ON life_history_periods
FOR EACH ROW EXECUTE FUNCTION account_knowledge_storage();

CREATE TRIGGER account_knowledge_storage_life_history_period_coverage
BEFORE INSERT OR UPDATE OR DELETE ON life_history_period_coverage
FOR EACH ROW EXECUTE FUNCTION account_knowledge_storage();

-- Period definitions are immutable Foundation structure. Coverage cells are audited Growth metadata.
CREATE TRIGGER protect_foundation_life_history_periods
BEFORE INSERT OR UPDATE OR DELETE ON life_history_periods
FOR EACH ROW EXECUTE FUNCTION reject_foundation_mutation();
