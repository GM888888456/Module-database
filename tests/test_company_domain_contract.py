"""Contract tests for the company / organization domain module (migration 052).

Structural contract tests run without a database. The DB integration test is
skipped unless AMO_DATA_TEST_OWNER_DSN is configured (test database only,
never production).
"""

import os
import typing
from pathlib import Path
from uuid import UUID, uuid4

import pytest

ROOT = Path(__file__).parents[1]
ROUTES_SOURCE = (ROOT / "src/amo_data/company_routes.py").read_text(encoding="utf-8")
MIGRATION_SOURCE = (ROOT / "migrations/052_domain_operation_modules.sql").read_text(encoding="utf-8")

OWNER_DSN = os.getenv("AMO_DATA_TEST_OWNER_DSN")
RUNTIME_DSN = os.getenv("AMO_DATA_TEST_RUNTIME_DSN") or OWNER_DSN

EXPECTED_UNIT_TYPES = {
    "DEPARTMENT", "TEAM", "PRODUCT", "PROJECT", "BRANCH", "COMMITTEE", "OTHER",
}
EXPECTED_UNIT_STATUSES = {"ACTIVE", "INACTIVE", "DISSOLVED"}
EXPECTED_RECORD_TYPES = {
    "MILESTONE", "DECISION", "FUNDRAISING", "PARTNERSHIP", "HIRING",
    "PRODUCT_RELEASE", "FINANCE", "LEGAL", "OTHER",
}
EXPECTED_VISIBILITIES = {"PRIVATE", "RELATIONSHIP", "GROUP", "PUBLIC"}
EXPECTED_VERIFICATIONS = {
    "CONFIRMED_BY_USER", "CONFIRMED_BY_ADMIN", "OBSERVED", "PROPOSED",
    "UNCONFIRMED", "INFERRED", "DISPUTED", "SUPERSEDED", "REJECTED",
}
EXPECTED_REALITY_MODES = {
    "REAL_WORLD_SOURCE", "FICTIONAL_CANON", "FICTIONAL_PROPOSAL",
    "USER_ASSERTED", "TOOL_OBSERVED",
}

EXPECTED_ENDPOINTS = {
    ("/v1/company/units", "POST"),
    ("/v1/company/units", "GET"),
    ("/v1/company/units/{unit_id}", "PATCH"),
    ("/v1/company/records", "POST"),
    ("/v1/company/records", "GET"),
    ("/v1/company/records/{record_id}", "GET"),
}


# ---------------------------------------------------------------------------
# Structural contract (no DB required)
# ---------------------------------------------------------------------------

def test_router_prefix_and_endpoints_are_registered():
    from amo_data.company_routes import router

    assert router.prefix == "/v1/company"
    assert "domain-company" in router.tags
    registered = {
        (route.path, method)
        for route in router.routes
        for method in getattr(route, "methods", set())
    }
    assert EXPECTED_ENDPOINTS <= registered


def _collect_dependency_scopes(route) -> set[str]:
    scopes: set[str] = set()

    def visit(node) -> None:
        for dep in node.dependencies:
            for cell in getattr(dep.call, "__closure__", None) or ():
                value = cell.cell_contents
                if isinstance(value, str) and value.startswith("data:"):
                    scopes.add(value)
            visit(dep)

    visit(route.dependant)
    return scopes


def test_write_endpoints_require_company_write_scope():
    from amo_data.company_routes import router

    write_routes = {
        (route.path, method): route
        for route in router.routes
        for method in getattr(route, "methods", set())
        if method in {"POST", "PATCH", "PUT", "DELETE"}
    }
    assert write_routes, "no write endpoints registered"
    for key, route in write_routes.items():
        scopes = _collect_dependency_scopes(route)
        assert "data:write:domain:company" in scopes, f"{key} missing write scope"
    # 059 完整版 + 062 运营层（deals/customers/contracts/invoices/payments/
    # cash/payables/financings/ops）后重新钉计数；_transition_deal 共享一个
    # require_domain_scope，故 write 两计数差 5（6 个动作端点共用 1 处）。
    assert ROUTES_SOURCE.count('require_scope("data:write:domain:company")') == 31
    assert ROUTES_SOURCE.count('require_domain_scope(principal, "write", "company")') == 26
    assert ROUTES_SOURCE.count("check_write_labels(principal") == 12
    assert "INSERT INTO audit_events" in ROUTES_SOURCE


