"""Finance domain module contract tests.

Structural contract tests (router registration, scopes, pydantic models) run
without a database. The DB integration test is skipped unless
AMO_DATA_TEST_OWNER_DSN is configured and never touches production data.
"""

import hashlib
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from amo_data.finance_routes import (
    FinanceAccountCreateRequest,
    FinanceAccountListResponse,
    FinanceAccountResponse,
    FinanceAccountUpdateRequest,
    FinanceBalanceResponse,
    FinanceBudgetCreateRequest,
    FinanceBudgetListResponse,
    FinanceBudgetResponse,
    FinanceBudgetUpdateRequest,
    FinanceCreditLineCreateRequest,
    FinanceCreditLineListResponse,
    FinanceCreditLineResponse,
    FinanceCreditLineUpdateRequest,
    FinanceLoanCreateRequest,
    FinanceLoanDecisionRequest,
    FinanceLoanListResponse,
    FinanceLoanResponse,
    FinanceLoanRepayRequest,
    FinanceLoanSettleRequest,
    FinanceReconciliationResponse,
    FinanceStatementResponse,
    FinanceSummaryResponse,
    FinanceTransferRequest,
    FinanceTransferResponse,
    FinanceTransactionCreateRequest,
    FinanceTransactionListResponse,
    FinanceTransactionResponse,
    router,
)

ROOT = Path(__file__).parents[1]

OWNER_DSN = os.getenv("AMO_DATA_TEST_OWNER_DSN")
RUNTIME_DSN = os.getenv("AMO_DATA_TEST_RUNTIME_DSN")

EXPECTED_ENDPOINTS = {
    ("POST", "/v1/finance/accounts"),
    ("GET", "/v1/finance/accounts"),
    ("GET", "/v1/finance/accounts/{account_id}"),
    ("PATCH", "/v1/finance/accounts/{account_id}"),
    ("POST", "/v1/finance/transactions"),
    ("GET", "/v1/finance/transactions"),
    ("GET", "/v1/finance/accounts/{account_id}/balance"),
    ("GET", "/v1/finance/summary"),
    ("GET", "/v1/finance/accounts/{account_id}/statement"),
    ("POST", "/v1/finance/transfers"),
    ("POST", "/v1/finance/budgets"),
    ("GET", "/v1/finance/budgets"),
    ("PATCH", "/v1/finance/budgets/{budget_id}"),
    ("POST", "/v1/finance/credit-lines"),
    ("GET", "/v1/finance/credit-lines"),
    ("PATCH", "/v1/finance/credit-lines/{line_id}"),
    ("POST", "/v1/finance/loans"),
    ("GET", "/v1/finance/loans"),
    ("GET", "/v1/finance/loans/{loan_id}"),
    ("POST", "/v1/finance/loans/{loan_id}/approve"),
    ("POST", "/v1/finance/loans/{loan_id}/reject"),
    ("POST", "/v1/finance/loans/{loan_id}/disburse"),
    ("POST", "/v1/finance/loans/{loan_id}/repay"),
    ("POST", "/v1/finance/loans/{loan_id}/accrue"),
    ("POST", "/v1/finance/loans/{loan_id}/settle"),
    ("POST", "/v1/finance/loans/{loan_id}/default"),
    ("GET", "/v1/finance/reconciliation"),
}
WRITE_ENDPOINTS = {
    ("POST", "/v1/finance/accounts"),
    ("PATCH", "/v1/finance/accounts/{account_id}"),
    ("POST", "/v1/finance/transactions"),
    ("POST", "/v1/finance/transfers"),
    ("POST", "/v1/finance/budgets"),
    ("PATCH", "/v1/finance/budgets/{budget_id}"),
    ("POST", "/v1/finance/credit-lines"),
    ("PATCH", "/v1/finance/credit-lines/{line_id}"),
    ("POST", "/v1/finance/loans"),
    ("POST", "/v1/finance/loans/{loan_id}/approve"),
    ("POST", "/v1/finance/loans/{loan_id}/reject"),
    ("POST", "/v1/finance/loans/{loan_id}/disburse"),
    ("POST", "/v1/finance/loans/{loan_id}/repay"),
    ("POST", "/v1/finance/loans/{loan_id}/accrue"),
    ("POST", "/v1/finance/loans/{loan_id}/settle"),
    ("POST", "/v1/finance/loans/{loan_id}/default"),
}
READ_ENDPOINTS = EXPECTED_ENDPOINTS - WRITE_ENDPOINTS


# ---------------------------------------------------------------------------
# Structural contract (no database required)
# ---------------------------------------------------------------------------

def _routes_by_path_method():
    table = {}
    for route in router.routes:
        for method in getattr(route, "methods", set()) or set():
            table[(method, route.path)] = route
    return table


def _dependant_scopes(route) -> set[str]:
    """Collect scope strings captured by require_scope closures on a route."""
    scopes: set[str] = set()

    def walk(dependant) -> None:
        call = dependant.call
        closure = getattr(call, "__closure__", None)
        if closure:
            for cell in closure:
                value = cell.cell_contents
                if isinstance(value, str) and value.startswith("data:"):
                    scopes.add(value)
        for sub in dependant.dependencies:
            walk(sub)

    walk(route.dependant)
    return scopes


def test_finance_router_prefix_and_tags():
    assert router.prefix == "/v1/finance"
    assert "domain-finance" in router.tags


def test_finance_endpoints_are_registered_with_expected_paths_and_methods():
    table = _routes_by_path_method()
    assert EXPECTED_ENDPOINTS <= set(table)


def test_finance_write_endpoints_depend_on_finance_write_scope():
    table = _routes_by_path_method()
    for key in WRITE_ENDPOINTS:
        assert "data:write:domain:finance" in _dependant_scopes(table[key]), key


def test_finance_read_endpoints_depend_on_finance_read_scope():
    table = _routes_by_path_method()
    for key in READ_ENDPOINTS:
        assert "data:read:domain:finance" in _dependant_scopes(table[key]), key


def test_finance_routes_wiring_matches_governance_contract():
    source = (ROOT / "src/amo_data/finance_routes.py").read_text(encoding="utf-8")
    # 写端点三重防护：require_scope + require_domain_scope + check_write_labels
    # （账户2 + 交易1 + 转账1 + 预算2 + 授信2 + 贷款8 = 16 处）
    assert source.count('require_domain_scope(principal, "write", "finance")') == 16
    assert source.count("check_write_labels(") >= 16
    # 读端点可见性过滤
    assert source.count("resolve_read_visibility(") >= 12
    # 所有写操作写审计（账户/交易/转账/预算/授信/贷款全生命周期）
    assert source.count("INSERT INTO audit_events") == 16
    assert "'CREATE','FINANCIAL_ACCOUNT'" in source
    assert "'UPDATE','FINANCIAL_ACCOUNT'" in source
    assert "'CREATE','FINANCIAL_TRANSACTION'" in source
    assert "'CREATE','FINANCIAL_TRANSFER'" in source
    assert "'CREATE','FINANCIAL_BUDGET'" in source
    assert "'UPDATE','FINANCIAL_BUDGET'" in source
    assert "'CREATE','FINANCIAL_CREDIT_LINE'" in source
    assert "'UPDATE','FINANCIAL_CREDIT_LINE'" in source
    assert "'CREATE','FINANCIAL_LOAN'" in source
    assert "'APPROVE','FINANCIAL_LOAN'" in source
    assert "'DISBURSE','FINANCIAL_LOAN'" in source
    assert "'REPAY','FINANCIAL_LOAN'" in source
    assert "'ACCRUE','FINANCIAL_LOAN'" in source
    # 治理列默认值：账户/预算/授信/贷款 MUTABLE、交易 APPEND_ONLY、partition 默认 GROWTH
    assert "'MUTABLE'" in source
    assert "'APPEND_ONLY'" in source
    assert 'partition: Partition = "GROWTH"' in source
    assert 'reality_mode: RealityMode = "USER_ASSERTED"' in source
    assert 'source_type: str = Field(default="PLUGIN_EVENT", max_length=60)' in source
    # owner 存在性校验（与 schedule_routes 相同写法）
    assert (
        source.count(
            "SELECT EXISTS(SELECT 1 FROM entities WHERE id = $1 AND deleted_at IS NULL)"
        )
        == 6
    )
    # 机器可读错误码
    for code in (
        "owner_entity_not_found",
        "account_not_found",
        "account_is_not_mutable",
        "transaction_account_owner_mismatch",
        "reverses_transaction_not_found",
        "reverses_transaction_mismatch",
        "naive_timestamp_rejected",
        "transaction_time_range_invalid",
        "account_name_required",
        "transfer_same_account",
        "transfer_currency_mismatch",
        "account_not_active",
        "budget_not_found",
        "budget_is_not_mutable",
        "budget_already_exists",
        "budget_scope_category_requires_category",
        "budget_scope_account_requires_account",
        "credit_line_not_found",
        "credit_line_not_active",
        "credit_limit_exceeded",
        "credit_line_is_not_mutable",
        "loan_not_found",
        "loan_not_approvable",
        "loan_not_rejectable",
        "loan_not_disbursable",
        "loan_not_repayable",
        "loan_not_interest_accruable",
        "loan_not_settleable",
        "loan_not_defaultable",
        "transaction_currency_mismatch",
        "pledged_receivables_required",
    ):
        assert f'"{code}"' in source or f"'{code}'" in source, code


