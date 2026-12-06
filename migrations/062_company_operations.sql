-- Company operations layer (2026-12-06): turns the 记录式 company module
-- (units / records / profiles / members / financials) into an 运营式 one —
-- the president runs a real business cycle on it.
--
--   company_deals       经营决策流：立项(DRAFT) → 接单/批预算(APPROVED|REJECTED)
--                       → 开工(IN_PROGRESS) → 交付(DELIVERED, 应收产生) →
--                       回款(COLLECTED, 真实现金流入) → 结案(CLOSED)。
--   company_customers   市场客户（政企/行业），合同主体。
--   company_contracts   客户合同（可源自某笔 deal），签署/履行/回款状态机。
--   company_invoices    发票（挂合同或 deal），开票 → 回款核销。
--   company_payments    回款流水（APPEND_ONLY：真金白银进账，触发现金流）。
--   company_cash_events 现金流总账（APPEND_ONLY：每笔真实现金移动一条，
--                       余额 = SUM(amount)；COLLECTION/EXPENSE/PAYROLL/
--                       LOAN_IN/LOAN_REPAY/PAYABLE_PAY）。
--   company_payables    应付（PENDING → PAID，付款真扣现金）。
--   company_financings  融资/应收质押（ACTIVE → CLOSED；放款 LOAN_IN 真进现金，
--                       还款 LOAN_REPAY 真扣；质押的 deal 由 ACTIVE 融资引用）。
--
-- 组织真运作：company_units 加 budget / parent_unit_id（汇报链、预算），
-- company_members 加 salary / reports_to（谁负责什么、向谁汇报）。
--
-- Runtime role keeps no DELETE grant: lifecycle tables close via status;
-- the two money ledgers are append-only by trigger.

