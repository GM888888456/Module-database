-- 062：医院模块「运营式」深化（真就诊流程 / 处方药房 / 依从性 / 预警 / 档案深化）。
--
-- 在 059（档案 / 就诊 / 服药记录）之上把「记录式」补成「运营式」：
--
--   medical_visits  增加就诊流程状态机列：
--                   REGISTERED(挂号)→TRIAGED(分诊)→IN_CONSULT(就诊)→
--                   PRESCRIBED(开方)→DISPENSED(取药)→FOLLOWUP_DUE(复查)→CLOSED，
--                   以及分诊记录 / 复查预约 / 关闭时间。
--   health_profiles 增加家族史 / 手术史 / 体检报告（jsonb 列表），
--                   供医生在接诊时调用（clinical-summary）。
--   prescriptions   处方（一次就诊可开一张；ACTIVE→DISPENSED/CANCELLED）。
--   prescription_items 处方明细（药名/剂量/频次/途径/数量/是否已发药）。
--                   取药时明细标记已发，并同步生成 medications 在用记录
--                   （source_ref='prescription:<id>'），打通
--                   处方→药房→服药提醒→依从性 链路。
--
-- 治理列与 052/059 同构；容量记账与 foundation 保护沿用通用触发器；
-- grant_runtime 的 ALL TABLES 授权自动覆盖。

-- ---------------------------------------------------------------------------
-- 就诊流程状态机
-- ---------------------------------------------------------------------------
ALTER TABLE medical_visits
    ADD COLUMN IF NOT EXISTS visit_status text NOT NULL DEFAULT 'REGISTERED'
        CHECK (visit_status IN (
            'REGISTERED','TRIAGED','IN_CONSULT','PRESCRIBED','DISPENSED','FOLLOWUP_DUE','CLOSED')),
    ADD COLUMN IF NOT EXISTS triage_note text,
    ADD COLUMN IF NOT EXISTS triaged_at timestamptz,
    ADD COLUMN IF NOT EXISTS followup_on date,
    ADD COLUMN IF NOT EXISTS followup_note text,
    ADD COLUMN IF NOT EXISTS closed_at timestamptz;

CREATE INDEX IF NOT EXISTS idx_medical_visits_status
    ON medical_visits(owner_entity_id, visit_status);

-- ---------------------------------------------------------------------------
-- 健康档案深化：家族史 / 手术史 / 体检报告
-- ---------------------------------------------------------------------------
ALTER TABLE health_profiles
    ADD COLUMN IF NOT EXISTS family_history text[] NOT NULL DEFAULT '{}',
    ADD COLUMN IF NOT EXISTS surgical_history text[] NOT NULL DEFAULT '{}',
    ADD COLUMN IF NOT EXISTS checkup_reports jsonb NOT NULL DEFAULT '[]';

-- ---------------------------------------------------------------------------
-- 处方与药房
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS prescriptions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    visit_id uuid REFERENCES medical_visits(id),
    owner_entity_id uuid NOT NULL REFERENCES entities(id),
    status text NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE','DISPENSED','CANCELLED')),
    prescribed_on date NOT NULL DEFAULT CURRENT_DATE,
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
CREATE INDEX IF NOT EXISTS idx_prescriptions_owner
    ON prescriptions(owner_entity_id, status);
CREATE INDEX IF NOT EXISTS idx_prescriptions_visit
    ON prescriptions(visit_id);

CREATE TABLE IF NOT EXISTS prescription_items (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    prescription_id uuid NOT NULL REFERENCES prescriptions(id),
    medication_id uuid REFERENCES medications(id),
    name text NOT NULL CHECK (length(btrim(name)) > 0),
    dosage text,
    frequency text,
    route text,
    quantity integer NOT NULL DEFAULT 1 CHECK (quantity >= 0),
    dispensed boolean NOT NULL DEFAULT false,
    dispensed_at timestamptz,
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
CREATE INDEX IF NOT EXISTS idx_prescription_items_rx
    ON prescription_items(prescription_id);

-- 处方与就诊同 owner（visit_id 可空：院外处方）。
CREATE OR REPLACE FUNCTION validate_prescription_owner() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE visit_owner uuid;
BEGIN
    IF NEW.visit_id IS NOT NULL THEN
        SELECT owner_entity_id INTO visit_owner FROM medical_visits WHERE id = NEW.visit_id;
        IF visit_owner IS NOT NULL AND visit_owner IS DISTINCT FROM NEW.owner_entity_id THEN
            RAISE EXCEPTION 'prescription owner mismatch with visit';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;
DROP TRIGGER IF EXISTS validate_prescription_owner ON prescriptions;
CREATE TRIGGER validate_prescription_owner
BEFORE INSERT OR UPDATE ON prescriptions
FOR EACH ROW EXECUTE FUNCTION validate_prescription_owner();

-- 容量记账 + foundation 保护（与 052/059 同一套通用触发器函数）。
DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY[
        'prescriptions','prescription_items'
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