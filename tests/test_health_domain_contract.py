"""Health domain (hospital) operation contract tests.

结构契约（无需数据库，必跑）：
- 端点注册齐全（9 个端点，前缀 /v1/health）
- 写端点依赖 ``data:write:domain:health``，读端点依赖 ``data:read:domain:health``
- pydantic 模型字段与 migration 052 列/枚举对齐
- 治理列写入约定（GROWTH / APPEND_ONLY / MUTABLE / PLUGIN_EVENT / USER_ASSERTED）
  与 audit_events 审计写入

DB 集成（仅当设置 AMO_DATA_TEST_OWNER_DSN 时运行，绝不连生产库）：
完整走 增记录 → 列 → 单条 → 排 appointment → 改 status → 增 medication →
改 status 流程，并断言 health_records 的直接 UPDATE/DELETE 被数据库触发器
拒绝（append-only），最后清理全部临时数据。
"""

import hashlib
import os
from pathlib import Path
from typing import Literal, get_args, get_origin, get_type_hints
from uuid import UUID, uuid4

import pytest

from amo_data import health_routes
from amo_data.health_routes import router

ROOT = Path(__file__).parents[1]
OWNER_DSN = os.getenv("AMO_DATA_TEST_OWNER_DSN")

EXPECTED_ENDPOINTS = {
    ("POST", "/v1/health/records"),
    ("GET", "/v1/health/records"),
    ("GET", "/v1/health/records/{record_id}"),
    ("POST", "/v1/health/appointments"),
    ("GET", "/v1/health/appointments"),
    ("PATCH", "/v1/health/appointments/{appointment_id}"),
    ("POST", "/v1/health/medications"),
    ("GET", "/v1/health/medications"),
    ("PATCH", "/v1/health/medications/{medication_id}"),
    # --- 059 完整版扩展 ---
    ("POST", "/v1/health/vitals"),
    ("GET", "/v1/health/vitals"),
    ("GET", "/v1/health/medications/reminders"),
    ("PUT", "/v1/health/profile"),
    ("GET", "/v1/health/profile/{owner_entity_id}"),
    ("POST", "/v1/health/visits"),
    ("GET", "/v1/health/visits"),
    ("GET", "/v1/health/visits/{visit_id}"),
    ("PATCH", "/v1/health/visits/{visit_id}"),
    ("POST", "/v1/health/medications/{medication_id}/doses"),
    ("GET", "/v1/health/doses"),
    ("GET", "/v1/health/summary"),
    # --- 062 运营式扩展 ---
    ("POST", "/v1/health/visits/{visit_id}/triage"),
    ("POST", "/v1/health/visits/{visit_id}/consult"),
    ("POST", "/v1/health/visits/{visit_id}/prescribe"),
    ("POST", "/v1/health/visits/{visit_id}/dispense"),
    ("POST", "/v1/health/visits/{visit_id}/followup"),
    ("POST", "/v1/health/visits/{visit_id}/close"),
    ("GET", "/v1/health/visits/{visit_id}/journey"),
    ("GET", "/v1/health/prescriptions"),
    ("POST", "/v1/health/prescriptions/{prescription_id}/cancel"),
    ("GET", "/v1/health/vitals/alerts"),
    ("GET", "/v1/health/medications/adherence"),
    ("GET", "/v1/health/profile/{owner_entity_id}/clinical-summary"),
}

# migration 052 的 CHECK 枚举（与 health_routes 模型必须一致）
MIGRATION_RECORD_TYPES = {
    "DIAGNOSIS", "SYMPTOM", "ALLERGY", "SURGERY", "MEDICATION_HISTORY",
    "IMMUNIZATION", "FOLLOWUP", "LAB_RESULT", "INSURANCE", "OTHER",
}
MIGRATION_APPOINTMENT_STATUSES = {
    "SCHEDULED", "CONFIRMED", "COMPLETED", "CANCELLED", "NO_SHOW",
}
MIGRATION_MEDICATION_STATUSES = {"ACTIVE", "COMPLETED", "PAUSED", "DISCONTINUED"}


def _routes_by_key() -> dict[tuple[str, str], object]:
    mapped: dict[tuple[str, str], object] = {}
    for route in router.routes:
        for method in getattr(route, "methods", None) or set():
            mapped[(method, route.path)] = route
    return mapped


def _dependency_scopes(route) -> set[str]:
    """Collect scope strings captured by require_scope(...) dependencies."""
    scopes: set[str] = set()

    def walk(dependant) -> None:
        for cell in getattr(dependant.call, "__closure__", None) or ():
            try:
                value = cell.cell_contents
            except ValueError:
                continue
            if isinstance(value, str):
                scopes.add(value)
        for child in dependant.dependencies:
            walk(child)

    for dependant in route.dependant.dependencies:
        walk(dependant)
    return scopes


def _literal_values(model, field: str):
    hint = get_type_hints(model)[field]
    if get_origin(hint) is Literal:
        return set(get_args(hint))
    return None


# ---------------------------------------------------------------------------
# 结构契约（无需 DB）
# ---------------------------------------------------------------------------
def test_health_router_prefix_and_endpoint_registration():
    assert router.prefix == "/v1/health"
    registered = {(method, path) for (method, path) in _routes_by_key()}
    assert EXPECTED_ENDPOINTS <= registered
    assert any(tag == "domain-health" for tag in router.tags)


