-- 055: V4-1 persona/emotion state (stable personality + emotional continuity +
-- internal/external separation). Pure additive, idempotent. Extracted from
-- src/amo_data/persona_state.py PERSONA_STATE_DDL.
--
-- Design constraints (user v4.0):
--   * personality traits are persistent, NOT regenerated per turn; FOUNDATION
--     traits immutable, slow drift only via experience-driven audit (trigger_event_ref).
--   * emotion changes are driven by experience events (trigger_event_ref NOT NULL),
--     no randomness; emotion / physical / expression are three independent facets.

CREATE TABLE IF NOT EXISTS persona_traits (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    subject_id text NOT NULL,
    trait_domain text NOT NULL
        CHECK (trait_domain IN (
            'TEMPERAMENT','HABIT','INTEREST','PREFERENCE','OPINION','BOUNDARY',
            'VOICE','RELATIONSHIP','AGENCY','WORK','PRIVACY','TRUTH')),
    trait_key text NOT NULL,
    version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
    trait_partition text NOT NULL DEFAULT 'GROWTH'
        CHECK (trait_partition IN ('FOUNDATION', 'GROWTH')),
    mutability text NOT NULL DEFAULT 'SLOW_DRIFT'
        CHECK (mutability IN ('IMMUTABLE', 'SLOW_DRIFT')),
    value jsonb NOT NULL DEFAULT '{}',
    expression_rules jsonb NOT NULL DEFAULT '{}',
    contexts jsonb NOT NULL DEFAULT '[]',
    revision integer NOT NULL DEFAULT 0 CHECK (revision >= 0),
    source_ref text NOT NULL DEFAULT '',
    verification text,
    supersedes uuid,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (subject_id, trait_key, version)
);
CREATE INDEX IF NOT EXISTS idx_persona_traits_subject_key
    ON persona_traits(subject_id, trait_key, version);

CREATE TABLE IF NOT EXISTS persona_trait_audit (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    subject_id text NOT NULL,
    trait_key text NOT NULL,
    trait_version integer NOT NULL,
    change_kind text NOT NULL
        CHECK (change_kind IN ('FOUNDATION_SEED', 'SLOW_DRIFT', 'GROWTH_VERSION')),
    old_value jsonb,
    new_value jsonb,
    delta jsonb NOT NULL DEFAULT '{}',
    trigger_event_ref text NOT NULL,
    reason text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_persona_trait_audit_subject_time
    ON persona_trait_audit(subject_id, created_at);

CREATE TABLE IF NOT EXISTS emotion_states (
    subject_id text PRIMARY KEY,
    emotion text NOT NULL DEFAULT 'calm',
    intensity real NOT NULL DEFAULT 0.1 CHECK (intensity >= 0 AND intensity <= 1),
    mood text NOT NULL DEFAULT 'steady',
    mood_pressure real NOT NULL DEFAULT 0,
    source_event_ref text NOT NULL DEFAULT '',
    since timestamptz,
    last_changed_at timestamptz,
    last_decay_at timestamptz,
    mood_updated_at timestamptz,
    changed_because text NOT NULL DEFAULT '',
    behavior_effect jsonb NOT NULL DEFAULT '{}',
    revision integer NOT NULL DEFAULT 1 CHECK (revision >= 1),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS emotion_transitions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    subject_id text NOT NULL,
    from_emotion text,
    from_intensity real,
    to_emotion text NOT NULL,
    to_intensity real NOT NULL,
    trigger_event_ref text NOT NULL,
    trigger_kind text NOT NULL DEFAULT 'experience',
    reason text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_emotion_transitions_subject_time
    ON emotion_transitions(subject_id, created_at);

CREATE TABLE IF NOT EXISTS physical_states (
    subject_id text PRIMARY KEY,
    fatigue real NOT NULL DEFAULT 0 CHECK (fatigue >= 0 AND fatigue <= 1),
    sleep_quality real CHECK (sleep_quality IS NULL OR (sleep_quality >= 0 AND sleep_quality <= 1)),
    notes text NOT NULL DEFAULT '',
    source_event_ref text NOT NULL DEFAULT '',
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS expression_styles (
    subject_id text PRIMARY KEY,
    style text NOT NULL DEFAULT 'natural',
    reason text NOT NULL DEFAULT '',
    source_ref text NOT NULL DEFAULT '',
    updated_at timestamptz NOT NULL DEFAULT now()
);
