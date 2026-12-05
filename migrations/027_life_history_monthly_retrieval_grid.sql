-- Additive fine-grained monthly memory layer; preserve the original immutable 81-period scaffold.
CREATE TABLE life_history_monthly_periods (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_entity_id uuid NOT NULL REFERENCES entities(id),
    slot_id text NOT NULL,
    period_order integer NOT NULL CHECK (period_order BETWEEN 0 AND 311),
    age_year integer NOT NULL CHECK (age_year BETWEEN 0 AND 25),
    month_in_age integer NOT NULL CHECK (month_in_age BETWEEN 1 AND 12),
    label text NOT NULL,
    period_data jsonb NOT NULL DEFAULT '{}',
    partition text NOT NULL DEFAULT 'FOUNDATION' CHECK (partition IN ('FOUNDATION','GROWTH')),
    visibility text NOT NULL DEFAULT 'PRIVATE' CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    mutability text NOT NULL DEFAULT 'IMMUTABLE' CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
    source_ref text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(owner_entity_id, slot_id),
    UNIQUE(owner_entity_id, period_order),
    UNIQUE(owner_entity_id, age_year, month_in_age)
);
CREATE INDEX idx_life_history_monthly_owner_age
    ON life_history_monthly_periods(owner_entity_id, age_year, month_in_age);

CREATE TABLE life_history_retrieval_points (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_entity_id uuid NOT NULL REFERENCES entities(id),
    monthly_period_id uuid NOT NULL REFERENCES life_history_monthly_periods(id),
    point_id text NOT NULL,
    dimension text NOT NULL,
    prompt_data jsonb NOT NULL,
    status text NOT NULL DEFAULT 'UNPOPULATED'
        CHECK (status IN ('UNPOPULATED','CANDIDATE','PARTIAL','SOURCED','USER_CONFIRMED','NOT_APPLICABLE')),
    verification text NOT NULL DEFAULT 'UNKNOWN'
        CHECK (verification IN ('UNKNOWN','PROPOSED','SOURCED','CONFIRMED_BY_USER','DISPUTED','SUPERSEDED')),
    evidence_refs text[] NOT NULL DEFAULT '{}',
    source_ref text NOT NULL,
    partition text NOT NULL DEFAULT 'GROWTH' CHECK (partition IN ('FOUNDATION','GROWTH')),
    visibility text NOT NULL DEFAULT 'PRIVATE' CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    mutability text NOT NULL DEFAULT 'MUTABLE' CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(owner_entity_id, point_id)
);
CREATE INDEX idx_life_history_retrieval_dimension
    ON life_history_retrieval_points(owner_entity_id, dimension, status);
CREATE INDEX idx_life_history_retrieval_period
    ON life_history_retrieval_points(monthly_period_id, dimension);

CREATE TRIGGER account_knowledge_storage_life_history_monthly_periods
BEFORE INSERT OR UPDATE OR DELETE ON life_history_monthly_periods
FOR EACH ROW EXECUTE FUNCTION account_knowledge_storage();
CREATE TRIGGER account_knowledge_storage_life_history_retrieval_points
BEFORE INSERT OR UPDATE OR DELETE ON life_history_retrieval_points
FOR EACH ROW EXECUTE FUNCTION account_knowledge_storage();

CREATE TRIGGER protect_foundation_life_history_monthly_periods
BEFORE INSERT OR UPDATE OR DELETE ON life_history_monthly_periods
FOR EACH ROW EXECUTE FUNCTION reject_foundation_mutation();
CREATE TRIGGER protect_foundation_life_history_retrieval_points
BEFORE INSERT OR UPDATE OR DELETE ON life_history_retrieval_points
FOR EACH ROW EXECUTE FUNCTION reject_foundation_mutation();

COMMENT ON TABLE life_history_monthly_periods IS
'312 relative age-month capture positions from age 0 through age 25; not a claim that events occurred.';
COMMENT ON TABLE life_history_retrieval_points IS
'5,616 retrieval prompts (18 per month); prompt slots are not autobiographical facts.';
