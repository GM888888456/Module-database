"""Unit tests for amo_data.finance_routes — pure logic + fake-conn handlers.

深化版测试套件（不依赖真实数据库；asyncio.run 直接驱动路由协程）：

1. 账本核心函数 transaction_delta_cents：7 种交易类型 × 冲正目标的全分支
   符号规则（INCOME/REFUND 流入、EXPENSE/PAYMENT/TRANSFER 流出、REVERSAL
   取被冲正交易反号、OTHER/不可解析冲正为 0）；
2. 账本聚合场景：支出冲正、收入冲正、支付退款、混合账本（与契约集成测试
   同场景净额 50000）、企业信贷还款流（LOAN/CREDIT_CARD 负余额与还款）；
3. 余额 SQL 与符号函数的一致性（单一事实来源 _INFLOW_TYPES/_OUTFLOW_TYPES）；
4. pydantic 模型校验边界：默认治理列、货币模式、枚举、amount_cents>=0、
   naive 时间戳拒绝、信贷账户负余额（bigint 无 CHECK）、部分更新语义；
5. 路由处理函数（fake connection）：错误码（404/409/422/403 机器可读码）、
   SQL 参数绑定（'MUTABLE'/'APPEND_ONLY' 字面量、可见性过滤、过滤条件）、
   audit_events 写入内容、响应映射。
"""

import asyncio
import json
import unittest
from contextlib import asynccontextmanager
from datetime import date, datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import HTTPException
from pydantic import ValidationError

from amo_data import finance_routes
from amo_data.auth import Principal
from amo_data.finance_routes import (
    FinanceAccountCreateRequest,
    FinanceAccountUpdateRequest,
    FinanceTransactionCreateRequest,
    transaction_delta_cents,
)

ROOT = Path(__file__).parents[1]

OWNER = uuid4()
ACCOUNT = uuid4()
TRANSACTION = uuid4()
NOW = datetime(2026, 12, 6, 8, 0, 0, tzinfo=timezone.utc)

WRITE_SCOPES = {"data:write:domain:finance"}
READ_SCOPES = {"data:read:domain:finance", "data:read:private"}


def _principal(scopes=frozenset(WRITE_SCOPES | READ_SCOPES)) -> Principal:
    return Principal(
        id=uuid4(), code="unit-finance", principal_type="PLUGIN", scopes=scopes,
    )


class FakeRecord(dict):
    """asyncpg.Record 替身：支持 row["col"] 与 dict(row)。"""


def _account_row(**overrides):
    row = {
        "id": ACCOUNT, "owner_entity_id": OWNER, "account_name": " unit account ",
        "institution": "测试银行", "account_type": "SAVINGS", "currency": "CNY",
        "balance_cents": 100000, "status": "ACTIVE", "opened_on": date(2020, 1, 15),
        "partition": "GROWTH", "visibility": "PRIVATE", "verification": "UNCONFIRMED",
        "mutability": "MUTABLE", "reality_mode": "USER_ASSERTED",
        "source_type": "PLUGIN_EVENT", "source_ref": None,
        "created_at": NOW, "updated_at": NOW,
    }
    row.update(overrides)
    return FakeRecord(row)


def _transaction_row(**overrides):
    row = {
        "id": TRANSACTION, "owner_entity_id": OWNER, "account_id": ACCOUNT,
        "transaction_type": "EXPENSE", "amount_cents": 30000, "currency": "CNY",
        "counterparty": "测试商户", "category": "grocery", "tags": [],
        "transaction_at": NOW,
        "note": None, "reverses_transaction_id": None,
        "transfer_group_id": None, "loan_id": None, "partition": "GROWTH",
        "visibility": "PRIVATE", "verification": "UNCONFIRMED",
        "mutability": "APPEND_ONLY", "reality_mode": "USER_ASSERTED",
        "source_type": "PLUGIN_EVENT", "source_ref": None, "created_at": NOW,
    }
    row.update(overrides)
    return FakeRecord(row)


class FakeConnection:
    """按 SQL 子句分发的假连接；记录全部 (kind, sql, params) 调用。"""

    def __init__(self):
        self.calls: list[tuple[str, str, tuple]] = []
        self.owner_exists = True
        self.account_row = None          # create_transaction 的账户查询结果
        self.current_account = None      # update_account FOR UPDATE 结果
        self.reversal_row = None         # 冲正目标查询结果
        self.insert_account_result = None
        self.updated_account_row = None
        self.insert_transaction_result = None
        self.balance_row = None
        self.account_rows: list = []
        self.transaction_rows: list = []
        self.account_count = 0
        self.transaction_count = 0

    @asynccontextmanager
    async def transaction(self):
        yield self

    async def fetchval(self, sql, *params):
        self.calls.append(("fetchval", sql, params))
        if "SELECT EXISTS" in sql:
            return self.owner_exists
        if "SELECT count(*) FROM financial_accounts" in sql:
            return self.account_count
        if "SELECT count(*) FROM financial_transactions" in sql:
            return self.transaction_count
        return None

    async def fetchrow(self, sql, *params):
        self.calls.append(("fetchrow", sql, params))
        if "FOR UPDATE" in sql:
            return self.current_account
        if "transaction_net_cents" in sql:
            return self.balance_row
        if "SELECT owner_entity_id, account_id FROM financial_transactions" in sql:
            return self.reversal_row
        if "SELECT owner_entity_id FROM financial_accounts" in sql:
            return self.account_row
        if "INSERT INTO financial_accounts" in sql:
            return self.insert_account_result
        if "UPDATE financial_accounts" in sql:
            return self.updated_account_row
        if "INSERT INTO financial_transactions" in sql:
            return self.insert_transaction_result
        if "FROM financial_accounts WHERE id = $1" in sql:
            return self.account_row
        return None

    async def fetch(self, sql, *params):
        self.calls.append(("fetch", sql, params))
        if "FROM financial_accounts WHERE visibility" in sql:
            return self.account_rows
        if "FROM financial_transactions WHERE visibility" in sql:
            return self.transaction_rows
        return []

    async def execute(self, sql, *params):
        self.calls.append(("execute", sql, params))
        return "INSERT 0 1"

    def sql_of(self, kind: str, needle: str) -> list[str]:
        return [sql for k, sql, _ in self.calls if k == kind and needle in sql]


