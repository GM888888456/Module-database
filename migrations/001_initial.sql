-- Amo Cognitive Data Platform: canonical PostgreSQL schema.
-- Apply through a versioned migration runner, never by editing production tables manually.
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE TABLE IF NOT EXISTS schema_migrations (
    version text PRIMARY KEY,
    checksum text NOT NULL,
    applied_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE principals (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    code text NOT NULL UNIQUE,
    display_name text NOT NULL,
    principal_type text NOT NULL CHECK (principal_type IN ('PLUGIN','ADMIN','SYSTEM','USER')),
    enabled boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE api_credentials (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    principal_id uuid NOT NULL REFERENCES principals(id),
    token_hash bytea NOT NULL UNIQUE,
    scopes text[] NOT NULL DEFAULT '{}',
    expires_at timestamptz,
    revoked_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    last_used_at timestamptz
);
CREATE INDEX idx_credentials_principal ON api_credentials(principal_id);

CREATE TABLE entities (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    entity_type text NOT NULL,
    canonical_name text NOT NULL,
    aliases text[] NOT NULL DEFAULT '{}',
    attributes jsonb NOT NULL DEFAULT '{}',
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
    valid_from timestamptz,
    valid_to timestamptz,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    created_by uuid REFERENCES principals(id),
    updated_at timestamptz NOT NULL DEFAULT now(),
    deleted_at timestamptz,
    CHECK (valid_to IS NULL OR valid_from IS NULL OR valid_to >= valid_from)
);
CREATE INDEX idx_entities_name ON entities USING gin (canonical_name gin_trgm_ops);
CREATE INDEX idx_entities_type ON entities(entity_type);
CREATE INDEX idx_entities_partition_state ON entities(partition, verification);

CREATE TABLE facts (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    subject_id uuid NOT NULL REFERENCES entities(id),
    predicate text NOT NULL,
    object_value jsonb NOT NULL,
    domain text NOT NULL,
    partition text NOT NULL CHECK (partition IN ('FOUNDATION','GROWTH')),
    visibility text NOT NULL DEFAULT 'PRIVATE'
        CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    mutability text NOT NULL CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
    verification text NOT NULL CHECK (verification IN (
        'CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN','OBSERVED','PROPOSED',
        'UNCONFIRMED','INFERRED','DISPUTED','SUPERSEDED','REJECTED'
    )),
    confidence numeric(4,3) CHECK (confidence BETWEEN 0 AND 1),
    source_type text NOT NULL,
    source_ref text,
    valid_from timestamptz,
    valid_to timestamptz,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    revision integer NOT NULL DEFAULT 1 CHECK (revision > 0),
    supersedes_id uuid REFERENCES facts(id),
    created_by uuid REFERENCES principals(id),
    updated_at timestamptz NOT NULL DEFAULT now(),
    deleted_at timestamptz,
    CHECK (valid_to IS NULL OR valid_from IS NULL OR valid_to >= valid_from)
);
CREATE INDEX idx_facts_subject_domain ON facts(subject_id, domain);
CREATE INDEX idx_facts_domain_state ON facts(domain, verification, partition);
CREATE INDEX idx_facts_value ON facts USING gin(object_value);

CREATE TABLE relationships (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    from_entity_id uuid NOT NULL REFERENCES entities(id),
    to_entity_id uuid NOT NULL REFERENCES entities(id),
    relation_type text NOT NULL,
    directionality text NOT NULL DEFAULT 'DIRECTED'
        CHECK (directionality IN ('DIRECTED','SYMMETRIC')),
    status text NOT NULL DEFAULT 'ACTIVE'
        CHECK (status IN ('ACTIVE','INACTIVE','PENDING','DISPUTED','ENDED')),
    partition text NOT NULL CHECK (partition IN ('FOUNDATION','GROWTH')),
    visibility text NOT NULL DEFAULT 'PRIVATE'
        CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    verification text NOT NULL CHECK (verification IN (
        'CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN','OBSERVED','PROPOSED',
        'UNCONFIRMED','INFERRED','DISPUTED','SUPERSEDED','REJECTED'
    )),
    source_type text NOT NULL,
    source_ref text,
    valid_from timestamptz,
    valid_to timestamptz,
    attributes jsonb NOT NULL DEFAULT '{}',
    created_by uuid REFERENCES principals(id),
    recorded_at timestamptz NOT NULL DEFAULT now(),
    CHECK (from_entity_id <> to_entity_id),
    CHECK (valid_to IS NULL OR valid_from IS NULL OR valid_to >= valid_from)
);
CREATE INDEX idx_relationships_from ON relationships(from_entity_id, relation_type, status);
CREATE INDEX idx_relationships_to ON relationships(to_entity_id, relation_type, status);

CREATE TABLE timeline_events (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_entity_id uuid NOT NULL REFERENCES entities(id),
    title text NOT NULL,
    narrative text NOT NULL DEFAULT '',
    domain text NOT NULL,
    precision text NOT NULL CHECK (precision IN ('YEAR','TERM','MONTH','DAY','DATETIME','RANGE')),
    start_at timestamptz,
    end_at timestamptz,
    time_label text,
    clarity text NOT NULL DEFAULT 'UNKNOWN'
        CHECK (clarity IN ('VAGUE','PARTIAL','CLEAR','PRECISE','UNKNOWN')),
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
    participants uuid[] NOT NULL DEFAULT '{}',
    details jsonb NOT NULL DEFAULT '{}',
    recorded_at timestamptz NOT NULL DEFAULT now(),
    created_by uuid REFERENCES principals(id),
    CHECK (end_at IS NULL OR start_at IS NULL OR end_at >= start_at)
);
CREATE INDEX idx_timeline_owner_time ON timeline_events(owner_entity_id, start_at);
CREATE INDEX idx_timeline_domain_precision ON timeline_events(domain, precision);

CREATE TABLE schedules (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_entity_id uuid REFERENCES entities(id),
    name text NOT NULL,
    description text NOT NULL DEFAULT '',
    timezone text NOT NULL,
    recurrence jsonb NOT NULL,
    effective_from timestamptz,
    effective_to timestamptz,
    next_run_at timestamptz,
    enabled boolean NOT NULL DEFAULT true,
    priority integer NOT NULL DEFAULT 50 CHECK (priority BETWEEN 0 AND 100),
    exceptions jsonb NOT NULL DEFAULT '[]',
    payload jsonb NOT NULL DEFAULT '{}',
    created_by uuid REFERENCES principals(id),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CHECK (effective_to IS NULL OR effective_from IS NULL OR effective_to >= effective_from)
);
CREATE INDEX idx_schedules_due ON schedules(next_run_at) WHERE enabled;

CREATE TABLE async_jobs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    job_type text NOT NULL,
    status text NOT NULL DEFAULT 'QUEUED'
        CHECK (status IN ('QUEUED','RUNNING','RETRY_WAIT','SUCCEEDED','FAILED','DEAD_LETTER','CANCELLED')),
    priority integer NOT NULL DEFAULT 50 CHECK (priority BETWEEN 0 AND 100),
    idempotency_key text UNIQUE,
    payload jsonb NOT NULL DEFAULT '{}',
    result_ref text,
    attempts integer NOT NULL DEFAULT 0,
    max_attempts integer NOT NULL DEFAULT 5,
    available_at timestamptz NOT NULL DEFAULT now(),
    lease_owner text,
    lease_until timestamptz,
    last_error_code text,
    last_error text,
    created_by uuid REFERENCES principals(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    started_at timestamptz,
    finished_at timestamptz,
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX idx_jobs_claim ON async_jobs(status, available_at, priority DESC);
CREATE INDEX idx_jobs_lease ON async_jobs(lease_until) WHERE status = 'RUNNING';

CREATE TABLE assets (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    asset_type text NOT NULL CHECK (asset_type IN ('IMAGE','AUDIO','VIDEO','DOCUMENT','OTHER')),
    object_key text NOT NULL UNIQUE,
    mime_type text,
    byte_size bigint CHECK (byte_size >= 0),
    checksum_sha256 text,
    metadata jsonb NOT NULL DEFAULT '{}',
    visibility text NOT NULL DEFAULT 'PRIVATE'
        CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    created_by uuid REFERENCES principals(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    deleted_at timestamptz
);

CREATE TABLE audit_events (
    id bigserial PRIMARY KEY,
    principal_id uuid REFERENCES principals(id),
    action text NOT NULL,
    resource_type text NOT NULL,
    resource_id text,
    outcome text NOT NULL CHECK (outcome IN ('ALLOW','DENY','ERROR')),
    reason_code text,
    request_id text,
    metadata jsonb NOT NULL DEFAULT '{}',
    occurred_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX idx_audit_resource ON audit_events(resource_type, resource_id, occurred_at DESC);
CREATE INDEX idx_audit_principal ON audit_events(principal_id, occurred_at DESC);

CREATE TABLE retrieval_documents (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    source_type text NOT NULL,
    source_id uuid NOT NULL,
    domain text NOT NULL,
    title text NOT NULL DEFAULT '',
    body text NOT NULL,
    search_vector tsvector GENERATED ALWAYS AS (
        setweight(to_tsvector('simple', coalesce(title,'')), 'A') ||
        setweight(to_tsvector('simple', coalesce(body,'')), 'B')
    ) STORED,
    partition text NOT NULL CHECK (partition IN ('FOUNDATION','GROWTH')),
    visibility text NOT NULL DEFAULT 'PRIVATE'
        CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    verification text NOT NULL,
    source_ref text,
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(source_type, source_id)
);
CREATE INDEX idx_retrieval_fts ON retrieval_documents USING gin(search_vector);
CREATE INDEX idx_retrieval_domain ON retrieval_documents(domain, verification, partition);

-- Foundation records are immutable through the runtime database role.
-- The API must use a non-owner role; only a separately controlled migration/bootstrap role
-- may bypass this trigger. This is defense in depth, not a substitute for API authorization.
CREATE FUNCTION reject_foundation_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT pg_has_role(current_user, 'amo_data_bootstrap', 'member') THEN
        IF TG_OP = 'INSERT' AND NEW.partition = 'FOUNDATION' THEN
            RAISE EXCEPTION 'runtime role cannot create foundation records';
        END IF;
        IF TG_OP IN ('UPDATE','DELETE') AND OLD.partition = 'FOUNDATION' THEN
            RAISE EXCEPTION 'runtime role cannot mutate foundation records';
        END IF;
    END IF;

    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER protect_foundation_entities
BEFORE INSERT OR UPDATE OR DELETE ON entities
FOR EACH ROW EXECUTE FUNCTION reject_foundation_mutation();

CREATE TRIGGER protect_foundation_facts
BEFORE INSERT OR UPDATE OR DELETE ON facts
FOR EACH ROW EXECUTE FUNCTION reject_foundation_mutation();

CREATE TRIGGER protect_foundation_relationships
BEFORE INSERT OR UPDATE OR DELETE ON relationships
FOR EACH ROW EXECUTE FUNCTION reject_foundation_mutation();

CREATE TRIGGER protect_foundation_timeline
BEFORE INSERT OR UPDATE OR DELETE ON timeline_events
FOR EACH ROW EXECUTE FUNCTION reject_foundation_mutation();

