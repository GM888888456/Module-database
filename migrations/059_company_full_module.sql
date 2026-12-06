-- Full company module (2026-12-06): complements migration 052
-- (company_units + company_records) with the pieces the 简易版 lacked:
--
--   company_profiles   one MUTABLE profile per owner entity — 公司详情
--                      (company_name / industry / scale / headcount /
--                       status / founded_on / hq / description).
--   company_members    MUTABLE roster — 公司成员/角色 (name / role /
--                       unit_id / person_entity_id / status lifecycle).
--                       Removal is a status transition to LEFT: the runtime
--                       role has no DELETE grant (grant_runtime policy), so
--                       CRUD "D" is lifecycle-based, audit-logged.
--   company_financials APPEND_ONLY period ledger — 经营数据 (revenue / cost
--                       per YYYY-MM period; profit is derived
--                       revenue - cost, never stored). Corrections are new
--                       rows; summaries take the latest row per period.
--
-- company_records gains amount + currency so 市场/业务 records (fundraising,
-- partnership, finance, ...) can carry money. Additive columns only; the
-- append-only trigger on company_records is untouched.

CREATE TABLE company_profiles (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_entity_id uuid NOT NULL REFERENCES entities(id),
    company_name text NOT NULL CHECK (length(btrim(company_name)) > 0),
    industry text,
    scale text,
    headcount integer CHECK (headcount IS NULL OR headcount >= 0),
    status text NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE','INACTIVE','DISSOLVED')),
    founded_on date,
    hq text,
    description text,
    partition text NOT NULL DEFAULT 'GROWTH' CHECK (partition IN ('FOUNDATION','GROWTH')),
    visibility text NOT NULL DEFAULT 'PRIVATE'
        CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    verification text NOT NULL DEFAULT 'UNCONFIRMED'
        CHECK (verification IN ('CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN','OBSERVED','PROPOSED',
                                'UNCONFIRMED','INFERRED','DISPUTED','SUPERSEDED','REJECTED')),
    mutability text NOT NULL DEFAULT 'MUTABLE'
        CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
    reality_mode text NOT NULL DEFAULT 'USER_ASSERTED'
        CHECK (reality_mode IN ('REAL_WORLD_SOURCE','FICTIONAL_CANON','FICTIONAL_PROPOSAL',
                                'USER_ASSERTED','TOOL_OBSERVED')),
    source_type text NOT NULL DEFAULT 'PLUGIN_EVENT',
    source_ref text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
-- One profile per owner entity: POST /v1/company/profile upserts on conflict.
CREATE UNIQUE INDEX uq_company_profiles_owner ON company_profiles(owner_entity_id);
CREATE INDEX idx_company_profiles_owner_status ON company_profiles(owner_entity_id, status);

CREATE TABLE company_members (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_entity_id uuid NOT NULL REFERENCES entities(id),
    unit_id uuid REFERENCES company_units(id),
    person_entity_id uuid REFERENCES entities(id),
    name text NOT NULL CHECK (length(btrim(name)) > 0),
    role text,
    status text NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE','INACTIVE','LEFT')),
    joined_on date,
    note text,
    partition text NOT NULL DEFAULT 'GROWTH' CHECK (partition IN ('FOUNDATION','GROWTH')),
    visibility text NOT NULL DEFAULT 'PRIVATE'
        CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    verification text NOT NULL DEFAULT 'UNCONFIRMED'
        CHECK (verification IN ('CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN','OBSERVED','PROPOSED',
                                'UNCONFIRMED','INFERRED','DISPUTED','SUPERSEDED','REJECTED')),
    mutability text NOT NULL DEFAULT 'MUTABLE'
        CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
    reality_mode text NOT NULL DEFAULT 'USER_ASSERTED'
        CHECK (reality_mode IN ('REAL_WORLD_SOURCE','FICTIONAL_CANON','FICTIONAL_PROPOSAL',
                                'USER_ASSERTED','TOOL_OBSERVED')),
    source_type text NOT NULL DEFAULT 'PLUGIN_EVENT',
    source_ref text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX idx_company_members_owner ON company_members(owner_entity_id, status);
CREATE INDEX idx_company_members_unit ON company_members(unit_id);

CREATE TABLE company_financials (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_entity_id uuid NOT NULL REFERENCES entities(id),
    unit_id uuid REFERENCES company_units(id),
    period text NOT NULL CHECK (period ~ '^[0-9]{4}-(0[1-9]|1[0-2])$'),
    revenue numeric(16,2) NOT NULL DEFAULT 0,
    cost numeric(16,2) NOT NULL DEFAULT 0,
    currency text NOT NULL DEFAULT 'CNY',
    note text,
    partition text NOT NULL DEFAULT 'GROWTH' CHECK (partition IN ('FOUNDATION','GROWTH')),
    visibility text NOT NULL DEFAULT 'PRIVATE'
        CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    verification text NOT NULL DEFAULT 'UNCONFIRMED'
        CHECK (verification IN ('CONFIRMED_BY_USER','CONFIRMED_BY_ADMIN','OBSERVED','PROPOSED',
                                'UNCONFIRMED','INFERRED','DISPUTED','SUPERSEDED','REJECTED')),
    mutability text NOT NULL DEFAULT 'APPEND_ONLY'
        CHECK (mutability IN ('IMMUTABLE','ADMIN_ONLY','APPEND_ONLY','MUTABLE')),
    reality_mode text NOT NULL DEFAULT 'USER_ASSERTED'
        CHECK (reality_mode IN ('REAL_WORLD_SOURCE','FICTIONAL_CANON','FICTIONAL_PROPOSAL',
                                'USER_ASSERTED','TOOL_OBSERVED')),
    source_type text NOT NULL DEFAULT 'PLUGIN_EVENT',
    source_ref text,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX idx_company_financials_owner ON company_financials(owner_entity_id, period);
CREATE INDEX idx_company_financials_unit ON company_financials(unit_id);

-- 市场/业务 records carry money: additive columns, defaults keep old rows valid.
ALTER TABLE company_records
    ADD COLUMN amount numeric(16,2),
    ADD COLUMN currency text NOT NULL DEFAULT 'CNY';

-- Append-only protection for the financial ledger (same rule as company_records).
CREATE TRIGGER protect_company_financials_mutation
BEFORE UPDATE OR DELETE ON company_financials
FOR EACH ROW EXECUTE FUNCTION reject_domain_ledger_mutation();

-- Storage accounting + foundation protection for the new tables (same as 052).
DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY[
        'company_profiles','company_members','company_financials'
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