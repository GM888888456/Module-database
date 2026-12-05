-- Daily-resolution calendar layer for Shen Xinmo's confirmed memory window.
-- The seed controls the inclusive cutoff; calendar dates are not claims about personal activities.
CREATE TABLE life_history_calendar_days (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_entity_id uuid NOT NULL REFERENCES entities(id),
    calendar_date date NOT NULL,
    day_order integer NOT NULL CHECK (day_order >= 0),
    age_year integer NOT NULL CHECK (age_year BETWEEN 0 AND 25),
    age_month_index integer NOT NULL CHECK (age_month_index BETWEEN 0 AND 311),
    day_of_week smallint NOT NULL CHECK (day_of_week BETWEEN 1 AND 7),
    lunar_date jsonb,
    calendar_context jsonb NOT NULL DEFAULT '{}',
    personal_memory_status text NOT NULL DEFAULT 'UNKNOWN'
        CHECK (personal_memory_status IN ('UNKNOWN','HAS_CANDIDATE','PARTIAL','SOURCED','USER_CONFIRMED','NOT_APPLICABLE')),
    partition text NOT NULL DEFAULT 'FOUNDATION' CHECK (partition IN ('FOUNDATION','GROWTH')),
    visibility text NOT NULL DEFAULT 'PRIVATE' CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    mutability text NOT NULL DEFAULT 'IMMUTABLE' CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
    source_ref text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(owner_entity_id, calendar_date),
    UNIQUE(owner_entity_id, day_order)
);
CREATE INDEX idx_life_history_calendar_age
    ON life_history_calendar_days(owner_entity_id, age_year, age_month_index, calendar_date);

-- A dated event is stored once in timeline_events and linked to its calendar day(s).
CREATE TABLE life_history_day_event_links (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_entity_id uuid NOT NULL REFERENCES entities(id),
    calendar_day_id uuid NOT NULL REFERENCES life_history_calendar_days(id),
    timeline_event_id uuid NOT NULL REFERENCES timeline_events(id),
    link_role text NOT NULL DEFAULT 'OCCURRED_ON'
        CHECK (link_role IN ('OCCURRED_ON','STARTED_ON','ENDED_ON','DURING','ANNIVERSARY_OF','OBSERVED_ON')),
    time_precision text NOT NULL DEFAULT 'DAY'
        CHECK (time_precision IN ('DAY','DATETIME','UNKNOWN')),
    source_ref text NOT NULL,
    partition text NOT NULL DEFAULT 'GROWTH' CHECK (partition IN ('FOUNDATION','GROWTH')),
    visibility text NOT NULL DEFAULT 'PRIVATE' CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    mutability text NOT NULL DEFAULT 'APPEND_ONLY' CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(calendar_day_id, timeline_event_id, link_role)
);
CREATE INDEX idx_life_history_day_event_owner
    ON life_history_day_event_links(owner_entity_id, calendar_day_id);

