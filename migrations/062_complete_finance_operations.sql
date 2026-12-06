-- 062：银行模块运营式深化——真信贷（贷款全流程 + 授信额度）、贷款↔账本联动、对账支撑。
--
-- 在 060（标签 / 转账双分录 / 预算）基础上，把「记录式」账本深化成「运营式」银行：
--
--   financial_credit_lines   授信额度（owner=银行 × 借款方）：limit / used / available；
--                            贷款放款占用、还款结清释放，超额度审批拦截。
--   financial_loans          贷款全生命周期状态机：
--                            APPLIED → UNDER_REVIEW → APPROVED / REJECTED
--                            → DISBURSED → REPAYING → SETTLED / DEFAULTED / WRITTEN_OFF；
--                            本金 / 核准额 / 利率(bp) / 期限 / 未结本金 / 未结利息 /
--                            已还本 / 已还息；loan_type 含 RECEIVABLE_PLEDGE（应收质押
--                            融资）、FACTORING（保理）、MORTGAGE（抵押）、LINE（循环）。
--   financial_transactions.loan_id  贷款↔账本联动：放款 / 还款落账时关联贷款（可空）。
--   transaction_type 扩      LOAN_DISBURSE（流出，放款出账）/ LOAN_REPAYMENT（流入，还款入账）。
--
-- 治理列与 052/059/060 同构（partition / visibility / verification / mutability /
-- reality_mode / source_type / source_ref），MUTABLE 便于状态机推进（audit_events 留痕）；
-- 容量记账与 foundation 保护触发器沿用 040/050 通用函数；grant_runtime 的 ALL TABLES
-- 授权自动覆盖新表。全部 IF NOT EXISTS / 动态约束发现，幂等可重跑。

