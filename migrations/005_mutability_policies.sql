-- Add per-record mutation policy and enforce it independently of partition.
ALTER TABLE entities ADD COLUMN mutability text NOT NULL DEFAULT 'MUTABLE'
    CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE'));
ALTER TABLE relationships ADD COLUMN mutability text NOT NULL DEFAULT 'MUTABLE'
    CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE'));
ALTER TABLE timeline_events ADD COLUMN mutability text NOT NULL DEFAULT 'APPEND_ONLY'
    CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE'));
ALTER TABLE memory_items ADD COLUMN mutability text NOT NULL DEFAULT 'APPEND_ONLY'
    CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE'));
ALTER TABLE style_examples ADD COLUMN mutability text NOT NULL DEFAULT 'APPEND_ONLY'
    CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE'));
ALTER TABLE retrieval_documents ADD COLUMN mutability text NOT NULL DEFAULT 'MUTABLE'
    CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE'));

CREATE OR REPLACE FUNCTION reject_foundation_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    is_bootstrap boolean;
    row_partition text;
    row_mutability text;
BEGIN
    is_bootstrap := pg_has_role(current_user, 'amo_data_bootstrap', 'member');

    IF TG_OP = 'INSERT' THEN
        IF NEW.partition = 'FOUNDATION' AND NOT is_bootstrap THEN
            RAISE EXCEPTION 'runtime role cannot create foundation records';
        END IF;
        RETURN NEW;
    END IF;

    row_partition := OLD.partition;
    row_mutability := OLD.mutability;

    IF row_partition = 'FOUNDATION' AND NOT is_bootstrap THEN
        RAISE EXCEPTION 'runtime role cannot mutate foundation records';
    END IF;

    IF row_mutability IN ('IMMUTABLE','APPEND_ONLY') THEN
        RAISE EXCEPTION 'record mutation policy forbids update or delete';
    END IF;

    IF row_mutability = 'ADMIN_ONLY' AND NOT is_bootstrap THEN
        RAISE EXCEPTION 'record requires bootstrap/admin mutation capability';
    END IF;

    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END;
$$;
