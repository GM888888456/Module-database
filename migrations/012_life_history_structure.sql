-- Structured life-history metadata and auditable age-band coverage.
-- This migration adds structure only; it does not invent or backfill life events.

ALTER TABLE timeline_events
    ADD COLUMN life_stage text NOT NULL DEFAULT 'UNKNOWN'
        CHECK (life_stage IN (
            'PRE_PRIMARY','PRIMARY','MIDDLE','HIGH','UNIVERSITY',
            'EARLY_ADULT','POST_25','UNKNOWN'
        )),
    ADD COLUMN life_track text NOT NULL DEFAULT 'MAJOR_TURNING_POINTS'
        CHECK (life_track IN (
            'FAMILY_HOME','EDUCATION','FRIENDS_SOCIAL','INTERESTS_SKILLS',
            'WORK_INDEPENDENCE','RELATIONSHIPS','DAILY_LIFE',
            'HEALTH_DEVELOPMENT','MAJOR_TURNING_POINTS'
        )),
    ADD COLUMN event_category text NOT NULL DEFAULT 'OTHER'
        CHECK (event_category IN (
            'IDENTITY','EDUCATION_TRANSITION','ACADEMIC_EXPERIENCE',
            'FRIENDSHIP','FAMILY','INTEREST','SKILL','WORK',
            'RELATIONSHIP','HEALTH','MILESTONE','DAILY_LIFE','OTHER'
        )),
    ADD COLUMN age_start_month integer CHECK (age_start_month >= 0),
    ADD COLUMN age_end_month integer CHECK (age_end_month >= 0);

ALTER TABLE timeline_events
    ADD CONSTRAINT ck_timeline_age_range
    CHECK (
        age_end_month IS NULL OR age_start_month IS NULL
        OR age_end_month >= age_start_month
    );

CREATE INDEX idx_timeline_life_history
    ON timeline_events(owner_entity_id, life_stage, life_track, age_start_month);

ALTER TABLE retrieval_documents
    ADD COLUMN life_stage text NOT NULL DEFAULT 'UNKNOWN'
        CHECK (life_stage IN (
            'PRE_PRIMARY','PRIMARY','MIDDLE','HIGH','UNIVERSITY',
            'EARLY_ADULT','POST_25','UNKNOWN'
        )),
    ADD COLUMN life_track text NOT NULL DEFAULT 'MAJOR_TURNING_POINTS'
        CHECK (life_track IN (
            'FAMILY_HOME','EDUCATION','FRIENDS_SOCIAL','INTERESTS_SKILLS',
            'WORK_INDEPENDENCE','RELATIONSHIPS','DAILY_LIFE',
            'HEALTH_DEVELOPMENT','MAJOR_TURNING_POINTS'
        )),
    ADD COLUMN event_category text NOT NULL DEFAULT 'OTHER'
        CHECK (event_category IN (
            'IDENTITY','EDUCATION_TRANSITION','ACADEMIC_EXPERIENCE',
            'FRIENDSHIP','FAMILY','INTEREST','SKILL','WORK',
            'RELATIONSHIP','HEALTH','MILESTONE','DAILY_LIFE','OTHER'
        )),
    ADD COLUMN age_start_month integer CHECK (age_start_month >= 0),
    ADD COLUMN age_end_month integer CHECK (age_end_month >= 0);

ALTER TABLE retrieval_documents
    ADD CONSTRAINT ck_retrieval_age_range
    CHECK (
        age_end_month IS NULL OR age_start_month IS NULL
        OR age_end_month >= age_start_month
    );

CREATE INDEX idx_retrieval_life_history
    ON retrieval_documents(domain, life_stage, life_track, age_start_month);

