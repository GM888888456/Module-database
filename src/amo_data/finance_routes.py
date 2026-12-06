"""Banking / finance domain operation routes (migration 052).

Accounts are mutable state rows; transactions are an append-only ledger —
migration 052 installs DB triggers that reject UPDATE/DELETE on
``financial_transactions``, so corrections are new compensating records
(``REVERSAL``), never in-place edits. Every write is audited into
``audit_events``, mirroring the schedule_routes pattern.
"""

import json
from datetime import date, datetime, timezone
from typing import Annotated, Literal
from uuid import UUID, uuid4

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, model_validator

from amo_data.auth import Principal, require_scope
from amo_data.db import database
from amo_data.permissions import check_write_labels, require_domain_scope, resolve_read_visibility
from amo_data.schemas import CreatedRecordResponse

router = APIRouter(prefix="/v1/finance", tags=["domain-finance"])

AccountType = Literal[
    "SAVINGS", "CHECKING", "CREDIT", "CREDIT_CARD", "DIGITAL_WALLET",
    "INVESTMENT", "LOAN", "ESCROW", "OTHER",
]
AccountStatus = Literal["ACTIVE", "FROZEN", "CLOSED"]
TransactionType = Literal[
    "INCOME", "EXPENSE", "TRANSFER", "REFUND", "PAYMENT", "REVERSAL", "OTHER",
    "TRANSFER_IN", "LOAN_DISBURSE", "LOAN_REPAYMENT",
]
Partition = Literal["FOUNDATION", "GROWTH"]
Visibility = Literal["PRIVATE", "RELATIONSHIP", "GROUP", "PUBLIC"]
Verification = Literal["PROPOSED", "UNCONFIRMED", "OBSERVED", "INFERRED"]
RealityMode = Literal[
    "REAL_WORLD_SOURCE", "FICTIONAL_CANON", "FICTIONAL_PROPOSAL",
    "USER_ASSERTED", "TOOL_OBSERVED",
]

_CURRENCY_PATTERN = r"^[A-Z]{3}$"

_ACCOUNT_COLUMNS = (
    "id, owner_entity_id, account_name, institution, account_type, currency, "
    "balance_cents, status, opened_on, partition, visibility, verification, "
    "mutability, reality_mode, source_type, source_ref, created_at, updated_at"
)
_TRANSACTION_COLUMNS = (
    "id, owner_entity_id, account_id, transaction_type, amount_cents, currency, "
    "counterparty, category, tags, transaction_at, note, reverses_transaction_id, "
    "transfer_group_id, loan_id, partition, visibility, verification, mutability, "
    "reality_mode, source_type, source_ref, created_at"
)

# Ledger sign rules (single source of truth for transaction_delta_cents and
# the balance aggregation SQL below). TRANSFER_IN is the destination side of a
# transfer (migration 060): an inflow, paired with a TRANSFER outflow on the
# source account via transfer_group_id. LOAN_REPAYMENT / LOAN_DISBURSE (migration
# 062) are the repayment inflow and disbursement outflow of a loan, linked via
# loan_id.
_INFLOW_TYPES = ("INCOME", "REFUND", "TRANSFER_IN", "LOAN_REPAYMENT")
_OUTFLOW_TYPES = ("EXPENSE", "PAYMENT", "TRANSFER", "LOAN_DISBURSE")


def _sql_in_list(types: tuple[str, ...]) -> str:
    return "(" + ",".join(f"'{value}'" for value in types) + ")"


def transaction_delta_cents(
    transaction_type: str, amount_cents: int, reversed_type: str | None = None
) -> int:
    """Signed ledger delta of one transaction for balance aggregation.

    INCOME/REFUND/TRANSFER_IN are inflows; EXPENSE/PAYMENT/TRANSFER are
    outflows; a REVERSAL takes the opposite sign of the transaction it
    compensates (append-only corrections never rewrite history); OTHER and
    reversals whose target is unknown, OTHER, or itself a REVERSAL contribute
    zero.
    """
    if transaction_type in _INFLOW_TYPES:
        return amount_cents
    if transaction_type in _OUTFLOW_TYPES:
        return -amount_cents
    if transaction_type == "REVERSAL":
        if reversed_type in _INFLOW_TYPES:
            return -amount_cents
        if reversed_type in _OUTFLOW_TYPES:
            return amount_cents
    return 0


# ---------------------------------------------------------------------------
# Request / response models (defined in-module by contract; not in schemas.py)
# ---------------------------------------------------------------------------

class FinanceAccountCreateRequest(BaseModel):
    owner_entity_id: UUID
    account_name: str = Field(min_length=1, max_length=200)
    institution: str | None = Field(default=None, max_length=200)
    account_type: AccountType = "OTHER"
    currency: str = Field(default="CNY", pattern=_CURRENCY_PATTERN)
    balance_cents: int = 0
    status: AccountStatus = "ACTIVE"
    opened_on: date | None = None
    partition: Partition = "GROWTH"
    visibility: Visibility = "PRIVATE"
    verification: Verification = "UNCONFIRMED"
    reality_mode: RealityMode = "USER_ASSERTED"
    source_type: str = Field(default="PLUGIN_EVENT", max_length=60)
    source_ref: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def validate_account_name(self):
        if not self.account_name.strip():
            raise ValueError("account_name_required")
        return self


class FinanceAccountUpdateRequest(BaseModel):
    """Partial account update; a field is applied when it is not None.

    ``institution`` is additionally applied when explicitly present in the
    request body (so it can be cleared with an explicit null).
    """

    status: AccountStatus | None = None
    balance_cents: int | None = None
    institution: str | None = Field(default=None, max_length=200)


class FinanceTransactionCreateRequest(BaseModel):
    owner_entity_id: UUID
    account_id: UUID
    transaction_type: TransactionType
    amount_cents: int = Field(ge=0)
    currency: str = Field(default="CNY", pattern=_CURRENCY_PATTERN)
    counterparty: str | None = Field(default=None, max_length=200)
    category: str | None = Field(default=None, max_length=100)
    tags: list[str] = Field(default_factory=list)
    transaction_at: datetime | None = None
    note: str | None = Field(default=None, max_length=2000)
    reverses_transaction_id: UUID | None = None
    transfer_group_id: UUID | None = None
    loan_id: UUID | None = None
    partition: Partition = "GROWTH"
    visibility: Visibility = "PRIVATE"
    verification: Verification = "UNCONFIRMED"
    reality_mode: RealityMode = "USER_ASSERTED"
    source_type: str = Field(default="PLUGIN_EVENT", max_length=60)
    source_ref: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def validate_transaction_time(self):
        if self.transaction_at is not None and self.transaction_at.utcoffset() is None:
            raise ValueError("transaction_at must include a timezone offset")
        return self


class FinanceAccountResponse(BaseModel):
    id: UUID
    owner_entity_id: UUID
    account_name: str
    institution: str | None
    account_type: str
    currency: str
    balance_cents: int
    status: str
    opened_on: date | None
    partition: str
    visibility: str
    verification: str
    mutability: str
    reality_mode: str
    source_type: str
    source_ref: str | None
    created_at: datetime
    updated_at: datetime


class FinanceAccountListResponse(BaseModel):
    items: list[FinanceAccountResponse]
    count: int


class FinanceTransactionResponse(BaseModel):
    id: UUID
    owner_entity_id: UUID
    account_id: UUID
    transaction_type: str
    amount_cents: int
    currency: str
    counterparty: str | None
    category: str | None
    tags: list[str]
    transaction_at: datetime
    note: str | None
    reverses_transaction_id: UUID | None
    transfer_group_id: UUID | None
    loan_id: UUID | None
    partition: str
    visibility: str
    verification: str
    mutability: str
    reality_mode: str
    source_type: str
    source_ref: str | None
    created_at: datetime


class FinanceTransactionListResponse(BaseModel):
    items: list[FinanceTransactionResponse]
    count: int


class FinanceBalanceResponse(BaseModel):
    account_id: UUID
    currency: str
    balance_cents: int
    transaction_net_cents: int
    transaction_count: int


# ---------------------------------------------------------------------------
# Accounts
# ---------------------------------------------------------------------------

@router.post("/accounts", response_model=CreatedRecordResponse)
async def create_account(
    request: FinanceAccountCreateRequest,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:finance"))],
) -> CreatedRecordResponse:
    check_write_labels(principal, request.visibility, request.verification)
    require_domain_scope(principal, "write", "finance")
    account_id = uuid4()
    async with database.connection() as conn:
        async with conn.transaction():
            owner_exists = await conn.fetchval(
                "SELECT EXISTS(SELECT 1 FROM entities WHERE id = $1 AND deleted_at IS NULL)",
                request.owner_entity_id,
            )
            if not owner_exists:
                raise HTTPException(status_code=404, detail="owner_entity_not_found")

            row = await conn.fetchrow(
                """
                INSERT INTO financial_accounts (
                    id, owner_entity_id, account_name, institution, account_type,
                    currency, balance_cents, status, opened_on, partition,
                    visibility, verification, mutability, reality_mode,
                    source_type, source_ref
                ) VALUES (
                    $1,$2,$3,$4,$5,$6,$7,$8,$9,$10,
                    $11,$12,'MUTABLE',$13,$14,$15
                )
                RETURNING created_at
                """,
                account_id, request.owner_entity_id, request.account_name,
                request.institution, request.account_type, request.currency,
                request.balance_cents, request.status, request.opened_on,
                request.partition, request.visibility, request.verification,
                request.reality_mode, request.source_type, request.source_ref,
            )
            await conn.execute(
                """
                INSERT INTO audit_events
                    (principal_id, action, resource_type, resource_id, outcome, metadata)
                VALUES ($1,'CREATE','FINANCIAL_ACCOUNT',$2,'ALLOW',$3::jsonb)
                """,
                principal.id, str(account_id),
                json.dumps({
                    "account_name": request.account_name,
                    "account_type": request.account_type,
                    "institution": request.institution,
                }),
            )

    return CreatedRecordResponse(
        id=account_id, verification=request.verification,
        partition=request.partition, created_at=row["created_at"],
    )