class FakeDatabase:
    def __init__(self, conn):
        self.conn = conn

    @asynccontextmanager
    async def connection(self):
        yield self.conn


# ---------------------------------------------------------------------------
# 1. 账本核心函数：符号规则全分支
# ---------------------------------------------------------------------------

class LedgerDeltaTests(unittest.TestCase):
    def test_inflow_types_are_positive(self):
        for tx_type in ("INCOME", "REFUND"):
            self.assertEqual(transaction_delta_cents(tx_type, 30000), 30000)

    def test_outflow_types_are_negative(self):
        for tx_type in ("EXPENSE", "PAYMENT", "TRANSFER"):
            self.assertEqual(transaction_delta_cents(tx_type, 30000), -30000)

    def test_reversal_of_outflow_is_positive(self):
        for tx_type in ("EXPENSE", "PAYMENT", "TRANSFER"):
            self.assertEqual(
                transaction_delta_cents("REVERSAL", 30000, reversed_type=tx_type),
                30000,
            )

    def test_reversal_of_inflow_is_negative(self):
        for tx_type in ("INCOME", "REFUND"):
            self.assertEqual(
                transaction_delta_cents("REVERSAL", 30000, reversed_type=tx_type),
                -30000,
            )

    def test_reversal_without_resolvable_target_is_zero(self):
        for reversed_type in (None, "OTHER", "REVERSAL", "UNKNOWN_TYPE"):
            self.assertEqual(
                transaction_delta_cents("REVERSAL", 30000, reversed_type=reversed_type),
                0,
            )

    def test_other_types_contribute_zero(self):
        self.assertEqual(transaction_delta_cents("OTHER", 30000), 0)
        self.assertEqual(
            transaction_delta_cents("OTHER", 30000, reversed_type="INCOME"), 0,
        )

    def test_zero_amount_stays_zero(self):
        self.assertEqual(transaction_delta_cents("EXPENSE", 0), 0)
        self.assertEqual(
            transaction_delta_cents("REVERSAL", 0, reversed_type="EXPENSE"), 0,
        )


# ---------------------------------------------------------------------------
# 2. 账本聚合场景（含企业信贷）
# ---------------------------------------------------------------------------

class LedgerAggregationTests(unittest.TestCase):
    @staticmethod
    def _net(entries):
        """entries: (type, amount, reversed_type|None) → 账本净额。"""
        return sum(
            transaction_delta_cents(tx_type, amount, reversed_type)
            for tx_type, amount, reversed_type in entries
        )

    def test_expense_then_reversal_nets_to_zero(self):
        net = self._net([
            ("EXPENSE", 30000, None),
            ("REVERSAL", 30000, "EXPENSE"),
        ])
        self.assertEqual(net, 0)

    def test_income_then_reversal_nets_to_zero(self):
        net = self._net([
            ("INCOME", 50000, None),
            ("REVERSAL", 50000, "INCOME"),
        ])
        self.assertEqual(net, 0)

    def test_payment_then_refund_nets_to_zero(self):
        net = self._net([
            ("PAYMENT", 20000, None),
            ("REFUND", 20000, None),
        ])
        self.assertEqual(net, 0)

    def test_mixed_ledger_matches_contract_integration_scenario(self):
        # 与 test_finance_domain_contract 集成测试同场景：
        # 支出 30000 + 收入 50000 + 冲正支出 30000 → 净额 50000
        net = self._net([
            ("EXPENSE", 30000, None),
            ("INCOME", 50000, None),
            ("REVERSAL", 30000, "EXPENSE"),
        ])
        self.assertEqual(net, 50000)

    def test_loan_repayment_flow(self):
        # 企业/个人信贷：LOAN 账户还款（PAYMENT 流出）、误记冲正、再消费
        net = self._net([
            ("PAYMENT", 5000, None),
            ("REVERSAL", 5000, "PAYMENT"),
            ("EXPENSE", 2000, None),
        ])
        self.assertEqual(net, -2000)

    def test_credit_card_spend_and_refund(self):
        net = self._net([
            ("PAYMENT", 88000, None),   # 信用卡消费
            ("REFUND", 88000, None),    # 全额退款
        ])
        self.assertEqual(net, 0)

    def test_other_and_unresolved_reversals_do_not_move_net(self):
        net = self._net([
            ("INCOME", 10000, None),
            ("OTHER", 99999, None),
            ("REVERSAL", 99999, "OTHER"),
            ("TRANSFER", 500, None),
        ])
        self.assertEqual(net, 9500)