ALTER TABLE memory_items
    ADD COLUMN life_stage text NOT NULL DEFAULT 'UNKNOWN'
        CHECK (life_stage IN (
            'PRE_PRIMARY','PRIMARY','MIDDLE','HIGH','UNIVERSITY',
            'EARLY_ADULT','POST_25','UNKNOWN'
        )),
    ADD COLUMN life_track text NOT NULL DEFAULT 'MAJOR_TURNING_POINTS'
        CHECK (life_track IN (
            'FAMILY_HOME','EDUCATION','FRIENDS_SOCIAL','INTERESTS_SKILLS',
            'WORK_INDEPENDENCE','RELATIONSHIPS','DAILY_LIFE',
            'HEALTH_DEVELOPMENT','MAJOR_TURNING_POINTS'
        )),
    ADD COLUMN event_category text NOT NULL DEFAULT 'OTHER'
        CHECK (event_category IN (
            'IDENTITY','EDUCATION_TRANSITION','ACADEMIC_EXPERIENCE',
            'FRIENDSHIP','FAMILY','INTEREST','SKILL','WORK',
            'RELATIONSHIP','HEALTH','MILESTONE','DAILY_LIFE','OTHER'
        )),
    ADD COLUMN age_start_month integer CHECK (age_start_month >= 0),
    ADD COLUMN age_end_month integer CHECK (age_end_month >= 0);

ALTER TABLE memory_items
    ADD CONSTRAINT ck_memory_age_range
    CHECK (
        age_end_month IS NULL OR age_start_month IS NULL
        OR age_end_month >= age_start_month
    );

CREATE INDEX idx_memory_life_history
    ON memory_items(owner_entity_id, life_stage, life_track, age_start_month)
    WHERE deleted_at IS NULL;

CREATE TABLE life_history_coverage (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_entity_id uuid NOT NULL REFERENCES entities(id),
    age_band text NOT NULL CHECK (age_band IN (
        '0_2','3_5','6_11','12_14','15_17','18_22','23_25'
    )),
    life_track text NOT NULL CHECK (life_track IN (
        'FAMILY_HOME','EDUCATION','FRIENDS_SOCIAL','INTERESTS_SKILLS',
        'WORK_INDEPENDENCE','RELATIONSHIPS','DAILY_LIFE',
        'HEALTH_DEVELOPMENT','MAJOR_TURNING_POINTS'
    )),
    coverage_status text NOT NULL DEFAULT 'UNKNOWN'
        CHECK (coverage_status IN (
            'UNKNOWN','NOT_APPLICABLE','PARTIAL','SOURCED','USER_CONFIRMED'
        )),
    evidence_refs text[] NOT NULL DEFAULT '{}',
    review_note text NOT NULL DEFAULT '',
    updated_by uuid REFERENCES principals(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(owner_entity_id, age_band, life_track)
);

CREATE INDEX idx_life_history_coverage_owner
    ON life_history_coverage(owner_entity_id, age_band, life_track);

CREATE TABLE life_history_coverage_history (
    id bigserial PRIMARY KEY,
    coverage_id uuid NOT NULL,
    operation text NOT NULL CHECK (operation IN ('INSERT','UPDATE')),
    old_record jsonb,
    new_record jsonb NOT NULL,
    changed_by uuid REFERENCES principals(id),
    changed_at timestamptz NOT NULL DEFAULT now()
);

CREATE FUNCTION audit_life_history_coverage() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'UPDATE' THEN
        NEW.updated_at := now();
        INSERT INTO life_history_coverage_history(
            coverage_id, operation, old_record, new_record, changed_by
        ) VALUES (
            OLD.id, 'UPDATE', to_jsonb(OLD), to_jsonb(NEW), NEW.updated_by
        );
        RETURN NEW;
    END IF;

    INSERT INTO life_history_coverage_history(
        coverage_id, operation, old_record, new_record, changed_by
    ) VALUES (
        NEW.id, 'INSERT', NULL, to_jsonb(NEW), NEW.updated_by
    );
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_audit_life_history_coverage
BEFORE INSERT OR UPDATE ON life_history_coverage
FOR EACH ROW EXECUTE FUNCTION audit_life_history_coverage();

CREATE FUNCTION reject_life_history_coverage_history_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'life history coverage history is append-only';
END;
$$;

CREATE TRIGGER trg_immutable_life_history_coverage_history
BEFORE UPDATE OR DELETE ON life_history_coverage_history
FOR EACH ROW EXECUTE FUNCTION reject_life_history_coverage_history_mutation();


CREATE FUNCTION reject_life_history_coverage_delete() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'life history coverage rows cannot be deleted; use NOT_APPLICABLE or a reviewed revision';
END;
$$;

CREATE TRIGGER trg_prevent_life_history_coverage_delete
BEFORE DELETE ON life_history_coverage
FOR EACH ROW EXECUTE FUNCTION reject_life_history_coverage_delete();