def test_finance_request_models_expose_full_field_sets():
    assert set(FinanceAccountCreateRequest.model_fields) == {
        "owner_entity_id", "account_name", "institution", "account_type",
        "currency", "balance_cents", "status", "opened_on", "partition",
        "visibility", "verification", "reality_mode", "source_type", "source_ref",
    }
    assert set(FinanceAccountUpdateRequest.model_fields) == {
        "status", "balance_cents", "institution",
    }
    assert set(FinanceTransactionCreateRequest.model_fields) == {
        "owner_entity_id", "account_id", "transaction_type", "amount_cents",
        "currency", "counterparty", "category", "tags", "transaction_at", "note",
        "reverses_transaction_id", "transfer_group_id", "loan_id", "partition",
        "visibility", "verification", "reality_mode", "source_type", "source_ref",
    }
    assert set(FinanceTransferRequest.model_fields) == {
        "owner_entity_id", "from_account_id", "to_account_id", "amount_cents",
        "currency", "category", "note", "tags", "transaction_at", "partition",
        "visibility", "verification", "reality_mode", "source_type", "source_ref",
    }
    assert set(FinanceBudgetCreateRequest.model_fields) == {
        "owner_entity_id", "account_id", "scope", "category", "period",
        "limit_cents", "currency", "status", "note", "partition", "visibility",
        "verification", "reality_mode", "source_type", "source_ref",
    }
    assert set(FinanceBudgetUpdateRequest.model_fields) == {
        "limit_cents", "status", "category", "note",
    }
    assert set(FinanceCreditLineCreateRequest.model_fields) == {
        "owner_entity_id", "borrower_entity_id", "line_name", "limit_cents",
        "currency", "status", "expires_on", "note", "partition", "visibility",
        "verification", "reality_mode", "source_type", "source_ref",
    }
    assert set(FinanceCreditLineUpdateRequest.model_fields) == {
        "limit_cents", "used_cents", "status", "note",
    }
    assert set(FinanceLoanCreateRequest.model_fields) == {
        "owner_entity_id", "borrower_entity_id", "credit_line_id", "loan_name",
        "loan_type", "principal_cents", "currency", "interest_rate_bp",
        "term_months", "disbursement_account_id", "repayment_account_id",
        "collateral_description", "pledged_receivables_cents", "note", "partition",
        "visibility", "verification", "reality_mode", "source_type", "source_ref",
    }
    assert set(FinanceLoanDecisionRequest.model_fields) == {
        "approved_cents", "interest_rate_bp", "decision_note",
    }
    assert set(FinanceLoanRepayRequest.model_fields) == {
        "amount_cents", "principal_cents", "interest_cents", "note", "transaction_at",
    }
    assert set(FinanceLoanSettleRequest.model_fields) == {"write_off", "note"}


def test_finance_response_models_expose_full_field_sets():
    assert set(FinanceAccountResponse.model_fields) == {
        "id", "owner_entity_id", "account_name", "institution", "account_type",
        "currency", "balance_cents", "status", "opened_on", "partition",
        "visibility", "verification", "mutability", "reality_mode",
        "source_type", "source_ref", "created_at", "updated_at",
    }
    assert set(FinanceTransactionResponse.model_fields) == {
        "id", "owner_entity_id", "account_id", "transaction_type",
        "amount_cents", "currency", "counterparty", "category", "tags",
        "transaction_at", "note", "reverses_transaction_id", "transfer_group_id",
        "loan_id", "partition", "visibility", "verification", "mutability",
        "reality_mode", "source_type", "source_ref", "created_at",
    }
    assert set(FinanceBalanceResponse.model_fields) == {
        "account_id", "currency", "balance_cents", "transaction_net_cents",
        "transaction_count",
    }
    assert set(FinanceTransferResponse.model_fields) == {
        "transfer_group_id", "from_transaction_id", "to_transaction_id",
        "amount_cents", "currency",
    }
    assert set(FinanceBudgetResponse.model_fields) == {
        "id", "owner_entity_id", "account_id", "scope", "category", "period",
        "limit_cents", "currency", "status", "note", "partition", "visibility",
        "verification", "mutability", "reality_mode", "source_type", "source_ref",
        "created_at", "updated_at", "spent_cents", "remaining_cents", "usage_pct",
        "alert_level",
    }
    assert set(FinanceAccountListResponse.model_fields) == {"items", "count"}
    assert set(FinanceTransactionListResponse.model_fields) == {"items", "count"}
    assert set(FinanceBudgetListResponse.model_fields) == {"items", "count", "period"}
    assert set(FinanceSummaryResponse.model_fields) == {
        "owner_entity_id", "accounts", "transactions",
    }
    assert set(FinanceStatementResponse.model_fields) == {
        "account_id", "currency", "balance_cents", "income_cents",
        "expense_cents", "net_cents", "transaction_count", "group_by", "groups",
    }
    assert set(FinanceCreditLineResponse.model_fields) == {
        "id", "owner_entity_id", "borrower_entity_id", "line_name", "limit_cents",
        "used_cents", "available_cents", "currency", "status", "expires_on", "note",
        "partition", "visibility", "verification", "mutability", "reality_mode",
        "source_type", "source_ref", "created_at", "updated_at",
    }
    assert set(FinanceCreditLineListResponse.model_fields) == {"items", "count"}
    assert set(FinanceLoanResponse.model_fields) == {
        "id", "owner_entity_id", "borrower_entity_id", "credit_line_id", "loan_name",
        "loan_type", "principal_cents", "approved_cents", "currency",
        "interest_rate_bp", "term_months", "status", "disbursement_account_id",
        "repayment_account_id", "outstanding_principal_cents",
        "outstanding_interest_cents", "total_repaid_cents",
        "total_interest_paid_cents", "applied_at", "decided_at", "disbursed_at",
        "settled_at", "last_accrual_at", "decision_note", "collateral_description",
        "pledged_receivables_cents", "note", "partition", "visibility",
        "verification", "mutability", "reality_mode", "source_type", "source_ref",
        "created_at", "updated_at",
    }
    assert set(FinanceLoanListResponse.model_fields) == {"items", "count"}
    assert set(FinanceReconciliationResponse.model_fields) == {
        "owner_entity_id", "accounts", "issues", "total_accounts", "issue_count",
        "negative_balance_count",
    }