class BalanceSqlConsistencyTests(unittest.TestCase):
    def test_balance_sql_is_built_from_sign_rule_tuples(self):
        source = (ROOT / "src/amo_data/finance_routes.py").read_text(encoding="utf-8")
        inflow_sql = finance_routes._sql_in_list(finance_routes._INFLOW_TYPES)
        outflow_sql = finance_routes._sql_in_list(finance_routes._OUTFLOW_TYPES)
        # 060 扩 TRANSFER_IN（转账入方）、062 扩 LOAN_REPAYMENT/LOAN_DISBURSE。
        self.assertEqual(
            inflow_sql, "('INCOME','REFUND','TRANSFER_IN','LOAN_REPAYMENT')")
        self.assertEqual(
            outflow_sql, "('EXPENSE','PAYMENT','TRANSFER','LOAN_DISBURSE')")
        self.assertIn("IN {inflow_sql}", source)
        self.assertIn("IN {outflow_sql}", source)
        self.assertIn("'REVERSAL'", source)

    def test_delta_function_covers_every_transaction_type(self):
        for tx_type in (
            "INCOME", "EXPENSE", "TRANSFER", "REFUND", "PAYMENT", "REVERSAL", "OTHER",
            "TRANSFER_IN", "LOAN_DISBURSE", "LOAN_REPAYMENT",
        ):
            value = transaction_delta_cents(tx_type, 100, reversed_type=None)
            self.assertIsInstance(value, int)


# ---------------------------------------------------------------------------
# 3. pydantic 模型校验边界
# ---------------------------------------------------------------------------

class AccountModelTests(unittest.TestCase):
    def test_defaults_match_governance_contract(self):
        request = FinanceAccountCreateRequest(
            owner_entity_id=OWNER, account_name="储蓄账户",
        )
        self.assertEqual(request.currency, "CNY")
        self.assertEqual(request.account_type, "OTHER")
        self.assertEqual(request.status, "ACTIVE")
        self.assertEqual(request.balance_cents, 0)
        self.assertEqual(request.partition, "GROWTH")
        self.assertEqual(request.visibility, "PRIVATE")
        self.assertEqual(request.verification, "UNCONFIRMED")
        self.assertEqual(request.reality_mode, "USER_ASSERTED")
        self.assertEqual(request.source_type, "PLUGIN_EVENT")

    def test_account_name_rejects_whitespace_only(self):
        with self.assertRaises(ValidationError) as ctx:
            FinanceAccountCreateRequest(owner_entity_id=OWNER, account_name="   ")
        self.assertIn("account_name_required", str(ctx.exception))

    def test_currency_must_be_three_uppercase_letters(self):
        for bad in ("cny", "CNYY", "CNY1", "", "us d"):
            with self.assertRaises(ValidationError):
                FinanceAccountCreateRequest(
                    owner_entity_id=OWNER, account_name="x", currency=bad,
                )
        ok = FinanceAccountCreateRequest(
            owner_entity_id=OWNER, account_name="x", currency="USD",
        )
        self.assertEqual(ok.currency, "USD")

    def test_all_credit_and_loan_account_types_accepted(self):
        for account_type in (
            "SAVINGS", "CHECKING", "CREDIT", "CREDIT_CARD", "DIGITAL_WALLET",
            "INVESTMENT", "LOAN", "ESCROW", "OTHER",
        ):
            request = FinanceAccountCreateRequest(
                owner_entity_id=OWNER, account_name="x", account_type=account_type,
            )
            self.assertEqual(request.account_type, account_type)
        with self.assertRaises(ValidationError):
            FinanceAccountCreateRequest(
                owner_entity_id=OWNER, account_name="x", account_type="BROKERAGE",
            )

    def test_credit_account_allows_negative_outstanding_balance(self):
        # balance_cents 为 bigint 无 CHECK：LOAN/CREDIT 账户可记负余额（欠款）
        loan = FinanceAccountCreateRequest(
            owner_entity_id=OWNER, account_name="经营贷",
            account_type="LOAN", balance_cents=-800000,
        )
        self.assertEqual(loan.balance_cents, -800000)
        credit = FinanceAccountCreateRequest(
            owner_entity_id=OWNER, account_name="信用额度",
            account_type="CREDIT", balance_cents=-1,
        )
        self.assertEqual(credit.balance_cents, -1)