def test_write_endpoints_carry_health_write_scope_and_domain_guard():
    routes = _routes_by_key()
    write_keys = [
        key for key in EXPECTED_ENDPOINTS
        if key[0] in {"POST", "PATCH"} and key[1].startswith("/v1/health/")
    ]
    assert len(write_keys) == 16
    for key in write_keys:
        scopes = _dependency_scopes(routes[key])
        assert "data:write:domain:health" in scopes, key
    source = (ROOT / "src/amo_data/health_routes.py").read_text(encoding="utf-8")
    # 052 的 6 处 + 059 扩展 + 062 流程动作端点
    assert source.count('require_domain_scope(principal, "write", DOMAIN)') == 18
    assert source.count("DOMAIN = \"health\"") == 1
    # 创建类端点都执行治理标签检查（PATCH/流程动作只改状态不重复查标签）
    assert source.count(
        "check_write_labels(principal, request.visibility, request.verification)"
    ) == 9


def test_read_endpoints_carry_health_read_scope_and_visibility_resolution():
    routes = _routes_by_key()
    read_keys = [key for key in EXPECTED_ENDPOINTS if key[0] == "GET"]
    assert len(read_keys) == 16
    for key in read_keys:
        scopes = _dependency_scopes(routes[key])
        assert "data:read:domain:health" in scopes, key
    source = (ROOT / "src/amo_data/health_routes.py").read_text(encoding="utf-8")
    # 052 的 5 处 + 059 扩展 + 062（journey/prescriptions/alerts/adherence/summary）
    assert source.count("resolve_read_visibility(principal") == 17


def test_request_model_fields_cover_migration_columns():
    record_fields = set(health_routes.HealthRecordCreateRequest.model_fields)
    assert {
        "owner_entity_id", "record_type", "title", "description",
        "institution", "department", "recorded_on", "occurred_on",
        "visibility", "verification", "reality_mode", "source_ref",
    } <= record_fields

    appointment_fields = set(health_routes.HealthAppointmentCreateRequest.model_fields)
    assert {
        "owner_entity_id", "appointment_at", "department", "doctor",
        "institution", "status", "note", "visibility", "verification",
        "reality_mode", "source_ref",
    } <= appointment_fields

    medication_fields = set(health_routes.HealthMedicationCreateRequest.model_fields)
    assert {
        "owner_entity_id", "name", "dosage", "frequency", "route",
        "started_on", "ended_on", "status", "visibility", "verification",
        "reality_mode", "source_ref",
    } <= medication_fields

    assert set(
        health_routes.HealthAppointmentStatusUpdateRequest.model_fields
    ) == {"status"}
    assert set(
        health_routes.HealthMedicationStatusUpdateRequest.model_fields
    ) == {"status"}

    # 059 扩展模型
    profile_fields = set(health_routes.HealthProfileUpsertRequest.model_fields)
    assert {
        "owner_entity_id", "blood_type", "chronic_conditions",
        "known_allergies", "primary_institution", "primary_doctor",
        "emergency_contact_name", "emergency_contact_phone", "notes",
        "visibility", "verification", "reality_mode", "source_ref",
    } <= profile_fields
    visit_fields = set(health_routes.MedicalVisitCreateRequest.model_fields)
    assert {
        "owner_entity_id", "visited_on", "institution", "department",
        "doctor", "complaint", "diagnosis", "treatment_plan", "medicines",
        "total_cost_cents", "reimbursed_cents", "self_pay_cents", "note",
        "visibility", "verification", "reality_mode", "source_ref",
    } <= visit_fields
    vital_fields = set(health_routes.VitalCreateRequest.model_fields)
    assert {
        "owner_entity_id", "metric", "value", "secondary_value", "unit",
        "measured_on", "note", "visibility", "verification", "reality_mode",
        "source_ref",
    } <= vital_fields
    assert set(
        health_routes.HealthAppointmentUpdateRequest.model_fields
    ) == {"appointment_at", "department", "doctor", "institution", "status", "note"}


def test_response_models_expose_full_governance_columns():
    governance = {
        "id", "owner_entity_id", "partition", "visibility", "verification",
        "mutability", "reality_mode", "source_type", "source_ref", "created_at",
    }
    assert governance <= set(health_routes.HealthRecordResponse.model_fields)
    assert governance <= set(health_routes.HealthAppointmentResponse.model_fields)
    assert governance <= set(health_routes.HealthMedicationResponse.model_fields)
    assert "updated_at" in health_routes.HealthAppointmentResponse.model_fields
    assert "updated_at" in health_routes.HealthMedicationResponse.model_fields
    assert "updated_at" not in health_routes.HealthRecordResponse.model_fields
    # 059 扩展响应模型
    assert governance <= set(health_routes.MedicalVisitResponse.model_fields)
    assert governance <= set(health_routes.MedicationDoseResponse.model_fields)
    assert (governance - {"id"}) <= set(health_routes.HealthProfileResponse.model_fields)
    assert "time_slot" in health_routes.HealthAppointmentResponse.model_fields


