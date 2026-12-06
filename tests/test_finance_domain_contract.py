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
}
WRITE_ENDPOINTS = {
    ("POST", "/v1/finance/accounts"),
    ("PATCH", "/v1/finance/accounts/{account_id}"),
    ("POST", "/v1/finance/transactions"),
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
    assert source.count('require_domain_scope(principal, "write", "finance")') == 3
    assert source.count("check_write_labels(") >= 3
    # 读端点可见性过滤
    assert source.count("resolve_read_visibility(") >= 4
    # 所有写操作写审计（建账户/改账户/记交易）
    assert source.count("INSERT INTO audit_events") == 3
    assert "'CREATE','FINANCIAL_ACCOUNT'" in source
    assert "'UPDATE','FINANCIAL_ACCOUNT'" in source
    assert "'CREATE','FINANCIAL_TRANSACTION'" in source
    # 治理列默认值：账户 MUTABLE、交易 APPEND_ONLY、partition 默认 GROWTH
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
        == 2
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
        "currency", "counterparty", "category", "transaction_at", "note",
        "reverses_transaction_id", "partition", "visibility", "verification",
        "reality_mode", "source_type", "source_ref",
    }


def test_finance_response_models_expose_full_field_sets():
    assert set(FinanceAccountResponse.model_fields) == {
        "id", "owner_entity_id", "account_name", "institution", "account_type",
        "currency", "balance_cents", "status", "opened_on", "partition",
        "visibility", "verification", "mutability", "reality_mode",
        "source_type", "source_ref", "created_at", "updated_at",
    }
    assert set(FinanceTransactionResponse.model_fields) == {
        "id", "owner_entity_id", "account_id", "transaction_type",
        "amount_cents", "currency", "counterparty", "category", "transaction_at",
        "note", "reverses_transaction_id", "partition", "visibility",
        "verification", "mutability", "reality_mode", "source_type",
        "source_ref", "created_at",
    }
    assert set(FinanceBalanceResponse.model_fields) == {
        "account_id", "currency", "balance_cents", "transaction_net_cents",
        "transaction_count",
    }
    assert set(FinanceAccountListResponse.model_fields) == {"items", "count"}
    assert set(FinanceTransactionListResponse.model_fields) == {"items", "count"}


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

            # 余额：存储余额与按交易聚合的净额（支出-30000 + 收入+50000 + 冲正+30000）
            balance = await client.get(f"/v1/finance/accounts/{account_id}/balance")
            assert balance.status_code == 200, balance.text
            balance_body = balance.json()
            assert balance_body["balance_cents"] == 100000
            assert balance_body["transaction_net_cents"] == 50000
            assert balance_body["transaction_count"] == 3
            assert balance_body["currency"] == "CNY"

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

        # 审计链：建账户 x2、改账户 x1、记交易 x3（被拒绝的写不产生审计）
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
        assert account_audits == 3
        assert transaction_audits == 3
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