def test_read_endpoints_require_company_read_scope_and_visibility_resolution():
    from amo_data.company_routes import router

    read_routes = {
        (route.path, method): route
        for route in router.routes
        for method in getattr(route, "methods", set())
        if method == "GET"
    }
    assert read_routes, "no read endpoints registered"
    for key, route in read_routes.items():
        scopes = _collect_dependency_scopes(route)
        assert "data:read:domain:company" in scopes, f"{key} missing read scope"
    # 059 完整版 + 062 运营层读端点（cash/market/org/deals 查询等）后重新钉计数
    assert ROUTES_SOURCE.count('require_scope("data:read:domain:company")') == 21
    assert ROUTES_SOURCE.count('require_domain_scope(principal, "read", "company")') == 21
    assert ROUTES_SOURCE.count("resolve_read_visibility(principal") == 22


def test_request_and_response_models_have_complete_fields():
    from amo_data.company_routes import (
        CompanyRecordCreate,
        CompanyRecordResponse,
        CompanyUnitCreate,
        CompanyUnitResponse,
        CompanyUnitUpdate,
    )

    assert {
        "owner_entity_id", "organization_entity_id", "unit_name", "unit_type",
        "lead_person", "status", "visibility", "verification", "reality_mode",
        "source_ref",
    } <= set(CompanyUnitCreate.model_fields)
    # 062 运营层扩展：单元可改名称/预算/上级（汇报链）
    assert {"status", "lead_person", "unit_name", "budget", "parent_unit_id"} == set(
        CompanyUnitUpdate.model_fields)
    assert {
        "owner_entity_id", "unit_id", "record_type", "title", "description",
        "recorded_on", "visibility", "verification", "reality_mode",
        "source_ref",
    } <= set(CompanyRecordCreate.model_fields)
    unit_columns = {
        "id", "owner_entity_id", "organization_entity_id", "unit_name",
        "unit_type", "lead_person", "status", "partition", "visibility",
        "verification", "mutability", "reality_mode", "source_type",
        "source_ref", "created_at", "updated_at",
    }
    record_columns = {
        "id", "owner_entity_id", "unit_id", "record_type", "title",
        "description", "recorded_on", "partition", "visibility",
        "verification", "mutability", "reality_mode", "source_type",
        "source_ref", "created_at",
    }
    assert unit_columns <= set(CompanyUnitResponse.model_fields)
    assert record_columns <= set(CompanyRecordResponse.model_fields)
    # Response columns must mirror migration 052 exactly.
    for column in unit_columns | record_columns:
        assert column in MIGRATION_SOURCE


def test_enum_literals_match_migration_052():
    from amo_data.company_routes import (
        CompanyRecordCreate,
        CompanyUnitCreate,
        CompanyUnitUpdate,
    )

    def literal_values(model, field_name):
        values: set[str] = set()

        def collect(annotation):
            for arg in typing.get_args(annotation):
                if isinstance(arg, str):
                    values.add(arg)
                else:
                    collect(arg)

        collect(model.model_fields[field_name].annotation)
        return values

    assert literal_values(CompanyUnitCreate, "unit_type") == EXPECTED_UNIT_TYPES
    assert literal_values(CompanyUnitCreate, "status") == EXPECTED_UNIT_STATUSES
    assert literal_values(CompanyUnitUpdate, "status") == EXPECTED_UNIT_STATUSES
    assert literal_values(CompanyRecordCreate, "record_type") == EXPECTED_RECORD_TYPES
    assert literal_values(CompanyUnitCreate, "visibility") == EXPECTED_VISIBILITIES
    assert literal_values(CompanyUnitCreate, "verification") == EXPECTED_VERIFICATIONS
    assert literal_values(CompanyUnitCreate, "reality_mode") == EXPECTED_REALITY_MODES
    assert literal_values(CompanyRecordCreate, "record_type") <= EXPECTED_RECORD_TYPES


def test_invalid_enum_values_are_rejected_by_models():
    from pydantic import ValidationError

    from amo_data.company_routes import CompanyRecordCreate, CompanyUnitCreate

    with pytest.raises(ValidationError):
        CompanyUnitCreate(owner_entity_id=uuid4(), unit_name="X", unit_type="SQUAD")
    with pytest.raises(ValidationError):
        CompanyRecordCreate(
            owner_entity_id=uuid4(), record_type="IPO", title="X",
        )