-- Registered source catalogs define which regional/institutional calendars may be imported.
CREATE TABLE life_history_calendar_sources (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    calendar_code text NOT NULL UNIQUE,
    region_code text NOT NULL,
    title text NOT NULL,
    source_data jsonb NOT NULL,
    source_ref text NOT NULL,
    partition text NOT NULL DEFAULT 'FOUNDATION' CHECK (partition IN ('FOUNDATION','GROWTH')),
    visibility text NOT NULL DEFAULT 'PRIVATE' CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    mutability text NOT NULL DEFAULT 'IMMUTABLE' CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TRIGGER account_knowledge_storage_life_history_calendar_sources
BEFORE INSERT OR UPDATE OR DELETE ON life_history_calendar_sources
FOR EACH ROW EXECUTE FUNCTION account_knowledge_storage();
CREATE TRIGGER protect_foundation_life_history_calendar_sources
BEFORE INSERT OR UPDATE OR DELETE ON life_history_calendar_sources
FOR EACH ROW EXECUTE FUNCTION reject_foundation_mutation();

-- Calendar periods represent externally verifiable public holidays, school terms,
-- school breaks and institution-specific academic calendars. No dates are inferred.
CREATE TABLE life_history_calendar_periods (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    calendar_code text NOT NULL REFERENCES life_history_calendar_sources(calendar_code),
    region_code text NOT NULL,
    institution text,
    period_kind text NOT NULL CHECK (period_kind IN (
        'PUBLIC_HOLIDAY','STATUTORY_ADJUSTED_WORKDAY','TRADITIONAL_FESTIVAL',
        'SCHOOL_TERM','SCHOOL_BREAK','UNIVERSITY_TERM','UNIVERSITY_BREAK',
        'EXAM_PERIOD','OTHER'
    )),
    title text NOT NULL,
    start_date date NOT NULL,
    end_date date NOT NULL,
    official_status text NOT NULL DEFAULT 'UNVERIFIED'
        CHECK (official_status IN ('UNVERIFIED','OFFICIAL_SOURCE','INSTITUTION_SOURCE','USER_CONFIRMED')),
    source_ref text,
    source_url text,
    notes text NOT NULL DEFAULT '',
    partition text NOT NULL DEFAULT 'GROWTH' CHECK (partition IN ('FOUNDATION','GROWTH')),
    visibility text NOT NULL DEFAULT 'PRIVATE' CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    mutability text NOT NULL DEFAULT 'MUTABLE' CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (end_date >= start_date),
    CHECK (official_status NOT IN ('OFFICIAL_SOURCE','INSTITUTION_SOURCE') OR source_ref IS NOT NULL OR source_url IS NOT NULL),
    UNIQUE(calendar_code, period_kind, title, start_date, end_date)
);
CREATE INDEX idx_life_history_calendar_period_dates
    ON life_history_calendar_periods(calendar_code, start_date, end_date);

CREATE TABLE life_history_calendar_day_periods (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    calendar_day_id uuid NOT NULL REFERENCES life_history_calendar_days(id),
    calendar_period_id uuid NOT NULL REFERENCES life_history_calendar_periods(id),
    participation_status text NOT NULL DEFAULT 'UNKNOWN'
        CHECK (participation_status IN ('UNKNOWN','NOT_PARTICIPATING','PARTICIPATED','USER_CONFIRMED')),
    evidence_refs text[] NOT NULL DEFAULT '{}',
    partition text NOT NULL DEFAULT 'GROWTH' CHECK (partition IN ('FOUNDATION','GROWTH')),
    visibility text NOT NULL DEFAULT 'PRIVATE' CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    mutability text NOT NULL DEFAULT 'MUTABLE' CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
    UNIQUE(calendar_day_id, calendar_period_id),
    CHECK (participation_status NOT IN ('PARTICIPATED','USER_CONFIRMED') OR cardinality(evidence_refs) > 0)
);

CREATE FUNCTION validate_life_history_day_event_link() RETURNS trigger
LANGUAGE plpgsql AS $validate_life_history_day_event_link$
DECLARE
    day_owner uuid;
    event_owner uuid;
BEGIN
    SELECT owner_entity_id INTO day_owner
      FROM life_history_calendar_days WHERE id = NEW.calendar_day_id;
    SELECT owner_entity_id INTO event_owner
      FROM timeline_events WHERE id = NEW.timeline_event_id;
    IF day_owner IS NULL OR event_owner IS NULL THEN
        RAISE EXCEPTION 'calendar day or timeline event does not exist';
    END IF;
    IF NEW.owner_entity_id <> day_owner OR NEW.owner_entity_id <> event_owner THEN
        RAISE EXCEPTION 'calendar day, event and link must have the same owner';
    END IF;
    RETURN NEW;
END;
$validate_life_history_day_event_link$;

CREATE TRIGGER validate_life_history_day_event_link
BEFORE INSERT OR UPDATE ON life_history_day_event_links
FOR EACH ROW EXECUTE FUNCTION validate_life_history_day_event_link();

CREATE TRIGGER account_knowledge_storage_life_history_calendar_days
BEFORE INSERT OR UPDATE OR DELETE ON life_history_calendar_days
FOR EACH ROW EXECUTE FUNCTION account_knowledge_storage();
CREATE TRIGGER account_knowledge_storage_life_history_day_event_links
BEFORE INSERT OR UPDATE OR DELETE ON life_history_day_event_links
FOR EACH ROW EXECUTE FUNCTION account_knowledge_storage();

CREATE TRIGGER account_knowledge_storage_life_history_calendar_periods
BEFORE INSERT OR UPDATE OR DELETE ON life_history_calendar_periods
FOR EACH ROW EXECUTE FUNCTION account_knowledge_storage();
CREATE TRIGGER account_knowledge_storage_life_history_calendar_day_periods
BEFORE INSERT OR UPDATE OR DELETE ON life_history_calendar_day_periods
FOR EACH ROW EXECUTE FUNCTION account_knowledge_storage();

CREATE TRIGGER protect_foundation_life_history_calendar_days
BEFORE INSERT OR UPDATE OR DELETE ON life_history_calendar_days
FOR EACH ROW EXECUTE FUNCTION reject_foundation_mutation();

CREATE FUNCTION require_calendar_catalog_admin() RETURNS trigger
LANGUAGE plpgsql AS $calendar_admin$
BEGIN
    IF NOT pg_has_role(current_user, 'amo_data_bootstrap', 'member') THEN
        RAISE EXCEPTION 'calendar catalog imports require bootstrap/admin capability';
    END IF;
    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END;
$calendar_admin$;

CREATE TRIGGER protect_life_history_calendar_period_catalog
BEFORE INSERT OR UPDATE OR DELETE ON life_history_calendar_periods
FOR EACH ROW EXECUTE FUNCTION require_calendar_catalog_admin();

COMMENT ON TABLE life_history_calendar_days IS
'Daily date index from the confirmed birth date through the day before age 26; empty personal memory remains UNKNOWN.';
COMMENT ON TABLE life_history_day_event_links IS
'Links one canonical timeline event to one or more calendar dates; prevents duplicate event memories.';
COMMENT ON TABLE life_history_calendar_periods IS
'Source-backed public holiday, statutory adjustment, festival, school and university calendar periods.';
COMMENT ON TABLE life_history_calendar_day_periods IS
'Links calendar dates to calendar periods while keeping actual personal participation independently UNKNOWN.';
