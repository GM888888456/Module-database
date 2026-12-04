-- Cognitive-specific records and operational reliability tables.
CREATE TABLE memory_items (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_entity_id uuid NOT NULL REFERENCES entities(id),
    memory_type text NOT NULL,
    domain text NOT NULL,
    title text NOT NULL DEFAULT '',
    summary text NOT NULL DEFAULT '',
    content text NOT NULL,
    event_precision text NOT NULL CHECK (event_precision IN ('YEAR','TERM','MONTH','DAY','DATETIME','RANGE')),
    event_start timestamptz,
    event_end timestamptz,
    clarity text NOT NULL DEFAULT 'UNKNOWN'
        CHECK (clarity IN ('VAGUE','PARTIAL','CLEAR','PRECISE','UNKNOWN')),
    importance smallint NOT NULL DEFAULT 50 CHECK (importance BETWEEN 0 AND 100),
    emotional_context jsonb NOT NULL DEFAULT '{}',
    participants uuid[] NOT NULL DEFAULT '{}',
    partition text NOT NULL CHECK (partition IN ('FOUNDATION','GROWTH')),
    visibility text NOT NULL DEFAULT 'PRIVATE'
        CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    verification text NOT NULL CHECK (verification IN (
        'CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN','OBSERVED','PROPOSED',
        'UNCONFIRMED','INFERRED','DISPUTED','SUPERSEDED','REJECTED'
    )),
    confidence numeric(4,3) CHECK (confidence BETWEEN 0 AND 1),
    source_type text NOT NULL,
    source_ref text,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    created_by uuid REFERENCES principals(id),
    deleted_at timestamptz,
    CHECK (event_end IS NULL OR event_start IS NULL OR event_end >= event_start)
);
CREATE INDEX idx_memory_owner_domain ON memory_items(owner_entity_id, domain, importance DESC);
CREATE INDEX idx_memory_event_time ON memory_items(event_start, event_end);
CREATE INDEX idx_memory_participants ON memory_items USING gin(participants);

CREATE TABLE personality_traits (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_entity_id uuid NOT NULL REFERENCES entities(id),
    trait_domain text NOT NULL,
    trait_key text NOT NULL,
    trait_value jsonb NOT NULL,
    expression_rules jsonb NOT NULL DEFAULT '{}',
    context_conditions jsonb NOT NULL DEFAULT '{}',
    mutability text NOT NULL CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
    partition text NOT NULL CHECK (partition IN ('FOUNDATION','GROWTH')),
    visibility text NOT NULL DEFAULT 'PRIVATE'
        CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    verification text NOT NULL CHECK (verification IN (
        'CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN','OBSERVED','PROPOSED',
        'UNCONFIRMED','INFERRED','DISPUTED','SUPERSEDED','REJECTED'
    )),
    source_type text NOT NULL,
    source_ref text,
    revision integer NOT NULL DEFAULT 1 CHECK (revision > 0),
    supersedes_id uuid REFERENCES personality_traits(id),
    recorded_at timestamptz NOT NULL DEFAULT now(),
    created_by uuid REFERENCES principals(id),
    deleted_at timestamptz,
    UNIQUE(owner_entity_id, trait_domain, trait_key, revision)
);
CREATE INDEX idx_personality_lookup ON personality_traits(owner_entity_id, trait_domain, trait_key);
CREATE INDEX idx_personality_partition ON personality_traits(partition, verification);

CREATE TABLE style_examples (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_entity_id uuid NOT NULL REFERENCES entities(id),
    situation text NOT NULL,
    intent text,
    emotional_state text,
    example_text text NOT NULL,
    style_tags text[] NOT NULL DEFAULT '{}',
    avoid_patterns text[] NOT NULL DEFAULT '{}',
    quality_score numeric(4,3) CHECK (quality_score BETWEEN 0 AND 1),
    partition text NOT NULL CHECK (partition IN ('FOUNDATION','GROWTH')),
    visibility text NOT NULL DEFAULT 'PRIVATE'
        CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    verification text NOT NULL CHECK (verification IN (
        'CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN','OBSERVED','PROPOSED',
        'UNCONFIRMED','INFERRED','DISPUTED','SUPERSEDED','REJECTED'
    )),
    source_type text NOT NULL,
    source_ref text,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    created_by uuid REFERENCES principals(id),
    deleted_at timestamptz
);
CREATE INDEX idx_style_owner ON style_examples(owner_entity_id, situation);
CREATE INDEX idx_style_tags ON style_examples USING gin(style_tags);

CREATE TABLE knowledge_conflicts (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    subject_entity_id uuid REFERENCES entities(id),
    domain text NOT NULL,
    predicate text NOT NULL,
    record_refs jsonb NOT NULL,
    status text NOT NULL DEFAULT 'OPEN'
        CHECK (status IN ('OPEN','UNDER_REVIEW','RESOLVED','ACCEPTED_AMBIGUITY','DISMISSED')),
    resolution text,
    resolved_by uuid REFERENCES principals(id),
    resolved_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX idx_conflicts_open ON knowledge_conflicts(status, domain, created_at);

CREATE TABLE timeline_event_participants (
    event_id uuid NOT NULL REFERENCES timeline_events(id) ON DELETE CASCADE,
    entity_id uuid NOT NULL REFERENCES entities(id),
    participation_role text NOT NULL DEFAULT 'PARTICIPANT',
    PRIMARY KEY(event_id, entity_id, participation_role)
);

CREATE TABLE async_job_attempts (
    id bigserial PRIMARY KEY,
    job_id uuid NOT NULL REFERENCES async_jobs(id) ON DELETE CASCADE,
    attempt_number integer NOT NULL,
    worker_id text NOT NULL,
    started_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    outcome text CHECK (outcome IN ('SUCCEEDED','RETRY','FAILED','LEASE_EXPIRED')),
    error_code text,
    error_summary text,
    UNIQUE(job_id, attempt_number)
);
CREATE INDEX idx_job_attempts_job ON async_job_attempts(job_id, attempt_number);

CREATE TABLE schedule_executions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    schedule_id uuid NOT NULL REFERENCES schedules(id),
    scheduled_for timestamptz NOT NULL,
    job_id uuid REFERENCES async_jobs(id),
    status text NOT NULL DEFAULT 'CREATED'
        CHECK (status IN ('CREATED','SKIPPED','ENQUEUED','COMPLETED','FAILED')),
    reason text,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(schedule_id, scheduled_for)
);
CREATE INDEX idx_schedule_execution_status ON schedule_executions(status, scheduled_for);

CREATE TABLE outbox_events (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    event_type text NOT NULL,
    aggregate_type text NOT NULL,
    aggregate_id text NOT NULL,
    payload jsonb NOT NULL,
    status text NOT NULL DEFAULT 'PENDING'
        CHECK (status IN ('PENDING','PUBLISHING','PUBLISHED','FAILED')),
    attempts integer NOT NULL DEFAULT 0,
    available_at timestamptz NOT NULL DEFAULT now(),
    published_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX idx_outbox_pending ON outbox_events(status, available_at);