class TransactionModelTests(unittest.TestCase):
    def test_amount_rejects_negative_and_allows_zero(self):
        with self.assertRaises(ValidationError):
            FinanceTransactionCreateRequest(
                owner_entity_id=OWNER, account_id=ACCOUNT,
                transaction_type="EXPENSE", amount_cents=-1,
            )
        zero = FinanceTransactionCreateRequest(
            owner_entity_id=OWNER, account_id=ACCOUNT,
            transaction_type="EXPENSE", amount_cents=0,
        )
        self.assertEqual(zero.amount_cents, 0)

    def test_transaction_type_enum_is_closed(self):
        for tx_type in (
            "INCOME", "EXPENSE", "TRANSFER", "REFUND", "PAYMENT", "REVERSAL", "OTHER",
        ):
            request = FinanceTransactionCreateRequest(
                owner_entity_id=OWNER, account_id=ACCOUNT,
                transaction_type=tx_type, amount_cents=1,
            )
            self.assertEqual(request.transaction_type, tx_type)
        with self.assertRaises(ValidationError):
            FinanceTransactionCreateRequest(
                owner_entity_id=OWNER, account_id=ACCOUNT,
                transaction_type="STEAL", amount_cents=1,
            )

    def test_naive_transaction_at_rejected_and_aware_accepted(self):
        with self.assertRaises(ValidationError):
            FinanceTransactionCreateRequest(
                owner_entity_id=OWNER, account_id=ACCOUNT,
                transaction_type="EXPENSE", amount_cents=1,
                transaction_at="2026-12-06T10:00:00",
            )
        aware = FinanceTransactionCreateRequest(
            owner_entity_id=OWNER, account_id=ACCOUNT,
            transaction_type="EXPENSE", amount_cents=1,
            transaction_at="2026-12-06T10:00:00+08:00",
        )
        self.assertIsNotNone(aware.transaction_at.utcoffset())

    def test_governance_overrides_supported(self):
        request = FinanceTransactionCreateRequest(
            owner_entity_id=OWNER, account_id=ACCOUNT,
            transaction_type="EXPENSE", amount_cents=1,
            reality_mode="TOOL_OBSERVED", verification="OBSERVED",
            visibility="GROUP", partition="FOUNDATION", source_ref="obs:1",
        )
        self.assertEqual(request.reality_mode, "TOOL_OBSERVED")
        self.assertEqual(request.verification, "OBSERVED")
        self.assertEqual(request.visibility, "GROUP")
        self.assertEqual(request.partition, "FOUNDATION")
        self.assertEqual(request.source_ref, "obs:1")


class UpdateRequestModelTests(unittest.TestCase):
    def test_update_request_has_exactly_three_fields(self):
        self.assertEqual(
            set(FinanceAccountUpdateRequest.model_fields),
            {"status", "balance_cents", "institution"},
        )
        self.assertEqual(FinanceAccountUpdateRequest().model_fields_set, set())

    def test_explicit_null_institution_is_tracked_in_fields_set(self):
        request = FinanceAccountUpdateRequest(institution=None)
        self.assertIn("institution", request.model_fields_set)

    def test_status_and_balance_are_typed(self):
        with self.assertRaises(ValidationError):
            FinanceAccountUpdateRequest(status="ARCHIVED")
        with self.assertRaises(ValidationError):
            FinanceAccountUpdateRequest(balance_cents="many")


# ---------------------------------------------------------------------------
# 4. 路由处理函数（fake connection，无数据库）
# ---------------------------------------------------------------------------