def test_finance_request_model_defaults_and_validation():
    from pydantic import ValidationError

    account = FinanceAccountCreateRequest(
        owner_entity_id=uuid4(), account_name="储蓄账户",
    )
    assert account.currency == "CNY"
    assert account.account_type == "OTHER"
    assert account.status == "ACTIVE"
    assert account.balance_cents == 0
    assert account.partition == "GROWTH"
    assert account.visibility == "PRIVATE"
    assert account.verification == "UNCONFIRMED"
    assert account.reality_mode == "USER_ASSERTED"
    assert account.source_type == "PLUGIN_EVENT"

    overridden = FinanceAccountCreateRequest(
        owner_entity_id=uuid4(), account_name="数字钱包",
        reality_mode="TOOL_OBSERVED", partition="GROWTH",
    )
    assert overridden.reality_mode == "TOOL_OBSERVED"

    with pytest.raises(ValidationError, match="account_name_required"):
        FinanceAccountCreateRequest(owner_entity_id=uuid4(), account_name="   ")

    transaction = FinanceTransactionCreateRequest(
        owner_entity_id=uuid4(), account_id=uuid4(),
        transaction_type="EXPENSE", amount_cents=0,
    )
    assert transaction.currency == "CNY"
    assert transaction.partition == "GROWTH"
    assert transaction.reality_mode == "USER_ASSERTED"

    with pytest.raises(ValidationError, match="greater than or equal"):
        FinanceTransactionCreateRequest(
            owner_entity_id=uuid4(), account_id=uuid4(),
            transaction_type="EXPENSE", amount_cents=-1,
        )

    with pytest.raises(ValidationError, match="timezone"):
        FinanceTransactionCreateRequest(
            owner_entity_id=uuid4(), account_id=uuid4(),
            transaction_type="EXPENSE", amount_cents=1,
            transaction_at="2026-12-06T10:00:00",
        )

    with pytest.raises(ValidationError):
        FinanceTransactionCreateRequest(
            owner_entity_id=uuid4(), account_id=uuid4(),
            transaction_type="STEAL", amount_cents=1,
        )


