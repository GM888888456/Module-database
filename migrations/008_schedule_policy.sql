-- Add explicit policy/provenance metadata to database-driven schedules.
ALTER TABLE schedules
    ADD COLUMN partition text NOT NULL DEFAULT 'GROWTH'
        CHECK (partition IN ('FOUNDATION','GROWTH')),
    ADD COLUMN visibility text NOT NULL DEFAULT 'PRIVATE'
        CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    ADD COLUMN verification text NOT NULL DEFAULT 'UNCONFIRMED'
        CHECK (verification IN (
            'CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN','OBSERVED','PROPOSED',
            'UNCONFIRMED','INFERRED','DISPUTED','SUPERSEDED','REJECTED'
        )),
    ADD COLUMN mutability text NOT NULL DEFAULT 'MUTABLE'
        CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
    ADD COLUMN source_type text NOT NULL DEFAULT 'PLUGIN_EVENT',
    ADD COLUMN source_ref text;

CREATE TRIGGER protect_schedule_policy
BEFORE INSERT OR UPDATE OR DELETE ON schedules
FOR EACH ROW EXECUTE FUNCTION reject_foundation_mutation();