class RouteHandlerTests(unittest.TestCase):
    def setUp(self):
        self.conn = FakeConnection()
        self.original_database = finance_routes.database
        finance_routes.database = FakeDatabase(self.conn)

    def tearDown(self):
        finance_routes.database = self.original_database

    # -- create_account --------------------------------------------------

    def test_create_account_success_binds_params_and_audits(self):
        self.conn.insert_account_result = FakeRecord({"created_at": NOW})
        request = FinanceAccountCreateRequest(
            owner_entity_id=OWNER, account_name=" unit account ",
            institution="测试银行", account_type="SAVINGS", balance_cents=100000,
            opened_on=date(2020, 1, 15),
        )
        response = asyncio.run(finance_routes.create_account(request, _principal()))
        self.assertEqual(response.verification, "UNCONFIRMED")
        self.assertEqual(response.partition, "GROWTH")
        self.assertEqual(response.created_at, NOW)

        inserts = self.conn.sql_of("fetchrow", "INSERT INTO financial_accounts")
        self.assertEqual(len(inserts), 1)
        insert_sql = inserts[0]
        self.assertIn("'MUTABLE'", insert_sql)
        self.assertNotIn("'APPEND_ONLY'", insert_sql)
        params = next(
            p for k, sql, p in self.conn.calls
            if k == "fetchrow" and "INSERT INTO financial_accounts" in sql
        )
        self.assertEqual(len(params), 15)
        self.assertEqual(params[1], OWNER)
        self.assertEqual(params[4], "SAVINGS")
        self.assertEqual(params[6], 100000)

        audits = [p for k, sql, p in self.conn.calls
                  if k == "execute" and "'CREATE','FINANCIAL_ACCOUNT'" in sql]
        self.assertEqual(len(audits), 1)
        metadata = json.loads(audits[0][2])
        self.assertEqual(metadata["account_name"], " unit account ")
        self.assertEqual(metadata["account_type"], "SAVINGS")

    def test_create_account_owner_missing_returns_404_without_insert(self):
        self.conn.owner_exists = False
        request = FinanceAccountCreateRequest(
            owner_entity_id=uuid4(), account_name="无主账户",
        )
        with self.assertRaises(HTTPException) as ctx:
            asyncio.run(finance_routes.create_account(request, _principal()))
        self.assertEqual(ctx.exception.status_code, 404)
        self.assertEqual(ctx.exception.detail, "owner_entity_not_found")
        self.assertEqual(
            self.conn.sql_of("fetchrow", "INSERT INTO financial_accounts"), [],
        )

    def test_create_account_requires_finance_write_domain(self):
        request = FinanceAccountCreateRequest(
            owner_entity_id=OWNER, account_name="x",
        )
        principal = _principal(frozenset({"data:write:domain:other"}))
        with self.assertRaises(HTTPException) as ctx:
            asyncio.run(finance_routes.create_account(request, principal))
        self.assertEqual(ctx.exception.status_code, 403)
        self.assertEqual(ctx.exception.detail, "domain_scope_required")

    def test_create_account_non_private_visibility_requires_scope(self):
        request = FinanceAccountCreateRequest(
            owner_entity_id=OWNER, account_name="x", visibility="RELATIONSHIP",
        )
        principal = _principal(frozenset(WRITE_SCOPES))
        with self.assertRaises(HTTPException) as ctx:
            asyncio.run(finance_routes.create_account(request, principal))
        self.assertEqual(ctx.exception.status_code, 403)
        self.assertEqual(ctx.exception.detail, "visibility_write_scope_required")

    def test_create_account_observed_verification_requires_scope(self):
        request = FinanceAccountCreateRequest(
            owner_entity_id=OWNER, account_name="x", verification="OBSERVED",
        )
        principal = _principal(frozenset(WRITE_SCOPES))
        with self.assertRaises(HTTPException) as ctx:
            asyncio.run(finance_routes.create_account(request, principal))
        self.assertEqual(ctx.exception.status_code, 403)
        self.assertEqual(ctx.exception.detail, "observed_write_scope_required")

    # -- create_transaction ------------------------------------------------

    def test_create_transaction_success_is_append_only_and_audited(self):
        # create_transaction 现在 SELECT owner_entity_id, currency 并校验币种一致。
        self.conn.account_row = FakeRecord({"owner_entity_id": OWNER, "currency": "CNY"})
        self.conn.insert_transaction_result = FakeRecord({"created_at": NOW})
        request = FinanceTransactionCreateRequest(
            owner_entity_id=OWNER, account_id=ACCOUNT,
            transaction_type="EXPENSE", amount_cents=30000,
            counterparty="测试商户", category="grocery",
        )
        response = asyncio.run(
            finance_routes.create_transaction(request, _principal())
        )
        self.assertEqual(response.partition, "GROWTH")

        inserts = self.conn.sql_of("fetchrow", "INSERT INTO financial_transactions")
        self.assertEqual(len(inserts), 1)
        self.assertIn("'APPEND_ONLY'", inserts[0])
        self.assertNotIn("'MUTABLE'", inserts[0])
        params = next(
            p for k, sql, p in self.conn.calls
            if k == "fetchrow" and "INSERT INTO financial_transactions" in sql
        )
        # 062 运营层扩展后 INSERT 带 tags/transfer_group_id/loan_id，共 20 个参数。
        self.assertEqual(len(params), 20)
        self.assertEqual(params[2], ACCOUNT)
        self.assertEqual(params[3], "EXPENSE")
        self.assertEqual(params[4], 30000)
        self.assertEqual(params[8], [])  # tags 默认空列表
        self.assertIsNotNone(params[9].utcoffset())  # transaction_at 默认带时区

        audits = [p for k, sql, p in self.conn.calls
                  if k == "execute" and "'CREATE','FINANCIAL_TRANSACTION'" in sql]
        self.assertEqual(len(audits), 1)
        self.assertEqual(json.loads(audits[0][2])["amount_cents"], 30000)

    def test_create_transaction_owner_missing_returns_404(self):
        self.conn.owner_exists = False
        request = FinanceTransactionCreateRequest(
            owner_entity_id=uuid4(), account_id=ACCOUNT,
            transaction_type="EXPENSE", amount_cents=1,
        )
        with self.assertRaises(HTTPException) as ctx:
            asyncio.run(finance_routes.create_transaction(request, _principal()))
        self.assertEqual(ctx.exception.detail, "owner_entity_not_found")

    def test_create_transaction_account_missing_returns_404(self):
        self.conn.account_row = None
        request = FinanceTransactionCreateRequest(
            owner_entity_id=OWNER, account_id=uuid4(),
            transaction_type="EXPENSE", amount_cents=1,
        )
        with self.assertRaises(HTTPException) as ctx:
            asyncio.run(finance_routes.create_transaction(request, _principal()))
        self.assertEqual(ctx.exception.status_code, 404)
        self.assertEqual(ctx.exception.detail, "account_not_found")

    def test_create_transaction_owner_mismatch_returns_422(self):
        self.conn.account_row = FakeRecord({"owner_entity_id": uuid4()})
        request = FinanceTransactionCreateRequest(
            owner_entity_id=OWNER, account_id=ACCOUNT,
            transaction_type="EXPENSE", amount_cents=1,
        )
        with self.assertRaises(HTTPException) as ctx:
            asyncio.run(finance_routes.create_transaction(request, _principal()))
        self.assertEqual(ctx.exception.status_code, 422)
        self.assertEqual(ctx.exception.detail, "transaction_account_owner_mismatch")
        self.assertEqual(
            self.conn.sql_of("fetchrow", "INSERT INTO financial_transactions"), [],
        )

    def test_create_transaction_reversal_target_missing_returns_404(self):
        # create_transaction 现在 SELECT owner_entity_id, currency 并校验币种一致。
        self.conn.account_row = FakeRecord({"owner_entity_id": OWNER, "currency": "CNY"})
        self.conn.reversal_row = None
        request = FinanceTransactionCreateRequest(
            owner_entity_id=OWNER, account_id=ACCOUNT,
            transaction_type="REVERSAL", amount_cents=30000,
            reverses_transaction_id=uuid4(),
        )
        with self.assertRaises(HTTPException) as ctx:
            asyncio.run(finance_routes.create_transaction(request, _principal()))
        self.assertEqual(ctx.exception.status_code, 404)
        self.assertEqual(ctx.exception.detail, "reverses_transaction_not_found")

    def test_create_transaction_reversal_mismatch_returns_422(self):
        # create_transaction 现在 SELECT owner_entity_id, currency 并校验币种一致。
        self.conn.account_row = FakeRecord({"owner_entity_id": OWNER, "currency": "CNY"})
        self.conn.reversal_row = FakeRecord({
            "owner_entity_id": OWNER, "account_id": uuid4(),
        })
        request = FinanceTransactionCreateRequest(
            owner_entity_id=OWNER, account_id=ACCOUNT,
            transaction_type="REVERSAL", amount_cents=30000,
            reverses_transaction_id=TRANSACTION,
        )
        with self.assertRaises(HTTPException) as ctx:
            asyncio.run(finance_routes.create_transaction(request, _principal()))
        self.assertEqual(ctx.exception.status_code, 422)
        self.assertEqual(ctx.exception.detail, "reverses_transaction_mismatch")

    def test_create_transaction_currency_mismatch_returns_422(self):
        # 余额实时准的前提：入账币种必须与账户币种一致（不在账本里混币）。
        self.conn.account_row = FakeRecord(
            {"owner_entity_id": OWNER, "currency": "USD"})
        request = FinanceTransactionCreateRequest(
            owner_entity_id=OWNER, account_id=ACCOUNT,
            transaction_type="EXPENSE", amount_cents=1, currency="CNY",
        )
        with self.assertRaises(HTTPException) as ctx:
            asyncio.run(finance_routes.create_transaction(request, _principal()))
        self.assertEqual(ctx.exception.status_code, 422)
        self.assertEqual(ctx.exception.detail, "transaction_currency_mismatch")
        self.assertEqual(
            self.conn.sql_of("fetchrow", "INSERT INTO financial_transactions"), [],
        )

    def test_create_transaction_negative_amount_rejected_by_model(self):
        with self.assertRaises(ValidationError):
            FinanceTransactionCreateRequest(
                owner_entity_id=OWNER, account_id=ACCOUNT,
                transaction_type="EXPENSE", amount_cents=-1,
            )

    # -- update_account ----------------------------------------------------

    def test_update_account_missing_returns_404(self):
        self.conn.current_account = None
        with self.assertRaises(HTTPException) as ctx:
            asyncio.run(finance_routes.update_account(
                uuid4(), FinanceAccountUpdateRequest(status="FROZEN"), _principal(),
            ))
        self.assertEqual(ctx.exception.status_code, 404)
        self.assertEqual(ctx.exception.detail, "account_not_found")

    def test_update_account_append_only_row_conflicts_409(self):
        self.conn.current_account = FakeRecord({
            "visibility": "PRIVATE", "verification": "UNCONFIRMED",
            "mutability": "APPEND_ONLY", "status": "ACTIVE",
            "balance_cents": 100, "institution": None,
        })
        with self.assertRaises(HTTPException) as ctx:
            asyncio.run(finance_routes.update_account(
                ACCOUNT, FinanceAccountUpdateRequest(status="FROZEN"), _principal(),
            ))
        self.assertEqual(ctx.exception.status_code, 409)
        self.assertEqual(ctx.exception.detail, "account_is_not_mutable")

    def test_update_account_rechecks_current_row_labels(self):
        self.conn.current_account = FakeRecord({
            "visibility": "RELATIONSHIP", "verification": "UNCONFIRMED",
            "mutability": "MUTABLE", "status": "ACTIVE",
            "balance_cents": 100, "institution": None,
        })
        principal = _principal(frozenset(WRITE_SCOPES))
        with self.assertRaises(HTTPException) as ctx:
            asyncio.run(finance_routes.update_account(
                ACCOUNT, FinanceAccountUpdateRequest(status="FROZEN"), principal,
            ))
        self.assertEqual(ctx.exception.status_code, 403)
        self.assertEqual(ctx.exception.detail, "visibility_write_scope_required")

    def test_update_account_partial_update_keeps_other_fields(self):
        self.conn.current_account = FakeRecord({
            "visibility": "PRIVATE", "verification": "UNCONFIRMED",
            "mutability": "MUTABLE", "status": "ACTIVE",
            "balance_cents": 100000, "institution": "测试银行",
        })
        self.conn.updated_account_row = _account_row(status="FROZEN")
        response = asyncio.run(finance_routes.update_account(
            ACCOUNT, FinanceAccountUpdateRequest(status="FROZEN"), _principal(),
        ))
        self.assertEqual(response.status, "FROZEN")
        params = next(
            p for k, sql, p in self.conn.calls
            if k == "fetchrow" and "UPDATE financial_accounts" in sql
        )
        self.assertEqual(params, (ACCOUNT, "FROZEN", 100000, "测试银行"))

    def test_update_account_explicit_null_institution_clears_it(self):
        self.conn.current_account = FakeRecord({
            "visibility": "PRIVATE", "verification": "UNCONFIRMED",
            "mutability": "MUTABLE", "status": "ACTIVE",
            "balance_cents": 100000, "institution": "测试银行",
        })
        self.conn.updated_account_row = _account_row(institution=None)
        response = asyncio.run(finance_routes.update_account(
            ACCOUNT, FinanceAccountUpdateRequest(institution=None), _principal(),
        ))
        self.assertIsNone(response.institution)
        params = next(
            p for k, sql, p in self.conn.calls
            if k == "fetchrow" and "UPDATE financial_accounts" in sql
        )
        self.assertEqual(params, (ACCOUNT, "ACTIVE", 100000, None))

    def test_update_account_audits_changed_fields(self):
        self.conn.current_account = FakeRecord({
            "visibility": "PRIVATE", "verification": "UNCONFIRMED",
            "mutability": "MUTABLE", "status": "ACTIVE",
            "balance_cents": 100000, "institution": "测试银行",
        })
        self.conn.updated_account_row = _account_row(status="CLOSED")
        asyncio.run(finance_routes.update_account(
            ACCOUNT, FinanceAccountUpdateRequest(status="CLOSED"), _principal(),
        ))
        audits = [p for k, sql, p in self.conn.calls
                  if k == "execute" and "'UPDATE','FINANCIAL_ACCOUNT'" in sql]
        self.assertEqual(len(audits), 1)
        metadata = json.loads(audits[0][2])
        self.assertEqual(metadata["status"], "CLOSED")
        self.assertEqual(metadata["changed_fields"], ["status"])

    # -- list_transactions --------------------------------------------------

    def test_list_transactions_rejects_naive_timestamp_without_db(self):
        with self.assertRaises(HTTPException) as ctx:
            asyncio.run(finance_routes.list_transactions(
                _principal(READ_SCOPES), time_from=datetime(2026, 1, 1),
            ))
        self.assertEqual(ctx.exception.status_code, 422)
        self.assertEqual(ctx.exception.detail, "naive_timestamp_rejected")
        self.assertEqual(self.conn.calls, [])

    def test_list_transactions_rejects_inverted_range(self):
        with self.assertRaises(HTTPException) as ctx:
            asyncio.run(finance_routes.list_transactions(
                _principal(READ_SCOPES),
                time_from=datetime(2026, 12, 6, tzinfo=timezone.utc),
                time_to=datetime(2026, 1, 1, tzinfo=timezone.utc),
            ))
        self.assertEqual(ctx.exception.status_code, 422)
        self.assertEqual(ctx.exception.detail, "transaction_time_range_invalid")

    def test_list_transactions_binds_filters_and_visibility(self):
        self.conn.transaction_rows = [_transaction_row()]
        self.conn.transaction_count = 1
        time_from = datetime(2026, 1, 1, tzinfo=timezone.utc)
        time_to = datetime(2026, 12, 6, tzinfo=timezone.utc)
        response = asyncio.run(finance_routes.list_transactions(
            _principal(READ_SCOPES),
            account_id=ACCOUNT, transaction_type="EXPENSE",
            owner_entity_id=OWNER,
            time_from=time_from,
            time_to=time_to,
            limit=10, offset=5,
        ))
        self.assertEqual(response.count, 1)
        self.assertEqual(response.items[0].transaction_type, "EXPENSE")
        params = next(
            p for k, sql, p in self.conn.calls
            if k == "fetch" and "FROM financial_transactions" in sql
        )
        self.assertEqual(params[0], ["PRIVATE", "PUBLIC"])  # 可见性白名单
        self.assertEqual(params[1], ACCOUNT)
        self.assertEqual(params[2], "EXPENSE")
        self.assertEqual(params[3], OWNER)
        # 062 扩展过滤位：tag($5)/loan_id($6) 未传则为 None；
        # time_from/time_to 移到 $7/$8，limit/offset 为 $9/$10。
        self.assertIsNone(params[4])
        self.assertIsNone(params[5])
        self.assertEqual(params[6], time_from)
        self.assertEqual(params[7], time_to)
        self.assertEqual(params[8], 10)
        self.assertEqual(params[9], 5)

    def test_list_transactions_without_private_scope_sees_public_only(self):
        self.conn.transaction_rows = []
        self.conn.transaction_count = 0
        principal = _principal(frozenset({"data:read:domain:finance"}))
        asyncio.run(finance_routes.list_transactions(principal))
        params = next(
            p for k, sql, p in self.conn.calls
            if k == "fetchval" and "count(*) FROM financial_transactions" in sql
        )
        self.assertEqual(params[0], ["PUBLIC"])

    def test_list_transactions_maps_reversal_links(self):
        self.conn.transaction_rows = [_transaction_row(
            transaction_type="REVERSAL", reverses_transaction_id=TRANSACTION,
        )]
        self.conn.transaction_count = 1
        response = asyncio.run(finance_routes.list_transactions(
            _principal(READ_SCOPES), account_id=ACCOUNT,
        ))
        self.assertEqual(
            response.items[0].reverses_transaction_id, TRANSACTION,
        )
        self.assertEqual(response.items[0].mutability, "APPEND_ONLY")

    # -- get_account / list_accounts / balance ------------------------------

    def test_get_account_binds_visibility_and_maps_row(self):
        self.conn.account_row = _account_row()
        response = asyncio.run(
            finance_routes.get_account(ACCOUNT, _principal(READ_SCOPES))
        )
        self.assertEqual(response.id, ACCOUNT)
        self.assertEqual(response.mutability, "MUTABLE")
        params = next(
            p for k, sql, p in self.conn.calls
            if k == "fetchrow" and "FROM financial_accounts WHERE id = $1" in sql
        )
        self.assertEqual(params, (ACCOUNT, ["PRIVATE", "PUBLIC"]))

    def test_get_account_not_found_returns_404(self):
        self.conn.account_row = None
        with self.assertRaises(HTTPException) as ctx:
            asyncio.run(
                finance_routes.get_account(uuid4(), _principal(READ_SCOPES))
            )
        self.assertEqual(ctx.exception.status_code, 404)
        self.assertEqual(ctx.exception.detail, "account_not_found")

    def test_list_accounts_binds_owner_and_status_filters(self):
        self.conn.account_rows = [_account_row()]
        self.conn.account_count = 1
        response = asyncio.run(finance_routes.list_accounts(
            _principal(READ_SCOPES), owner_entity_id=OWNER, status="ACTIVE",
        ))
        self.assertEqual(response.count, 1)
        self.assertEqual(response.items[0].id, ACCOUNT)
        params = next(
            p for k, sql, p in self.conn.calls
            if k == "fetchval" and "count(*) FROM financial_accounts" in sql
        )
        self.assertEqual(params, (["PRIVATE", "PUBLIC"], OWNER, "ACTIVE"))

    def test_balance_missing_account_returns_404(self):
        self.conn.balance_row = None
        with self.assertRaises(HTTPException) as ctx:
            asyncio.run(
                finance_routes.get_account_balance(
                    uuid4(), _principal(READ_SCOPES),
                )
            )
        self.assertEqual(ctx.exception.status_code, 404)
        self.assertEqual(ctx.exception.detail, "account_not_found")

    def test_balance_maps_stored_and_net_amounts(self):
        self.conn.balance_row = FakeRecord({
            "id": ACCOUNT, "currency": "CNY", "balance_cents": 100000,
            "transaction_net_cents": 50000, "transaction_count": 3,
        })
        response = asyncio.run(
            finance_routes.get_account_balance(ACCOUNT, _principal(READ_SCOPES))
        )
        self.assertEqual(response.account_id, ACCOUNT)
        self.assertEqual(response.balance_cents, 100000)
        self.assertEqual(response.transaction_net_cents, 50000)
        self.assertEqual(response.transaction_count, 3)
        balance_sql = self.conn.sql_of("fetchrow", "transaction_net_cents")[0]
        self.assertIn("'REVERSAL'", balance_sql)
        # 060/062 扩展后的完整符号规则元组。
        self.assertIn("('INCOME','REFUND','TRANSFER_IN','LOAN_REPAYMENT')", balance_sql)
        self.assertIn("('EXPENSE','PAYMENT','TRANSFER','LOAN_DISBURSE')", balance_sql)

    def test_credit_account_status_lifecycle(self):
        # 企业信贷场景：LOAN 账户建立 → 冻结 → 关闭（状态机由 PATCH 驱动）
        self.conn.insert_account_result = FakeRecord({"created_at": NOW})
        created = asyncio.run(finance_routes.create_account(
            FinanceAccountCreateRequest(
                owner_entity_id=OWNER, account_name="经营贷",
                account_type="LOAN", balance_cents=-800000,
            ),
            _principal(),
        ))
        self.assertEqual(created.partition, "GROWTH")

        self.conn.current_account = FakeRecord({
            "visibility": "PRIVATE", "verification": "UNCONFIRMED",
            "mutability": "MUTABLE", "status": "ACTIVE",
            "balance_cents": -800000, "institution": None,
        })
        self.conn.updated_account_row = _account_row(
            account_type="LOAN", balance_cents=-800000, status="FROZEN",
            institution=None,
        )
        frozen = asyncio.run(finance_routes.update_account(
            ACCOUNT, FinanceAccountUpdateRequest(status="FROZEN"), _principal(),
        ))
        self.assertEqual(frozen.status, "FROZEN")
        self.assertEqual(frozen.balance_cents, -800000)


if __name__ == "__main__":
    unittest.main()