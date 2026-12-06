-- 060：银行 / 金融模块补全（转账配对、交易标签、预算）。
--
-- 052 已有 financial_accounts（可变状态行）、financial_transactions（只追加账本）、
-- 余额聚合；本迁移补齐「完整版」银行模块缺的三块：
--
--   financial_transactions.tags             交易标签 text[]（收支/分类之外的自由标记）。
--   financial_transactions.transfer_group_id 转账配对组 id：一次转账在源/目的账户
--                                            各落一条账（TRANSFER 流出 / TRANSFER_IN
--                                            流入），同组 id 让账本可自描述地配对。
--   transaction_type 增加 'TRANSFER_IN'      转账流入侧；路由层 _INFLOW_TYPES 同步
--                                            纳入，余额/收支/账单符号规则不变。
--   financial_budgets                       预算（owner × 范围 × 月份）：限额落库，
--                                            已用/剩余由 API 按账本实时聚合，MUTABLE。
--
-- 治理列与 052 同构（partition / visibility / verification / mutability /
-- reality_mode / source_type / source_ref），容量记账与 foundation 保护
-- 触发器沿用 050/051 的通用函数；grant_runtime 的 ALL TABLES 授权自动覆盖新表。
-- 全部 ADD COLUMN IF NOT EXISTS / 动态约束发现 / IF NOT EXISTS，幂等可重跑。

ALTER TABLE financial_transactions
    ADD COLUMN IF NOT EXISTS tags text[] NOT NULL DEFAULT '{}',
    ADD COLUMN IF NOT EXISTS transfer_group_id uuid;

-- 转账配对回溯：按组 id 取回一次转账的两条账。
CREATE INDEX IF NOT EXISTS idx_financial_transactions_transfer_group
    ON financial_transactions(transfer_group_id)
    WHERE transfer_group_id IS NOT NULL;

-- transaction_type 扩枚举（动态发现命名约束后 DROP/ADD，047/057 同模式）；
-- 存量行不受影响，重跑时找到的是新约束，DROP/ADD 等价。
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
            'TRANSFER_IN'
        ));
END
$$;

CREATE TABLE IF NOT EXISTS financial_budgets (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_entity_id uuid NOT NULL REFERENCES entities(id),
    account_id uuid REFERENCES financial_accounts(id),
    scope text NOT NULL DEFAULT 'CATEGORY' CHECK (scope IN ('CATEGORY','ACCOUNT','TOTAL')),
    category text,
    period text NOT NULL CHECK (period ~ '^[0-9]{4}-(0[1-9]|1[0-2])$'),
    limit_cents bigint NOT NULL DEFAULT 0 CHECK (limit_cents >= 0),
    currency text NOT NULL DEFAULT 'CNY' CHECK (currency ~ '^[A-Z]{3}$'),
    status text NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE','PAUSED','CLOSED')),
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
CREATE INDEX IF NOT EXISTS idx_financial_budgets_owner
    ON financial_budgets(owner_entity_id, period, status);
-- 同一 owner × 范围 × 分类 × 月份 × 账户 只允许一条生效预算（CLOSED/PAUSED 可并存历史）。
CREATE UNIQUE INDEX IF NOT EXISTS uq_financial_budgets_active
    ON financial_budgets(
        owner_entity_id, scope, COALESCE(category, ''), period,
        COALESCE(account_id, '00000000-0000-0000-0000-000000000000')
    )
    WHERE status = 'ACTIVE';

-- 预算与账户同 owner（防串档，与 052 validate_financial_transaction_owner 同构）。
CREATE OR REPLACE FUNCTION validate_financial_budget_account_owner() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE acct_owner uuid;
BEGIN
    IF NEW.account_id IS NOT NULL THEN
        SELECT owner_entity_id INTO acct_owner FROM financial_accounts WHERE id = NEW.account_id;
        IF acct_owner IS DISTINCT FROM NEW.owner_entity_id THEN
            RAISE EXCEPTION 'financial budget owner mismatch with account';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;
DROP TRIGGER IF EXISTS validate_financial_budget_account_owner ON financial_budgets;
CREATE TRIGGER validate_financial_budget_account_owner
BEFORE INSERT OR UPDATE ON financial_budgets
FOR EACH ROW EXECUTE FUNCTION validate_financial_budget_account_owner();

-- 容量记账 + foundation 保护（与 052 同一套通用触发器函数）。
DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['financial_budgets'] LOOP
        EXECUTE format(
            'CREATE TRIGGER account_knowledge_storage_%I BEFORE INSERT OR UPDATE OR DELETE ON %I '
            'FOR EACH ROW EXECUTE FUNCTION account_knowledge_storage()', t, t);
        EXECUTE format(
            'CREATE TRIGGER protect_foundation_%I BEFORE UPDATE OR DELETE ON %I '
            'FOR EACH ROW EXECUTE FUNCTION reject_foundation_mutation()', t, t);
    END LOOP;
END
$$;