def test_sql_policy_and_machine_readable_errors_are_encoded():
    # Governance policy written by the routes, not left to column defaults.
    assert "'GROWTH'" in ROUTES_SOURCE
    assert "'MUTABLE'" in ROUTES_SOURCE          # units
    assert "'APPEND_ONLY'" in ROUTES_SOURCE      # records
    assert "'PLUGIN_EVENT'" in ROUTES_SOURCE
    assert '= "USER_ASSERTED"' in ROUTES_SOURCE  # reality_mode default
    # Append-only enforcement is database-side (migration 052 trigger).
    assert "protect_company_records_mutation" in MIGRATION_SOURCE
    assert "reject_domain_ledger_mutation" in MIGRATION_SOURCE
    # Machine-readable error details.
    for detail in (
        "owner_entity_not_found",
        "organization_entity_not_found",
        "company_unit_not_found",
        "company_unit_not_mutable",
        "record_unit_not_found",
        "record_unit_owner_mismatch",
        "record_not_found",
        "invalid_unit_type_filter",
        "invalid_record_type_filter",
        "invalid_recorded_on_range",
        "no_fields_to_update",
    ):
        assert f'"{detail}"' in ROUTES_SOURCE


# ---------------------------------------------------------------------------
# DB integration (skipped without AMO_DATA_TEST_OWNER_DSN)
# ---------------------------------------------------------------------------

async def _cleanup_test_data(owner_dsn, owner_id, org_id, other_owner_id, principal_id, resource_ids):
    """Best-effort cleanup; company_records is append-only by trigger."""
    import asyncpg

    conn = await asyncpg.connect(owner_dsn)
    try:
        try:
            await conn.execute("SET session_replication_role = replica")
        except Exception:
            pass  # non-superuser: append-only rows may remain in the test DB
        statements = [
            ("DELETE FROM company_records WHERE owner_entity_id = $1", owner_id),
            ("DELETE FROM company_units WHERE owner_entity_id = $1", owner_id),
            (
                "DELETE FROM audit_events WHERE resource_id = ANY($1::text[])",
                [str(item) for item in resource_ids],
            ),
            ("DELETE FROM api_credentials WHERE principal_id = $1", principal_id),
            ("DELETE FROM principals WHERE id = $1", principal_id),
            (
                "DELETE FROM entities WHERE id = ANY($1::uuid[])",
                [item for item in (owner_id, org_id, other_owner_id) if item],
            ),
        ]
        for statement, argument in statements:
            try:
                await conn.execute(statement, argument)
            except Exception:
                pass
    finally:
        await conn.close()