def test_request_enums_match_migration_check_constraints():
    assert _literal_values(
        health_routes.HealthRecordCreateRequest, "record_type"
    ) == MIGRATION_RECORD_TYPES
    assert _literal_values(
        health_routes.HealthAppointmentCreateRequest, "status"
    ) == MIGRATION_APPOINTMENT_STATUSES
    assert _literal_values(
        health_routes.HealthMedicationCreateRequest, "status"
    ) == MIGRATION_MEDICATION_STATUSES
    assert _literal_values(
        health_routes.HealthAppointmentStatusUpdateRequest, "status"
    ) == MIGRATION_APPOINTMENT_STATUSES
    assert _literal_values(
        health_routes.HealthMedicationStatusUpdateRequest, "status"
    ) == MIGRATION_MEDICATION_STATUSES

    migration = (ROOT / "migrations/052_domain_operation_modules.sql").read_text(
        encoding="utf-8"
    )
    for value in MIGRATION_RECORD_TYPES | MIGRATION_APPOINTMENT_STATUSES | MIGRATION_MEDICATION_STATUSES:
        assert f"'{value}'" in migration


def test_writes_stamp_governance_columns_and_audit_events():
    source = (ROOT / "src/amo_data/health_routes.py").read_text(encoding="utf-8")
    # records / conditions-assess / vitals 写入 append-only 账本；状态表可变
    assert source.count("'GROWTH'") >= 4
    assert source.count("'APPEND_ONLY'") == 3
    assert source.count("'MUTABLE'") == 8
    assert source.count("'PLUGIN_EVENT'") >= 3
    # reality_mode 默认 USER_ASSERTED（模型默认值）
    assert source.count('"USER_ASSERTED"') >= 3
    # 每个写端点都在事务内写审计
    assert source.count("INSERT INTO audit_events") >= 1
    assert source.count("_audit(") >= 6
    # owner_entity_id 必须存在
    assert "owner_entity_not_found" in source
    assert "SELECT EXISTS(SELECT 1 FROM entities WHERE id = $1 AND deleted_at IS NULL)" in source
    # 机器可读错误 detail
    for detail in (
        "health_record_not_found",
        "appointment_not_found",
        "medication_not_found",
        "appointment_is_not_mutable",
        "medication_is_not_mutable",
        "severity_deterioration_must_be_adjacent",
        "unknown_condition_severity",
        "medication_frequency_required",
        "unsupported_medication_frequency",
        "negative_medication_cost_input",
        "negative_insurance_input",
        "coverage_ratio_out_of_range",
        # 059 扩展
        "no_fields_to_update",
        "medical_visit_not_found",
        "visit_is_not_mutable",
        # 062 运营式
        "invalid_visit_transition",
        "no_active_prescription",
        "prescription_already_dispensed",
        "prescription_not_found",
        "prescription_not_cancellable",
    ):
        assert detail in source


