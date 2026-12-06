-- 063：银行模块「真操作」深化之二——余额实时同步 + 贷款计息支撑（bank-ops2）。
--
-- 在 060（转账双分录/预算）与 062（授信/贷款全生命周期/对账）基础上，把
-- 「记录式」账本深化成「运营式」银行：
--
--   ① 余额实时准：financial_accounts.balance_cents 是「当前余额缓存」，
--      此前只有手工 PATCH 才会变，与账本（financial_transactions）脱节。
--      本迁移加 AFTER INSERT 触发器：账本每追加一笔（含 060 转账双腿、
--      062 放款/还款落账），账户余额立即按符号规则更新，杜绝「账实不符」。
--      符号规则与路由层 _INFLOW_TYPES / _OUTFLOW_TYPES / REVERSAL 完全一致：
--        INCOME / REFUND / TRANSFER_IN / LOAN_REPAYMENT  → +amount
--        EXPENSE / PAYMENT / TRANSFER / LOAN_DISBURSE    → -amount
--        REVERSAL → 与被冲销原分录反号（原为流入 → -；原为流出 → +；
--                   原为 OTHER/REVERSAL 或目标缺失 → 0）
--        OTHER → 0（不动余额）
--      delta = 0 时跳过 UPDATE（不触碰 updated_at / 容量记账）。
--      FOUNDATION 账户仍受 protect_foundation 保护：runtime 角色不可变
--      更其余额（语义：foundation 账户不可变，向其入账即报错回滚）。
--      账本 append-only（052 已禁 UPDATE/DELETE），故只需 INSERT 侧同步。
--
--   ② 贷款计息：financial_loans.last_accrual_at 记录最近一次计息时点；
--      POST /v1/finance/loans/{id}/accrue 按未结本金 simple interest
--      （365 天年、bp/10000）从 last_accrual_at（首次为 disbursed_at）
--      计至当前，累入 outstanding_interest_cents；不产生现金流水
--      （应计利息是贷款侧指标，还款时才落 LOAN_REPAYMENT 账）。
--
-- 幂等：CREATE OR REPLACE / ADD COLUMN IF NOT EXISTS / DROP TRIGGER IF EXISTS，
-- 可重跑。062 未应用时本迁移不可独立应用（依赖 financial_loans 与
-- LOAN_DISBURSE/LOAN_REPAYMENT 类型），迁移按文件名序 062 → 063 应用。

-- ── 1. 余额实时同步触发器 ───────────────────────────────────────────────────
CREATE OR REPLACE FUNCTION sync_financial_account_balance() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    delta bigint := 0;
    rev_type text;
BEGIN
    CASE NEW.transaction_type
        WHEN 'INCOME'          THEN delta := NEW.amount_cents;
        WHEN 'REFUND'          THEN delta := NEW.amount_cents;
        WHEN 'TRANSFER_IN'     THEN delta := NEW.amount_cents;
        WHEN 'LOAN_REPAYMENT'  THEN delta := NEW.amount_cents;
        WHEN 'EXPENSE'         THEN delta := -NEW.amount_cents;
        WHEN 'PAYMENT'         THEN delta := -NEW.amount_cents;
        WHEN 'TRANSFER'        THEN delta := -NEW.amount_cents;
        WHEN 'LOAN_DISBURSE'   THEN delta := -NEW.amount_cents;
        WHEN 'REVERSAL' THEN
            IF NEW.reverses_transaction_id IS NOT NULL THEN
                SELECT transaction_type INTO rev_type
                FROM financial_transactions
                WHERE id = NEW.reverses_transaction_id;
                IF rev_type IN ('INCOME','REFUND','TRANSFER_IN','LOAN_REPAYMENT') THEN
                    delta := -NEW.amount_cents;
                ELSIF rev_type IN ('EXPENSE','PAYMENT','TRANSFER','LOAN_DISBURSE') THEN
                    delta := NEW.amount_cents;
                END IF;
            END IF;
        ELSE delta := 0;
    END CASE;

    IF delta = 0 THEN
        RETURN NEW;
    END IF;

    UPDATE financial_accounts
       SET balance_cents = balance_cents + delta,
           updated_at = now()
     WHERE id = NEW.account_id;

    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS sync_financial_account_balance ON financial_transactions;
CREATE TRIGGER sync_financial_account_balance
AFTER INSERT ON financial_transactions
FOR EACH ROW EXECUTE FUNCTION sync_financial_account_balance();

-- ── 2. 贷款计息时点 ──────────────────────────────────────────────────────────
ALTER TABLE financial_loans
    ADD COLUMN IF NOT EXISTS last_accrual_at timestamptz;