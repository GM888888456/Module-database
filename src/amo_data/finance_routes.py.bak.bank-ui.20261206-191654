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
    "counterparty, category, transaction_at, note, reverses_transaction_id, "
    "partition, visibility, verification, mutability, reality_mode, source_type, "
    "source_ref, created_at"
)

# Ledger sign rules (single source of truth for transaction_delta_cents and
# the balance aggregation SQL below).
_INFLOW_TYPES = ("INCOME", "REFUND")
_OUTFLOW_TYPES = ("EXPENSE", "PAYMENT", "TRANSFER")


def _sql_in_list(types: tuple[str, ...]) -> str:
    return "(" + ",".join(f"'{value}'" for value in types) + ")"


def transaction_delta_cents(
    transaction_type: str, amount_cents: int, reversed_type: str | None = None
) -> int:
    """Signed ledger delta of one transaction for balance aggregation.

    INCOME/REFUND are inflows; EXPENSE/PAYMENT/TRANSFER are outflows; a
    REVERSAL takes the opposite sign of the transaction it compensates
    (append-only corrections never rewrite history); OTHER and reversals
    whose target is unknown, OTHER, or itself a REVERSAL contribute zero.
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
    transaction_at: datetime | None = None
    note: str | None = Field(default=None, max_length=2000)
    reverses_transaction_id: UUID | None = None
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
    transaction_at: datetime
    note: str | None
    reverses_transaction_id: UUID | None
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
                "SELECT owner_entity_id FROM financial_accounts WHERE id = $1",
                request.account_id,
            )
            if account is None:
                raise HTTPException(status_code=404, detail="account_not_found")
            if account["owner_entity_id"] != request.owner_entity_id:
                raise HTTPException(
                    status_code=422, detail="transaction_account_owner_mismatch"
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
                    amount_cents, currency, counterparty, category,
                    transaction_at, note, reverses_transaction_id, partition,
                    visibility, verification, mutability, reality_mode,
                    source_type, source_ref
                ) VALUES (
                    $1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,
                    $13,$14,'APPEND_ONLY',$15,$16,$17
                )
                RETURNING created_at
                """,
                transaction_id, request.owner_entity_id, request.account_id,
                request.transaction_type, request.amount_cents, request.currency,
                request.counterparty, request.category, transaction_at,
                request.note, request.reverses_transaction_id, request.partition,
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
        "AND ($5::timestamptz IS NULL OR transaction_at >= $5) "
        "AND ($6::timestamptz IS NULL OR transaction_at <= $6)"
    )
    args = (allowed_visibility, account_id, transaction_type, owner_entity_id,
            time_from, time_to)
    async with database.connection() as conn:
        count = await conn.fetchval(
            f"SELECT count(*) FROM financial_transactions WHERE {filters}", *args,
        )
        rows = await conn.fetch(
            f"SELECT {_TRANSACTION_COLUMNS} FROM financial_transactions "
            f"WHERE {filters} ORDER BY transaction_at DESC, id LIMIT $7 OFFSET $8",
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