@router.get("/accounts", response_model=FinanceAccountListResponse)
async def list_accounts(
    principal: Annotated[Principal, Depends(require_scope("data:read:domain:finance"))],
    owner_entity_id: UUID | None = None,
    status: AccountStatus | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> FinanceAccountListResponse:
    allowed_visibility = resolve_read_visibility(principal, scope_type="PRIVATE")
    filters = (
        "visibility = ANY($1::text[]) "
        "AND ($2::uuid IS NULL OR owner_entity_id = $2) "
        "AND ($3::text IS NULL OR status = $3)"
    )
    async with database.connection() as conn:
        count = await conn.fetchval(
            f"SELECT count(*) FROM financial_accounts WHERE {filters}",
            allowed_visibility, owner_entity_id, status,
        )
        rows = await conn.fetch(
            f"SELECT {_ACCOUNT_COLUMNS} FROM financial_accounts WHERE {filters} "
            "ORDER BY created_at DESC, id LIMIT $4 OFFSET $5",
            allowed_visibility, owner_entity_id, status, limit, offset,
        )
    return FinanceAccountListResponse(
        items=[FinanceAccountResponse(**dict(row)) for row in rows], count=count,
    )


@router.get("/accounts/{account_id}", response_model=FinanceAccountResponse)
async def get_account(
    account_id: UUID,
    principal: Annotated[Principal, Depends(require_scope("data:read:domain:finance"))],
) -> FinanceAccountResponse:
    allowed_visibility = resolve_read_visibility(principal, scope_type="PRIVATE")
    async with database.connection() as conn:
        row = await conn.fetchrow(
            f"SELECT {_ACCOUNT_COLUMNS} FROM financial_accounts "
            "WHERE id = $1 AND visibility = ANY($2::text[])",
            account_id, allowed_visibility,
        )
    if row is None:
        raise HTTPException(status_code=404, detail="account_not_found")
    return FinanceAccountResponse(**dict(row))


@router.patch("/accounts/{account_id}", response_model=FinanceAccountResponse)
async def update_account(
    account_id: UUID,
    request: FinanceAccountUpdateRequest,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:finance"))],
) -> FinanceAccountResponse:
    require_domain_scope(principal, "write", "finance")
    async with database.connection() as conn:
        async with conn.transaction():
            current = await conn.fetchrow(
                """
                SELECT visibility, verification, mutability, status,
                       balance_cents, institution
                FROM financial_accounts WHERE id = $1 FOR UPDATE
                """,
                account_id,
            )
            if current is None:
                raise HTTPException(status_code=404, detail="account_not_found")
            check_write_labels(principal, current["visibility"], current["verification"])
            if current["mutability"] in {"IMMUTABLE", "APPEND_ONLY"}:
                raise HTTPException(status_code=409, detail="account_is_not_mutable")

            updated_fields = request.model_fields_set
            status = request.status if request.status is not None else current["status"]
            balance_cents = (
                request.balance_cents
                if request.balance_cents is not None
                else current["balance_cents"]
            )
            institution = (
                request.institution
                if "institution" in updated_fields
                else current["institution"]
            )
            row = await conn.fetchrow(
                f"""
                UPDATE financial_accounts
                SET status = $2, balance_cents = $3, institution = $4, updated_at = now()
                WHERE id = $1
                RETURNING {_ACCOUNT_COLUMNS}
                """,
                account_id, status, balance_cents, institution,
            )
            await conn.execute(
                """
                INSERT INTO audit_events
                    (principal_id, action, resource_type, resource_id, outcome, metadata)
                VALUES ($1,'UPDATE','FINANCIAL_ACCOUNT',$2,'ALLOW',$3::jsonb)
                """,
                principal.id, str(account_id),
                json.dumps({
                    "status": status,
                    "balance_cents": balance_cents,
                    "institution": institution,
                    "changed_fields": sorted(updated_fields),
                }),
            )

    return FinanceAccountResponse(**dict(row))


# ---------------------------------------------------------------------------
# Transactions (append-only ledger)
# ---------------------------------------------------------------------------

@router.post("/transactions", response_model=CreatedRecordResponse)
async def create_transaction(
    request: FinanceTransactionCreateRequest,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:finance"))],
) -> CreatedRecordResponse:
    check_write_labels(principal, request.visibility, request.verification)
    require_domain_scope(principal, "write", "finance")
    transaction_id = uuid4()
    async with database.connection() as conn:
        async with conn.transaction():
            owner_exists = await conn.fetchval(
                "SELECT EXISTS(SELECT 1 FROM entities WHERE id = $1 AND deleted_at IS NULL)",
                request.owner_entity_id,
            )
            if not owner_exists:
                raise HTTPException(status_code=404, detail="owner_entity_not_found")

            account = await conn.fetchrow(
                "SELECT owner_entity_id, currency FROM financial_accounts "
                "WHERE id = $1",
                request.account_id,
            )
            if account is None:
                raise HTTPException(status_code=404, detail="account_not_found")
            if account["owner_entity_id"] != request.owner_entity_id:
                raise HTTPException(
                    status_code=422, detail="transaction_account_owner_mismatch"
                )
            # 余额实时准的前提：入账币种必须与账户币种一致（换汇是另一笔
            # 交易的事，不在账本里混币）。
            if request.currency != account["currency"]:
                raise HTTPException(
                    status_code=422, detail="transaction_currency_mismatch"
                )

            if request.reverses_transaction_id is not None:
                reversed_row = await conn.fetchrow(
                    "SELECT owner_entity_id, account_id FROM financial_transactions "
                    "WHERE id = $1",
                    request.reverses_transaction_id,
                )
                if reversed_row is None:
                    raise HTTPException(
                        status_code=404, detail="reverses_transaction_not_found"
                    )
                if (
                    reversed_row["account_id"] != request.account_id
                    or reversed_row["owner_entity_id"] != request.owner_entity_id
                ):
                    raise HTTPException(
                        status_code=422, detail="reverses_transaction_mismatch"
                    )

            transaction_at = request.transaction_at or datetime.now(timezone.utc)
            row = await conn.fetchrow(
                """
                INSERT INTO financial_transactions (
                    id, owner_entity_id, account_id, transaction_type,
                    amount_cents, currency, counterparty, category, tags,
                    transaction_at, note, reverses_transaction_id,
                    transfer_group_id, loan_id, partition,
                    visibility, verification, mutability, reality_mode,
                    source_type, source_ref
                ) VALUES (
                    $1,$2,$3,$4,$5,$6,$7,$8,$9,
                    $10,$11,$12,$13,$14,$15,
                    $16,$17,'APPEND_ONLY',$18,$19,$20
                )
                RETURNING created_at
                """,
                transaction_id, request.owner_entity_id, request.account_id,
                request.transaction_type, request.amount_cents, request.currency,
                request.counterparty, request.category, request.tags,
                transaction_at, request.note, request.reverses_transaction_id,
                request.transfer_group_id, request.loan_id, request.partition,
                request.visibility, request.verification, request.reality_mode,
                request.source_type, request.source_ref,
            )
            await conn.execute(
                """
                INSERT INTO audit_events
                    (principal_id, action, resource_type, resource_id, outcome, metadata)
                VALUES ($1,'CREATE','FINANCIAL_TRANSACTION',$2,'ALLOW',$3::jsonb)
                """,
                principal.id, str(transaction_id),
                json.dumps({
                    "account_id": str(request.account_id),
                    "transaction_type": request.transaction_type,
                    "amount_cents": request.amount_cents,
                }),
            )

    return CreatedRecordResponse(
        id=transaction_id, verification=request.verification,
        partition=request.partition, created_at=row["created_at"],
    )


@router.get("/transactions", response_model=FinanceTransactionListResponse)
async def list_transactions(
    principal: Annotated[Principal, Depends(require_scope("data:read:domain:finance"))],
    account_id: UUID | None = None,
    transaction_type: TransactionType | None = None,
    owner_entity_id: UUID | None = None,
    tag: str | None = None,
    loan_id: UUID | None = None,
    time_from: datetime | None = None,
    time_to: datetime | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> FinanceTransactionListResponse:
    for value in (time_from, time_to):
        if value is not None and value.utcoffset() is None:
            raise HTTPException(status_code=422, detail="naive_timestamp_rejected")
    if time_from is not None and time_to is not None and time_to < time_from:
        raise HTTPException(status_code=422, detail="transaction_time_range_invalid")

    allowed_visibility = resolve_read_visibility(principal, scope_type="PRIVATE")
    filters = (
        "visibility = ANY($1::text[]) "
        "AND ($2::uuid IS NULL OR account_id = $2) "
        "AND ($3::text IS NULL OR transaction_type = $3) "
        "AND ($4::uuid IS NULL OR owner_entity_id = $4) "
        "AND ($5::text IS NULL OR $5 = ANY(tags)) "
        "AND ($6::uuid IS NULL OR loan_id = $6) "
        "AND ($7::timestamptz IS NULL OR transaction_at >= $7) "
        "AND ($8::timestamptz IS NULL OR transaction_at <= $8)"
    )
    args = (allowed_visibility, account_id, transaction_type, owner_entity_id,
            tag, loan_id, time_from, time_to)
    async with database.connection() as conn:
        count = await conn.fetchval(
            f"SELECT count(*) FROM financial_transactions WHERE {filters}", *args,
        )
        rows = await conn.fetch(
            f"SELECT {_TRANSACTION_COLUMNS} FROM financial_transactions "
            f"WHERE {filters} ORDER BY transaction_at DESC, id LIMIT $9 OFFSET $10",
            *args, limit, offset,
        )
    return FinanceTransactionListResponse(
        items=[FinanceTransactionResponse(**dict(row)) for row in rows], count=count,
    )


# ---------------------------------------------------------------------------
# Balance: stored balance_cents plus the transaction-derived net amount.
# INCOME/REFUND are inflows; EXPENSE/PAYMENT/TRANSFER are outflows; a REVERSAL
# takes the opposite sign of the transaction it compensates (append-only
# corrections never rewrite history, so the net must be derived from the
# whole ledger).
# ---------------------------------------------------------------------------

@router.get("/accounts/{account_id}/balance", response_model=FinanceBalanceResponse)
async def get_account_balance(
    account_id: UUID,
    principal: Annotated[Principal, Depends(require_scope("data:read:domain:finance"))],
) -> FinanceBalanceResponse:
    allowed_visibility = resolve_read_visibility(principal, scope_type="PRIVATE")
    inflow_sql = _sql_in_list(_INFLOW_TYPES)
    outflow_sql = _sql_in_list(_OUTFLOW_TYPES)
    async with database.connection() as conn:
        row = await conn.fetchrow(
            f"""
            SELECT a.id,
                   a.currency,
                   a.balance_cents,
                   COALESCE(SUM(
                       CASE
                           WHEN t.transaction_type IN {inflow_sql} THEN t.amount_cents
                           WHEN t.transaction_type IN {outflow_sql}
                               THEN -t.amount_cents
                           WHEN t.transaction_type = 'REVERSAL' THEN (
                               CASE
                                   WHEN rev.transaction_type IN {inflow_sql}
                                       THEN -t.amount_cents
                                   WHEN rev.transaction_type IN {outflow_sql}
                                       THEN t.amount_cents
                                   ELSE 0
                               END
                           )
                           ELSE 0
                       END
                   ), 0)::bigint AS transaction_net_cents,
                   COUNT(t.id)::int AS transaction_count
            FROM financial_accounts a
            LEFT JOIN financial_transactions t
                   ON t.account_id = a.id AND t.owner_entity_id = a.owner_entity_id
            LEFT JOIN financial_transactions rev
                   ON rev.id = t.reverses_transaction_id
                  AND t.transaction_type = 'REVERSAL'
            WHERE a.id = $1 AND a.visibility = ANY($2::text[])
            GROUP BY a.id, a.currency, a.balance_cents
            """,
            account_id, allowed_visibility,
        )
    if row is None:
        raise HTTPException(status_code=404, detail="account_not_found")
    return FinanceBalanceResponse(
        account_id=row["id"], currency=row["currency"],
        balance_cents=row["balance_cents"],
        transaction_net_cents=row["transaction_net_cents"],
        transaction_count=row["transaction_count"],
    )


# ---------------------------------------------------------------------------
# Control-panel aggregations (read-only): owner-level 收支 summary and
# per-account 账单 (statement) grouped by month / category / type. Sign rules
# mirror transaction_delta_cents above so the UI bars match the balance math.
# ---------------------------------------------------------------------------

def _jsonb_to_dict(value: object) -> dict:
    """asyncpg returns jsonb as str (no codec registered); tolerate both."""
    if value is None:
        return {}
    if isinstance(value, dict):
        return value
    if isinstance(value, (bytes, bytearray)):
        value = value.decode("utf-8", "replace")
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except (TypeError, ValueError):
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


class FinanceSummaryAccounts(BaseModel):
    total: int
    active: int
    frozen: int
    closed: int
    by_type: dict[str, int]
    balance_by_currency: dict[str, int]


class FinanceSummaryTransactions(BaseModel):
    count: int
    income_cents: int
    expense_cents: int
    net_cents: int
    by_type: dict[str, int]
    by_category: dict[str, int]


class FinanceSummaryResponse(BaseModel):
    owner_entity_id: UUID | None
    accounts: FinanceSummaryAccounts
    transactions: FinanceSummaryTransactions


class FinanceStatementGroup(BaseModel):
    key: str
    income_cents: int
    expense_cents: int
    net_cents: int
    count: int


class FinanceStatementResponse(BaseModel):
    account_id: UUID
    currency: str
    balance_cents: int
    income_cents: int
    expense_cents: int
    net_cents: int
    transaction_count: int
    group_by: str
    groups: list[FinanceStatementGroup]


class FinanceTransferRequest(BaseModel):
    """Atomic dual-entry transfer between two accounts of the same owner.

    Creates a TRANSFER outflow on ``from_account_id`` and a TRANSFER_IN
    inflow on ``to_account_id`` sharing one ``transfer_group_id``. Both
    accounts must be ACTIVE and hold the same currency.
    """

    owner_entity_id: UUID
    from_account_id: UUID
    to_account_id: UUID
    amount_cents: int = Field(ge=1)
    currency: str = Field(default="CNY", pattern=_CURRENCY_PATTERN)
    category: str | None = Field(default=None, max_length=100)
    note: str | None = Field(default=None, max_length=2000)
    tags: list[str] = Field(default_factory=list)
    transaction_at: datetime | None = None
    partition: Partition = "GROWTH"
    visibility: Visibility = "PRIVATE"
    verification: Verification = "UNCONFIRMED"
    reality_mode: RealityMode = "USER_ASSERTED"
    source_type: str = Field(default="PLUGIN_EVENT", max_length=60)
    source_ref: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def validate_transfer(self):
        if self.from_account_id == self.to_account_id:
            raise ValueError("transfer_same_account")
        if self.transaction_at is not None and self.transaction_at.utcoffset() is None:
            raise ValueError("transaction_at must include a timezone offset")
        return self


class FinanceTransferResponse(BaseModel):
    transfer_group_id: UUID
    from_transaction_id: UUID
    to_transaction_id: UUID
    amount_cents: int
    currency: str


BudgetScope = Literal["CATEGORY", "ACCOUNT", "TOTAL"]
BudgetStatus = Literal["ACTIVE", "PAUSED", "CLOSED"]
_PERIOD_PATTERN = r"^[0-9]{4}-(0[1-9]|1[0-2])$"


class FinanceBudgetCreateRequest(BaseModel):
    owner_entity_id: UUID
    account_id: UUID | None = None
    scope: BudgetScope = "CATEGORY"
    category: str | None = Field(default=None, max_length=100)
    period: str = Field(pattern=_PERIOD_PATTERN)
    limit_cents: int = Field(default=0, ge=0)
    currency: str = Field(default="CNY", pattern=_CURRENCY_PATTERN)
    status: BudgetStatus = "ACTIVE"
    note: str | None = Field(default=None, max_length=2000)
    partition: Partition = "GROWTH"
    visibility: Visibility = "PRIVATE"
    verification: Verification = "UNCONFIRMED"
    reality_mode: RealityMode = "USER_ASSERTED"
    source_type: str = Field(default="PLUGIN_EVENT", max_length=60)
    source_ref: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def validate_scope(self):
        if self.scope == "CATEGORY" and not (self.category or "").strip():
            raise ValueError("budget_scope_category_requires_category")
        if self.scope == "ACCOUNT" and self.account_id is None:
            raise ValueError("budget_scope_account_requires_account")
        return self


class FinanceBudgetUpdateRequest(BaseModel):
    """Partial budget update; a field is applied when it is not None."""

    limit_cents: int | None = Field(default=None, ge=0)
    status: BudgetStatus | None = None
    category: str | None = Field(default=None, max_length=100)
    note: str | None = Field(default=None, max_length=2000)


class FinanceBudgetResponse(BaseModel):
    id: UUID
    owner_entity_id: UUID
    account_id: UUID | None
    scope: str
    category: str | None
    period: str
    limit_cents: int
    currency: str
    status: str
    note: str | None
    partition: str
    visibility: str
    verification: str
    mutability: str
    reality_mode: str
    source_type: str
    source_ref: str | None
    created_at: datetime
    updated_at: datetime
    spent_cents: int
    remaining_cents: int
    usage_pct: float | None
    alert_level: str = "OK"


class FinanceBudgetListResponse(BaseModel):
    items: list[FinanceBudgetResponse]
    count: int
    period: str | None


def _validate_time_range(time_from: datetime | None, time_to: datetime | None) -> None:
    for value in (time_from, time_to):
        if value is not None and value.utcoffset() is None:
            raise HTTPException(status_code=422, detail="naive_timestamp_rejected")
    if time_from is not None and time_to is not None and time_to < time_from:
        raise HTTPException(status_code=422, detail="transaction_time_range_invalid")


@router.get("/summary", response_model=FinanceSummaryResponse)
async def get_finance_summary(
    principal: Annotated[Principal, Depends(require_scope("data:read:domain:finance"))],
    owner_entity_id: UUID | None = None,
    time_from: datetime | None = None,
    time_to: datetime | None = None,
) -> FinanceSummaryResponse:
    """Owner-level banking overview: account totals + 收支 flow in a window."""
    _validate_time_range(time_from, time_to)
    allowed_visibility = resolve_read_visibility(principal, scope_type="PRIVATE")

    account_filters = "visibility = ANY($1::text[])"
    account_args: list = [allowed_visibility]
    if owner_entity_id is not None:
        account_filters += " AND owner_entity_id = $2"
        account_args.append(owner_entity_id)

    # 列必须带 t. 前缀：tx_row 的 CTE 里 financial_transactions 与
    # financial_transactions rev 自连接（REVERSAL 反号），裸列名会
    # ambiguous（062 深化加 rev 连接时引入，bank-ops2 修复）。
    tx_filters = "t.visibility = ANY($1::text[])"
    tx_args: list = [allowed_visibility]
    if owner_entity_id is not None:
        tx_filters += " AND t.owner_entity_id = $2"
        tx_args.append(owner_entity_id)
    if time_from is not None:
        tx_filters += f" AND t.transaction_at >= ${len(tx_args) + 1}"
        tx_args.append(time_from)
    if time_to is not None:
        tx_filters += f" AND t.transaction_at <= ${len(tx_args) + 1}"
        tx_args.append(time_to)

    inflow_sql = _sql_in_list(_INFLOW_TYPES)
    outflow_sql = _sql_in_list(_OUTFLOW_TYPES)
    async with database.connection() as conn:
        acc_row = await conn.fetchrow(
            f"""
            SELECT count(*)::int AS total,
                   count(*) FILTER (WHERE status = 'ACTIVE')::int AS active,
                   count(*) FILTER (WHERE status = 'FROZEN')::int AS frozen,
                   count(*) FILTER (WHERE status = 'CLOSED')::int AS closed,
                   COALESCE((SELECT jsonb_object_agg(account_type, n) FROM (
                       SELECT account_type, count(*) AS n
                       FROM financial_accounts WHERE {account_filters}
                       GROUP BY account_type) t1), '{{}}'::jsonb) AS by_type,
                   COALESCE((SELECT jsonb_object_agg(currency, bal) FROM (
                       SELECT currency, sum(balance_cents) AS bal
                       FROM financial_accounts WHERE {account_filters}
                       GROUP BY currency) t2), '{{}}'::jsonb) AS balance_by_currency
            FROM financial_accounts
            WHERE {account_filters}
            """,
            *account_args,
        )
        tx_row = await conn.fetchrow(
            f"""
            WITH rows_x AS (
                SELECT t.transaction_type AS k_type,
                       COALESCE(t.category, '未分类') AS k_cat,
                       t.amount_cents AS amount,
                       CASE
                           WHEN t.transaction_type IN {inflow_sql} THEN t.amount_cents
                           WHEN t.transaction_type IN {outflow_sql} THEN -t.amount_cents
                           WHEN t.transaction_type = 'REVERSAL' THEN (
                               CASE
                                   WHEN rev.transaction_type IN {inflow_sql} THEN -t.amount_cents
                                   WHEN rev.transaction_type IN {outflow_sql} THEN t.amount_cents
                                   ELSE 0
                               END
                           )
                           ELSE 0
                       END AS delta
                FROM financial_transactions t
                LEFT JOIN financial_transactions rev
                       ON rev.id = t.reverses_transaction_id
                      AND t.transaction_type = 'REVERSAL'
                WHERE {tx_filters}
            )
            SELECT count(*)::int AS count,
                   COALESCE(SUM(CASE WHEN k_type IN {inflow_sql}
                                     THEN amount ELSE 0 END), 0)::bigint AS income_cents,
                   COALESCE(SUM(CASE WHEN k_type IN {outflow_sql}
                                     THEN amount ELSE 0 END), 0)::bigint AS expense_cents,
                   COALESCE(SUM(delta), 0)::bigint AS net_cents,
                   COALESCE((SELECT jsonb_object_agg(k_type, s) FROM (
                       SELECT k_type, SUM(delta) AS s FROM rows_x GROUP BY k_type) t3),
                       '{{}}'::jsonb) AS by_type,
                   COALESCE((SELECT jsonb_object_agg(k_cat, s) FROM (
                       SELECT k_cat, SUM(delta) AS s FROM rows_x GROUP BY k_cat) t4),
                       '{{}}'::jsonb) AS by_category
            FROM rows_x
            """,
            *tx_args,
        )
    return FinanceSummaryResponse(
        owner_entity_id=owner_entity_id,
        accounts=FinanceSummaryAccounts(
            total=acc_row["total"], active=acc_row["active"],
            frozen=acc_row["frozen"], closed=acc_row["closed"],
            by_type=_jsonb_to_dict(acc_row["by_type"]),
            balance_by_currency=_jsonb_to_dict(acc_row["balance_by_currency"]),
        ),
        transactions=FinanceSummaryTransactions(
            count=tx_row["count"], income_cents=tx_row["income_cents"],
            expense_cents=tx_row["expense_cents"], net_cents=tx_row["net_cents"],
            by_type=_jsonb_to_dict(tx_row["by_type"]),
            by_category=_jsonb_to_dict(tx_row["by_category"]),
        ),
    )


@router.get(
    "/accounts/{account_id}/statement", response_model=FinanceStatementResponse
)
async def get_account_statement(
    account_id: UUID,
    principal: Annotated[Principal, Depends(require_scope("data:read:domain:finance"))],
    time_from: datetime | None = None,
    time_to: datetime | None = None,
    group_by: Literal["month", "category", "type"] = "month",
) -> FinanceStatementResponse:
    """账单: per-account flow in a window, grouped by month/category/type."""
    _validate_time_range(time_from, time_to)
    allowed_visibility = resolve_read_visibility(principal, scope_type="PRIVATE")
    async with database.connection() as conn:
        account = await conn.fetchrow(
            "SELECT currency, balance_cents FROM financial_accounts "
            "WHERE id = $1 AND visibility = ANY($2::text[])",
            account_id, allowed_visibility,
        )
        if account is None:
            raise HTTPException(status_code=404, detail="account_not_found")

        # t. 前缀：statement 查询与 rev 自连接（REVERSAL 反号），裸列名 ambiguous。
        filters = "t.account_id = $1 AND t.visibility = ANY($2::text[])"
        args: list = [account_id, allowed_visibility]
        if time_from is not None:
            filters += f" AND t.transaction_at >= ${len(args) + 1}"
            args.append(time_from)
        if time_to is not None:
            filters += f" AND t.transaction_at <= ${len(args) + 1}"
            args.append(time_to)

        inflow_sql = _sql_in_list(_INFLOW_TYPES)
        outflow_sql = _sql_in_list(_OUTFLOW_TYPES)
        income_case = (
            f"CASE WHEN t.transaction_type IN {inflow_sql} "
            "THEN t.amount_cents ELSE 0 END"
        )
        expense_case = (
            f"CASE WHEN t.transaction_type IN {outflow_sql} "
            "THEN t.amount_cents ELSE 0 END"
        )
        net_case = f"""
            CASE
                WHEN t.transaction_type IN {inflow_sql} THEN t.amount_cents
                WHEN t.transaction_type IN {outflow_sql} THEN -t.amount_cents
                WHEN t.transaction_type = 'REVERSAL' THEN (
                    CASE
                        WHEN rev.transaction_type IN {inflow_sql} THEN -t.amount_cents
                        WHEN rev.transaction_type IN {outflow_sql} THEN t.amount_cents
                        ELSE 0
                    END
                )
                ELSE 0
            END
        """
        join_rev = (
            "LEFT JOIN financial_transactions rev "
            "ON rev.id = t.reverses_transaction_id AND t.transaction_type = 'REVERSAL'"
        )

        head = await conn.fetchrow(
            f"""
            SELECT COALESCE(SUM({income_case}), 0)::bigint AS income_cents,
                   COALESCE(SUM({expense_case}), 0)::bigint AS expense_cents,
                   COALESCE(SUM({net_case}), 0)::bigint AS net_cents,
                   count(t.id)::int AS transaction_count
            FROM financial_transactions t
            {join_rev}
            WHERE {filters}
            """,
            *args,
        )
        group_expr = {
            "month": "to_char(t.transaction_at, 'YYYY-MM')",
            "category": "COALESCE(t.category, '未分类')",
            "type": "t.transaction_type",
        }[group_by]
        group_rows = await conn.fetch(
            f"""
            SELECT {group_expr} AS key,
                   COALESCE(SUM({income_case}), 0)::bigint AS income_cents,
                   COALESCE(SUM({expense_case}), 0)::bigint AS expense_cents,
                   COALESCE(SUM({net_case}), 0)::bigint AS net_cents,
                   count(t.id)::int AS count
            FROM financial_transactions t
            {join_rev}
            WHERE {filters}
            GROUP BY {group_expr}
            ORDER BY key DESC
            """,
            *args,
        )
    return FinanceStatementResponse(
        account_id=account_id, currency=account["currency"],
        balance_cents=account["balance_cents"],
        income_cents=head["income_cents"], expense_cents=head["expense_cents"],
        net_cents=head["net_cents"], transaction_count=head["transaction_count"],
        group_by=group_by,
        groups=[
            FinanceStatementGroup(
                key=str(row["key"]), income_cents=row["income_cents"],
                expense_cents=row["expense_cents"], net_cents=row["net_cents"],
                count=row["count"],
            )
            for row in group_rows
        ],
    )


# ---------------------------------------------------------------------------
# Transfers (migration 060): atomic dual-entry moves between two accounts of
# the same owner — a TRANSFER outflow on the source and a TRANSFER_IN inflow
# on the destination sharing one transfer_group_id. Both accounts must be
# ACTIVE and hold the same currency; the pair is written in one transaction.
# ---------------------------------------------------------------------------

@router.post("/transfers", response_model=FinanceTransferResponse)
async def create_transfer(
    request: FinanceTransferRequest,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:finance"))],
) -> FinanceTransferResponse:
    check_write_labels(principal, request.visibility, request.verification)
    require_domain_scope(principal, "write", "finance")
    transfer_group_id = uuid4()
    from_transaction_id = uuid4()
    to_transaction_id = uuid4()
    transaction_at = request.transaction_at or datetime.now(timezone.utc)
    async with database.connection() as conn:
        async with conn.transaction():
            owner_exists = await conn.fetchval(
                "SELECT EXISTS(SELECT 1 FROM entities WHERE id = $1 AND deleted_at IS NULL)",
                request.owner_entity_id,
            )
            if not owner_exists:
                raise HTTPException(status_code=404, detail="owner_entity_not_found")

            accounts = await conn.fetch(
                "SELECT id, owner_entity_id, currency, status, balance_cents "
                "FROM financial_accounts WHERE id = ANY($1::uuid[])",
                [request.from_account_id, request.to_account_id],
            )
            by_id = {row["id"]: row for row in accounts}
            from_account = by_id.get(request.from_account_id)
            to_account = by_id.get(request.to_account_id)
            if from_account is None or to_account is None:
                raise HTTPException(status_code=404, detail="account_not_found")
            if (
                from_account["owner_entity_id"] != request.owner_entity_id
                or to_account["owner_entity_id"] != request.owner_entity_id
            ):
                raise HTTPException(
                    status_code=422, detail="transaction_account_owner_mismatch"
                )
            if (
                from_account["currency"] != to_account["currency"]
                or request.currency != from_account["currency"]
            ):
                raise HTTPException(
                    status_code=422, detail="transfer_currency_mismatch"
                )
            if from_account["status"] != "ACTIVE" or to_account["status"] != "ACTIVE":
                raise HTTPException(status_code=409, detail="account_not_active")
            # 真银行转账：源账户余额（063 触发器实时同步）必须足额；不足则
            # 整笔拒绝——双分录一条都不落，余额保持不变（原子性）。
            if request.amount_cents > from_account["balance_cents"]:
                raise HTTPException(
                    status_code=409, detail="insufficient_funds"
                )

            insert_sql = """
                INSERT INTO financial_transactions (
                    id, owner_entity_id, account_id, transaction_type,
                    amount_cents, currency, counterparty, category, tags,
                    transaction_at, note, reverses_transaction_id,
                    transfer_group_id, partition,
                    visibility, verification, mutability, reality_mode,
                    source_type, source_ref
                ) VALUES (
                    $1,$2,$3,$4,$5,$6,$7,$8,$9,
                    $10,$11,$12,$13,$14,
                    $15,$16,'APPEND_ONLY',$17,$18,$19
                )
            """
            await conn.execute(
                insert_sql,
                from_transaction_id, request.owner_entity_id,
                request.from_account_id, "TRANSFER", request.amount_cents,
                from_account["currency"], None, request.category, request.tags,
                transaction_at, request.note, None, transfer_group_id,
                request.partition, request.visibility, request.verification,
                request.reality_mode, request.source_type, request.source_ref,
            )
            await conn.execute(
                insert_sql,
                to_transaction_id, request.owner_entity_id,
                request.to_account_id, "TRANSFER_IN", request.amount_cents,
                to_account["currency"], None, request.category, request.tags,
                transaction_at, request.note, None, transfer_group_id,
                request.partition, request.visibility, request.verification,
                request.reality_mode, request.source_type, request.source_ref,
            )
            await conn.execute(
                """
                INSERT INTO audit_events
                    (principal_id, action, resource_type, resource_id, outcome, metadata)
                VALUES ($1,'CREATE','FINANCIAL_TRANSFER',$2,'ALLOW',$3::jsonb)
                """,
                principal.id, str(transfer_group_id),
                json.dumps({
                    "from_account_id": str(request.from_account_id),
                    "to_account_id": str(request.to_account_id),
                    "amount_cents": request.amount_cents,
                    "currency": request.currency,
                }),
            )

    return FinanceTransferResponse(
        transfer_group_id=transfer_group_id,
        from_transaction_id=from_transaction_id,
        to_transaction_id=to_transaction_id,
        amount_cents=request.amount_cents,
        currency=from_account["currency"],
    )


# ---------------------------------------------------------------------------
# Budgets (migration 060): monthly spending limits per owner/scope/category/
# account. limit_cents is stored; spent/remaining/usage are computed live from
# the append-only ledger so they always reflect corrections (REVERSAL).
# ---------------------------------------------------------------------------

_BUDGET_COLUMNS = (
    "id, owner_entity_id, account_id, scope, category, period, limit_cents, "
    "currency, status, note, partition, visibility, verification, mutability, "
    "reality_mode, source_type, source_ref, created_at, updated_at"
)


async def _budget_spent_map(conn, budgets, allowed_visibility) -> dict:
    """{(owner, period): [(category, account_id, spent_cents), ...]}.

    A REVERSAL is attributed to the category/account of the transaction it
    compensates (not its own), so corrections offset the spending they cancel.
    """
    outflow_sql = _sql_in_list(_OUTFLOW_TYPES)
    pairs = {(row["owner_entity_id"], row["period"]) for row in budgets}
    result: dict = {}
    for owner, period in pairs:
        rows = await conn.fetch(
            f"""
            WITH tx_groups AS (
                SELECT CASE WHEN t.transaction_type = 'REVERSAL'
                            THEN COALESCE(rev.category, '')
                            ELSE COALESCE(t.category, '') END AS category,
                       CASE WHEN t.transaction_type = 'REVERSAL'
                            THEN rev.account_id
                            ELSE t.account_id END AS account_id,
                       CASE WHEN t.transaction_type IN {outflow_sql}
                            THEN t.amount_cents ELSE 0 END AS gross,
                       CASE WHEN t.transaction_type = 'REVERSAL'
                             AND rev.transaction_type IN {outflow_sql}
                            THEN -t.amount_cents ELSE 0 END AS adj
                FROM financial_transactions t
                LEFT JOIN financial_transactions rev
                       ON rev.id = t.reverses_transaction_id
                      AND t.transaction_type = 'REVERSAL'
                WHERE t.owner_entity_id = $1
                  AND to_char(t.transaction_at, 'YYYY-MM') = $2
                  AND t.visibility = ANY($3::text[])
            )
            SELECT category, account_id,
                   COALESCE(SUM(gross), 0)::bigint
                   + COALESCE(SUM(adj), 0)::bigint AS spent
            FROM tx_groups
            GROUP BY category, account_id
            """,
            owner, period, allowed_visibility,
        )
        result[(owner, period)] = [
            (row["category"], row["account_id"], row["spent"]) for row in rows
        ]
    return result


def _budget_spent_for(budget, spent_map) -> int:
    groups = spent_map.get((budget["owner_entity_id"], budget["period"]), [])
    scope = budget["scope"]
    if scope == "TOTAL":
        return sum(spent for _, _, spent in groups)
    if scope == "CATEGORY":
        return sum(
            spent for cat, _, spent in groups if cat == (budget["category"] or "")
        )
    return sum(spent for _, acct, spent in groups if acct == budget["account_id"])


def _budget_response(row, spent_map) -> FinanceBudgetResponse:
    budget = dict(row)
    spent = _budget_spent_for(row, spent_map)
    remaining = budget["limit_cents"] - spent
    usage = (
        round(spent / budget["limit_cents"] * 100, 1)
        if budget["limit_cents"] > 0 else None
    )
    # 超支预警：已超支 EXCEEDED；用量 ≥80% WARN；其余 OK（暂停/关闭的预算不预警）。
    if budget.get("status") in {"PAUSED", "CLOSED"}:
        alert = "OK"
    elif remaining < 0:
        alert = "EXCEEDED"
    elif usage is not None and usage >= 80:
        alert = "WARN"
    else:
        alert = "OK"
    return FinanceBudgetResponse(
        **budget, spent_cents=spent, remaining_cents=remaining, usage_pct=usage,
        alert_level=alert,
    )


@router.post("/budgets", response_model=CreatedRecordResponse)
async def create_budget(
    request: FinanceBudgetCreateRequest,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:finance"))],
) -> CreatedRecordResponse:
    check_write_labels(principal, request.visibility, request.verification)
    require_domain_scope(principal, "write", "finance")
    budget_id = uuid4()
    async with database.connection() as conn:
        async with conn.transaction():
            owner_exists = await conn.fetchval(
                "SELECT EXISTS(SELECT 1 FROM entities WHERE id = $1 AND deleted_at IS NULL)",
                request.owner_entity_id,
            )
            if not owner_exists:
                raise HTTPException(status_code=404, detail="owner_entity_not_found")
            if request.account_id is not None:
                account = await conn.fetchrow(
                    "SELECT owner_entity_id FROM financial_accounts WHERE id = $1",
                    request.account_id,
                )
                if account is None:
                    raise HTTPException(status_code=404, detail="account_not_found")
                if account["owner_entity_id"] != request.owner_entity_id:
                    raise HTTPException(
                        status_code=422, detail="transaction_account_owner_mismatch"
                    )
            try:
                row = await conn.fetchrow(
                    """
                    INSERT INTO financial_budgets (
                        id, owner_entity_id, account_id, scope, category, period,
                        limit_cents, currency, status, note, partition,
                        visibility, verification, mutability, reality_mode,
                        source_type, source_ref
                    ) VALUES (
                        $1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,
                        $12,$13,'MUTABLE',$14,$15,$16
                    )
                    RETURNING created_at
                    """,
                    budget_id, request.owner_entity_id, request.account_id,
                    request.scope, request.category, request.period,
                    request.limit_cents, request.currency, request.status,
                    request.note, request.partition, request.visibility,
                    request.verification, request.reality_mode, request.source_type,
                    request.source_ref,
                )
            except asyncpg.UniqueViolationError:
                raise HTTPException(
                    status_code=409, detail="budget_already_exists"
                ) from None
            await conn.execute(
                """
                INSERT INTO audit_events
                    (principal_id, action, resource_type, resource_id, outcome, metadata)
                VALUES ($1,'CREATE','FINANCIAL_BUDGET',$2,'ALLOW',$3::jsonb)
                """,
                principal.id, str(budget_id),
                json.dumps({
                    "scope": request.scope,
                    "category": request.category,
                    "period": request.period,
                    "limit_cents": request.limit_cents,
                }),
            )
    return CreatedRecordResponse(
        id=budget_id, verification=request.verification,
        partition=request.partition, created_at=row["created_at"],
    )


@router.get("/budgets", response_model=FinanceBudgetListResponse)
async def list_budgets(
    principal: Annotated[Principal, Depends(require_scope("data:read:domain:finance"))],
    owner_entity_id: UUID | None = None,
    period: str | None = Query(default=None, pattern=_PERIOD_PATTERN),
    status: BudgetStatus | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> FinanceBudgetListResponse:
    allowed_visibility = resolve_read_visibility(principal, scope_type="PRIVATE")
    filters = (
        "visibility = ANY($1::text[]) "
        "AND ($2::uuid IS NULL OR owner_entity_id = $2) "
        "AND ($3::text IS NULL OR period = $3) "
        "AND ($4::text IS NULL OR status = $4)"
    )
    args = (allowed_visibility, owner_entity_id, period, status)
    async with database.connection() as conn:
        count = await conn.fetchval(
            f"SELECT count(*) FROM financial_budgets WHERE {filters}", *args,
        )
        rows = await conn.fetch(
            f"SELECT {_BUDGET_COLUMNS} FROM financial_budgets WHERE {filters} "
            "ORDER BY period DESC, scope, category, created_at DESC "
            "LIMIT $5 OFFSET $6",
            *args, limit, offset,
        )
        spent_map = await _budget_spent_map(conn, rows, allowed_visibility)
    return FinanceBudgetListResponse(
        items=[_budget_response(row, spent_map) for row in rows],
        count=count, period=period,
    )


@router.patch("/budgets/{budget_id}", response_model=FinanceBudgetResponse)
async def update_budget(
    budget_id: UUID,
    request: FinanceBudgetUpdateRequest,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:finance"))],
) -> FinanceBudgetResponse:
    require_domain_scope(principal, "write", "finance")
    allowed_visibility = resolve_read_visibility(principal, scope_type="PRIVATE")
    async with database.connection() as conn:
        async with conn.transaction():
            current = await conn.fetchrow(
                """
                SELECT visibility, verification, mutability,
                       limit_cents, status, category, note
                FROM financial_budgets WHERE id = $1 FOR UPDATE
                """,
                budget_id,
            )
            if current is None:
                raise HTTPException(status_code=404, detail="budget_not_found")
            check_write_labels(principal, current["visibility"], current["verification"])
            if current["mutability"] in {"IMMUTABLE", "APPEND_ONLY"}:
                raise HTTPException(status_code=409, detail="budget_is_not_mutable")

            updated_fields = request.model_fields_set
            limit_cents = (
                request.limit_cents
                if request.limit_cents is not None else current["limit_cents"]
            )
            status = request.status if request.status is not None else current["status"]
            category = (
                request.category if "category" in updated_fields
                else current["category"]
            )
            note = request.note if "note" in updated_fields else current["note"]
            row = await conn.fetchrow(
                f"""
                UPDATE financial_budgets
                SET limit_cents = $2, status = $3, category = $4, note = $5,
                    updated_at = now()
                WHERE id = $1
                RETURNING {_BUDGET_COLUMNS}
                """,
                budget_id, limit_cents, status, category, note,
            )
            await conn.execute(
                """
                INSERT INTO audit_events
                    (principal_id, action, resource_type, resource_id, outcome, metadata)
                VALUES ($1,'UPDATE','FINANCIAL_BUDGET',$2,'ALLOW',$3::jsonb)
                """,
                principal.id, str(budget_id),
                json.dumps({
                    "limit_cents": limit_cents,
                    "status": status,
                    "changed_fields": sorted(updated_fields),
                }),
            )
            spent_map = await _budget_spent_map(conn, [row], allowed_visibility)
    return _budget_response(row, spent_map)# ---------------------------------------------------------------------------
# Credit lines (migration 062): 授信额度. used_cents is占用 by loan disbursement
# and released on repayment / settlement; available = limit - used.
# ---------------------------------------------------------------------------

CreditLineStatus = Literal["ACTIVE", "FROZEN", "CLOSED", "EXPIRED"]
LoanType = Literal[
    "TERM", "LINE", "RECEIVABLE_PLEDGE", "MORTGAGE", "FACTORING", "OTHER",
]
LoanStatus = Literal[
    "APPLIED", "UNDER_REVIEW", "APPROVED", "REJECTED", "DISBURSED", "REPAYING",
    "SETTLED", "DEFAULTED", "WRITTEN_OFF",
]

_CREDIT_LINE_COLUMNS = (
    "id, owner_entity_id, borrower_entity_id, line_name, limit_cents, used_cents, "
    "currency, status, expires_on, note, partition, visibility, verification, "
    "mutability, reality_mode, source_type, source_ref, created_at, updated_at"
)
_LOAN_COLUMNS = (
    "id, owner_entity_id, borrower_entity_id, credit_line_id, loan_name, loan_type, "
    "principal_cents, approved_cents, currency, interest_rate_bp, term_months, "
    "status, disbursement_account_id, repayment_account_id, "
    "outstanding_principal_cents, outstanding_interest_cents, total_repaid_cents, "
    "total_interest_paid_cents, applied_at, decided_at, disbursed_at, settled_at, "
    "last_accrual_at, "
    "decision_note, collateral_description, pledged_receivables_cents, note, "
    "partition, visibility, verification, mutability, reality_mode, source_type, "
    "source_ref, created_at, updated_at"
)


class FinanceCreditLineCreateRequest(BaseModel):
    owner_entity_id: UUID
    borrower_entity_id: UUID | None = None
    line_name: str = Field(min_length=1, max_length=200)
    limit_cents: int = Field(default=0, ge=0)
    currency: str = Field(default="CNY", pattern=_CURRENCY_PATTERN)
    status: CreditLineStatus = "ACTIVE"
    expires_on: date | None = None
    note: str | None = Field(default=None, max_length=2000)
    partition: Partition = "GROWTH"
    visibility: Visibility = "PRIVATE"
    verification: Verification = "UNCONFIRMED"
    reality_mode: RealityMode = "USER_ASSERTED"
    source_type: str = Field(default="PLUGIN_EVENT", max_length=60)
    source_ref: str | None = Field(default=None, max_length=500)


class FinanceCreditLineUpdateRequest(BaseModel):
    limit_cents: int | None = Field(default=None, ge=0)
    used_cents: int | None = Field(default=None, ge=0)
    status: CreditLineStatus | None = None
    note: str | None = Field(default=None, max_length=2000)


class FinanceCreditLineResponse(BaseModel):
    id: UUID
    owner_entity_id: UUID
    borrower_entity_id: UUID | None
    line_name: str
    limit_cents: int
    used_cents: int
    available_cents: int
    currency: str
    status: str
    expires_on: date | None
    note: str | None
    partition: str
    visibility: str
    verification: str
    mutability: str
    reality_mode: str
    source_type: str
    source_ref: str | None
    created_at: datetime
    updated_at: datetime


class FinanceCreditLineListResponse(BaseModel):
    items: list[FinanceCreditLineResponse]
    count: int


class FinanceLoanCreateRequest(BaseModel):
    owner_entity_id: UUID
    borrower_entity_id: UUID | None = None
    credit_line_id: UUID | None = None
    loan_name: str = Field(min_length=1, max_length=200)
    loan_type: LoanType = "TERM"
    principal_cents: int = Field(default=0, ge=0)
    currency: str = Field(default="CNY", pattern=_CURRENCY_PATTERN)
    interest_rate_bp: int = Field(default=0, ge=0)
    term_months: int | None = Field(default=None, ge=1)
    disbursement_account_id: UUID | None = None
    repayment_account_id: UUID | None = None
    collateral_description: str | None = Field(default=None, max_length=2000)
    pledged_receivables_cents: int = Field(default=0, ge=0)
    note: str | None = Field(default=None, max_length=2000)
    partition: Partition = "GROWTH"
    visibility: Visibility = "PRIVATE"
    verification: Verification = "UNCONFIRMED"
    reality_mode: RealityMode = "USER_ASSERTED"
    source_type: str = Field(default="PLUGIN_EVENT", max_length=60)
    source_ref: str | None = Field(default=None, max_length=500)


class FinanceLoanDecisionRequest(BaseModel):
    """审批决定（approve / reject 共用）。"""

    approved_cents: int | None = Field(default=None, ge=0)
    interest_rate_bp: int | None = Field(default=None, ge=0)
    decision_note: str | None = Field(default=None, max_length=2000)


class FinanceLoanRepayRequest(BaseModel):
    """还款：默认先息后本自动分摊；也可显式指定本金 / 利息分摊额。"""

    amount_cents: int = Field(ge=1)
    principal_cents: int | None = Field(default=None, ge=0)
    interest_cents: int | None = Field(default=None, ge=0)
    note: str | None = Field(default=None, max_length=2000)
    transaction_at: datetime | None = None

    @model_validator(mode="after")
    def validate_repay_time(self):
        if self.transaction_at is not None and self.transaction_at.utcoffset() is None:
            raise ValueError("transaction_at must include a timezone offset")
        return self


class FinanceLoanSettleRequest(BaseModel):
    """结清 / 核销：write_off=true 时记 WRITTEN_OFF（坏账核销），否则 SETTLED。"""

    write_off: bool = False
    note: str | None = Field(default=None, max_length=2000)


class FinanceLoanResponse(BaseModel):
    id: UUID
    owner_entity_id: UUID
    borrower_entity_id: UUID | None
    credit_line_id: UUID | None
    loan_name: str
    loan_type: str
    principal_cents: int
    approved_cents: int
    currency: str
    interest_rate_bp: int
    term_months: int | None
    status: str
    disbursement_account_id: UUID | None
    repayment_account_id: UUID | None
    outstanding_principal_cents: int
    outstanding_interest_cents: int
    total_repaid_cents: int
    total_interest_paid_cents: int
    applied_at: datetime
    decided_at: datetime | None
    disbursed_at: datetime | None
    settled_at: datetime | None
    last_accrual_at: datetime | None
    decision_note: str | None
    collateral_description: str | None
    pledged_receivables_cents: int
    note: str | None
    partition: str
    visibility: str
    verification: str
    mutability: str
    reality_mode: str
    source_type: str
    source_ref: str | None
    created_at: datetime
    updated_at: datetime


class FinanceLoanListResponse(BaseModel):
    items: list[FinanceLoanResponse]
    count: int


class FinanceReconciliationAccount(BaseModel):
    account_id: UUID
    account_name: str
    currency: str
    status: str
    stored_balance_cents: int
    ledger_net_cents: int
    transaction_count: int
    last_transaction_at: datetime | None


class FinanceReconciliationIssue(BaseModel):
    code: str
    severity: str
    account_id: UUID | None = None
    loan_id: UUID | None = None
    credit_line_id: UUID | None = None
    detail: str


class FinanceReconciliationResponse(BaseModel):
    owner_entity_id: UUID | None
    accounts: list[FinanceReconciliationAccount]
    issues: list[FinanceReconciliationIssue]
    total_accounts: int
    issue_count: int
    negative_balance_count: int


async def _loan_row(conn, loan_id, allowed_visibility):
    row = await conn.fetchrow(
        f"SELECT {_LOAN_COLUMNS} FROM financial_loans "
        "WHERE id = $1 AND visibility = ANY($2::text[])",
        loan_id, allowed_visibility,
    )
    if row is None:
        raise HTTPException(status_code=404, detail="loan_not_found")
    return row


def _loan_response(row) -> FinanceLoanResponse:
    return FinanceLoanResponse(**dict(row))


async def _check_credit_limit(conn, credit_line_id, amount_cents):
    """放款前校验授信额度：used + amount 不得超过 limit（超额度拦截）。"""
    if credit_line_id is None:
        return
    line = await conn.fetchrow(
        "SELECT limit_cents, used_cents, status, line_name "
        "FROM financial_credit_lines WHERE id = $1",
        credit_line_id,
    )
    if line is None:
        raise HTTPException(status_code=404, detail="credit_line_not_found")
    if line["status"] != "ACTIVE":
        raise HTTPException(status_code=409, detail="credit_line_not_active")
    if line["used_cents"] + amount_cents > line["limit_cents"]:
        raise HTTPException(
            status_code=409,
            detail="credit_limit_exceeded"
                   + f":used={line['used_cents']}+{amount_cents}>limit={line['limit_cents']}",
        )


@router.post("/credit-lines", response_model=CreatedRecordResponse)
async def create_credit_line(
    request: FinanceCreditLineCreateRequest,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:finance"))],
) -> CreatedRecordResponse:
    check_write_labels(principal, request.visibility, request.verification)
    require_domain_scope(principal, "write", "finance")
    line_id = uuid4()
    async with database.connection() as conn:
        async with conn.transaction():
            owner_exists = await conn.fetchval(
                "SELECT EXISTS(SELECT 1 FROM entities WHERE id = $1 AND deleted_at IS NULL)",
                request.owner_entity_id,
            )
            if not owner_exists:
                raise HTTPException(status_code=404, detail="owner_entity_not_found")
            row = await conn.fetchrow(
                """
                INSERT INTO financial_credit_lines (
                    id, owner_entity_id, borrower_entity_id, line_name, limit_cents,
                    used_cents, currency, status, expires_on, note, partition,
                    visibility, verification, mutability, reality_mode,
                    source_type, source_ref
                ) VALUES (
                    $1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,
                    $12,$13,'MUTABLE',$14,$15,$16
                )
                RETURNING created_at
                """,
                line_id, request.owner_entity_id, request.borrower_entity_id,
                request.line_name, request.limit_cents, 0, request.currency,
                request.status, request.expires_on, request.note, request.partition,
                request.visibility, request.verification, request.reality_mode,
                request.source_type, request.source_ref,
            )
            await conn.execute(
                """
                INSERT INTO audit_events
                    (principal_id, action, resource_type, resource_id, outcome, metadata)
                VALUES ($1,'CREATE','FINANCIAL_CREDIT_LINE',$2,'ALLOW',$3::jsonb)
                """,
                principal.id, str(line_id),
                json.dumps({
                    "line_name": request.line_name,
                    "limit_cents": request.limit_cents,
                    "borrower_entity_id": str(request.borrower_entity_id)
                    if request.borrower_entity_id else None,
                }),
            )
    return CreatedRecordResponse(
        id=line_id, verification=request.verification,
        partition=request.partition, created_at=row["created_at"],
    )


@router.get("/credit-lines", response_model=FinanceCreditLineListResponse)
async def list_credit_lines(
    principal: Annotated[Principal, Depends(require_scope("data:read:domain:finance"))],
    owner_entity_id: UUID | None = None,
    borrower_entity_id: UUID | None = None,
    status: CreditLineStatus | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> FinanceCreditLineListResponse:
    allowed_visibility = resolve_read_visibility(principal, scope_type="PRIVATE")
    filters = (
        "visibility = ANY($1::text[]) "
        "AND ($2::uuid IS NULL OR owner_entity_id = $2) "
        "AND ($3::uuid IS NULL OR borrower_entity_id = $3) "
        "AND ($4::text IS NULL OR status = $4)"
    )
    args = (allowed_visibility, owner_entity_id, borrower_entity_id, status)
    async with database.connection() as conn:
        count = await conn.fetchval(
            f"SELECT count(*) FROM financial_credit_lines WHERE {filters}", *args,
        )
        rows = await conn.fetch(
            f"SELECT {_CREDIT_LINE_COLUMNS} FROM financial_credit_lines WHERE {filters} "
            "ORDER BY created_at DESC, id LIMIT $5 OFFSET $6",
            *args, limit, offset,
        )
    items = []
    for row in rows:
        line = dict(row)
        line["available_cents"] = line["limit_cents"] - line["used_cents"]
        items.append(FinanceCreditLineResponse(**line))
    return FinanceCreditLineListResponse(items=items, count=count)


@router.patch("/credit-lines/{line_id}", response_model=FinanceCreditLineResponse)
async def update_credit_line(
    line_id: UUID,
    request: FinanceCreditLineUpdateRequest,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:finance"))],
) -> FinanceCreditLineResponse:
    require_domain_scope(principal, "write", "finance")
    async with database.connection() as conn:
        async with conn.transaction():
            current = await conn.fetchrow(
                "SELECT visibility, verification, mutability, limit_cents, used_cents, "
                "status, note FROM financial_credit_lines WHERE id = $1 FOR UPDATE",
                line_id,
            )
            if current is None:
                raise HTTPException(status_code=404, detail="credit_line_not_found")
            check_write_labels(principal, current["visibility"], current["verification"])
            if current["mutability"] in {"IMMUTABLE", "APPEND_ONLY"}:
                raise HTTPException(status_code=409, detail="credit_line_is_not_mutable")
            updated = request.model_fields_set
            limit_cents = (
                request.limit_cents
                if request.limit_cents is not None else current["limit_cents"]
            )
            used_cents = (
                request.used_cents
                if request.used_cents is not None else current["used_cents"]
            )
            status = request.status if request.status is not None else current["status"]
            note = request.note if "note" in updated else current["note"]
            row = await conn.fetchrow(
                f"""
                UPDATE financial_credit_lines
                SET limit_cents = $2, used_cents = $3, status = $4, note = $5,
                    updated_at = now()
                WHERE id = $1
                RETURNING {_CREDIT_LINE_COLUMNS}
                """,
                line_id, limit_cents, used_cents, status, note,
            )
            await conn.execute(
                """
                INSERT INTO audit_events
                    (principal_id, action, resource_type, resource_id, outcome, metadata)
                VALUES ($1,'UPDATE','FINANCIAL_CREDIT_LINE',$2,'ALLOW',$3::jsonb)
                """,
                principal.id, str(line_id),
                json.dumps({
                    "limit_cents": limit_cents, "used_cents": used_cents,
                    "status": status, "changed_fields": sorted(updated),
                }),
            )
    line = dict(row)
    line["available_cents"] = line["limit_cents"] - line["used_cents"]
    return FinanceCreditLineResponse(**line)


# ---------------------------------------------------------------------------
# Loans (migration 062): full lifecycle 申请→审批→放款→还款→结清, with credit-line
# occupancy and optional ledger linkage (LOAN_DISBURSE / LOAN_REPAYMENT).
# ---------------------------------------------------------------------------

@router.post("/loans", response_model=FinanceLoanResponse)
async def create_loan(
    request: FinanceLoanCreateRequest,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:finance"))],
) -> CreatedRecordResponse:
    check_write_labels(principal, request.visibility, request.verification)
    require_domain_scope(principal, "write", "finance")
    loan_id = uuid4()
    async with database.connection() as conn:
        async with conn.transaction():
            owner_exists = await conn.fetchval(
                "SELECT EXISTS(SELECT 1 FROM entities WHERE id = $1 AND deleted_at IS NULL)",
                request.owner_entity_id,
            )
            if not owner_exists:
                raise HTTPException(status_code=404, detail="owner_entity_not_found")
            if request.credit_line_id is not None:
                line = await conn.fetchrow(
                    "SELECT owner_entity_id FROM financial_credit_lines WHERE id = $1",
                    request.credit_line_id,
                )
                if line is None:
                    raise HTTPException(status_code=404, detail="credit_line_not_found")
                if line["owner_entity_id"] != request.owner_entity_id:
                    raise HTTPException(
                        status_code=422, detail="transaction_account_owner_mismatch"
                    )
            row = await conn.fetchrow(
                f"""
                INSERT INTO financial_loans (
                    id, owner_entity_id, borrower_entity_id, credit_line_id,
                    loan_name, loan_type, principal_cents, approved_cents, currency,
                    interest_rate_bp, term_months, status,
                    disbursement_account_id, repayment_account_id,
                    collateral_description, pledged_receivables_cents, note,
                    partition, visibility, verification, mutability, reality_mode,
                    source_type, source_ref
                ) VALUES (
                    $1,$2,$3,$4,$5,$6,$7,0,$8,$9,$10,'APPLIED',$11,$12,$13,$14,$15,$16,
                    $17,$18,'MUTABLE',$19,$20,$21
                )
                RETURNING {_LOAN_COLUMNS}
                """,
                loan_id, request.owner_entity_id, request.borrower_entity_id,
                request.credit_line_id, request.loan_name, request.loan_type,
                request.principal_cents, request.currency, request.interest_rate_bp,
                request.term_months, request.disbursement_account_id,
                request.repayment_account_id, request.collateral_description,
                request.pledged_receivables_cents, request.note, request.partition,
                request.visibility, request.verification, request.reality_mode,
                request.source_type, request.source_ref,
            )
            await conn.execute(
                """
                INSERT INTO audit_events
                    (principal_id, action, resource_type, resource_id, outcome, metadata)
                VALUES ($1,'CREATE','FINANCIAL_LOAN',$2,'ALLOW',$3::jsonb)
                """,
                principal.id, str(loan_id),
                json.dumps({
                    "loan_name": request.loan_name, "loan_type": request.loan_type,
                    "principal_cents": request.principal_cents,
                    "credit_line_id": str(request.credit_line_id)
                    if request.credit_line_id else None,
                }),
            )
    # 返回完整贷款记录（APPLIED 状态 + 0 核准额），前端/SDK 一次拿到状态机起点。
    return _loan_response(row)


@router.get("/loans", response_model=FinanceLoanListResponse)
async def list_loans(
    principal: Annotated[Principal, Depends(require_scope("data:read:domain:finance"))],
    owner_entity_id: UUID | None = None,
    borrower_entity_id: UUID | None = None,
    credit_line_id: UUID | None = None,
    loan_type: LoanType | None = None,
    status: LoanStatus | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> FinanceLoanListResponse:
    allowed_visibility = resolve_read_visibility(principal, scope_type="PRIVATE")
    filters = (
        "visibility = ANY($1::text[]) "
        "AND ($2::uuid IS NULL OR owner_entity_id = $2) "
        "AND ($3::uuid IS NULL OR borrower_entity_id = $3) "
        "AND ($4::uuid IS NULL OR credit_line_id = $4) "
        "AND ($5::text IS NULL OR loan_type = $5) "
        "AND ($6::text IS NULL OR status = $6)"
    )
    args = (allowed_visibility, owner_entity_id, borrower_entity_id,
            credit_line_id, loan_type, status)
    async with database.connection() as conn:
        count = await conn.fetchval(
            f"SELECT count(*) FROM financial_loans WHERE {filters}", *args,
        )
        rows = await conn.fetch(
            f"SELECT {_LOAN_COLUMNS} FROM financial_loans WHERE {filters} "
            "ORDER BY applied_at DESC, id LIMIT $7 OFFSET $8",
            *args, limit, offset,
        )
    return FinanceLoanListResponse(
        items=[_loan_response(row) for row in rows], count=count,
    )


@router.get("/loans/{loan_id}", response_model=FinanceLoanResponse)
async def get_loan(
    loan_id: UUID,
    principal: Annotated[Principal, Depends(require_scope("data:read:domain:finance"))],
) -> FinanceLoanResponse:
    allowed_visibility = resolve_read_visibility(principal, scope_type="PRIVATE")
    async with database.connection() as conn:
        row = await _loan_row(conn, loan_id, allowed_visibility)
    return _loan_response(row)


@router.post("/loans/{loan_id}/approve", response_model=FinanceLoanResponse)
async def approve_loan(
    loan_id: UUID,
    request: FinanceLoanDecisionRequest,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:finance"))],
) -> FinanceLoanResponse:
    require_domain_scope(principal, "write", "finance")
    async with database.connection() as conn:
        async with conn.transaction():
            current = await conn.fetchrow(
                "SELECT visibility, verification, mutability, status, principal_cents, "
                "credit_line_id, interest_rate_bp, loan_type, "
                "pledged_receivables_cents FROM financial_loans "
                "WHERE id = $1 FOR UPDATE",
                loan_id,
            )
            if current is None:
                raise HTTPException(status_code=404, detail="loan_not_found")
            check_write_labels(principal, current["visibility"], current["verification"])
            if current["status"] not in {"APPLIED", "UNDER_REVIEW"}:
                raise HTTPException(
                    status_code=409,
                    detail="loan_not_approvable" + f":{current['status']}",
                )
            # 应收质押融资：审批前必须登记质押应收金额（真银行的风控前提）。
            if (
                current["loan_type"] == "RECEIVABLE_PLEDGE"
                and (current["pledged_receivables_cents"] or 0) <= 0
            ):
                raise HTTPException(
                    status_code=422, detail="pledged_receivables_required"
                )
            approved = (
                request.approved_cents
                if request.approved_cents is not None else current["principal_cents"]
            )
            rate = (
                request.interest_rate_bp
                if request.interest_rate_bp is not None else current["interest_rate_bp"]
            )
            await _check_credit_limit(
                conn, current["credit_line_id"], approved,
            )
            row = await conn.fetchrow(
                f"""
                UPDATE financial_loans
                SET status = 'APPROVED', approved_cents = $2, interest_rate_bp = $3,
                    decision_note = $4, decided_at = now(), updated_at = now()
                WHERE id = $1
                RETURNING {_LOAN_COLUMNS}
                """,
                loan_id, approved, rate, request.decision_note,
            )
            await conn.execute(
                """
                INSERT INTO audit_events
                    (principal_id, action, resource_type, resource_id, outcome, metadata)
                VALUES ($1,'APPROVE','FINANCIAL_LOAN',$2,'ALLOW',$3::jsonb)
                """,
                principal.id, str(loan_id),
                json.dumps({"approved_cents": approved, "interest_rate_bp": rate}),
            )
    return _loan_response(row)


@router.post("/loans/{loan_id}/reject", response_model=FinanceLoanResponse)
async def reject_loan(
    loan_id: UUID,
    request: FinanceLoanDecisionRequest,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:finance"))],
) -> FinanceLoanResponse:
    require_domain_scope(principal, "write", "finance")
    async with database.connection() as conn:
        async with conn.transaction():
            current = await conn.fetchrow(
                "SELECT visibility, verification, mutability, status FROM financial_loans "
                "WHERE id = $1 FOR UPDATE",
                loan_id,
            )
            if current is None:
                raise HTTPException(status_code=404, detail="loan_not_found")
            check_write_labels(principal, current["visibility"], current["verification"])
            if current["status"] not in {"APPLIED", "UNDER_REVIEW"}:
                raise HTTPException(
                    status_code=409, detail="loan_not_rejectable" + f":{current['status']}"
                )
            row = await conn.fetchrow(
                f"""
                UPDATE financial_loans
                SET status = 'REJECTED', decision_note = $2, decided_at = now(),
                    updated_at = now()
                WHERE id = $1
                RETURNING {_LOAN_COLUMNS}
                """,
                loan_id, request.decision_note,
            )
            await conn.execute(
                """
                INSERT INTO audit_events
                    (principal_id, action, resource_type, resource_id, outcome, metadata)
                VALUES ($1,'REJECT','FINANCIAL_LOAN',$2,'ALLOW',$3::jsonb)
                """,
                principal.id, str(loan_id),
                json.dumps({"decision_note": request.decision_note}),
            )
    return _loan_response(row)


@router.post("/loans/{loan_id}/disburse", response_model=FinanceLoanResponse)
async def disburse_loan(
    loan_id: UUID,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:finance"))],
) -> FinanceLoanResponse:
    require_domain_scope(principal, "write", "finance")
    async with database.connection() as conn:
        async with conn.transaction():
            current = await conn.fetchrow(
                "SELECT visibility, verification, mutability, status, approved_cents, "
                "credit_line_id, disbursement_account_id, currency, owner_entity_id, "
                "partition FROM financial_loans WHERE id = $1 FOR UPDATE",
                loan_id,
            )
            if current is None:
                raise HTTPException(status_code=404, detail="loan_not_found")
            check_write_labels(principal, current["visibility"], current["verification"])
            if current["status"] != "APPROVED":
                raise HTTPException(
                    status_code=409, detail="loan_not_disbursable" + f":{current['status']}"
                )
            amount = current["approved_cents"]
            await _check_credit_limit(conn, current["credit_line_id"], amount)
            # 占用授信额度
            if current["credit_line_id"] is not None:
                await conn.execute(
                    "UPDATE financial_credit_lines SET used_cents = used_cents + $2, "
                    "updated_at = now() WHERE id = $1",
                    current["credit_line_id"], amount,
                )
            # 放款出账（LOAN_DISBURSE 流出，关联贷款）
            if current["disbursement_account_id"] is not None:
                disp_account = await conn.fetchrow(
                    "SELECT currency FROM financial_accounts "
                    "WHERE id = $1",
                    current["disbursement_account_id"],
                )
                if disp_account is None:
                    raise HTTPException(
                        status_code=404, detail="account_not_found"
                    )
                if disp_account["currency"] != current["currency"]:
                    raise HTTPException(
                        status_code=422, detail="transaction_currency_mismatch"
                    )
                await conn.execute(
                    """
                    INSERT INTO financial_transactions (
                        id, owner_entity_id, account_id, transaction_type,
                        amount_cents, currency, counterparty, category, tags,
                        transaction_at, note, reverses_transaction_id,
                        transfer_group_id, loan_id, partition,
                        visibility, verification, mutability, reality_mode,
                        source_type, source_ref
                    ) VALUES (
                        $1,$2,$3,'LOAN_DISBURSE',$4,$5,$6,$7,$8,$9,$10,NULL,NULL,$11,$12,
                        $13,$14,'APPEND_ONLY',$15,$16,$17
                    )
                    """,
                    uuid4(), current["owner_entity_id"],
                    current["disbursement_account_id"], amount, current["currency"],
                    None, "贷款放款", [], datetime.now(timezone.utc),
                    "放款出账", loan_id, current["partition"], current["visibility"],
                    current["verification"], "USER_ASSERTED", "PLUGIN_EVENT", None,
                )
            row = await conn.fetchrow(
                f"""
                UPDATE financial_loans
                SET status = 'DISBURSED', outstanding_principal_cents = $2,
                    disbursed_at = now(), updated_at = now()
                WHERE id = $1
                RETURNING {_LOAN_COLUMNS}
                """,
                loan_id, amount,
            )
            await conn.execute(
                """
                INSERT INTO audit_events
                    (principal_id, action, resource_type, resource_id, outcome, metadata)
                VALUES ($1,'DISBURSE','FINANCIAL_LOAN',$2,'ALLOW',$3::jsonb)
                """,
                principal.id, str(loan_id),
                json.dumps({
                    "amount_cents": amount,
                    "credit_line_id": str(current["credit_line_id"])
                    if current["credit_line_id"] else None,
                }),
            )
    return _loan_response(row)


@router.post("/loans/{loan_id}/repay", response_model=FinanceLoanResponse)
async def repay_loan(
    loan_id: UUID,
    request: FinanceLoanRepayRequest,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:finance"))],
) -> FinanceLoanResponse:
    require_domain_scope(principal, "write", "finance")
    async with database.connection() as conn:
        async with conn.transaction():
            current = await conn.fetchrow(
                "SELECT visibility, verification, mutability, status, "
                "outstanding_principal_cents, outstanding_interest_cents, "
                "credit_line_id, repayment_account_id, currency, owner_entity_id, "
                "total_repaid_cents, total_interest_paid_cents "
                "FROM financial_loans WHERE id = $1 FOR UPDATE",
                loan_id,
            )
            if current is None:
                raise HTTPException(status_code=404, detail="loan_not_found")
            check_write_labels(principal, current["visibility"], current["verification"])
            if current["status"] not in {"DISBURSED", "REPAYING"}:
                raise HTTPException(
                    status_code=409, detail="loan_not_repayable" + f":{current['status']}"
                )
            # 分摊：显式优先，否则先息后本
            out_prin = current["outstanding_principal_cents"]
            out_int = current["outstanding_interest_cents"]
            if request.interest_cents is not None or request.principal_cents is not None:
                interest = min(
                    request.interest_cents if request.interest_cents is not None else 0,
                    out_int,
                )
                principal_part = min(
                    request.principal_cents
                    if request.principal_cents is not None
                    else max(0, request.amount_cents - interest),
                    out_prin,
                )
            else:
                interest = min(request.amount_cents, out_int)
                principal_part = min(request.amount_cents - interest, out_prin)
            applied = interest + principal_part
            new_out_int = out_int - interest
            new_out_prin = out_prin - principal_part
            settled = new_out_int == 0 and new_out_prin == 0
            new_status = "SETTLED" if settled else "REPAYING"
            # 释放授信额度（按归还本金）
            if current["credit_line_id"] is not None and principal_part > 0:
                await conn.execute(
                    "UPDATE financial_credit_lines "
                    "SET used_cents = GREATEST(0, used_cents - $2), updated_at = now() "
                    "WHERE id = $1",
                    current["credit_line_id"], principal_part,
                )
            # 还款入账（LOAN_REPAYMENT 流入，关联贷款）
            if current["repayment_account_id"] is not None and applied > 0:
                repay_account = await conn.fetchrow(
                    "SELECT currency FROM financial_accounts "
                    "WHERE id = $1",
                    current["repayment_account_id"],
                )
                if repay_account is None:
                    raise HTTPException(
                        status_code=404, detail="account_not_found"
                    )
                if repay_account["currency"] != current["currency"]:
                    raise HTTPException(
                        status_code=422, detail="transaction_currency_mismatch"
                    )
                await conn.execute(
                    """
                    INSERT INTO financial_transactions (
                        id, owner_entity_id, account_id, transaction_type,
                        amount_cents, currency, counterparty, category, tags,
                        transaction_at, note, reverses_transaction_id,
                        transfer_group_id, loan_id, partition,
                        visibility, verification, mutability, reality_mode,
                        source_type, source_ref
                    ) VALUES (
                        $1,$2,$3,'LOAN_REPAYMENT',$4,$5,$6,$7,$8,$9,$10,NULL,NULL,$11,$12,
                        $13,$14,'APPEND_ONLY',$15,$16,$17
                    )
                    """,
                    uuid4(), current["owner_entity_id"],
                    current["repayment_account_id"], applied, current["currency"],
                    None, "贷款还款", [],
                    request.transaction_at or datetime.now(timezone.utc),
                    request.note or "还款入账", loan_id, "GROWTH", current["visibility"],
                    current["verification"], "USER_ASSERTED", "PLUGIN_EVENT", None,
                )
            row = await conn.fetchrow(
                f"""
                UPDATE financial_loans
                SET status = $2,
                    outstanding_principal_cents = $3,
                    outstanding_interest_cents = $4,
                    total_repaid_cents = total_repaid_cents + $5,
                    total_interest_paid_cents = total_interest_paid_cents + $6,
                    settled_at = CASE WHEN $2 = 'SETTLED' THEN now() ELSE settled_at END,
                    updated_at = now()
                WHERE id = $1
                RETURNING {_LOAN_COLUMNS}
                """,
                loan_id, new_status, new_out_prin, new_out_int,
                principal_part, interest,
            )
            await conn.execute(
                """
                INSERT INTO audit_events
                    (principal_id, action, resource_type, resource_id, outcome, metadata)
                VALUES ($1,'REPAY','FINANCIAL_LOAN',$2,'ALLOW',$3::jsonb)
                """,
                principal.id, str(loan_id),
                json.dumps({
                    "amount_cents": applied, "principal_cents": principal_part,
                    "interest_cents": interest, "status": new_status,
                }),
            )
    return _loan_response(row)


@router.post("/loans/{loan_id}/accrue", response_model=FinanceLoanResponse)
async def accrue_loan_interest(
    loan_id: UUID,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:finance"))],
) -> FinanceLoanResponse:
    """计息（真信贷）：按未结本金 simple interest 从 last_accrual_at（首次为
    disbursed_at）计至当前，365 天年、bp/10000，floor 到分；累入
    outstanding_interest_cents 并推进 last_accrual_at。应计利息是贷款侧
    指标，不落现金流水；还款（repay）时才以 LOAN_REPAYMENT 入账。
    可重复调用（增量计息），同一时点重复调用 accrued=0 不改状态。
    """
    require_domain_scope(principal, "write", "finance")
    async with database.connection() as conn:
        async with conn.transaction():
            current = await conn.fetchrow(
                "SELECT visibility, verification, mutability, status, "
                "outstanding_principal_cents, interest_rate_bp, "
                "last_accrual_at, disbursed_at "
                "FROM financial_loans WHERE id = $1 FOR UPDATE",
                loan_id,
            )
            if current is None:
                raise HTTPException(status_code=404, detail="loan_not_found")
            check_write_labels(principal, current["visibility"], current["verification"])
            if current["status"] not in {"DISBURSED", "REPAYING", "DEFAULTED"}:
                raise HTTPException(
                    status_code=409,
                    detail="loan_not_interest_accruable" + f":{current['status']}",
                )
            base = current["last_accrual_at"] or current["disbursed_at"]
            rate_bp = current["interest_rate_bp"]
            out_prin = current["outstanding_principal_cents"]
            elapsed = (
                (datetime.now(timezone.utc) - base).total_seconds()
                if base is not None else 0.0
            )
            accrued = (
                int(out_prin * rate_bp * elapsed / (10000 * 365 * 86400))
                if rate_bp > 0 and out_prin > 0 and elapsed > 0 else 0
            )
            if accrued <= 0:
                row = await conn.fetchrow(
                    f"SELECT {_LOAN_COLUMNS} FROM financial_loans WHERE id = $1",
                    loan_id,
                )
                return _loan_response(row)
            row = await conn.fetchrow(
                f"""
                UPDATE financial_loans
                SET outstanding_interest_cents = outstanding_interest_cents + $2,
                    last_accrual_at = now(), updated_at = now()
                WHERE id = $1
                RETURNING {_LOAN_COLUMNS}
                """,
                loan_id, accrued,
            )
            await conn.execute(
                """
                INSERT INTO audit_events
                    (principal_id, action, resource_type, resource_id, outcome, metadata)
                VALUES ($1,'ACCRUE','FINANCIAL_LOAN',$2,'ALLOW',$3::jsonb)
                """,
                principal.id, str(loan_id),
                json.dumps({
                    "accrued_cents": accrued,
                    "rate_bp": rate_bp,
                    "base": base.isoformat() if base else None,
                }),
            )
    return _loan_response(row)


@router.post("/loans/{loan_id}/settle", response_model=FinanceLoanResponse)
async def settle_loan(
    loan_id: UUID,
    request: FinanceLoanSettleRequest,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:finance"))],
) -> FinanceLoanResponse:
    require_domain_scope(principal, "write", "finance")
    async with database.connection() as conn:
        async with conn.transaction():
            current = await conn.fetchrow(
                "SELECT visibility, verification, mutability, status, "
                "outstanding_principal_cents, credit_line_id "
                "FROM financial_loans WHERE id = $1 FOR UPDATE",
                loan_id,
            )
            if current is None:
                raise HTTPException(status_code=404, detail="loan_not_found")
            check_write_labels(principal, current["visibility"], current["verification"])
            if current["status"] not in {"DISBURSED", "REPAYING", "DEFAULTED"}:
                raise HTTPException(
                    status_code=409, detail="loan_not_settleable" + f":{current['status']}"
                )
            remaining = current["outstanding_principal_cents"]
            new_status = "WRITTEN_OFF" if request.write_off else "SETTLED"
            if current["credit_line_id"] is not None and remaining > 0:
                await conn.execute(
                    "UPDATE financial_credit_lines "
                    "SET used_cents = GREATEST(0, used_cents - $2), updated_at = now() "
                    "WHERE id = $1",
                    current["credit_line_id"], remaining,
                )
            row = await conn.fetchrow(
                f"""
                UPDATE financial_loans
                SET status = $2, outstanding_principal_cents = 0,
                    outstanding_interest_cents = 0, settled_at = now(),
                    decision_note = COALESCE($3, decision_note), updated_at = now()
                WHERE id = $1
                RETURNING {_LOAN_COLUMNS}
                """,
                loan_id, new_status, request.note,
            )
            await conn.execute(
                """
                INSERT INTO audit_events
                    (principal_id, action, resource_type, resource_id, outcome, metadata)
                VALUES ($1,$2,'FINANCIAL_LOAN',$3,'ALLOW',$4::jsonb)
                """,
                principal.id, "WRITE_OFF" if request.write_off else "SETTLE",
                str(loan_id),
                json.dumps({"written_off": request.write_off, "released_cents": remaining}),
            )
    return _loan_response(row)


@router.post("/loans/{loan_id}/default", response_model=FinanceLoanResponse)
async def default_loan(
    loan_id: UUID,
    principal: Annotated[Principal, Depends(require_scope("data:write:domain:finance"))],
) -> FinanceLoanResponse:
    require_domain_scope(principal, "write", "finance")
    async with database.connection() as conn:
        async with conn.transaction():
            current = await conn.fetchrow(
                "SELECT visibility, verification, mutability, status FROM financial_loans "
                "WHERE id = $1 FOR UPDATE",
                loan_id,
            )
            if current is None:
                raise HTTPException(status_code=404, detail="loan_not_found")
            check_write_labels(principal, current["visibility"], current["verification"])
            if current["status"] not in {"DISBURSED", "REPAYING"}:
                raise HTTPException(
                    status_code=409, detail="loan_not_defaultable" + f":{current['status']}"
                )
            row = await conn.fetchrow(
                f"""
                UPDATE financial_loans
                SET status = 'DEFAULTED', updated_at = now()
                WHERE id = $1
                RETURNING {_LOAN_COLUMNS}
                """,
                loan_id,
            )
            await conn.execute(
                """
                INSERT INTO audit_events
                    (principal_id, action, resource_type, resource_id, outcome, metadata)
                VALUES ($1,'DEFAULT','FINANCIAL_LOAN',$2,'ALLOW',$3::jsonb)
                """,
                principal.id, str(loan_id), json.dumps({}),
            )
    return _loan_response(row)


# ---------------------------------------------------------------------------
# Reconciliation (对账): bank-style integrity & consistency report across the
# owner's accounts, transfers, loans and credit lines. Read-only.
# ---------------------------------------------------------------------------

@router.get("/reconciliation", response_model=FinanceReconciliationResponse)
async def get_reconciliation(
    principal: Annotated[Principal, Depends(require_scope("data:read:domain:finance"))],
    owner_entity_id: UUID | None = None,
) -> FinanceReconciliationResponse:
    allowed_visibility = resolve_read_visibility(principal, scope_type="PRIVATE")
    account_filters = "a.visibility = ANY($1::text[])"
    account_args: list = [allowed_visibility]
    if owner_entity_id is not None:
        account_filters += " AND a.owner_entity_id = $2"
        account_args.append(owner_entity_id)
    tx_filters = "t.visibility = ANY($1::text[])"
    tx_args: list = [allowed_visibility]
    if owner_entity_id is not None:
        tx_filters += " AND t.owner_entity_id = $2"
        tx_args.append(owner_entity_id)

    inflow_sql = _sql_in_list(_INFLOW_TYPES)
    outflow_sql = _sql_in_list(_OUTFLOW_TYPES)
    net_case = f"""
        CASE
            WHEN t.transaction_type IN {inflow_sql} THEN t.amount_cents
            WHEN t.transaction_type IN {outflow_sql} THEN -t.amount_cents
            WHEN t.transaction_type = 'REVERSAL' THEN (
                CASE
                    WHEN rev.transaction_type IN {inflow_sql} THEN -t.amount_cents
                    WHEN rev.transaction_type IN {outflow_sql} THEN t.amount_cents
                    ELSE 0
                END
            )
            ELSE 0
        END
    """
    async with database.connection() as conn:
        account_rows = await conn.fetch(
            f"""
            SELECT a.id AS account_id, a.account_name, a.currency, a.status,
                   a.balance_cents AS stored_balance_cents,
                   COALESCE(SUM({net_case}), 0)::bigint AS ledger_net_cents,
                   COUNT(t.id)::int AS transaction_count,
                   MAX(t.transaction_at) AS last_transaction_at
            FROM financial_accounts a
            LEFT JOIN financial_transactions t
                   ON t.account_id = a.id AND t.owner_entity_id = a.owner_entity_id
            LEFT JOIN financial_transactions rev
                   ON rev.id = t.reverses_transaction_id AND t.transaction_type = 'REVERSAL'
            WHERE {account_filters}
            GROUP BY a.id, a.account_name, a.currency, a.status, a.balance_cents
            ORDER BY a.created_at DESC
            """,
            *account_args,
        )
        issues: list[FinanceReconciliationIssue] = []
        negative_count = 0
        for row in account_rows:
            if row["stored_balance_cents"] < 0:
                negative_count += 1
                issues.append(FinanceReconciliationIssue(
                    code="negative_balance", severity="warn",
                    account_id=row["account_id"],
                    detail=f"{row['account_name']} 存储余额为负 "
                           f"{row['stored_balance_cents']}",
                ))

        # 转账配对完整性：每个 transfer_group 双腿净额应为 0
        leg_rows = await conn.fetch(
            f"""
            SELECT t.transfer_group_id,
                   COALESCE(SUM({net_case}), 0)::bigint AS net
            FROM financial_transactions t
            LEFT JOIN financial_transactions rev
                   ON rev.id = t.reverses_transaction_id AND t.transaction_type = 'REVERSAL'
            WHERE t.transfer_group_id IS NOT NULL AND {tx_filters}
            GROUP BY t.transfer_group_id
            HAVING COALESCE(SUM({net_case}), 0)::bigint <> 0
            """,
            *tx_args,
        )
        for row in leg_rows:
            issues.append(FinanceReconciliationIssue(
                code="transfer_leg_mismatch", severity="error",
                detail=f"转账组 {row['transfer_group_id']} 双腿净额 {row['net']} ≠ 0",
            ))

        # 贷款完整性：未结本金不得超过核准额
        loan_rows = await conn.fetch(
            f"""
            SELECT id, loan_name, approved_cents, outstanding_principal_cents, status
            FROM financial_loans
            WHERE visibility = ANY($1::text[])
              AND ($2::uuid IS NULL OR owner_entity_id = $2)
              AND status IN ('DISBURSED','REPAYING','DEFAULTED')
              AND outstanding_principal_cents > approved_cents
            """,
            allowed_visibility, owner_entity_id,
        )
        for row in loan_rows:
            issues.append(FinanceReconciliationIssue(
                code="loan_outstanding_exceeds_approved", severity="error",
                loan_id=row["id"],
                detail=f"贷款 {row['loan_name']} 未结本金 {row['outstanding_principal_cents']}"
                       f" > 核准额 {row['approved_cents']}",
            ))

        # 授信额度完整性：used 不得超过 limit
        line_rows = await conn.fetch(
            f"""
            SELECT id, line_name, limit_cents, used_cents
            FROM financial_credit_lines
            WHERE visibility = ANY($1::text[])
              AND ($2::uuid IS NULL OR owner_entity_id = $2)
              AND used_cents > limit_cents
            """,
            allowed_visibility, owner_entity_id,
        )
        for row in line_rows:
            issues.append(FinanceReconciliationIssue(
                code="credit_line_overused", severity="error",
                credit_line_id=row["id"],
                detail=f"授信 {row['line_name']} 已用 {row['used_cents']}"
                       f" > 额度 {row['limit_cents']}",
            ))

    accounts = [FinanceReconciliationAccount(**dict(row)) for row in account_rows]
    return FinanceReconciliationResponse(
        owner_entity_id=owner_entity_id,
        accounts=accounts,
        issues=issues,
        total_accounts=len(accounts),
        issue_count=len(issues),
        negative_balance_count=negative_count,
    )