# ---------------------------------------------------------------------------
# DB integration (skipped without AMO_DATA_TEST_OWNER_DSN)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
@pytest.mark.skipif(not OWNER_DSN, reason="PostgreSQL owner DSN not configured")
async def test_finance_domain_api_full_flow_and_append_only_ledger():
    import asyncpg
    import httpx

    from amo_data.db import database
    from amo_data.main import app

    pool_dsn = RUNTIME_DSN or OWNER_DSN
    pool = await asyncpg.create_pool(pool_dsn, min_size=1, max_size=3)
    owner = await asyncpg.connect(OWNER_DSN)
    database.pool = pool
    token = f"finance-contract:{uuid4()}"
    owner_id = None
    other_owner_id = None
    principal_id = None
    account_id = None
    transaction_id = None
    try:
        # owner 实体与第二 owner（用于账户/属主一致性负例）；MUTABLE 便于清理。
        owner_id = await owner.fetchval(
            """
            INSERT INTO entities(
                entity_type, canonical_name, partition, visibility,
                verification, source_type, source_ref, mutability
            ) VALUES ('PERSON',$1,'GROWTH','PRIVATE','UNCONFIRMED',
                      'INTEGRATION_TEST',$2,'MUTABLE')
            RETURNING id
            """,
            f"finance-contract-owner-{uuid4()}",
            f"test:finance-domain:{uuid4()}",
        )
        other_owner_id = await owner.fetchval(
            """
            INSERT INTO entities(
                entity_type, canonical_name, partition, visibility,
                verification, source_type, source_ref, mutability
            ) VALUES ('PERSON',$1,'GROWTH','PRIVATE','UNCONFIRMED',
                      'INTEGRATION_TEST',$2,'MUTABLE')
            RETURNING id
            """,
            f"finance-contract-owner-{uuid4()}",
            f"test:finance-domain-other:{uuid4()}",
        )

        # 临时 principal + 凭证（凭证发放属于 owner 的 provision 流程）
        principal_id = await owner.fetchval(
            """
            INSERT INTO principals(code, display_name, principal_type)
            VALUES ($1,'Finance Contract Test','PLUGIN')
            RETURNING id
            """,
            f"finance-contract-{uuid4()}",
        )
        await owner.execute(
            """
            INSERT INTO api_credentials(principal_id, token_hash, scopes)
            VALUES ($1,$2,$3)
            """,
            principal_id,
            hashlib.sha256(token.encode("utf-8")).digest(),
            [
                "data:read:private",
                "data:read:domain:finance",
                "data:write:domain:finance",
            ],
        )

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://amo.test",
            headers={"Authorization": f"Bearer {token}"},
        ) as client:
            # 建账户
            created = await client.post("/v1/finance/accounts", json={
                "owner_entity_id": str(owner_id),
                "account_name": "集成测试储蓄账户",
                "institution": "测试银行",
                "account_type": "SAVINGS",
                "balance_cents": 100000,
                "opened_on": "2020-01-15",
            })
            assert created.status_code == 200, created.text
            body = created.json()
            assert body["verification"] == "UNCONFIRMED"
            assert body["partition"] == "GROWTH"
            account_id = body["id"]

            # 列账户（owner 范围 + 可见性过滤）
            listed = await client.get(
                "/v1/finance/accounts",
                params={"owner_entity_id": str(owner_id)},
            )
            assert listed.status_code == 200, listed.text
            listed_body = listed.json()
            assert listed_body["count"] == 1
            assert listed_body["items"][0]["id"] == account_id
            assert listed_body["items"][0]["mutability"] == "MUTABLE"
            assert listed_body["items"][0]["reality_mode"] == "USER_ASSERTED"
            assert listed_body["items"][0]["source_type"] == "PLUGIN_EVENT"

            # 单账户
            fetched = await client.get(f"/v1/finance/accounts/{account_id}")
            assert fetched.status_code == 200, fetched.text
            assert fetched.json()["account_type"] == "SAVINGS"
            assert fetched.json()["balance_cents"] == 100000
            assert fetched.json()["institution"] == "测试银行"

            # 记交易：支出、收入、冲正（append-only 补偿记录）
            expense = await client.post("/v1/finance/transactions", json={
                "owner_entity_id": str(owner_id),
                "account_id": account_id,
                "transaction_type": "EXPENSE",
                "amount_cents": 30000,
                "counterparty": "测试商户",
                "category": "grocery",
                "note": "集成测试支出",
            })
            assert expense.status_code == 200, expense.text
            transaction_id = expense.json()["id"]

            income = await client.post("/v1/finance/transactions", json={
                "owner_entity_id": str(owner_id),
                "account_id": account_id,
                "transaction_type": "INCOME",
                "amount_cents": 50000,
                "counterparty": "工资",
                "category": "salary",
            })
            assert income.status_code == 200, income.text

            reversal = await client.post("/v1/finance/transactions", json={
                "owner_entity_id": str(owner_id),
                "account_id": account_id,
                "transaction_type": "REVERSAL",
                "amount_cents": 30000,
                "reverses_transaction_id": transaction_id,
                "note": "冲正测试支出",
            })
            assert reversal.status_code == 200, reversal.text

            # 列交易：全量 / 按类型 / 按日期范围
            all_transactions = await client.get(
                "/v1/finance/transactions",
                params={"account_id": account_id},
            )
            assert all_transactions.status_code == 200, all_transactions.text
            assert all_transactions.json()["count"] == 3

            income_only = await client.get(
                "/v1/finance/transactions",
                params={"account_id": account_id, "transaction_type": "INCOME"},
            )
            assert income_only.status_code == 200, income_only.text
            income_body = income_only.json()
            assert income_body["count"] == 1
            assert income_body["items"][0]["transaction_type"] == "INCOME"

            window_from = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
            windowed = await client.get(
                "/v1/finance/transactions",
                params={"account_id": account_id, "time_from": window_from},
            )
            assert windowed.status_code == 200, windowed.text
            assert windowed.json()["count"] == 3

            future_from = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
            future = await client.get(
                "/v1/finance/transactions",
                params={"account_id": account_id, "time_from": future_from},
            )
            assert future.status_code == 200, future.text
            assert future.json()["count"] == 0

            # 余额（063 实时同步）：存储余额 = 开户 100000 + 账本净额
            # （支出-30000 + 收入+50000 + 冲正+30000）= 150000；触发器
            # sync_financial_account_balance 保证账实时刻一致。
            balance = await client.get(f"/v1/finance/accounts/{account_id}/balance")
            assert balance.status_code == 200, balance.text
            balance_body = balance.json()
            assert balance_body["balance_cents"] == 150000
            assert balance_body["transaction_net_cents"] == 50000
            assert balance_body["transaction_count"] == 3
            assert balance_body["currency"] == "CNY"

            # 转账（060）：同 owner 双账户原子双分录，TRANSFER 流出 / TRANSFER_IN 流入
            second_account = await client.post("/v1/finance/accounts", json={
                "owner_entity_id": str(owner_id),
                "account_name": "集成测试支票账户",
                "account_type": "CHECKING",
                "balance_cents": 0,
            })
            assert second_account.status_code == 200, second_account.text
            second_id = second_account.json()["id"]
            transfer = await client.post("/v1/finance/transfers", json={
                "owner_entity_id": str(owner_id),
                "from_account_id": account_id,
                "to_account_id": second_id,
                "amount_cents": 20000,
                "category": "transfer",
                "note": "集成测试转账",
                "tags": ["test"],
            })
            assert transfer.status_code == 200, transfer.text
            transfer_body = transfer.json()
            assert transfer_body["amount_cents"] == 20000
            assert transfer_body["currency"] == "CNY"
            # 转账后源账户净额 50000-20000=30000，目的账户 +20000；
            # 063：双腿落账同时实时同步存储余额（150000-20000 / 0+20000）
            src_balance = await client.get(f"/v1/finance/accounts/{account_id}/balance")
            assert src_balance.status_code == 200, src_balance.text
            assert src_balance.json()["transaction_net_cents"] == 30000
            assert src_balance.json()["balance_cents"] == 130000
            dst_balance = await client.get(f"/v1/finance/accounts/{second_id}/balance")
            assert dst_balance.status_code == 200, dst_balance.text
            assert dst_balance.json()["transaction_net_cents"] == 20000
            assert dst_balance.json()["balance_cents"] == 20000
            # 负例：同账户转账
            same_account = await client.post("/v1/finance/transfers", json={
                "owner_entity_id": str(owner_id),
                "from_account_id": account_id,
                "to_account_id": account_id,
                "amount_cents": 1,
            })
            assert same_account.status_code == 422

            # 标签（060）：记一笔带 tags 的交易，按 tag 过滤
            tagged = await client.post("/v1/finance/transactions", json={
                "owner_entity_id": str(owner_id),
                "account_id": account_id,
                "transaction_type": "EXPENSE",
                "amount_cents": 5000,
                "category": "grocery",
                "tags": ["daily", "test"],
                "note": "带标签支出",
            })
            assert tagged.status_code == 200, tagged.text
            tag_filtered = await client.get(
                "/v1/finance/transactions",
                params={"account_id": account_id, "tag": "daily"},
            )
            assert tag_filtered.status_code == 200, tag_filtered.text
            assert tag_filtered.json()["count"] == 1
            assert tag_filtered.json()["items"][0]["tags"] == ["daily", "test"]

            # 预算（060）：建分类预算 → 列表带 spent/remaining/usage
            period = datetime.now(timezone.utc).strftime("%Y-%m")
            budget = await client.post("/v1/finance/budgets", json={
                "owner_entity_id": str(owner_id),
                "scope": "CATEGORY",
                "category": "grocery",
                "period": period,
                "limit_cents": 100000,
            })
            assert budget.status_code == 200, budget.text
            budget_list = await client.get(
                "/v1/finance/budgets",
                params={"owner_entity_id": str(owner_id), "period": period},
            )
            assert budget_list.status_code == 200, budget_list.text
            budget_body = budget_list.json()
            assert budget_body["count"] == 1
            grocery_budget = budget_body["items"][0]
            assert grocery_budget["scope"] == "CATEGORY"
            # grocery 支出：expense 30000（被冲正，冲正归回 grocery）+ tagged 5000 → 净 5000
            assert grocery_budget["spent_cents"] == 5000
            assert grocery_budget["remaining_cents"] == 95000
            assert grocery_budget["usage_pct"] == 5.0
            # 负例：CATEGORY 缺 category / 同 owner+scope+category+period 重复
            bad_scope = await client.post("/v1/finance/budgets", json={
                "owner_entity_id": str(owner_id),
                "scope": "CATEGORY",
                "period": period,
            })
            assert bad_scope.status_code == 422
            dup = await client.post("/v1/finance/budgets", json={
                "owner_entity_id": str(owner_id),
                "scope": "CATEGORY",
                "category": "grocery",
                "period": period,
                "limit_cents": 200000,
            })
            assert dup.status_code == 409
            assert dup.json()["detail"] == "budget_already_exists"

            # 收支汇总（060）：owner 级账户概况 + 收支流（含 TRANSFER_IN 与冲正）
            summary = await client.get(
                "/v1/finance/summary",
                params={"owner_entity_id": str(owner_id)},
            )
            assert summary.status_code == 200, summary.text
            summary_body = summary.json()
            assert summary_body["accounts"]["total"] == 2
            assert summary_body["accounts"]["active"] == 2
            # 6 笔：expense/income/reversal/transfer出/transfer入/tagged expense
            assert summary_body["transactions"]["count"] == 6
            assert summary_body["transactions"]["income_cents"] == 70000
            assert summary_body["transactions"]["expense_cents"] == 55000
            assert summary_body["transactions"]["net_cents"] == 45000

            # 账单（060）：源账户按月分组的收支（5 笔，不含转入目的账户的转账）
            statement = await client.get(
                f"/v1/finance/accounts/{account_id}/statement",
                params={"group_by": "month"},
            )
            assert statement.status_code == 200, statement.text
            statement_body = statement.json()
            assert statement_body["account_id"] == account_id
            assert statement_body["currency"] == "CNY"
            # 063：150000 - 20000（转出）- 5000（标签支出）= 125000
            assert statement_body["balance_cents"] == 125000
            assert statement_body["transaction_count"] == 5
            assert statement_body["income_cents"] == 50000
            assert statement_body["expense_cents"] == 55000
            assert statement_body["net_cents"] == 25000
            assert len(statement_body["groups"]) >= 1

            # 信贷（062）：授信额度 + 贷款全生命周期 申请→审批→放款→还款→结清
            line = await client.post("/v1/finance/credit-lines", json={
                "owner_entity_id": str(owner_id),
                "line_name": "测试授信额度",
                "limit_cents": 100000,
            })
            assert line.status_code == 200, line.text
            line_id = line.json()["id"]

            def _line_used(items):
                for it in items:
                    if it["id"] == line_id:
                        return it
                raise AssertionError("credit line not found")

            line_list = await client.get(
                "/v1/finance/credit-lines",
                params={"owner_entity_id": str(owner_id)},
            )
            assert line_list.status_code == 200, line_list.text
            lv = _line_used(line_list.json()["items"])
            assert lv["limit_cents"] == 100000
            assert lv["used_cents"] == 0
            assert lv["available_cents"] == 100000

            loan = await client.post("/v1/finance/loans", json={
                "owner_entity_id": str(owner_id),
                "credit_line_id": line_id,
                "loan_name": "测试经营贷",
                "loan_type": "TERM",
                "principal_cents": 50000,
                "interest_rate_bp": 500,
                "disbursement_account_id": account_id,
                "repayment_account_id": account_id,
            })
            assert loan.status_code == 200, loan.text
            loan_id = loan.json()["id"]
            assert loan.json()["status"] == "APPLIED"
            assert loan.json()["approved_cents"] == 0

            # 未审批不能放款（状态机拦截）
            early = await client.post(f"/v1/finance/loans/{loan_id}/disburse")
            assert early.status_code == 409
            assert early.json()["detail"].startswith("loan_not_disbursable")

            approved = await client.post(
                f"/v1/finance/loans/{loan_id}/approve", json={"approved_cents": 50000}
            )
            assert approved.status_code == 200, approved.text
            assert approved.json()["status"] == "APPROVED"
            assert approved.json()["approved_cents"] == 50000

            disbursed = await client.post(f"/v1/finance/loans/{loan_id}/disburse")
            assert disbursed.status_code == 200, disbursed.text
            assert disbursed.json()["status"] == "DISBURSED"
            assert disbursed.json()["outstanding_principal_cents"] == 50000
            # 放款占用授信额度
            line_list = await client.get(
                "/v1/finance/credit-lines",
                params={"owner_entity_id": str(owner_id)},
            )
            lv = _line_used(line_list.json()["items"])
            assert lv["used_cents"] == 50000
            assert lv["available_cents"] == 50000
            # 放款出账落账（LOAN_DISBURSE 流出，关联贷款）
            disburse_tx = await client.get(
                "/v1/finance/transactions",
                params={"loan_id": loan_id, "transaction_type": "LOAN_DISBURSE"},
            )
            assert disburse_tx.status_code == 200, disburse_tx.text
            assert disburse_tx.json()["count"] == 1
            assert disburse_tx.json()["items"][0]["amount_cents"] == 50000

            repaid = await client.post(
                f"/v1/finance/loans/{loan_id}/repay", json={"amount_cents": 20000}
            )
            assert repaid.status_code == 200, repaid.text
            assert repaid.json()["status"] == "REPAYING"
            assert repaid.json()["outstanding_principal_cents"] == 30000
            assert repaid.json()["total_repaid_cents"] == 20000
            # 还款按归还本金释放授信
            line_list = await client.get(
                "/v1/finance/credit-lines",
                params={"owner_entity_id": str(owner_id)},
            )
            lv = _line_used(line_list.json()["items"])
            assert lv["used_cents"] == 30000
            # 还款入账落账（LOAN_REPAYMENT 流入）
            repay_tx = await client.get(
                "/v1/finance/transactions",
                params={"loan_id": loan_id, "transaction_type": "LOAN_REPAYMENT"},
            )
            assert repay_tx.status_code == 200, repay_tx.text
            assert repay_tx.json()["count"] == 1

            settled = await client.post(
                f"/v1/finance/loans/{loan_id}/settle", json={"write_off": False}
            )
            assert settled.status_code == 200, settled.text
            assert settled.json()["status"] == "SETTLED"
            assert settled.json()["outstanding_principal_cents"] == 0
            # 结清释放全部授信占用
            line_list = await client.get(
                "/v1/finance/credit-lines",
                params={"owner_entity_id": str(owner_id)},
            )
            lv = _line_used(line_list.json()["items"])
            assert lv["used_cents"] == 0
            assert lv["available_cents"] == 100000

            # 超额度拦截：本金 > 剩余额度，审批即 409
            big_loan = await client.post("/v1/finance/loans", json={
                "owner_entity_id": str(owner_id),
                "credit_line_id": line_id,
                "loan_name": "超额贷",
                "principal_cents": 200000,
            })
            assert big_loan.status_code == 200, big_loan.text
            big_approve = await client.post(
                f"/v1/finance/loans/{big_loan.json()['id']}/approve", json={}
            )
            assert big_approve.status_code == 409
            assert big_approve.json()["detail"].startswith("credit_limit_exceeded")

            # 币种校验（063）：入账币种必须与账户币种一致，混币拒绝
            bad_currency = await client.post("/v1/finance/transactions", json={
                "owner_entity_id": str(owner_id),
                "account_id": account_id,
                "transaction_type": "EXPENSE",
                "amount_cents": 100,
                "currency": "USD",
            })
            assert bad_currency.status_code == 422
            assert bad_currency.json()["detail"] == "transaction_currency_mismatch"

            # 应收质押（062 风控 + 063 校验）：未登记质押应收金额，审批拦截
            pledge_loan = await client.post("/v1/finance/loans", json={
                "owner_entity_id": str(owner_id),
                "loan_name": "应收质押贷-无质押",
                "loan_type": "RECEIVABLE_PLEDGE",
                "principal_cents": 30000,
            })
            assert pledge_loan.status_code == 200, pledge_loan.text
            pledge_approve = await client.post(
                f"/v1/finance/loans/{pledge_loan.json()['id']}/approve", json={}
            )
            assert pledge_approve.status_code == 422
            assert pledge_approve.json()["detail"] == "pledged_receivables_required"

            # 计息（063）：last_accrual_at 拨回一年，10% 年化、10 万本金
            # → 应计 ≈ 10000 分（365 天年、floor 到分）；重复计息增量 0。
            accrue_loan = await client.post("/v1/finance/loans", json={
                "owner_entity_id": str(owner_id),
                "loan_name": "计息测试贷",
                "loan_type": "TERM",
                "principal_cents": 100000,
                "interest_rate_bp": 1000,
            })
            assert accrue_loan.status_code == 200, accrue_loan.text
            accrue_id = accrue_loan.json()["id"]
            accrue_approve = await client.post(
                f"/v1/finance/loans/{accrue_id}/approve", json={}
            )
            assert accrue_approve.status_code == 200, accrue_approve.text
            accrue_disburse = await client.post(
                f"/v1/finance/loans/{accrue_id}/disburse"
            )
            assert accrue_disburse.status_code == 200, accrue_disburse.text
            # owner 直改计息起点（模拟历史放款）；MUTABLE/GROWTH 行允许。
            await owner.execute(
                "UPDATE financial_loans SET last_accrual_at = now() - interval '365 days' "
                "WHERE id = $1",
                UUID(accrue_id),
            )
            accrued = await client.post(f"/v1/finance/loans/{accrue_id}/accrue")
            assert accrued.status_code == 200, accrued.text
            accrued_body = accrued.json()
            assert 10000 <= accrued_body["outstanding_interest_cents"] <= 10020
            assert accrued_body["status"] == "DISBURSED"
            # 同一时点重复计息：增量 0，余额/状态不变（不产生重复审计）
            re_accrued = await client.post(f"/v1/finance/loans/{accrue_id}/accrue")
            assert re_accrued.status_code == 200, re_accrued.text
            assert (
                re_accrued.json()["outstanding_interest_cents"]
                == accrued_body["outstanding_interest_cents"]
            )
            # 未放款贷款不可计息（状态机拦截）
            not_accruable = await client.post(
                f"/v1/finance/loans/{pledge_loan.json()['id']}/accrue"
            )
            assert not_accruable.status_code == 409
            assert not_accruable.json()["detail"].startswith("loan_not_interest_accruable")

            # 对账（062）：完整性报告可读、账户数正确
            recon = await client.get(
                "/v1/finance/reconciliation",
                params={"owner_entity_id": str(owner_id)},
            )
            assert recon.status_code == 200, recon.text
            recon_body = recon.json()
            assert recon_body["total_accounts"] == 2
            assert recon_body["negative_balance_count"] == 0

            # 改账户 status / balance_cents / institution（账户可变）
            patched = await client.patch(
                f"/v1/finance/accounts/{account_id}",
                json={
                    "status": "FROZEN",
                    "balance_cents": 120000,
                    "institution": "测试银行总行",
                },
            )
            assert patched.status_code == 200, patched.text
            patched_body = patched.json()
            assert patched_body["status"] == "FROZEN"
            assert patched_body["balance_cents"] == 120000
            assert patched_body["institution"] == "测试银行总行"

            refetched = await client.get(f"/v1/finance/accounts/{account_id}")
            assert refetched.status_code == 200, refetched.text
            assert refetched.json()["status"] == "FROZEN"

            # 负例：owner 不一致 / 账户不存在 / owner 不存在 / 冲正目标不存在
            other_account = await client.post("/v1/finance/accounts", json={
                "owner_entity_id": str(other_owner_id),
                "account_name": "他人账户",
                "account_type": "CHECKING",
            })
            assert other_account.status_code == 200, other_account.text
            mismatch = await client.post("/v1/finance/transactions", json={
                "owner_entity_id": str(owner_id),
                "account_id": other_account.json()["id"],
                "transaction_type": "EXPENSE",
                "amount_cents": 1,
            })
            assert mismatch.status_code == 422
            assert mismatch.json()["detail"] == "transaction_account_owner_mismatch"

            missing_account = await client.post("/v1/finance/transactions", json={
                "owner_entity_id": str(owner_id),
                "account_id": str(uuid4()),
                "transaction_type": "EXPENSE",
                "amount_cents": 1,
            })
            assert missing_account.status_code == 404
            assert missing_account.json()["detail"] == "account_not_found"

            missing_owner = await client.post("/v1/finance/accounts", json={
                "owner_entity_id": str(uuid4()),
                "account_name": "无主账户",
            })
            assert missing_owner.status_code == 404
            assert missing_owner.json()["detail"] == "owner_entity_not_found"

            missing_reversal = await client.post("/v1/finance/transactions", json={
                "owner_entity_id": str(owner_id),
                "account_id": account_id,
                "transaction_type": "REVERSAL",
                "amount_cents": 1,
                "reverses_transaction_id": str(uuid4()),
            })
            assert missing_reversal.status_code == 404
            assert missing_reversal.json()["detail"] == "reverses_transaction_not_found"

            unknown_account = str(uuid4())
            for method, url in (
                ("get", f"/v1/finance/accounts/{unknown_account}"),
                ("patch", f"/v1/finance/accounts/{unknown_account}"),
                ("get", f"/v1/finance/accounts/{unknown_account}/balance"),
            ):
                negative = await client.request(method, url, json={"status": "CLOSED"})
                assert negative.status_code == 404, (method, url, negative.text)
                assert negative.json()["detail"] == "account_not_found"

            negative_amount = await client.post("/v1/finance/transactions", json={
                "owner_entity_id": str(owner_id),
                "account_id": account_id,
                "transaction_type": "EXPENSE",
                "amount_cents": -1,
            })
            assert negative_amount.status_code == 422

        # append-only：DB 触发器拒绝直接 UPDATE / DELETE 交易流水
        with pytest.raises(asyncpg.PostgresError) as update_error:
            await owner.execute(
                "UPDATE financial_transactions SET amount_cents = 1 WHERE id = $1",
                UUID(transaction_id),
            )
        assert (
            "append-only" in str(update_error.value)
            or "mutation policy" in str(update_error.value)
        )
        with pytest.raises(asyncpg.PostgresError) as delete_error:
            await owner.execute(
                "DELETE FROM financial_transactions WHERE id = $1",
                UUID(transaction_id),
            )
        assert (
            "append-only" in str(delete_error.value)
            or "mutation policy" in str(delete_error.value)
        )

        # 审计链：建账户 x3、改账户 x1、记交易 x4、转账 x1、建预算 x1、
        # 建授信 x1、贷款 x11（主贷 CREATE/APPROVE/DISBURSE/REPAY/SETTLE 5
        # + 超额贷 CREATE + 质押贷 CREATE（审批 422 无审计）
        # + 计息贷 CREATE/APPROVE/DISBURSE/ACCRUE 4；重复计息增量 0 无审计）
        # （被拒绝的写不产生审计）
        account_audits = await owner.fetchval(
            """
            SELECT count(*) FROM audit_events
            WHERE principal_id = $1 AND resource_type = 'FINANCIAL_ACCOUNT'
            """,
            principal_id,
        )
        transaction_audits = await owner.fetchval(
            """
            SELECT count(*) FROM audit_events
            WHERE principal_id = $1 AND resource_type = 'FINANCIAL_TRANSACTION'
            """,
            principal_id,
        )
        transfer_audits = await owner.fetchval(
            """
            SELECT count(*) FROM audit_events
            WHERE principal_id = $1 AND resource_type = 'FINANCIAL_TRANSFER'
            """,
            principal_id,
        )
        budget_audits = await owner.fetchval(
            """
            SELECT count(*) FROM audit_events
            WHERE principal_id = $1 AND resource_type = 'FINANCIAL_BUDGET'
            """,
            principal_id,
        )
        credit_line_audits = await owner.fetchval(
            """
            SELECT count(*) FROM audit_events
            WHERE principal_id = $1 AND resource_type = 'FINANCIAL_CREDIT_LINE'
            """,
            principal_id,
        )
        loan_audits = await owner.fetchval(
            """
            SELECT count(*) FROM audit_events
            WHERE principal_id = $1 AND resource_type = 'FINANCIAL_LOAN'
            """,
            principal_id,
        )
        assert account_audits == 4
        assert transaction_audits == 4
        assert transfer_audits == 1
        assert budget_audits == 1
        assert credit_line_audits == 1
        assert loan_audits == 11
    finally:
        # 清理临时数据。financial_transactions 为 append-only（DB 触发器禁止
        # DELETE），无法物理清除；以关闭账户 + 软删 owner 实体 + 删除临时
        # 凭证/审计的方式收尾，遗留行均为带唯一标记的测试数据。
        try:
            if owner_id is not None:
                await owner.execute(
                    """
                    UPDATE financial_accounts SET status = 'CLOSED'
                    WHERE owner_entity_id = ANY($1::uuid[])
                    """,
                    [owner_id, other_owner_id],
                )
                await owner.execute(
                    """
                    DELETE FROM financial_budgets
                    WHERE owner_entity_id = ANY($1::uuid[])
                    """,
                    [owner_id, other_owner_id],
                )
            for entity_id in (owner_id, other_owner_id):
                if entity_id is not None:
                    await owner.execute(
                        "UPDATE entities SET deleted_at = now() "
                        "WHERE id = $1 AND partition = 'GROWTH'",
                        entity_id,
                    )
            if principal_id is not None:
                await owner.execute(
                    "DELETE FROM audit_events WHERE principal_id = $1",
                    principal_id,
                )
                await owner.execute(
                    "DELETE FROM api_credentials WHERE principal_id = $1",
                    principal_id,
                )
                await owner.execute(
                    "DELETE FROM principals WHERE id = $1", principal_id,
                )
        except Exception:
            pass
        database.pool = None
        await pool.close()
        await owner.close()


