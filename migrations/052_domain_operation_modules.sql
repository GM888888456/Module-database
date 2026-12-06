-- Domain operation modules for banking (finance), hospital (health) and company.
-- These give the five plugins a complete, versioned operational surface on top of
-- the generic cognitive model. Every table is owner-scoped, carries the standard
-- governance columns (partition / visibility / verification / mutability /
-- reality_mode / source), is counted against the 1024 MB knowledge budget, and is
-- protected against runtime foundation writes.
--
-- Ledger tables (financial_transactions, health_records, company_records) are
-- append-only at the database level: corrections are new compensating records,
-- never in-place edits. State tables (financial_accounts, medical_appointments,
-- medications, company_units) are mutable so status can transition.

-- ---------------------------------------------------------------------------
-- Banking / finance
-- ---------------------------------------------------------------------------
CREATE TABLE financial_accounts (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_entity_id uuid NOT NULL REFERENCES entities(id),
    account_name text NOT NULL CHECK (length(btrim(account_name)) > 0),
    institution text,
    account_type text NOT NULL DEFAULT 'OTHER' CHECK (account_type IN (
        'SAVINGS','CHECKING','CREDIT','CREDIT_CARD','DIGITAL_WALLET',
        'INVESTMENT','LOAN','ESCROW','OTHER')),
    currency text NOT NULL DEFAULT 'CNY' CHECK (currency ~ '^[A-Z]{3}$'),
    balance_cents bigint NOT NULL DEFAULT 0,
    status text NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE','FROZEN','CLOSED')),
    opened_on date,
    partition text NOT NULL DEFAULT 'GROWTH' CHECK (partition IN ('FOUNDATION','GROWTH')),
    visibility text NOT NULL DEFAULT 'PRIVATE'
        CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    verification text NOT NULL DEFAULT 'UNCONFIRMED' CHECK (verification IN (
        'CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN','OBSERVED','PROPOSED',
        'UNCONFIRMED','INFERRED','DISPUTED','SUPERSEDED','REJECTED')),
    mutability text NOT NULL DEFAULT 'MUTABLE'
        CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
    reality_mode text NOT NULL DEFAULT 'USER_ASSERTED' CHECK (reality_mode IN (
        'REAL_WORLD_SOURCE','FICTIONAL_CANON','FICTIONAL_PROPOSAL',
        'USER_ASSERTED','TOOL_OBSERVED')),
    source_type text NOT NULL DEFAULT 'PLUGIN_EVENT',
    source_ref text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX idx_financial_accounts_owner ON financial_accounts(owner_entity_id, status);

CREATE TABLE financial_transactions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_entity_id uuid NOT NULL REFERENCES entities(id),
    account_id uuid NOT NULL REFERENCES financial_accounts(id),
    transaction_type text NOT NULL CHECK (transaction_type IN (
        'INCOME','EXPENSE','TRANSFER','REFUND','PAYMENT','REVERSAL','OTHER')),
    amount_cents bigint NOT NULL CHECK (amount_cents >= 0),
    currency text NOT NULL DEFAULT 'CNY' CHECK (currency ~ '^[A-Z]{3}$'),
    counterparty text,
    category text,
    transaction_at timestamptz NOT NULL DEFAULT now(),
    note text,
    reverses_transaction_id uuid REFERENCES financial_transactions(id),
    partition text NOT NULL DEFAULT 'GROWTH' CHECK (partition IN ('FOUNDATION','GROWTH')),
    visibility text NOT NULL DEFAULT 'PRIVATE'
        CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    verification text NOT NULL DEFAULT 'UNCONFIRMED' CHECK (verification IN (
        'CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN','OBSERVED','PROPOSED',
        'UNCONFIRMED','INFERRED','DISPUTED','SUPERSEDED','REJECTED')),
    mutability text NOT NULL DEFAULT 'APPEND_ONLY'
        CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
    reality_mode text NOT NULL DEFAULT 'USER_ASSERTED' CHECK (reality_mode IN (
        'REAL_WORLD_SOURCE','FICTIONAL_CANON','FICTIONAL_PROPOSAL',
        'USER_ASSERTED','TOOL_OBSERVED')),
    source_type text NOT NULL DEFAULT 'PLUGIN_EVENT',
    source_ref text,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX idx_financial_transactions_account ON financial_transactions(account_id, transaction_at);
CREATE INDEX idx_financial_transactions_owner ON financial_transactions(owner_entity_id, transaction_at);

-- ---------------------------------------------------------------------------
-- Hospital / health
-- ---------------------------------------------------------------------------
CREATE TABLE health_records (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_entity_id uuid NOT NULL REFERENCES entities(id),
    record_type text NOT NULL CHECK (record_type IN (
        'DIAGNOSIS','SYMPTOM','ALLERGY','SURGERY','MEDICATION_HISTORY',
        'IMMUNIZATION','FOLLOWUP','LAB_RESULT','INSURANCE','OTHER')),
    title text NOT NULL CHECK (length(btrim(title)) > 0),
    description text,
    institution text,
    department text,
    recorded_on date,
    occurred_on date,
    partition text NOT NULL DEFAULT 'GROWTH' CHECK (partition IN ('FOUNDATION','GROWTH')),
    visibility text NOT NULL DEFAULT 'PRIVATE'
        CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    verification text NOT NULL DEFAULT 'UNCONFIRMED' CHECK (verification IN (
        'CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN','OBSERVED','PROPOSED',
        'UNCONFIRMED','INFERRED','DISPUTED','SUPERSEDED','REJECTED')),
    mutability text NOT NULL DEFAULT 'APPEND_ONLY'
        CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
    reality_mode text NOT NULL DEFAULT 'USER_ASSERTED' CHECK (reality_mode IN (
        'REAL_WORLD_SOURCE','FICTIONAL_CANON','FICTIONAL_PROPOSAL',
        'USER_ASSERTED','TOOL_OBSERVED')),
    source_type text NOT NULL DEFAULT 'PLUGIN_EVENT',
    source_ref text,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX idx_health_records_owner ON health_records(owner_entity_id, recorded_on);

CREATE TABLE medical_appointments (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_entity_id uuid NOT NULL REFERENCES entities(id),
    appointment_at timestamptz NOT NULL,
    department text,
    doctor text,
    institution text,
    status text NOT NULL DEFAULT 'SCHEDULED' CHECK (status IN (
        'SCHEDULED','CONFIRMED','COMPLETED','CANCELLED','NO_SHOW')),
    note text,
    partition text NOT NULL DEFAULT 'GROWTH' CHECK (partition IN ('FOUNDATION','GROWTH')),
    visibility text NOT NULL DEFAULT 'PRIVATE'
        CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    verification text NOT NULL DEFAULT 'UNCONFIRMED' CHECK (verification IN (
        'CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN','OBSERVED','PROPOSED',
        'UNCONFIRMED','INFERRED','DISPUTED','SUPERSEDED','REJECTED')),
    mutability text NOT NULL DEFAULT 'MUTABLE'
        CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
    reality_mode text NOT NULL DEFAULT 'USER_ASSERTED' CHECK (reality_mode IN (
        'REAL_WORLD_SOURCE','FICTIONAL_CANON','FICTIONAL_PROPOSAL',
        'USER_ASSERTED','TOOL_OBSERVED')),
    source_type text NOT NULL DEFAULT 'PLUGIN_EVENT',
    source_ref text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX idx_medical_appointments_owner ON medical_appointments(owner_entity_id, appointment_at);

CREATE TABLE medications (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_entity_id uuid NOT NULL REFERENCES entities(id),
    name text NOT NULL CHECK (length(btrim(name)) > 0),
    dosage text,
    frequency text,
    route text,
    started_on date,
    ended_on date,
    status text NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE','COMPLETED','PAUSED','DISCONTINUED')),
    partition text NOT NULL DEFAULT 'GROWTH' CHECK (partition IN ('FOUNDATION','GROWTH')),
    visibility text NOT NULL DEFAULT 'PRIVATE'
        CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    verification text NOT NULL DEFAULT 'UNCONFIRMED' CHECK (verification IN (
        'CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN','OBSERVED','PROPOSED',
        'UNCONFIRMED','INFERRED','DISPUTED','SUPERSEDED','REJECTED')),
    mutability text NOT NULL DEFAULT 'MUTABLE'
        CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
    reality_mode text NOT NULL DEFAULT 'USER_ASSERTED' CHECK (reality_mode IN (
        'REAL_WORLD_SOURCE','FICTIONAL_CANON','FICTIONAL_PROPOSAL',
        'USER_ASSERTED','TOOL_OBSERVED')),
    source_type text NOT NULL DEFAULT 'PLUGIN_EVENT',
    source_ref text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX idx_medications_owner ON medications(owner_entity_id, status);

-- ---------------------------------------------------------------------------
-- Company / organization operations
-- ---------------------------------------------------------------------------
CREATE TABLE company_units (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_entity_id uuid NOT NULL REFERENCES entities(id),
    organization_entity_id uuid REFERENCES entities(id),
    unit_name text NOT NULL CHECK (length(btrim(unit_name)) > 0),
    unit_type text NOT NULL DEFAULT 'DEPARTMENT' CHECK (unit_type IN (
        'DEPARTMENT','TEAM','PRODUCT','PROJECT','BRANCH','COMMITTEE','OTHER')),
    lead_person text,
    status text NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE','INACTIVE','DISSOLVED')),
    partition text NOT NULL DEFAULT 'GROWTH' CHECK (partition IN ('FOUNDATION','GROWTH')),
    visibility text NOT NULL DEFAULT 'PRIVATE'
        CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    verification text NOT NULL DEFAULT 'UNCONFIRMED' CHECK (verification IN (
        'CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN','OBSERVED','PROPOSED',
        'UNCONFIRMED','INFERRED','DISPUTED','SUPERSEDED','REJECTED')),
    mutability text NOT NULL DEFAULT 'MUTABLE'
        CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
    reality_mode text NOT NULL DEFAULT 'USER_ASSERTED' CHECK (reality_mode IN (
        'REAL_WORLD_SOURCE','FICTIONAL_CANON','FICTIONAL_PROPOSAL',
        'USER_ASSERTED','TOOL_OBSERVED')),
    source_type text NOT NULL DEFAULT 'PLUGIN_EVENT',
    source_ref text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX idx_company_units_owner ON company_units(owner_entity_id, status);

CREATE TABLE company_records (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_entity_id uuid NOT NULL REFERENCES entities(id),
    unit_id uuid REFERENCES company_units(id),
    record_type text NOT NULL CHECK (record_type IN (
        'MILESTONE','DECISION','FUNDRAISING','PARTNERSHIP','HIRING','PRODUCT_RELEASE',
        'FINANCE','LEGAL','OTHER')),
    title text NOT NULL CHECK (length(btrim(title)) > 0),
    description text,
    recorded_on date,
    partition text NOT NULL DEFAULT 'GROWTH' CHECK (partition IN ('FOUNDATION','GROWTH')),
    visibility text NOT NULL DEFAULT 'PRIVATE'
        CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    verification text NOT NULL DEFAULT 'UNCONFIRMED' CHECK (verification IN (
        'CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN','OBSERVED','PROPOSED',
        'UNCONFIRMED','INFERRED','DISPUTED','SUPERSEDED','REJECTED')),
    mutability text NOT NULL DEFAULT 'APPEND_ONLY'
        CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
    reality_mode text NOT NULL DEFAULT 'USER_ASSERTED' CHECK (reality_mode IN (
        'REAL_WORLD_SOURCE','FICTIONAL_CANON','FICTIONAL_PROPOSAL',
        'USER_ASSERTED','TOOL_OBSERVED')),
    source_type text NOT NULL DEFAULT 'PLUGIN_EVENT',
    source_ref text,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX idx_company_records_owner ON company_records(owner_entity_id, recorded_on);

-- ---------------------------------------------------------------------------
-- Owner consistency: a transaction must belong to an account of the same owner.
-- ---------------------------------------------------------------------------
CREATE FUNCTION validate_financial_transaction_owner() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE account_owner uuid;
BEGIN
    SELECT owner_entity_id INTO account_owner FROM financial_accounts WHERE id = NEW.account_id;
    IF account_owner IS DISTINCT FROM NEW.owner_entity_id THEN
        RAISE EXCEPTION 'financial transaction owner mismatch with account';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER validate_financial_transaction_owner
BEFORE INSERT OR UPDATE ON financial_transactions
FOR EACH ROW EXECUTE FUNCTION validate_financial_transaction_owner();

-- ---------------------------------------------------------------------------
-- Append-only protection for ledger tables (corrections are new records).
-- ---------------------------------------------------------------------------
CREATE FUNCTION reject_domain_ledger_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'domain ledger is append-only; add a compensating record';
END;
$$;
CREATE TRIGGER protect_financial_transactions_mutation
BEFORE UPDATE OR DELETE ON financial_transactions
FOR EACH ROW EXECUTE FUNCTION reject_domain_ledger_mutation();
CREATE TRIGGER protect_health_records_mutation
BEFORE UPDATE OR DELETE ON health_records
FOR EACH ROW EXECUTE FUNCTION reject_domain_ledger_mutation();
CREATE TRIGGER protect_company_records_mutation
BEFORE UPDATE OR DELETE ON company_records
FOR EACH ROW EXECUTE FUNCTION reject_domain_ledger_mutation();

-- ---------------------------------------------------------------------------
-- Capacity accounting + foundation protection for every new table.
-- ---------------------------------------------------------------------------
DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY[
        'financial_accounts','financial_transactions',
        'health_records','medical_appointments','medications',
        'company_units','company_records'
    ] LOOP
        EXECUTE format(
            'CREATE TRIGGER account_knowledge_storage_%I BEFORE INSERT OR UPDATE OR DELETE ON %I '
            'FOR EACH ROW EXECUTE FUNCTION account_knowledge_storage()', t, t);
        EXECUTE format(
            'CREATE TRIGGER protect_foundation_%I BEFORE UPDATE OR DELETE ON %I '
            'FOR EACH ROW EXECUTE FUNCTION reject_foundation_mutation()', t, t);
    END LOOP;
END;
$$;