@pytest.mark.skipif(not OWNER_DSN, reason="AMO_DATA_TEST_OWNER_DSN not configured")
async def test_company_domain_flow_and_append_only_enforcement():
    import hashlib

    import asyncpg
    import httpx
    from fastapi import FastAPI

    from amo_data.company_routes import router as company_router
    from amo_data.db import database

    app = FastAPI()
    app.include_router(company_router)

    pool = await asyncpg.create_pool(RUNTIME_DSN, min_size=1, max_size=3)
    database.pool = pool
    token = f"company-contract:{uuid4()}"
    owner_id = uuid4()
    org_id = uuid4()
    other_owner_id = uuid4()
    principal_id = None
    resource_ids: list = []
    try:
        async with pool.acquire() as conn:
            principal_id = await conn.fetchval(
                """
                INSERT INTO principals(code, display_name, principal_type)
                VALUES ($1,'Company Contract','PLUGIN')
                RETURNING id
                """,
                f"company-{uuid4()}",
            )
        provisioner = await asyncpg.connect(OWNER_DSN)
        try:
            await provisioner.execute(
                """
                INSERT INTO api_credentials(principal_id, token_hash, scopes)
                VALUES ($1,$2,$3)
                """,
                principal_id,
                hashlib.sha256(token.encode("utf-8")).digest(),
                [
                    "data:write:domain:company",
                    "data:read:domain:company",
                    "data:read:private",
                ],
            )
        finally:
            await provisioner.close()
        async with pool.acquire() as conn:
            for entity_id, entity_type, name in (
                (owner_id, "PERSON", "company-owner"),
                (org_id, "ORGANIZATION", "company-org"),
                (other_owner_id, "PERSON", "company-other-owner"),
            ):
                await conn.execute(
                    """
                    INSERT INTO entities(
                        id, entity_type, canonical_name, partition, visibility,
                        verification, source_type, mutability
                    ) VALUES ($1,$2,$3,'GROWTH','PRIVATE',
                              'UNCONFIRMED','INTEGRATION_TEST','MUTABLE')
                    """,
                    entity_id, entity_type, f"{name}-{uuid4()}",
                )

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://amo.test",
            headers={"Authorization": f"Bearer {token}"},
        ) as client:
            # create unit
            created = await client.post(
                "/v1/company/units",
                json={
                    "owner_entity_id": str(owner_id),
                    "organization_entity_id": str(org_id),
                    "unit_name": "Platform Department",
                    "unit_type": "DEPARTMENT",
                    "lead_person": "alice",
                },
            )
            assert created.status_code == 200, created.text
            unit = created.json()
            unit_id = unit["id"]
            resource_ids.append(unit_id)
            assert unit["mutability"] == "MUTABLE"
            assert unit["partition"] == "GROWTH"
            assert unit["reality_mode"] == "USER_ASSERTED"
            assert unit["source_type"] == "PLUGIN_EVENT"
            assert unit["status"] == "ACTIVE"

            # unknown owner entity is rejected
            missing_owner = await client.post(
                "/v1/company/units",
                json={"owner_entity_id": str(uuid4()), "unit_name": "X"},
            )
            assert missing_owner.status_code == 404
            assert missing_owner.json()["detail"] == "owner_entity_not_found"

            # list units
            listed = await client.get(
                "/v1/company/units",
                params={"owner_entity_id": str(owner_id)},
            )
            assert listed.status_code == 200, listed.text
            body = listed.json()
            assert body["count"] >= 1
            assert any(item["id"] == unit_id for item in body["items"])

            # patch status / lead_person
            patched = await client.patch(
                f"/v1/company/units/{unit_id}",
                json={"status": "INACTIVE", "lead_person": "bob"},
            )
            assert patched.status_code == 200, patched.text
            assert patched.json()["status"] == "INACTIVE"
            assert patched.json()["lead_person"] == "bob"

            # unknown unit patch is rejected
            missing_unit = await client.patch(
                f"/v1/company/units/{uuid4()}", json={"status": "ACTIVE"},
            )
            assert missing_unit.status_code == 404
            assert missing_unit.json()["detail"] == "company_unit_not_found"

            # create record linked to the unit
            record = await client.post(
                "/v1/company/records",
                json={
                    "owner_entity_id": str(owner_id),
                    "unit_id": unit_id,
                    "record_type": "MILESTONE",
                    "title": "Platform kickoff",
                    "description": "First milestone of the test unit",
                    "recorded_on": "2026-01-15",
                },
            )
            assert record.status_code == 200, record.text
            record_body = record.json()
            record_id = record_body["id"]
            resource_ids.append(record_id)
            assert record_body["mutability"] == "APPEND_ONLY"
            assert record_body["partition"] == "GROWTH"
            assert record_body["unit_id"] == unit_id

            # record for another owner's unit is rejected
            mismatched = await client.post(
                "/v1/company/records",
                json={
                    "owner_entity_id": str(other_owner_id),
                    "unit_id": unit_id,
                    "record_type": "DECISION",
                    "title": "cross-owner",
                },
            )
            assert mismatched.status_code == 409
            assert mismatched.json()["detail"] == "record_unit_owner_mismatch"

            # list records with unit/type/date filters
            records = await client.get(
                "/v1/company/records",
                params={
                    "owner_entity_id": str(owner_id),
                    "unit_id": unit_id,
                    "record_type": "MILESTONE",
                    "recorded_on_from": "2026-01-01",
                    "recorded_on_to": "2026-12-31",
                },
            )
            assert records.status_code == 200, records.text
            records_body = records.json()
            assert records_body["count"] == 1
            assert records_body["items"][0]["id"] == record_id

            # out-of-range date filter yields nothing
            outside = await client.get(
                "/v1/company/records",
                params={
                    "owner_entity_id": str(owner_id),
                    "unit_id": unit_id,
                    "recorded_on_from": "2027-01-01",
                },
            )
            assert outside.status_code == 200
            assert outside.json()["count"] == 0

            # fetch a single record
            single = await client.get(f"/v1/company/records/{record_id}")
            assert single.status_code == 200, single.text
            assert single.json()["title"] == "Platform kickoff"
            assert single.json()["recorded_on"] == "2026-01-15"

            missing_record = await client.get(f"/v1/company/records/{uuid4()}")
            assert missing_record.status_code == 404
            assert missing_record.json()["detail"] == "record_not_found"

        # append-only is enforced by the database itself
        async with pool.acquire() as conn:
            with pytest.raises(asyncpg.PostgresError):
                await conn.execute(
                    "UPDATE company_records SET title = 'tampered' WHERE id = $1",
                    UUID(record_id),
                )
            with pytest.raises(asyncpg.PostgresError):
                await conn.execute(
                    "DELETE FROM company_records WHERE id = $1",
                    UUID(record_id),
                )
    finally:
        database.pool = None
        await pool.close()
        await _cleanup_test_data(
            OWNER_DSN, owner_id, org_id, other_owner_id, principal_id, resource_ids,
        )