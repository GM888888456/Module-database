-- 064：银行模块「余额实时准」补完——存量余额一次性回填（bank-ops3）。
--
-- 063 的 sync_financial_account_balance 触发器只保证「增量实时」：账本每
-- 追加一笔，账户 balance_cents 立即按符号规则更新。但 063 应用之前已入库
-- 的存量账户，balance_cents 是旧的「手工缓存」，与账本（financial_transactions）
-- 脱节；触发器不会追溯修正，「账实不符」会一直保留到下一次人工 PATCH。
--
-- 本迁移做一次性存量回填：
--     balance_cents := balance_cents + 账本净额
-- 符号规则与 063 触发器 / 余额端点 / 对账 / 预算聚合完全一致：
--   INCOME / REFUND / TRANSFER_IN / LOAN_REPAYMENT  → +amount
--   EXPENSE / PAYMENT / TRANSFER / LOAN_DISBURSE    → -amount
--   REVERSAL → 与被冲销原分录反号（原为流入 → -；原为流出 → +；
--              原为 OTHER/REVERSAL 或目标缺失 → 0）
--   OTHER → 0（不动余额）
--
-- 回填语义：把 063 之前的「手工缓存」修正为「开户底数 + 账本净额」，
-- 与 063 增量规则（trigger 在现存 balance_cents 上加减）自然衔接；回填后
-- 任何新账本追加都经触发器实时同步，不再有账实 drift。
--
-- 幂等：finance_balance_backfill 标记表记录一次性完成状态。回填 UPDATE
-- 重跑会重复累加（double count），故标记是语义必需而非防御冗余：
-- 首跑执行回填并落标记；重跑见标记直接跳过。CREATE TABLE IF NOT EXISTS
-- 可重跑；DO 块整体一个事务，失败回滚不留半状态。
--
-- 权限：迁移由 owner（amo_data_bootstrap 成员）执行，
-- reject_foundation_mutation 允许 owner 修改 FOUNDATION 行；runtime 角色
-- 无 EXECUTE 需求（触发器/UPDATE 均在 owner 会话内完成）。
-- 依赖：060（TRANSFER_IN 等类型）、062（LOAN_* 类型）；063 非硬依赖
-- （CASE 里列出 LOAN_* 类型对无这些类型的库无副作用），按文件名序
-- 063 → 064 应用。

CREATE TABLE IF NOT EXISTS finance_balance_backfill (
    done boolean PRIMARY KEY DEFAULT true CHECK (done)
);

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM finance_balance_backfill WHERE done) THEN
        UPDATE financial_accounts a
           SET balance_cents = a.balance_cents + COALESCE((
                   SELECT SUM(
                       CASE
                           WHEN t.transaction_type IN (
                                'INCOME','REFUND','TRANSFER_IN','LOAN_REPAYMENT')
                               THEN t.amount_cents
                           WHEN t.transaction_type IN (
                                'EXPENSE','PAYMENT','TRANSFER','LOAN_DISBURSE')
                               THEN -t.amount_cents
                           WHEN t.transaction_type = 'REVERSAL' THEN (
                               CASE
                                   WHEN rev.transaction_type IN (
                                        'INCOME','REFUND','TRANSFER_IN','LOAN_REPAYMENT')
                                       THEN -t.amount_cents
                                   WHEN rev.transaction_type IN (
                                        'EXPENSE','PAYMENT','TRANSFER','LOAN_DISBURSE')
                                       THEN t.amount_cents
                                   ELSE 0
                               END
                           )
                           ELSE 0
                       END
                   )
                   FROM financial_transactions t
                   LEFT JOIN financial_transactions rev
                          ON rev.id = t.reverses_transaction_id
                         AND t.transaction_type = 'REVERSAL'
                   WHERE t.account_id = a.id
                     AND t.owner_entity_id = a.owner_entity_id
               ), 0),
               updated_at = now()
         WHERE EXISTS (
             SELECT 1
             FROM financial_transactions t2
             WHERE t2.account_id = a.id
               AND t2.owner_entity_id = a.owner_entity_id
         );

        INSERT INTO finance_balance_backfill (done) VALUES (true)
        ON CONFLICT (done) DO NOTHING;
    END IF;
END
$$;