-- ---- customers first (contracts reference them) ----
CREATE TABLE company_customers (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_entity_id uuid NOT NULL REFERENCES entities(id),
    name text NOT NULL CHECK (length(btrim(name)) > 0),
    sector text,
    contact text,
    note text,
    status text NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE','INACTIVE')),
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
CREATE INDEX idx_company_customers_owner ON company_customers(owner_entity_id, status);

-- ---- deals (经营决策流) ----
CREATE TABLE company_deals (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_entity_id uuid NOT NULL REFERENCES entities(id),
    customer_id uuid REFERENCES company_customers(id),
    unit_id uuid REFERENCES company_units(id),
    title text NOT NULL CHECK (length(btrim(title)) > 0),
    amount numeric(16,2) NOT NULL DEFAULT 0 CHECK (amount >= 0),
    status text NOT NULL DEFAULT 'DRAFT' CHECK (status IN (
        'DRAFT','APPROVED','REJECTED','IN_PROGRESS','DELIVERED','COLLECTED',
        'CLOSED','CANCELLED')),
    decided_by text,
    decided_at timestamptz,
    decision_note text,
    delivered_at timestamptz,
    collected_at timestamptz,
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
CREATE INDEX idx_company_deals_owner ON company_deals(owner_entity_id, status);
CREATE INDEX idx_company_deals_customer ON company_deals(customer_id);

-- ---- contracts ----
CREATE TABLE company_contracts (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_entity_id uuid NOT NULL REFERENCES entities(id),
    customer_id uuid NOT NULL REFERENCES company_customers(id),
    deal_id uuid REFERENCES company_deals(id),
    title text NOT NULL CHECK (length(btrim(title)) > 0),
    amount numeric(16,2) NOT NULL DEFAULT 0 CHECK (amount >= 0),
    received numeric(16,2) NOT NULL DEFAULT 0 CHECK (received >= 0),
    status text NOT NULL DEFAULT 'DRAFT' CHECK (status IN (
        'DRAFT','SIGNED','FULFILLED','PAID','CANCELLED')),
    signed_at timestamptz,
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
CREATE INDEX idx_company_contracts_owner ON company_contracts(owner_entity_id, status);
CREATE INDEX idx_company_contracts_customer ON company_contracts(customer_id);

-- ---- invoices ----
CREATE TABLE company_invoices (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_entity_id uuid NOT NULL REFERENCES entities(id),
    contract_id uuid REFERENCES company_contracts(id),
    deal_id uuid REFERENCES company_deals(id),
    amount numeric(16,2) NOT NULL DEFAULT 0 CHECK (amount >= 0),
    status text NOT NULL DEFAULT 'ISSUED' CHECK (status IN ('ISSUED','PAID','VOID')),
    issued_on date NOT NULL DEFAULT CURRENT_DATE,
    paid_on date,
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
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX idx_company_invoices_owner ON company_invoices(owner_entity_id, status);
CREATE INDEX idx_company_invoices_contract ON company_invoices(contract_id);

-- ---- payments (回款流水, append-only) ----
CREATE TABLE company_payments (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_entity_id uuid NOT NULL REFERENCES entities(id),
    contract_id uuid REFERENCES company_contracts(id),
    invoice_id uuid REFERENCES company_invoices(id),
    amount numeric(16,2) NOT NULL CHECK (amount > 0),
    received_on date NOT NULL DEFAULT CURRENT_DATE,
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
CREATE INDEX idx_company_payments_owner ON company_payments(owner_entity_id, received_on);
CREATE INDEX idx_company_payments_contract ON company_payments(contract_id);

-- ---- cash events (现金流总账, append-only; balance = SUM(amount)) ----
CREATE TABLE company_cash_events (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_entity_id uuid NOT NULL REFERENCES entities(id),
    kind text NOT NULL CHECK (kind IN (
        'COLLECTION','EXPENSE','PAYROLL','LOAN_IN','LOAN_REPAY','PAYABLE_PAY','OTHER')),
    amount numeric(16,2) NOT NULL,
    ref_type text,
    ref_id uuid,
    unit_id uuid REFERENCES company_units(id),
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
CREATE INDEX idx_company_cash_events_owner ON company_cash_events(owner_entity_id, created_at);
CREATE INDEX idx_company_cash_events_kind ON company_cash_events(kind);

-- ---- payables (应付) ----
CREATE TABLE company_payables (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_entity_id uuid NOT NULL REFERENCES entities(id),
    vendor text NOT NULL CHECK (length(btrim(vendor)) > 0),
    amount numeric(16,2) NOT NULL DEFAULT 0 CHECK (amount >= 0),
    due_on date,
    status text NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING','PAID','CANCELLED')),
    paid_on date,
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
CREATE INDEX idx_company_payables_owner ON company_payables(owner_entity_id, status);

-- ---- financings (融资 / 应收质押) ----
CREATE TABLE company_financings (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_entity_id uuid NOT NULL REFERENCES entities(id),
    kind text NOT NULL DEFAULT 'PLEDGE_LOAN' CHECK (kind IN (
        'PLEDGE_LOAN','CREDIT_LOAN','OTHER')),
    lender text,
    principal numeric(16,2) NOT NULL DEFAULT 0 CHECK (principal >= 0),
    repaid numeric(16,2) NOT NULL DEFAULT 0 CHECK (repaid >= 0),
    status text NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE','CLOSED')),
    deal_id uuid REFERENCES company_deals(id),
    contract_id uuid REFERENCES company_contracts(id),
    taken_on date NOT NULL DEFAULT CURRENT_DATE,
    closed_on date,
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
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX idx_company_financings_owner ON company_financings(owner_entity_id, status);


-- ---- 企业文化（智慧幻方科技集团 canon：可检索/可展示/总裁可修订） ----
CREATE TABLE company_culture (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_entity_id uuid REFERENCES entities(id),
    section text NOT NULL UNIQUE,
    title text NOT NULL,
    content jsonb NOT NULL,
    sort integer NOT NULL DEFAULT 0,
    partition text NOT NULL DEFAULT 'FOUNDATION' CHECK (partition IN ('FOUNDATION','GROWTH')),
    visibility text NOT NULL DEFAULT 'PRIVATE'
        CHECK (visibility IN ('PRIVATE','RELATIONSHIP','GROUP','PUBLIC')),
    verification text NOT NULL DEFAULT 'CONFIRMED_BY_USER'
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

INSERT INTO company_culture (section, title, content, sort, partition, visibility, verification, source_ref) VALUES
    ('brand', '品牌口号',
     '{"brand": "智慧幻方，智慧无量。", "brand_en": "Wisdom Beyond Limits.", "note": "品牌层：一句话记住智慧幻方。"}'::jsonb,
     10, 'GROWTH', 'PRIVATE', 'CONFIRMED_BY_USER', 'user:corporate-culture-20261206'),
    ('manifesto', '全球宣言',
     '{"manifesto": "让世界充满 AI，让 AI 改变世界。", "manifesto_en": "AI for Everyone. AI to Change the World.", "note": "「让世界充满 AI」是经营方式，不只是广告。"}'::jsonb,
     20, 'GROWTH', 'PRIVATE', 'CONFIRMED_BY_USER', 'user:corporate-culture-20261206'),
    ('spirit', '集团精神',
     '{"spirit": "以智慧探索未知，以创新突破边界，以科技创造未来。"}'::jsonb,
     30, 'GROWTH', 'PRIVATE', 'CONFIRMED_BY_USER', 'user:corporate-culture-20261206'),
    ('pillars', '六大文化支柱',
     '{"pillars": [{"name": "智慧无量", "note": "知识无边界"}, {"name": "创新无界"}, {"name": "技术至上"}, {"name": "开放协作", "note": "人与 AI 共创"}, {"name": "追求卓越"}, {"name": "科技向善"}]}'::jsonb,
     40, 'GROWTH', 'PRIVATE', 'CONFIRMED_BY_USER', 'user:corporate-culture-20261206'),
    ('mission', '使命',
     '{"mission": "让人工智能走进世界的每一个角落，让智慧成为推动人类进步的力量。"}'::jsonb,
     50, 'GROWTH', 'PRIVATE', 'CONFIRMED_BY_USER', 'user:corporate-culture-20261206'),
    ('vision', '愿景',
     '{"vision": "成为具有全球影响力的人工智能科技集团，探索智慧的无限可能，推动人类与人工智能共同迈向新的时代。"}'::jsonb,
     60, 'GROWTH', 'PRIVATE', 'CONFIRMED_BY_USER', 'user:corporate-culture-20261206'),
    ('values', '价值观',
     '{"values": ["求真", "探索", "创造", "协作", "责任"]}'::jsonb,
     70, 'GROWTH', 'PRIVATE', 'CONFIRMED_BY_USER', 'user:corporate-culture-20261206'),
    ('internal_spirit', '内部精神',
     '{"internal_spirit": "不崇拜工具，不迷信模型，不设限于技术。", "note": "对模型保持清醒：工具好用但不崇拜，评估看实证。"}'::jsonb,
     80, 'GROWTH', 'PRIVATE', 'CONFIRMED_BY_USER', 'user:corporate-culture-20261206'),
    ('visual', '视觉方向',
     '{"visual": ["科技极简（银白/深空蓝/几何幻方）", "未来实验室", "智慧无量", "改变世界"]}'::jsonb,
     90, 'GROWTH', 'PRIVATE', 'CONFIRMED_BY_USER', 'user:corporate-culture-20261206'),
    ('ai_org', 'AI 融入组织',
     '{"ai_org": ["研发 AI 协作制度", "管理 AI 辅助决策", "员工 AI 工作伙伴", "统一智慧体协作网络"], "note": "AI 是组织成员与经营方式，不是外挂。"}'::jsonb,
     100, 'GROWTH', 'PRIVATE', 'CONFIRMED_BY_USER', 'user:corporate-culture-20261206');

-- ---- 组织真运作：预算 / 汇报链 / 薪资 ----
ALTER TABLE company_units
    ADD COLUMN budget numeric(16,2),
    ADD COLUMN parent_unit_id uuid REFERENCES company_units(id);
ALTER TABLE company_members
    ADD COLUMN salary numeric(16,2),
    ADD COLUMN reports_to uuid REFERENCES company_members(id);

-- ---- triggers ----
-- Money ledgers are append-only (corrections are compensating entries).
CREATE TRIGGER protect_company_payments_mutation
BEFORE UPDATE OR DELETE ON company_payments
FOR EACH ROW EXECUTE FUNCTION reject_domain_ledger_mutation();
CREATE TRIGGER protect_company_cash_events_mutation
BEFORE UPDATE OR DELETE ON company_cash_events
FOR EACH ROW EXECUTE FUNCTION reject_domain_ledger_mutation();

-- Storage accounting + foundation protection for every new table (same as 052/059).
DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY[
        'company_customers','company_deals','company_contracts','company_invoices',
        'company_payments','company_cash_events','company_payables','company_financings',
        'company_culture'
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