-- ── 1. 授信额度 ─────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS financial_credit_lines (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_entity_id uuid NOT NULL REFERENCES entities(id),
    borrower_entity_id uuid REFERENCES entities(id),
    line_name text NOT NULL CHECK (length(btrim(line_name)) > 0),
    limit_cents bigint NOT NULL DEFAULT 0 CHECK (limit_cents >= 0),
    used_cents bigint NOT NULL DEFAULT 0 CHECK (used_cents >= 0),
    currency text NOT NULL DEFAULT 'CNY' CHECK (currency ~ '^[A-Z]{3}$'),
    status text NOT NULL DEFAULT 'ACTIVE' CHECK (status IN (
        'ACTIVE','FROZEN','CLOSED','EXPIRED')),
    expires_on date,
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
CREATE INDEX IF NOT EXISTS idx_financial_credit_lines_owner
    ON financial_credit_lines(owner_entity_id, status);
CREATE INDEX IF NOT EXISTS idx_financial_credit_lines_borrower
    ON financial_credit_lines(borrower_entity_id);

-- ── 2. 贷款全生命周期 ───────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS financial_loans (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_entity_id uuid NOT NULL REFERENCES entities(id),
    borrower_entity_id uuid REFERENCES entities(id),
    credit_line_id uuid REFERENCES financial_credit_lines(id),
    loan_name text NOT NULL CHECK (length(btrim(loan_name)) > 0),
    loan_type text NOT NULL DEFAULT 'TERM' CHECK (loan_type IN (
        'TERM','LINE','RECEIVABLE_PLEDGE','MORTGAGE','FACTORING','OTHER')),
    principal_cents bigint NOT NULL DEFAULT 0 CHECK (principal_cents >= 0),
    approved_cents bigint NOT NULL DEFAULT 0 CHECK (approved_cents >= 0),
    currency text NOT NULL DEFAULT 'CNY' CHECK (currency ~ '^[A-Z]{3}$'),
    interest_rate_bp integer NOT NULL DEFAULT 0 CHECK (interest_rate_bp >= 0),
    term_months integer,
    status text NOT NULL DEFAULT 'APPLIED' CHECK (status IN (
        'APPLIED','UNDER_REVIEW','APPROVED','REJECTED','DISBURSED','REPAYING',
        'SETTLED','DEFAULTED','WRITTEN_OFF')),
    disbursement_account_id uuid REFERENCES financial_accounts(id),
    repayment_account_id uuid REFERENCES financial_accounts(id),
    outstanding_principal_cents bigint NOT NULL DEFAULT 0 CHECK (outstanding_principal_cents >= 0),
    outstanding_interest_cents bigint NOT NULL DEFAULT 0 CHECK (outstanding_interest_cents >= 0),
    total_repaid_cents bigint NOT NULL DEFAULT 0 CHECK (total_repaid_cents >= 0),
    total_interest_paid_cents bigint NOT NULL DEFAULT 0 CHECK (total_interest_paid_cents >= 0),
    applied_at timestamptz NOT NULL DEFAULT now(),
    decided_at timestamptz,
    disbursed_at timestamptz,
    settled_at timestamptz,
    decision_note text,
    collateral_description text,
    pledged_receivables_cents bigint NOT NULL DEFAULT 0 CHECK (pledged_receivables_cents >= 0),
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
CREATE INDEX IF NOT EXISTS idx_financial_loans_owner ON financial_loans(owner_entity_id, status);
CREATE INDEX IF NOT EXISTS idx_financial_loans_borrower ON financial_loans(borrower_entity_id);
CREATE INDEX IF NOT EXISTS idx_financial_loans_credit_line ON financial_loans(credit_line_id);

-- ── 3. 贷款↔账本联动 + 交易类型扩展 ─────────────────────────────────────────
ALTER TABLE financial_transactions
    ADD COLUMN IF NOT EXISTS loan_id uuid REFERENCES financial_loans(id);
CREATE INDEX IF NOT EXISTS idx_financial_transactions_loan
    ON financial_transactions(loan_id)
    WHERE loan_id IS NOT NULL;

-- transaction_type 扩 LOAN_DISBURSE / LOAN_REPAYMENT（动态发现命名约束后 DROP/ADD，
-- 047/057/060 同模式）；存量行不受影响，重跑时找到的是新约束，DROP/ADD 等价。
DO $$
DECLARE
    constraint_name text;
BEGIN
    SELECT c.conname INTO constraint_name
    FROM pg_constraint c
    JOIN pg_class t ON t.oid = c.conrelid
    JOIN pg_namespace n ON n.oid = t.relnamespace
    WHERE t.relname = 'financial_transactions'
      AND n.nspname = 'public'
      AND c.contype = 'c'
      AND pg_get_constraintdef(c.oid) LIKE '%transaction_type%'
    LIMIT 1;

    IF constraint_name IS NOT NULL THEN
        EXECUTE format('ALTER TABLE financial_transactions DROP CONSTRAINT %I', constraint_name);
    END IF;

    ALTER TABLE financial_transactions
        ADD CONSTRAINT ck_financial_transactions_transaction_type
        CHECK (transaction_type IN (
            'INCOME','EXPENSE','TRANSFER','REFUND','PAYMENT','REVERSAL','OTHER',
            'TRANSFER_IN','LOAN_DISBURSE','LOAN_REPAYMENT'
        ));
END
$$;

-- ── 4. 属主一致性（防串档）：贷款挂的授信额度 / 放款还款账户须同 owner ────────
CREATE OR REPLACE FUNCTION validate_financial_loan_links() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    cl_owner uuid;
    acct_owner uuid;
BEGIN
    IF NEW.credit_line_id IS NOT NULL THEN
        SELECT owner_entity_id INTO cl_owner
        FROM financial_credit_lines WHERE id = NEW.credit_line_id;
        IF cl_owner IS DISTINCT FROM NEW.owner_entity_id THEN
            RAISE EXCEPTION 'financial loan credit line owner mismatch';
        END IF;
    END IF;
    IF NEW.disbursement_account_id IS NOT NULL THEN
        SELECT owner_entity_id INTO acct_owner
        FROM financial_accounts WHERE id = NEW.disbursement_account_id;
        IF acct_owner IS DISTINCT FROM NEW.owner_entity_id THEN
            RAISE EXCEPTION 'financial loan disbursement account owner mismatch';
        END IF;
    END IF;
    IF NEW.repayment_account_id IS NOT NULL THEN
        SELECT owner_entity_id INTO acct_owner
        FROM financial_accounts WHERE id = NEW.repayment_account_id;
        IF acct_owner IS DISTINCT FROM NEW.owner_entity_id THEN
            RAISE EXCEPTION 'financial loan repayment account owner mismatch';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;
DROP TRIGGER IF EXISTS validate_financial_loan_links ON financial_loans;
CREATE TRIGGER validate_financial_loan_links
BEFORE INSERT OR UPDATE ON financial_loans
FOR EACH ROW EXECUTE FUNCTION validate_financial_loan_links();

-- ── 5. 容量记账 + foundation 保护（与 052/059/060 同一套通用触发器函数） ─────
DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['financial_credit_lines','financial_loans'] LOOP
        EXECUTE format(
            'CREATE TRIGGER account_knowledge_storage_%I BEFORE INSERT OR UPDATE OR DELETE ON %I '
            'FOR EACH ROW EXECUTE FUNCTION account_knowledge_storage()', t, t);
        EXECUTE format(
            'CREATE TRIGGER protect_foundation_%I BEFORE UPDATE OR DELETE ON %I '
            'FOR EACH ROW EXECUTE FUNCTION reject_foundation_mutation()', t, t);
    END LOOP;
END
$$;