# ---------------------------------------------------------------------------
# DB 集成（skipif 无 AMO_DATA_TEST_OWNER_DSN；DSN 来自环境变量，不连生产库）
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
@pytest.mark.skipif(not OWNER_DSN, reason="AMO_DATA_TEST_OWNER_DSN not configured")
async def test_health_domain_api_flow_and_append_only_guarantee():
    import asyncpg
    import httpx
    from fastapi import FastAPI

    from amo_data.db import database

    app = FastAPI()
    app.include_router(health_routes.router)

    pool = await asyncpg.create_pool(OWNER_DSN, min_size=1, max_size=3)
    database.pool = pool
    token = f"health-contract:{uuid4()}"
    owner_id = None
    principal_id = None
    record_id = None
    appointment_id = None
    medication_id = None
    try:
        async with pool.acquire() as conn:
            owner_id = await conn.fetchval(
                """
                INSERT INTO entities(
                    entity_type, canonical_name, partition, visibility,
                    verification, source_type, mutability
                ) VALUES ('TEST',$1,'GROWTH','PRIVATE',
                          'UNCONFIRMED','INTEGRATION_TEST','MUTABLE')
                RETURNING id
                """,
                f"health-owner-{uuid4()}",
            )
            principal_id = await conn.fetchval(
                """
                INSERT INTO principals(code, display_name, principal_type)
                VALUES ($1,'Health Contract Test','PLUGIN')
                RETURNING id
                """,
                f"health-contract-{uuid4()}",
            )
            await conn.execute(
                """
                INSERT INTO api_credentials(principal_id, token_hash, scopes)
                VALUES ($1,$2,$3)
                """,
                principal_id,
                hashlib.sha256(token.encode("utf-8")).digest(),
                [
                    "data:write:domain:health",
                    "data:read:domain:health",
                    "data:read:private",
                ],
            )

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://amo.test",
            headers={"Authorization": f"Bearer {token}"},
        ) as client:
            # 1) 增健康记录（append-only）
            created = await client.post(
                "/v1/health/records",
                json={
                    "owner_entity_id": str(owner_id),
                    "record_type": "DIAGNOSIS",
                    "title": "急性胃炎复诊",
                    "description": "胃镜提示浅表性胃炎",
                    "institution": "联合医院",
                    "department": "消化内科",
                    "recorded_on": "2026-11-20",
                    "occurred_on": "2026-11-18",
                    "source_ref": f"health-contract:{uuid4()}",
                },
            )
            assert created.status_code == 200, created.text
            record_id = created.json()["id"]
            assert created.json()["record_type"] == "DIAGNOSIS"
            assert created.json()["partition"] == "GROWTH"
            assert created.json()["mutability"] == "APPEND_ONLY"
            assert created.json()["reality_mode"] == "USER_ASSERTED"
            assert created.json()["source_type"] == "PLUGIN_EVENT"

            # 2) 列记录 + 单条读取 + 404
            listed = await client.get(
                "/v1/health/records", params={"owner_entity_id": str(owner_id)}
            )
            assert listed.status_code == 200, listed.text
            assert record_id in {item["id"] for item in listed.json()["items"]}
            single = await client.get(f"/v1/health/records/{record_id}")
            assert single.status_code == 200, single.text
            assert single.json()["title"] == "急性胃炎复诊"
            missing = await client.get(f"/v1/health/records/{uuid4()}")
            assert missing.status_code == 404
            assert missing.json()["detail"] == "health_record_not_found"

            # 3) 排 appointment
            appointment = await client.post(
                "/v1/health/appointments",
                json={
                    "owner_entity_id": str(owner_id),
                    "appointment_at": "2026-12-10T09:30:00+08:00",
                    "department": "消化内科",
                    "doctor": "张医生",
                    "institution": "联合医院",
                },
            )
            assert appointment.status_code == 200, appointment.text
            appointment_id = appointment.json()["id"]
            assert appointment.json()["status"] == "SCHEDULED"
            assert appointment.json()["mutability"] == "MUTABLE"

            # 4) 改 status（含非法状态 422 与不存在 404）
            confirmed = await client.patch(
                f"/v1/health/appointments/{appointment_id}",
                json={"status": "CONFIRMED"},
            )
            assert confirmed.status_code == 200, confirmed.text
            assert confirmed.json()["status"] == "CONFIRMED"
            bad_status = await client.patch(
                f"/v1/health/appointments/{appointment_id}",
                json={"status": "NOT_A_STATUS"},
            )
            assert bad_status.status_code == 422
            missing_appointment = await client.patch(
                f"/v1/health/appointments/{uuid4()}", json={"status": "CONFIRMED"}
            )
            assert missing_appointment.status_code == 404
            assert missing_appointment.json()["detail"] == "appointment_not_found"

            # 5) 增 medication
            medication = await client.post(
                "/v1/health/medications",
                json={
                    "owner_entity_id": str(owner_id),
                    "name": "奥美拉唑",
                    "dosage": "20mg",
                    "frequency": "每日一次",
                    "route": "口服",
                    "started_on": "2026-11-20",
                },
            )
            assert medication.status_code == 200, medication.text
            medication_id = medication.json()["id"]
            assert medication.json()["status"] == "ACTIVE"

            # 6) 改 status
            finished = await client.patch(
                f"/v1/health/medications/{medication_id}",
                json={"status": "COMPLETED"},
            )
            assert finished.status_code == 200, finished.text
            assert finished.json()["status"] == "COMPLETED"

            # 7) 病情分级：相邻档恶化放行并落 FOLLOWUP 账本；跳档恶化 409
            assess_ok = await client.post(
                "/v1/health/conditions/assess",
                json={
                    "owner_entity_id": str(owner_id),
                    "condition": "慢性胃炎",
                    "current_severity": "MILD",
                    "proposed_severity": "MODERATE",
                    "note": "复诊评估上调一档",
                },
            )
            assert assess_ok.status_code == 200, assess_ok.text
            assess_body = assess_ok.json()
            assert assess_body["transition"] == "DETERIORATED"
            assert assess_body["current_level"] == 1
            assert assess_body["proposed_level"] == 2
            async with pool.acquire() as conn:
                assess_row = await conn.fetchrow(
                    """
                    SELECT record_type, mutability, title FROM health_records
                    WHERE id = $1
                    """,
                    assess_body["record_id"],
                )
                assert assess_row["record_type"] == "FOLLOWUP"
                assert assess_row["mutability"] == "APPEND_ONLY"
            assess_bad = await client.post(
                "/v1/health/conditions/assess",
                json={
                    "owner_entity_id": str(owner_id),
                    "condition": "慢性胃炎",
                    "current_severity": "MILD",
                    "proposed_severity": "CRITICAL",
                },
            )
            assert assess_bad.status_code == 409
            assert assess_bad.json()["detail"] == "severity_deterioration_must_be_adjacent"
            assess_improve = await client.post(
                "/v1/health/conditions/assess",
                json={
                    "owner_entity_id": str(owner_id),
                    "condition": "慢性胃炎",
                    "current_severity": "CRITICAL",
                    "proposed_severity": "MILD",
                },
            )
            assert assess_improve.status_code == 200
            assert assess_improve.json()["transition"] == "IMPROVED"

            # 8) 药价估算（BID × 14 天 × 150 分 = 4200 分）
            cost = await client.post(
                "/v1/health/medications/cost-estimates",
                json={
                    "frequency": "BID",
                    "price_per_dose_cents": 150,
                    "days": 14,
                },
            )
            assert cost.status_code == 200, cost.text
            assert cost.json()["total_doses"] == 28
            assert cost.json()["total_cost_cents"] == 4200
            bad_frequency = await client.post(
                "/v1/health/medications/cost-estimates",
                json={
                    "frequency": "PRN",
                    "price_per_dose_cents": 150,
                    "days": 7,
                },
            )
            assert bad_frequency.status_code == 422
            assert bad_frequency.json()["detail"] == "unsupported_medication_frequency"

            # 9) 医保结算：(3000-1000)×0.7 = 1400 可报销
            insurance = await client.post(
                "/v1/health/insurance/assess",
                json={
                    "total_cost_cents": 3000,
                    "coverage_ratio": 0.7,
                    "deductible_cents": 1000,
                },
            )
            assert insurance.status_code == 200, insurance.text
            insurance_body = insurance.json()
            assert insurance_body["reimbursable_cents"] == 1400
            assert insurance_body["out_of_pocket_cents"] == 1600
            assert insurance_body["applied_deductible_cents"] == 1000

            # 治理列落库 + 审计事件
            async with pool.acquire() as conn:
                stored = await conn.fetchrow(
                    """
                    SELECT partition, mutability, reality_mode, source_type
                    FROM health_records WHERE id = $1
                    """,
                    record_id,
                )
                assert (
                    stored["partition"], stored["mutability"],
                    stored["reality_mode"], stored["source_type"],
                ) == ("GROWTH", "APPEND_ONLY", "USER_ASSERTED", "PLUGIN_EVENT")
                appointment_row = await conn.fetchrow(
                    "SELECT status FROM medical_appointments WHERE id = $1",
                    appointment_id,
                )
                assert appointment_row["status"] == "CONFIRMED"
                medication_row = await conn.fetchrow(
                    "SELECT status FROM medications WHERE id = $1",
                    medication_id,
                )
                assert medication_row["status"] == "COMPLETED"
                audited = await conn.fetchval(
                    """
                    SELECT count(*) FROM audit_events
                    WHERE principal_id = $1 AND outcome = 'ALLOW'
                      AND (
                          (resource_type = 'HEALTH_RECORD' AND resource_id = $2)
                          OR (resource_type = 'MEDICAL_APPOINTMENT' AND resource_id = $3)
                          OR (resource_type = 'MEDICATION' AND resource_id = $4)
                      )
                    """,
                    principal_id, record_id, appointment_id, medication_id,
                )
                assert audited >= 4  # 3 CREATE + 2 UPDATE

            # append-only：health_records 直接 UPDATE/DELETE 必须被 DB 拒绝
            async with pool.acquire() as conn:
                with pytest.raises(asyncpg.PostgresError):
                    await conn.execute(
                        "UPDATE health_records SET title = 'tampered' WHERE id = $1",
                        record_id,
                    )
                with pytest.raises(asyncpg.PostgresError):
                    await conn.execute(
                        "DELETE FROM health_records WHERE id = $1", record_id
                    )
                # 状态表允许直接 UPDATE（对照：证明拒绝仅来自账本保护）
                await conn.execute(
                    "UPDATE medical_appointments SET status = 'CANCELLED' WHERE id = $1",
                    appointment_id,
                )
    finally:
        # 清理临时数据（按测试 owner 范围删除，覆盖全部测试行）。
        # health_records 受 append-only 触发器保护，需临时停用保护触发器
        # 再删除；knowledge_storage_events 为数据库级 append-only 记账，
        # 按设计保留。
        try:
            async with pool.acquire() as conn:
                if owner_id is not None:
                    await conn.execute(
                        "ALTER TABLE health_records DISABLE TRIGGER protect_health_records_mutation"
                    )
                    await conn.execute(
                        "ALTER TABLE health_records DISABLE TRIGGER protect_foundation_health_records"
                    )
                    await conn.execute(
                        "DELETE FROM health_records WHERE owner_entity_id = $1",
                        owner_id,
                    )
                    await conn.execute(
                        "ALTER TABLE health_records ENABLE TRIGGER protect_health_records_mutation"
                    )
                    await conn.execute(
                        "ALTER TABLE health_records ENABLE TRIGGER protect_foundation_health_records"
                    )
                    await conn.execute(
                        "DELETE FROM medical_appointments WHERE owner_entity_id = $1",
                        owner_id,
                    )
                    await conn.execute(
                        "DELETE FROM medications WHERE owner_entity_id = $1",
                        owner_id,
                    )
                if principal_id is not None:
                    await conn.execute(
                        "DELETE FROM audit_events WHERE principal_id = $1",
                        principal_id,
                    )
                    await conn.execute(
                        "DELETE FROM api_credentials WHERE principal_id = $1",
                        principal_id,
                    )
                    await conn.execute(
                        "DELETE FROM principals WHERE id = $1", principal_id
                    )
                if owner_id is not None:
                    await conn.execute(
                        "DELETE FROM entities WHERE id = $1", owner_id
                    )
        finally:
            database.pool = None
            await pool.close()