# ---------------------------------------------------------------------------
# DB integration（二）：真银行运营深路径——credit 拒绝/先息后本/违约核销、
# 预算超支预警、账单分组、多币种、转账足额拦截、064 存量余额回填。
# 必须真跑（scratch 库 + 全量迁移），skip 即假绿。
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
@pytest.mark.skipif(not OWNER_DSN, reason="PostgreSQL owner DSN not configured")
async def test_finance_bank_real_operations_deep_paths():
    import asyncpg
    import httpx

    from amo_data.db import database
    from amo_data.main import app

    pool_dsn = RUNTIME_DSN or OWNER_DSN
    pool = await asyncpg.create_pool(pool_dsn, min_size=1, max_size=3)
    owner = await asyncpg.connect(OWNER_DSN)
    database.pool = pool
    token = f"finance-deep:{uuid4()}"
    owner_id = None
    principal_id = None
    try:
        owner_id = await owner.fetchval(
            """
            INSERT INTO entities(
                entity_type, canonical_name, partition, visibility,
                verification, source_type, source_ref, mutability
            ) VALUES ('PERSON',$1,'GROWTH','PRIVATE','UNCONFIRMED',
                      'INTEGRATION_TEST',$2,'MUTABLE')
            RETURNING id
            """,
            f"finance-deep-owner-{uuid4()}",
            f"test:finance-deep:{uuid4()}",
        )
        principal_id = await owner.fetchval(
            """
            INSERT INTO principals(code, display_name, principal_type)
            VALUES ($1,'Finance Deep Test','PLUGIN')
            RETURNING id
            """,
            f"finance-deep-{uuid4()}",
        )
        await owner.execute(
            """
            INSERT INTO api_credentials(principal_id, token_hash, scopes)
            VALUES ($1,$2,$3)
            """,
            principal_id,
            hashlib.sha256(token.encode("utf-8")).digest(),
            [
                "data:read:private",
                "data:read:domain:finance",
                "data:write:domain:finance",
            ],
        )

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://amo.test",
            headers={"Authorization": f"Bearer {token}"},
        ) as client:
            # ── ⑦ 真银行转账：余额不足整笔拒绝（双腿不落、余额不变） ──────
            acct_a = await client.post("/v1/finance/accounts", json={
                "owner_entity_id": str(owner_id),
                "account_name": "深测-不足额账户",
                "account_type": "CHECKING",
                "balance_cents": 1000,
            })
            assert acct_a.status_code == 200, acct_a.text
            acct_a_id = acct_a.json()["id"]
            acct_b = await client.post("/v1/finance/accounts", json={
                "owner_entity_id": str(owner_id),
                "account_name": "深测-收款账户",
                "account_type": "CHECKING",
            })
            assert acct_b.status_code == 200, acct_b.text
            acct_b_id = acct_b.json()["id"]

            overdraft = await client.post("/v1/finance/transfers", json={
                "owner_entity_id": str(owner_id),
                "from_account_id": acct_a_id,
                "to_account_id": acct_b_id,
                "amount_cents": 5000,
            })
            assert overdraft.status_code == 409
            assert overdraft.json()["detail"] == "insufficient_funds"
            # 原子性：两条腿都没落账，源账户余额/流水不变
            tx_after = await client.get(
                "/v1/finance/transactions",
                params={"account_id": acct_a_id},
            )
            assert tx_after.status_code == 200, tx_after.text
            assert tx_after.json()["count"] == 0
            bal_a = await client.get(f"/v1/finance/accounts/{acct_a_id}/balance")
            assert bal_a.status_code == 200, bal_a.text
            assert bal_a.json()["balance_cents"] == 1000
            # 入账足额后转账成功（063 触发器：1000+5000-5000=1000）
            fund = await client.post("/v1/finance/transactions", json={
                "owner_entity_id": str(owner_id),
                "account_id": acct_a_id,
                "transaction_type": "INCOME",
                "amount_cents": 5000,
                "category": "salary",
            })
            assert fund.status_code == 200, fund.text
            ok_transfer = await client.post("/v1/finance/transfers", json={
                "owner_entity_id": str(owner_id),
                "from_account_id": acct_a_id,
                "to_account_id": acct_b_id,
                "amount_cents": 5000,
            })
            assert ok_transfer.status_code == 200, ok_transfer.text
            bal_a2 = await client.get(f"/v1/finance/accounts/{acct_a_id}/balance")
            assert bal_a2.status_code == 200, bal_a2.text
            assert bal_a2.json()["balance_cents"] == 1000

            # ── ⑥ 多币种：USD 账户独立记账；跨币种转账拒绝 ────────────────
            usd_acct = await client.post("/v1/finance/accounts", json={
                "owner_entity_id": str(owner_id),
                "account_name": "深测-USD 账户",
                "account_type": "CHECKING",
                "currency": "USD",
            })
            assert usd_acct.status_code == 200, usd_acct.text
            usd_id = usd_acct.json()["id"]
            usd_tx = await client.post("/v1/finance/transactions", json={
                "owner_entity_id": str(owner_id),
                "account_id": usd_id,
                "transaction_type": "EXPENSE",
                "amount_cents": 500,
                "currency": "USD",
                "category": "food",
            })
            assert usd_tx.status_code == 200, usd_tx.text
            usd_bal = await client.get(f"/v1/finance/accounts/{usd_id}/balance")
            assert usd_bal.status_code == 200, usd_bal.text
            assert usd_bal.json()["currency"] == "USD"
            assert usd_bal.json()["balance_cents"] == -500
            xfer = await client.post("/v1/finance/transfers", json={
                "owner_entity_id": str(owner_id),
                "from_account_id": usd_id,
                "to_account_id": acct_b_id,
                "amount_cents": 100,
                "currency": "USD",
            })
            assert xfer.status_code == 422
            assert xfer.json()["detail"] == "transfer_currency_mismatch"

            # ── ④ 预算执行 + 超支预警：OK → WARN(≥80%) → EXCEEDED → PAUSED ─
            period = datetime.now(timezone.utc).strftime("%Y-%m")
            bud = await client.post("/v1/finance/budgets", json={
                "owner_entity_id": str(owner_id),
                "scope": "CATEGORY",
                "category": "alertcat",
                "period": period,
                "limit_cents": 10000,
            })
            assert bud.status_code == 200, bud.text
            budget_id = bud.json()["id"]

            async def _alert():
                bl = await client.get(
                    "/v1/finance/budgets",
                    params={"owner_entity_id": str(owner_id), "period": period},
                )
                assert bl.status_code == 200, bl.text
                for it in bl.json()["items"]:
                    if it["id"] == budget_id:
                        return it
                raise AssertionError("budget not found")

            item = await _alert()
            assert item["alert_level"] == "OK"
            assert item["spent_cents"] == 0

            spend85 = await client.post("/v1/finance/transactions", json={
                "owner_entity_id": str(owner_id),
                "account_id": acct_b_id,
                "transaction_type": "EXPENSE",
                "amount_cents": 8500,
                "category": "alertcat",
            })
            assert spend85.status_code == 200, spend85.text
            item = await _alert()
            assert item["spent_cents"] == 8500
            assert item["usage_pct"] == 85.0
            assert item["alert_level"] == "WARN"

            spend_more = await client.post("/v1/finance/transactions", json={
                "owner_entity_id": str(owner_id),
                "account_id": acct_b_id,
                "transaction_type": "EXPENSE",
                "amount_cents": 3500,
                "category": "alertcat",
            })
            assert spend_more.status_code == 200, spend_more.text
            item = await _alert()
            assert item["spent_cents"] == 12000
            assert item["remaining_cents"] == -2000
            assert item["alert_level"] == "EXCEEDED"

            paused = await client.patch(
                f"/v1/finance/budgets/{budget_id}", json={"status": "PAUSED"}
            )
            assert paused.status_code == 200, paused.text
            assert paused.json()["alert_level"] == "OK"

            # ── ⑤ 账单分组：group_by=category / type ───────────────────────
            st_acct = await client.post("/v1/finance/accounts", json={
                "owner_entity_id": str(owner_id),
                "account_name": "深测-账单账户",
                "account_type": "SAVINGS",
            })
            assert st_acct.status_code == 200, st_acct.text
            st_acct_id = st_acct.json()["id"]
            for tx_type, amount, category in (
                ("EXPENSE", 1000, "food"),
                ("EXPENSE", 2000, "transport"),
                ("INCOME", 5000, "salary"),
            ):
                r = await client.post("/v1/finance/transactions", json={
                    "owner_entity_id": str(owner_id),
                    "account_id": st_acct_id,
                    "transaction_type": tx_type,
                    "amount_cents": amount,
                    "category": category,
                })
                assert r.status_code == 200, r.text

            st_cat = await client.get(
                f"/v1/finance/accounts/{st_acct_id}/statement",
                params={"group_by": "category"},
            )
            assert st_cat.status_code == 200, st_cat.text
            st_cat_body = st_cat.json()
            groups = {g["key"]: g for g in st_cat_body["groups"]}
            assert set(groups) == {"food", "transport", "salary"}
            assert groups["food"]["expense_cents"] == 1000
            assert groups["transport"]["expense_cents"] == 2000
            assert groups["salary"]["income_cents"] == 5000
            assert st_cat_body["balance_cents"] == 2000  # 0 + 5000 - 3000

            st_type = await client.get(
                f"/v1/finance/accounts/{st_acct_id}/statement",
                params={"group_by": "type"},
            )
            assert st_type.status_code == 200, st_type.text
            tgroups = {g["key"]: g for g in st_type.json()["groups"]}
            assert tgroups["EXPENSE"]["expense_cents"] == 3000
            assert tgroups["INCOME"]["income_cents"] == 5000

            # ── ① 信贷拒绝路径：APPLIED → REJECTED，放款/计息/再拒绝拦截 ───
            rej_loan = await client.post("/v1/finance/loans", json={
                "owner_entity_id": str(owner_id),
                "loan_name": "深测-被拒贷款",
                "loan_type": "TERM",
                "principal_cents": 10000,
            })
            assert rej_loan.status_code == 200, rej_loan.text
            rej_id = rej_loan.json()["id"]
            rejected = await client.post(
                f"/v1/finance/loans/{rej_id}/reject",
                json={"decision_note": "信用不足"},
            )
            assert rejected.status_code == 200, rejected.text
            assert rejected.json()["status"] == "REJECTED"
            d = await client.post(f"/v1/finance/loans/{rej_id}/disburse")
            assert d.status_code == 409
            a = await client.post(f"/v1/finance/loans/{rej_id}/accrue")
            assert a.status_code == 409
            r2 = await client.post(f"/v1/finance/loans/{rej_id}/reject", json={})
            assert r2.status_code == 409

            # ── ② 先息后本还款分摊 + 授信按本金释放 ────────────────────────
            fund_acct = await client.post("/v1/finance/accounts", json={
                "owner_entity_id": str(owner_id),
                "account_name": "深测-放款资金账户",
                "account_type": "CHECKING",
                "balance_cents": 200000,
            })
            assert fund_acct.status_code == 200, fund_acct.text
            fund_id = fund_acct.json()["id"]
            line2 = await client.post("/v1/finance/credit-lines", json={
                "owner_entity_id": str(owner_id),
                "line_name": "深测-授信2",
                "limit_cents": 100000,
            })
            assert line2.status_code == 200, line2.text
            line2_id = line2.json()["id"]

            async def _line_used(line_id):
                ll = await client.get(
                    "/v1/finance/credit-lines",
                    params={"owner_entity_id": str(owner_id)},
                )
                assert ll.status_code == 200, ll.text
                for it in ll.json()["items"]:
                    if it["id"] == line_id:
                        return it
                raise AssertionError("credit line not found")

            loan = await client.post("/v1/finance/loans", json={
                "owner_entity_id": str(owner_id),
                "credit_line_id": line2_id,
                "loan_name": "深测-先息后本贷",
                "loan_type": "TERM",
                "principal_cents": 100000,
                "interest_rate_bp": 1000,
                "disbursement_account_id": fund_id,
                "repayment_account_id": fund_id,
            })
            assert loan.status_code == 200, loan.text
            loan_id = loan.json()["id"]
            approved = await client.post(
                f"/v1/finance/loans/{loan_id}/approve",
                json={"approved_cents": 100000},
            )
            assert approved.status_code == 200, approved.text
            disbursed = await client.post(f"/v1/finance/loans/{loan_id}/disburse")
            assert disbursed.status_code == 200, disbursed.text
            assert (await _line_used(line2_id))["used_cents"] == 100000

            # 计息起点拨回一年：10% 年化 × 10 万本金 ≈ 10000 分应计利息
            await owner.execute(
                "UPDATE financial_loans SET last_accrual_at = now() - interval '365 days' "
                "WHERE id = $1",
                UUID(loan_id),
            )
            accrued = await client.post(f"/v1/finance/loans/{loan_id}/accrue")
            assert accrued.status_code == 200, accrued.text
            accrued_interest = accrued.json()["outstanding_interest_cents"]
            assert 10000 <= accrued_interest <= 10020

            # 还 15000：先息（≈10000）后本（≈5000）；授信仅按归还本金释放
            repaid = await client.post(
                f"/v1/finance/loans/{loan_id}/repay",
                json={"amount_cents": 15000},
            )
            assert repaid.status_code == 200, repaid.text
            repaid_body = repaid.json()
            principal_paid = 15000 - accrued_interest
            assert repaid_body["status"] == "REPAYING"
            assert repaid_body["outstanding_interest_cents"] == 0
            assert repaid_body["outstanding_principal_cents"] == 100000 - principal_paid
            assert repaid_body["total_interest_paid_cents"] == accrued_interest
            assert repaid_body["total_repaid_cents"] == principal_paid
            assert (await _line_used(line2_id))["used_cents"] == 100000 - principal_paid
            # 还款落账（LOAN_REPAYMENT 流入，关联贷款）
            rep_tx = await client.get(
                "/v1/finance/transactions",
                params={"loan_id": loan_id, "transaction_type": "LOAN_REPAYMENT"},
            )
            assert rep_tx.status_code == 200, rep_tx.text
            assert rep_tx.json()["count"] == 1
            assert rep_tx.json()["items"][0]["amount_cents"] == 15000

            # ── ③ 违约 → 核销：DEFAULTED → WRITTEN_OFF + 授信全释放 ────────
            line3 = await client.post("/v1/finance/credit-lines", json={
                "owner_entity_id": str(owner_id),
                "line_name": "深测-授信3",
                "limit_cents": 50000,
            })
            assert line3.status_code == 200, line3.text
            line3_id = line3.json()["id"]
            loan2 = await client.post("/v1/finance/loans", json={
                "owner_entity_id": str(owner_id),
                "credit_line_id": line3_id,
                "loan_name": "深测-违约核销贷",
                "loan_type": "TERM",
                "principal_cents": 50000,
                "disbursement_account_id": fund_id,
                "repayment_account_id": fund_id,
            })
            assert loan2.status_code == 200, loan2.text
            loan2_id = loan2.json()["id"]
            a2 = await client.post(
                f"/v1/finance/loans/{loan2_id}/approve",
                json={"approved_cents": 50000},
            )
            assert a2.status_code == 200, a2.text
            d2 = await client.post(f"/v1/finance/loans/{loan2_id}/disburse")
            assert d2.status_code == 200, d2.text
            assert (await _line_used(line3_id))["used_cents"] == 50000
            defaulted = await client.post(f"/v1/finance/loans/{loan2_id}/default")
            assert defaulted.status_code == 200, defaulted.text
            assert defaulted.json()["status"] == "DEFAULTED"
            rp = await client.post(
                f"/v1/finance/loans/{loan2_id}/repay",
                json={"amount_cents": 100},
            )
            assert rp.status_code == 409
            assert rp.json()["detail"].startswith("loan_not_repayable")
            written = await client.post(
                f"/v1/finance/loans/{loan2_id}/settle",
                json={"write_off": True, "note": "确认无法收回"},
            )
            assert written.status_code == 200, written.text
            assert written.json()["status"] == "WRITTEN_OFF"
            assert written.json()["outstanding_principal_cents"] == 0
            assert (await _line_used(line3_id))["used_cents"] == 0
            st_again = await client.post(
                f"/v1/finance/loans/{loan2_id}/settle", json={"write_off": False}
            )
            assert st_again.status_code == 409

            # ── ⑧ 064 存量余额回填（必须放最后：重跑迁移会对全库账户
            #     再加一次账本净额，前面所有余额断言到此已全部完成） ────────
            bk_acct = await client.post("/v1/finance/accounts", json={
                "owner_entity_id": str(owner_id),
                "account_name": "深测-064 回填账户",
                "account_type": "SAVINGS",
                "balance_cents": 100000,
            })
            assert bk_acct.status_code == 200, bk_acct.text
            bk_id = bk_acct.json()["id"]
            for tx_type, amount in (("EXPENSE", 30000), ("INCOME", 10000)):
                r = await client.post("/v1/finance/transactions", json={
                    "owner_entity_id": str(owner_id),
                    "account_id": bk_id,
                    "transaction_type": tx_type,
                    "amount_cents": amount,
                })
                assert r.status_code == 200, r.text
            # 063 触发器已把余额同步到 80000；手动拨回 100000 模拟
            # 「063 之前的旧手工缓存、与账本脱节」的存量状态。
            await owner.execute(
                "UPDATE financial_accounts SET balance_cents = 100000 "
                "WHERE id = $1",
                UUID(bk_id),
            )
            stale = await client.get(f"/v1/finance/accounts/{bk_id}/balance")
            assert stale.status_code == 200, stale.text
            assert stale.json()["balance_cents"] == 100000
            assert stale.json()["transaction_net_cents"] == -20000

            # 以 owner 重跑 064 迁移文件（删标记 → 回填 → 标记重建）
            await owner.execute("DELETE FROM finance_balance_backfill")
            migration_sql = (
                ROOT / "migrations" / "064_finance_balance_backfill.sql"
            ).read_text(encoding="utf-8")
            await owner.execute(migration_sql)
            repaired = await client.get(f"/v1/finance/accounts/{bk_id}/balance")
            assert repaired.status_code == 200, repaired.text
            # 100000（旧缓存）+ (-20000)（账本净额）= 80000（开户底数+账本）
            assert repaired.json()["balance_cents"] == 80000

            # 幂等：标记已重建，再跑一次不重复累加
            await owner.execute(migration_sql)
            again = await client.get(f"/v1/finance/accounts/{bk_id}/balance")
            assert again.status_code == 200, again.text
            assert again.json()["balance_cents"] == 80000
    finally:
        try:
            if owner_id is not None:
                await owner.execute(
                    """
                    UPDATE financial_accounts SET status = 'CLOSED'
                    WHERE owner_entity_id = $1
                    """,
                    owner_id,
                )
                await owner.execute(
                    "DELETE FROM financial_budgets WHERE owner_entity_id = $1",
                    owner_id,
                )
                await owner.execute(
                    "UPDATE entities SET deleted_at = now() "
                    "WHERE id = $1 AND partition = 'GROWTH'",
                    owner_id,
                )
            if principal_id is not None:
                await owner.execute(
                    "DELETE FROM audit_events WHERE principal_id = $1",
                    principal_id,
                )
                await owner.execute(
                    "DELETE FROM api_credentials WHERE principal_id = $1",
                    principal_id,
                )
                await owner.execute(
                    "DELETE FROM principals WHERE id = $1", principal_id,
                )
        except Exception:
            pass
        database.pool = None
        await pool.close()
        await owner.close()