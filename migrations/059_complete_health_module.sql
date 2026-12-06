-- 059：医院 / 健康模块补全（健康档案、就诊历史、服药记录）。
--
-- 052 已有 health_records（只追加病历台账）、medical_appointments、medications；
-- 本迁移补齐「完整版」健康模块缺的三块：
--
--   health_profiles   每位 owner 一份的健康档案（血型 / 慢性病 / 过敏 /
--                     常去机构与医生 / 紧急联系人），MUTABLE，PUT 语义 upsert。
--   medical_visits    就诊历史（就诊日期 / 机构 / 科室 / 医生 / 主诉 / 诊断 /
--                     治疗方案 / 用药清单 jsonb / 费用与医保分摊）。MUTABLE：
--                     就诊事实允许事后补录与更正（audit_events 留痕）；
--                     需要追溯链的结论性记录仍走 health_records 台账。
--   medication_doses  用药提醒的执行记录（应服时段 / 实服时间 /
--                     TAKEN|SKIPPED|MISSED|LATE），让 reminders 可闭环。
--
-- 治理列与 052 同构（partition / visibility / verification / mutability /
-- reality_mode / source_type / source_ref），容量记账与 foundation 保护
-- 触发器沿用 050/051 的通用函数；grant_runtime 的 ALL TABLES 授权自动覆盖。

CREATE TABLE IF NOT EXISTS health_profiles (
    owner_entity_id uuid PRIMARY KEY REFERENCES entities(id),
    blood_type text,
    chronic_conditions text[] NOT NULL DEFAULT '{}',
    known_allergies text[] NOT NULL DEFAULT '{}',
    primary_institution text,
    primary_doctor text,
    emergency_contact_name text,
    emergency_contact_phone text,
    notes text,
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

CREATE TABLE IF NOT EXISTS medical_visits (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_entity_id uuid NOT NULL REFERENCES entities(id),
    visited_on date NOT NULL DEFAULT CURRENT_DATE,
    institution text,
    department text,
    doctor text,
    complaint text,
    diagnosis text,
    treatment_plan text,
    medicines jsonb NOT NULL DEFAULT '[]',
    total_cost_cents integer NOT NULL DEFAULT 0 CHECK (total_cost_cents >= 0),
    reimbursed_cents integer NOT NULL DEFAULT 0 CHECK (reimbursed_cents >= 0),
    self_pay_cents integer NOT NULL DEFAULT 0 CHECK (self_pay_cents >= 0),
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
CREATE INDEX IF NOT EXISTS idx_medical_visits_owner
    ON medical_visits(owner_entity_id, visited_on);

CREATE TABLE IF NOT EXISTS medication_doses (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    medication_id uuid NOT NULL REFERENCES medications(id),
    owner_entity_id uuid NOT NULL REFERENCES entities(id),
    scheduled_for timestamptz,
    taken_at timestamptz,
    outcome text NOT NULL DEFAULT 'TAKEN' CHECK (outcome IN (
        'TAKEN','SKIPPED','MISSED','LATE')),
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
CREATE INDEX IF NOT EXISTS idx_medication_doses_medication
    ON medication_doses(medication_id, created_at);
CREATE INDEX IF NOT EXISTS idx_medication_doses_owner
    ON medication_doses(owner_entity_id, created_at);

-- 服药记录与药物同 owner（防串档）。
CREATE OR REPLACE FUNCTION validate_medication_dose_owner() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE med_owner uuid;
BEGIN
    SELECT owner_entity_id INTO med_owner FROM medications WHERE id = NEW.medication_id;
    IF med_owner IS DISTINCT FROM NEW.owner_entity_id THEN
        RAISE EXCEPTION 'medication dose owner mismatch with medication';
    END IF;
    RETURN NEW;
END;
$$;
DROP TRIGGER IF EXISTS validate_medication_dose_owner ON medication_doses;
CREATE TRIGGER validate_medication_dose_owner
BEFORE INSERT OR UPDATE ON medication_doses
FOR EACH ROW EXECUTE FUNCTION validate_medication_dose_owner();

-- 容量记账 + foundation 保护（与 052 同一套通用触发器函数）。
DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY[
        'health_profiles','medical_visits','medication_doses'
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