@pytest.mark.asyncio
@pytest.mark.skipif(not OWNER_DSN, reason="AMO_DATA_TEST_OWNER_DSN not configured")
async def test_health_module_full_flow_profile_visit_vital_dose_summary():
    """059 完整版：档案 upsert → 就诊 → 体征 → 服药记录 → 提醒 → 总览。"""
    import asyncpg
    import httpx
    from fastapi import FastAPI

    from amo_data.db import database

    app = FastAPI()
    app.include_router(health_routes.router)

    pool = await asyncpg.create_pool(OWNER_DSN, min_size=1, max_size=3)
    database.pool = pool
    token = f"health-full:{uuid4()}"
    owner_id = None
    principal_id = None
    try:
        async with pool.acquire() as conn:
            owner_id = await conn.fetchval(
                """
                INSERT INTO entities(
                    entity_type, canonical_name, partition, visibility,
                    verification, source_type, mutability
                ) VALUES ('TEST',$1,'GROWTH','PRIVATE',
                          'UNCONFIRMED','INTEGRATION_TEST','MUTABLE')
                RETURNING id
                """,
                f"health-full-{uuid4()}",
            )
            principal_id = await conn.fetchval(
                """
                INSERT INTO principals(code, display_name, principal_type)
                VALUES ($1,'Health Full Test','PLUGIN')
                RETURNING id
                """,
                f"health-full-{uuid4()}",
            )
            await conn.execute(
                """
                INSERT INTO api_credentials(principal_id, token_hash, scopes)
                VALUES ($1,$2,$3)
                """,
                principal_id,
                hashlib.sha256(token.encode("utf-8")).digest(),
                [
                    "data:write:domain:health",
                    "data:read:domain:health",
                    "data:read:private",
                ],
            )

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://amo.test",
            headers={"Authorization": f"Bearer {token}"},
        ) as client:
            # 1) 健康档案：PUT upsert 两次（第二次覆盖），GET 读回
            first = await client.put(
                "/v1/health/profile",
                json={
                    "owner_entity_id": str(owner_id),
                    "blood_type": "A RhD阳性",
                    "chronic_conditions": ["慢性胃炎"],
                    "known_allergies": ["青霉素"],
                    "primary_institution": "联合医院",
                },
            )
            assert first.status_code == 200, first.text
            assert first.json()["blood_type"] == "A RhD阳性"
            second = await client.put(
                "/v1/health/profile",
                json={
                    "owner_entity_id": str(owner_id),
                    "blood_type": "B RhD阳性",
                    "emergency_contact_phone": "13800000000",
                },
            )
            assert second.status_code == 200, second.text
            assert second.json()["blood_type"] == "B RhD阳性"
            assert second.json()["chronic_conditions"] == []
            profile = await client.get(f"/v1/health/profile/{owner_id}")
            assert profile.status_code == 200, profile.text
            assert profile.json()["emergency_contact_phone"] == "13800000000"

            # 2) 就诊历史：创建 → 列表 → 更新 → 单条
            visit = await client.post(
                "/v1/health/visits",
                json={
                    "owner_entity_id": str(owner_id),
                    "visited_on": "2026-11-20",
                    "institution": "联合医院",
                    "department": "消化内科",
                    "doctor": "张医生",
                    "complaint": "反酸、上腹痛三天",
                    "diagnosis": "浅表性胃炎",
                    "medicines": [{"name": "奥美拉唑", "dosage": "20mg"}],
                    "total_cost_cents": 32000,
                    "reimbursed_cents": 15400,
                    "self_pay_cents": 16600,
                },
            )
            assert visit.status_code == 200, visit.text
            visit_id = visit.json()["id"]
            assert visit.json()["medicines"][0]["name"] == "奥美拉唑"
            visits = await client.get(
                "/v1/health/visits", params={"owner_entity_id": str(owner_id)}
            )
            assert visits.status_code == 200, visits.text
            assert visit_id in {item["id"] for item in visits.json()["items"]}
            patched = await client.patch(
                f"/v1/health/visits/{visit_id}",
                json={"diagnosis": "慢性胃炎急性发作", "self_pay_cents": 16000},
            )
            assert patched.status_code == 200, patched.text
            assert patched.json()["diagnosis"] == "慢性胃炎急性发作"
            assert patched.json()["self_pay_cents"] == 16000
            missing_visit = await client.get(f"/v1/health/visits/{uuid4()}")
            assert missing_visit.status_code == 404
            assert missing_visit.json()["detail"] == "medical_visit_not_found"

            # 3) 体征：血压双值 + 心率单值；列表解析回结构化
            bp = await client.post(
                "/v1/health/vitals",
                json={
                    "owner_entity_id": str(owner_id),
                    "metric": "BLOOD_PRESSURE",
                    "value": 132,
                    "secondary_value": 86,
                    "note": "晨起自测",
                },
            )
            assert bp.status_code == 200, bp.text
            assert bp.json()["display"] == "132/86 mmHg"
            hr_vital = await client.post(
                "/v1/health/vitals",
                json={
                    "owner_entity_id": str(owner_id),
                    "metric": "HEART_RATE",
                    "value": 78,
                },
            )
            assert hr_vital.status_code == 200, hr_vital.text
            vitals = await client.get(
                "/v1/health/vitals", params={"owner_entity_id": str(owner_id)}
            )
            assert vitals.status_code == 200, vitals.text
            vital_items = vitals.json()["items"]
            assert len(vital_items) == 2
            assert {item["metric"] for item in vital_items} == {
                "BLOOD_PRESSURE", "HEART_RATE",
            }
            # 体征落库为 health_records（OTHER + marker），append-only
            async with pool.acquire() as conn:
                row = await conn.fetchrow(
                    "SELECT record_type, mutability FROM health_records WHERE id = $1",
                    bp.json()["id"],
                )
                assert (row["record_type"], row["mutability"]) == ("OTHER", "APPEND_ONLY")
            # 血压缺一个值 → 422
            bad_bp = await client.post(
                "/v1/health/vitals",
                json={
                    "owner_entity_id": str(owner_id),
                    "metric": "BLOOD_PRESSURE",
                    "value": 120,
                },
            )
            assert bad_bp.status_code == 422

            # 4) 用药 + 服药记录 + 提醒闭环
            medication = await client.post(
                "/v1/health/medications",
                json={
                    "owner_entity_id": str(owner_id),
                    "name": "奥美拉唑",
                    "dosage": "20mg",
                    "frequency": "每日一次",
                    "route": "口服",
                },
            )
            assert medication.status_code == 200, medication.text
            medication_id = medication.json()["id"]
            dose = await client.post(
                f"/v1/health/medications/{medication_id}/doses",
                json={"outcome": "TAKEN", "taken_at": "2026-12-06T08:05:00+08:00"},
            )
            assert dose.status_code == 200, dose.text
            assert dose.json()["medication_id"] == medication_id
            reminders = await client.get(
                "/v1/health/medications/reminders",
                params={"owner_entity_id": str(owner_id)},
            )
            assert reminders.status_code == 200, reminders.text
            reminder_items = reminders.json()["items"]
            assert len(reminder_items) == 1
            reminder = reminder_items[0]
            assert reminder["doses_per_day"] == 1
            assert reminder["schedule"] == ["08:00"]
            assert reminder["today_doses"][0]["outcome"] == "TAKEN"
            # 跨 owner 服药记录被触发器拒绝
            async with pool.acquire() as conn:
                other_owner = await conn.fetchval(
                    """
                    INSERT INTO entities(
                        entity_type, canonical_name, partition, visibility,
                        verification, source_type, mutability
                    ) VALUES ('TEST',$1,'GROWTH','PRIVATE',
                              'UNCONFIRMED','INTEGRATION_TEST','MUTABLE')
                    RETURNING id
                    """,
                    f"health-full-other-{uuid4()}",
                )
                try:
                    with pytest.raises(asyncpg.PostgresError):
                        await conn.execute(
                            """
                            INSERT INTO medication_doses(
                                medication_id, owner_entity_id, outcome
                            ) VALUES ($1,$2,'TAKEN')
                            """,
                            medication_id, other_owner,
                        )
                finally:
                    await conn.execute(
                        "DELETE FROM entities WHERE id = $1", other_owner
                    )

            # 5) 总览聚合
            summary = await client.get(
                "/v1/health/summary", params={"owner_entity_id": str(owner_id)}
            )
            assert summary.status_code == 200, summary.text
            body = summary.json()
            assert body["record_count"] == 2  # 本测试只落了 2 条体征记录
            assert body["visit_count"] == 1
            assert body["active_medication_count"] == 1
            assert body["profile"]["blood_type"] == "B RhD阳性"
            assert body["latest_vitals"]
            assert "medical_visits" not in body["degraded"]

            # ---- 062 运营式：完整就医链 ----
            # 6a) 状态机拒绝非法跳段：REGISTERED 直接 close 必须 409
            bad_close = await client.post(f"/v1/health/visits/{visit_id}/close")
            assert bad_close.status_code == 409
            assert "invalid_visit_transition" in bad_close.json()["detail"]
            triaged = await client.post(
                f"/v1/health/visits/{visit_id}/triage",
                json={"note": "测血压 145/92，主诉反酸"},
            )
            assert triaged.status_code == 200, triaged.text
            assert triaged.json()["visit_status"] == "TRIAGED"
            assert triaged.json()["triage_note"] == "测血压 145/92，主诉反酸"

            # 6b) 就诊→开方（两张药）
            consulted = await client.post(
                f"/v1/health/visits/{visit_id}/consult",
                json={"diagnosis": "慢性胃炎急性发作", "treatment_plan": "抑酸+胃黏膜保护"},
            )
            assert consulted.status_code == 200, consulted.text
            assert consulted.json()["visit_status"] == "IN_CONSULT"
            prescribed = await client.post(
                f"/v1/health/visits/{visit_id}/prescribe",
                json={
                    "diagnosis": "慢性胃炎急性发作",
                    "items": [
                        {"name": "奥美拉唑", "dosage": "20mg", "frequency": "每日一次", "route": "口服", "quantity": 14},
                        {"name": "铝碳酸镁", "dosage": "1.0g", "frequency": "每日三次", "quantity": 21},
                    ],
                },
            )
            assert prescribed.status_code == 200, prescribed.text
            assert prescribed.json()["visit"]["visit_status"] == "PRESCRIBED"
            prescription = prescribed.json()["prescription"]
            prescription_id = prescription["id"]
            assert len(prescription["items"]) == 2
            assert all(not item["dispensed"] for item in prescription["items"])

            # 6c) 取药：处方转 DISPENSED，明细落成在用药物
            dispensed = await client.post(f"/v1/health/visits/{visit_id}/dispense")
            assert dispensed.status_code == 200, dispensed.text
            dispense_body = dispensed.json()
            assert dispense_body["visit"]["visit_status"] == "DISPENSED"
            assert dispense_body["dispensed_count"] == 2
            assert len(dispense_body["medication_ids"]) == 2
            meds = await client.get(
                "/v1/health/medications", params={"owner_entity_id": str(owner_id)}
            )
            assert meds.status_code == 200, meds.text
            source_refs = {m.get("source_ref") for m in meds.json()["items"]}
            assert f"prescription:{prescription_id}" in source_refs
            # 重复取药 409（无 ACTIVE 处方）
            again = await client.post(f"/v1/health/visits/{visit_id}/dispense")
            assert again.status_code == 409
            assert again.json()["detail"] in {
                "invalid_visit_transition:DISPENSED->DISPENSED",
                "no_active_prescription",
            }

            # 6d) 复查→关闭；journey 时间线完整
            followed = await client.post(
                f"/v1/health/visits/{visit_id}/followup",
                json={"note": "四周后复查胃镜"},
            )
            assert followed.status_code == 200, followed.text
            assert followed.json()["visit_status"] == "FOLLOWUP_DUE"
            assert followed.json()["followup_on"]
            closed = await client.post(f"/v1/health/visits/{visit_id}/close")
            assert closed.status_code == 200, closed.text
            assert closed.json()["visit_status"] == "CLOSED"
            assert closed.json()["closed_at"]
            journey = await client.get(f"/v1/health/visits/{visit_id}/journey")
            assert journey.status_code == 200, journey.text
            journey_body = journey.json()
            assert journey_body["visit"]["visit_status"] == "CLOSED"
            assert len(journey_body["prescriptions"]) == 1
            actions = {event["action"] for event in journey_body["timeline"]}
            assert {"TRIAGE", "CONSULT", "PRESCRIBE", "DISPENSE", "FOLLOWUP", "CLOSE"} <= actions

            # 6e) 处方列表 + 依从性（刚开的药用不上来，rate 可为 None/0）
            rxs = await client.get(
                "/v1/health/prescriptions",
                params={"owner_entity_id": str(owner_id)},
            )
            assert rxs.status_code == 200, rxs.text
            assert rxs.json()["count"] >= 1
            adherence = await client.get(
                "/v1/health/medications/adherence",
                params={"owner_entity_id": str(owner_id), "days": 30},
            )
            assert adherence.status_code == 200, adherence.text
            adherence_body = adherence.json()
            assert adherence_body["count"] >= 1
            for item in adherence_body["items"]:
                if item["expected_doses"]:
                    assert 0.0 <= (item["adherence_rate"] or 0.0) <= 1.0

            # 6f) 体征预警：高血压危象读数 → CRITICAL
            crisis = await client.post(
                "/v1/health/vitals",
                json={
                    "owner_entity_id": str(owner_id),
                    "metric": "BLOOD_PRESSURE",
                    "value": 186,
                    "secondary_value": 121,
                },
            )
            assert crisis.status_code == 200, crisis.text
            alerts = await client.get(
                "/v1/health/vitals/alerts",
                params={"owner_entity_id": str(owner_id), "days": 7},
            )
            assert alerts.status_code == 200, alerts.text
            alerts_body = alerts.json()
            assert alerts_body["critical_count"] >= 1
            bp_alert = next(
                (i for i in alerts_body["items"] if i["metric"] == "BLOOD_PRESSURE"),
                None,
            )
            assert bp_alert is not None
            assert any(a["level"] == "CRITICAL" for a in bp_alert["alerts"])

            # 6g) 医生调用档案：clinical-summary 聚合过敏/诊断/用药/预警
            brief = await client.get(
                f"/v1/health/profile/{owner_id}/clinical-summary"
            )
            assert brief.status_code == 200, brief.text
            brief_body = brief.json()
            assert brief_body["profile"]["known_allergies"] == ["青霉素"]
            assert brief_body["allergies"] == ["青霉素"]
            assert brief_body["active_medications"]

            # 6h) 档案深化字段：家族史/手术史/体检报告
            deep = await client.put(
                "/v1/health/profile",
                json={
                    "owner_entity_id": str(owner_id),
                    "blood_type": "B RhD阳性",
                    "family_history": ["父亲：高血压", "母亲：2 型糖尿病"],
                    "surgical_history": ["2019 阑尾切除术"],
                    "checkup_reports": [
                        {"date": "2026-09-01", "institution": "联合医院", "summary": "年度体检未见重大异常"}
                    ],
                },
            )
            assert deep.status_code == 200, deep.text
            assert deep.json()["family_history"] == ["父亲：高血压", "母亲：2 型糖尿病"]
            assert deep.json()["checkup_reports"][0]["institution"] == "联合医院"
    finally:
        try:
            async with pool.acquire() as conn:
                if owner_id is not None:
                    await conn.execute(
                        "ALTER TABLE health_records DISABLE TRIGGER protect_health_records_mutation"
                    )
                    await conn.execute(
                        "ALTER TABLE health_records DISABLE TRIGGER protect_foundation_health_records"
                    )
                    await conn.execute(
                        "DELETE FROM prescription_items WHERE prescription_id IN "
                        "(SELECT id FROM prescriptions WHERE owner_entity_id = $1)",
                        owner_id,
                    )
                    await conn.execute(
                        "DELETE FROM prescriptions WHERE owner_entity_id = $1",
                        owner_id,
                    )
                    await conn.execute(
                        "DELETE FROM medication_doses WHERE owner_entity_id = $1",
                        owner_id,
                    )
                    await conn.execute(
                        "DELETE FROM health_records WHERE owner_entity_id = $1",
                        owner_id,
                    )
                    await conn.execute(
                        "ALTER TABLE health_records ENABLE TRIGGER protect_health_records_mutation"
                    )
                    await conn.execute(
                        "ALTER TABLE health_records ENABLE TRIGGER protect_foundation_health_records"
                    )
                    await conn.execute(
                        "DELETE FROM medical_visits WHERE owner_entity_id = $1",
                        owner_id,
                    )
                    await conn.execute(
                        "DELETE FROM health_profiles WHERE owner_entity_id = $1",
                        owner_id,
                    )
                    await conn.execute(
                        "DELETE FROM medications WHERE owner_entity_id = $1",
                        owner_id,
                    )
                if principal_id is not None:
                    await conn.execute(
                        "DELETE FROM audit_events WHERE principal_id = $1",
                        principal_id,
                    )
                    await conn.execute(
                        "DELETE FROM api_credentials WHERE principal_id = $1",
                        principal_id
                    )
                    await conn.execute(
                        "DELETE FROM principals WHERE id = $1", principal_id
                    )
                if owner_id is not None:
                    await conn.execute(
                        "DELETE FROM entities WHERE id = $1", owner_id
                    )
        finally:
            database.pool = None
            await pool.close()