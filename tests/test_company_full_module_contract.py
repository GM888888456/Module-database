"""Contract tests for the FULL company module (migration 059).

Complements test_company_domain_contract.py (migration 052 简易版). Structural
contract tests run without a database; they pin the data model + API surface
the control panel (webui.py /panel 公司模块) consumes:

  - company_profiles  公司详情（规模/行业/状态）：GET/POST(upsert)/PATCH
  - company_members   公司成员/角色：GET/POST/PATCH/DELETE（删除为生命周期 +
                      owner 受控硬删）
  - company_financials 经营数据（营收/成本/利润，APPEND_ONLY + 触发器保护）
  - company_records   市场/业务记录带 amount/currency
  - /overview、/market-summary、/financials/summary 聚合端点（面板快渲染）
"""

from pathlib import Path

ROOT = Path(__file__).parents[1]
ROUTES_SOURCE = (ROOT / "src/amo_data/company_routes.py").read_text(encoding="utf-8")
MIGRATION_SOURCE = (ROOT / "migrations/059_company_full_module.sql").read_text(encoding="utf-8")

EXPECTED_NEW_ENDPOINTS = {
    ("/v1/company/profile", "GET"),
    ("/v1/company/profile", "POST"),
    ("/v1/company/profile/{profile_id}", "PATCH"),
    ("/v1/company/members", "GET"),
    ("/v1/company/members", "POST"),
    ("/v1/company/members/{member_id}", "PATCH"),
    ("/v1/company/members/{member_id}", "DELETE"),
    ("/v1/company/financials", "GET"),
    ("/v1/company/financials", "POST"),
    ("/v1/company/financials/summary", "GET"),
    ("/v1/company/market-summary", "GET"),
    ("/v1/company/overview", "GET"),
}

PROFILE_FIELDS = {
    "company_name", "industry", "scale", "headcount", "status",
    "founded_on", "hq", "description",
}
MEMBER_FIELDS = {"name", "role", "status", "unit_id", "person_entity_id", "joined_on"}
FINANCIAL_FIELDS = {"period", "revenue", "cost", "currency"}


# ---------------------------------------------------------------------------
# Structural contract (no DB required)
# ---------------------------------------------------------------------------

def test_new_endpoints_are_registered():
    from amo_data.company_routes import router

    registered = {
        (route.path, method)
        for route in router.routes
        for method in getattr(route, "methods", set())
    }
    missing = EXPECTED_NEW_ENDPOINTS - registered
    assert not missing, f"missing endpoints: {missing}"


def test_migration_059_defines_full_module_tables():
    for table in ("company_profiles", "company_members", "company_financials"):
        assert f"CREATE TABLE {table}" in MIGRATION_SOURCE
    # 公司详情字段：规模 / 行业 / 状态
    for column in ("industry", "scale", "headcount", "founded_on", "hq"):
        assert column in MIGRATION_SOURCE
    # 公司成员：角色 + 生命周期状态
    assert "'ACTIVE','INACTIVE','LEFT'" in MIGRATION_SOURCE
    # 经营数据：期间 + 营收/成本，period 格式受 CHECK 约束
    assert "revenue numeric" in MIGRATION_SOURCE
    assert "cost numeric" in MIGRATION_SOURCE
    assert "^[0-9]{4}-(0[1-9]|1[0-2])$" in MIGRATION_SOURCE
    # 市场/业务记录补金额（加列，不动只追加触发器）
    assert "ALTER TABLE company_records" in MIGRATION_SOURCE
    assert "ADD COLUMN amount" in MIGRATION_SOURCE
    assert "ADD COLUMN currency" in MIGRATION_SOURCE
    # 财务账本只追加保护 + 新表纳入存储核算/Foundation 保护
    assert "protect_company_financials_mutation" in MIGRATION_SOURCE
    assert "reject_domain_ledger_mutation()" in MIGRATION_SOURCE
    assert "account_knowledge_storage_" in MIGRATION_SOURCE
    assert "protect_foundation_" in MIGRATION_SOURCE
    # 一个 owner 一份公司档案（upsert 语义的前提）
    assert "CREATE UNIQUE INDEX uq_company_profiles_owner" in MIGRATION_SOURCE


def test_profile_upsert_uses_on_conflict_owner():
    assert "ON CONFLICT (owner_entity_id) DO UPDATE" in ROUTES_SOURCE


def test_financial_summary_takes_latest_row_per_period():
    # 只追加更正以「每期最新一行」为准（对照组语义）
    assert "DISTINCT ON (period)" in ROUTES_SOURCE
    assert "ORDER BY period, created_at DESC, id DESC" in ROUTES_SOURCE


def test_member_removal_is_lifecycle_plus_owner_delete():
    # 运行角色无 DELETE 授权：日常移除走 status=LEFT，硬删留给 owner 运维
    assert '"ACTIVE", "INACTIVE", "LEFT"' in ROUTES_SOURCE or '"ACTIVE","INACTIVE","LEFT"' in ROUTES_SOURCE
    assert "DELETE FROM company_members" in ROUTES_SOURCE


def test_models_carry_full_field_sets():
    from amo_data.company_routes import (
        CompanyFinancialCreate,
        CompanyMemberCreate,
        CompanyMemberUpdate,
        CompanyProfileCreate,
        CompanyRecordCreate,
        CompanyRecordResponse,
    )

    assert PROFILE_FIELDS <= set(CompanyProfileCreate.model_fields)
    assert MEMBER_FIELDS <= set(CompanyMemberCreate.model_fields)
    assert {"unit_id", "role", "status"} <= set(CompanyMemberUpdate.model_fields)
    assert FINANCIAL_FIELDS <= set(CompanyFinancialCreate.model_fields)
    # 市场/业务记录带金额
    assert "amount" in CompanyRecordCreate.model_fields
    assert "currency" in CompanyRecordCreate.model_fields
    assert "amount" in CompanyRecordResponse.model_fields
    assert "currency" in CompanyRecordResponse.model_fields


def test_period_pattern_on_financial_create():
    from amo_data.company_routes import CompanyFinancialCreate

    field = CompanyFinancialCreate.model_fields["period"]
    meta = field.metadata[0] if field.metadata else None
    pattern = getattr(meta, "pattern", None) or getattr(meta, "regex", None)
    assert pattern and "0[1-9]" in pattern


def test_new_routes_use_company_domain_scopes():
    from amo_data.company_routes import router

    def collect(node, found: set) -> None:
        for dep in node.dependencies:
            for cell in getattr(dep.call, "__closure__", None) or ():
                value = cell.cell_contents
                if isinstance(value, str) and value.startswith("data:"):
                    found.add(value)
            collect(dep, found)

    prefixes = ("/v1/company/profile", "/v1/company/members",
                "/v1/company/financials", "/v1/company/overview",
                "/v1/company/market-summary")
    checked = 0
    for route in router.routes:
        if not route.path.startswith(prefixes):
            continue
        found: set = set()
        collect(route.dependant, found)
        assert found, f"{route.path} has no company scope dependency"
        assert found <= {
            "data:read:domain:company", "data:write:domain:company",
        } | {s for s in found if not s.startswith("data:")}, route.path
        checked += 1
    assert checked >= len(EXPECTED_NEW_ENDPOINTS)


def test_overview_bundles_panel_payload():
    source = ROUTES_SOURCE
    # 面板一次拉全：profile / units / members / records / financials / recent
    for key in ('"profile"', '"units"', '"members"', '"records"', '"financials"',
                '"recent_records"', '"recent_units"'):
        assert key in source

# ---------------------------------------------------------------------------
# 062 运营层：记录式 → 运营式（经营决策流 / 真实现金流 / 市场链 / 质押融资）
# ---------------------------------------------------------------------------

MIGRATION_062_SOURCE = (
    ROOT / "migrations/062_company_operations.sql"
).read_text(encoding="utf-8")

EXPECTED_OPS_ENDPOINTS = {
    # 经营决策流（立项/接单/交付/回款/取消/结案）
    ("/v1/company/deals", "POST"),
    ("/v1/company/deals", "GET"),
    ("/v1/company/deals/{deal_id}", "GET"),
    ("/v1/company/deals/{deal_id}/decide", "POST"),
    ("/v1/company/deals/{deal_id}/start", "POST"),
    ("/v1/company/deals/{deal_id}/deliver", "POST"),
    ("/v1/company/deals/{deal_id}/collect", "POST"),
    ("/v1/company/deals/{deal_id}/cancel", "POST"),
    ("/v1/company/deals/{deal_id}/close", "POST"),
    # 市场/客户链
    ("/v1/company/customers", "POST"),
    ("/v1/company/customers", "GET"),
    ("/v1/company/customers/{customer_id}", "PATCH"),
    ("/v1/company/contracts", "POST"),
    ("/v1/company/contracts", "GET"),
    ("/v1/company/contracts/{contract_id}", "PATCH"),
    ("/v1/company/invoices", "POST"),
    ("/v1/company/invoices", "GET"),
    ("/v1/company/invoices/{invoice_id}", "PATCH"),
    ("/v1/company/payments", "POST"),
    ("/v1/company/payments", "GET"),
    # 现金流 + 日常经营动作
    ("/v1/company/cash", "GET"),
    ("/v1/company/ops/expense", "POST"),
    ("/v1/company/ops/payroll", "POST"),
    ("/v1/company/ops/close-day", "POST"),
    # 应付 / 融资
    ("/v1/company/payables", "POST"),
    ("/v1/company/payables", "GET"),
    ("/v1/company/payables/{payable_id}/pay", "POST"),
    ("/v1/company/financings", "POST"),
    ("/v1/company/financings", "GET"),
    ("/v1/company/financings/{financing_id}/repay", "POST"),
    # 聚合
    ("/v1/company/market", "GET"),
    ("/v1/company/org", "GET"),
}


def test_ops_endpoints_are_registered():
    from amo_data.company_routes import router

    registered = {
        (route.path, method)
        for route in router.routes
        for method in getattr(route, "methods", set())
    }
    missing = EXPECTED_OPS_ENDPOINTS - registered
    assert not missing, f"missing ops endpoints: {missing}"


def test_deal_state_machine_covers_business_cycle():
    from amo_data.company_routes import DEAL_TRANSITIONS

    # 立项 → 接单（批预算）→ 开工 → 交付 → 回款 → 结案，全链路在状态机里
    assert DEAL_TRANSITIONS["decide"]["DRAFT"] == {"APPROVE": "APPROVED", "REJECT": "REJECTED"}
    assert DEAL_TRANSITIONS["start"]["APPROVED"] == {"": "IN_PROGRESS"}
    assert DEAL_TRANSITIONS["deliver"]["IN_PROGRESS"] == {"": "DELIVERED"}
    assert DEAL_TRANSITIONS["collect"]["DELIVERED"] == {"": "COLLECTED"}
    assert DEAL_TRANSITIONS["cancel"]["DRAFT"] == {"": "CANCELLED"}
    assert DEAL_TRANSITIONS["close"]["COLLECTED"] == {"": "CLOSED"}
    # 开工后不能取消（只能交付/回款）
    assert "cancel" not in DEAL_TRANSITIONS or "IN_PROGRESS" not in DEAL_TRANSITIONS["cancel"]


def test_collection_writes_real_cash_event():
    # 回款 = 真实现金流入：collect 转换里插 COLLECTION 现金流（只追加总账）
    assert '"COLLECTION"' in ROUTES_SOURCE or "'COLLECTION'" in ROUTES_SOURCE
    assert "_insert_cash_event" in ROUTES_SOURCE
    collect_idx = ROUTES_SOURCE.index('if action == "collect":')
    segment = ROUTES_SOURCE[collect_idx:collect_idx + 600]
    assert "_insert_cash_event" in segment and "COLLECTION" in segment


def test_money_ledgers_are_append_only():
    for table in ("company_payments", "company_cash_events"):
        assert f"CREATE TRIGGER protect_{table}_mutation" in MIGRATION_062_SOURCE
    assert MIGRATION_062_SOURCE.count("reject_domain_ledger_mutation()") >= 2
    # 余额口径：SUM(amount)
    assert "COALESCE(SUM(amount), 0)" in ROUTES_SOURCE


def test_org_columns_for_reporting_chain():
    # 组织真运作：部门预算/上级，成员薪资/汇报对象
    assert "ADD COLUMN budget" in MIGRATION_062_SOURCE
    assert "ADD COLUMN parent_unit_id" in MIGRATION_062_SOURCE
    assert "ADD COLUMN salary" in MIGRATION_062_SOURCE
    assert "ADD COLUMN reports_to" in MIGRATION_062_SOURCE


def test_payroll_defaults_to_active_member_salaries():
    # 发薪缺省口径 = 在职成员薪资合计（真实发薪，不是手填数字）
    assert "SUM(salary)" in ROUTES_SOURCE
    assert "status = 'ACTIVE'" in ROUTES_SOURCE


def test_pledge_financing_requires_delivered_deal():
    # 应收质押：deal 必须 DELIVERED 且未被其他 ACTIVE 融资质押
    assert "deal_not_pledgeable" in ROUTES_SOURCE
    assert "deal_already_pledged" in MIGRATION_062_SOURCE or "deal_already_pledged" in ROUTES_SOURCE
    assert "LOAN_IN" in ROUTES_SOURCE and "LOAN_REPAY" in ROUTES_SOURCE


def test_payment_settles_invoice_and_contract():
    # 回款核销：发票 ISSUED→PAID；合同累计 received，回满→PAID
    assert "invoice_not_payable" in ROUTES_SOURCE
    assert "contract_not_receiving" in ROUTES_SOURCE
    assert "received = received + $2" in ROUTES_SOURCE


def test_market_and_org_bundles():
    from amo_data.company_routes import router

    registered = {route.path for route in router.routes}
    assert "/v1/company/market" in registered
    assert "/v1/company/org" in registered
    # org 返回单元树 + 成员（汇报链）
    assert "unit_tree" in ROUTES_SOURCE
    assert "reports_to" in ROUTES_SOURCE


# ---------------------------------------------------------------------------
# 企业文化 canon（智慧幻方科技集团）：可检索 / 可展示 / 可修订
# ---------------------------------------------------------------------------

def test_culture_endpoints_registered():
    from amo_data.company_routes import router

    registered = {
        (route.path, method)
        for route in router.routes
        for method in getattr(route, "methods", set())
    }
    assert {("/v1/company/culture", "GET"), ("/v1/company/culture", "POST")} <= registered


def test_culture_table_seeds_full_canon():
    src = MIGRATION_062_SOURCE
    assert "CREATE TABLE company_culture" in src
    for section in ("'brand'", "'manifesto'", "'spirit'", "'pillars'", "'mission'",
                    "'vision'", "'values'", "'internal_spirit'", "'visual'", "'ai_org'"):
        assert section in src
    # 三级口号 + 六大支柱 + 使命愿景价值观 + 内部精神（用户 2026-12-06 给定口径）
    assert "智慧幻方，智慧无量" in src
    assert "Wisdom Beyond Limits" in src
    assert "让世界充满 AI，让 AI 改变世界" in src
    assert "AI for Everyone" in src
    assert "以智慧探索未知，以创新突破边界，以科技创造未来" in src
    assert "科技向善" in src and "追求卓越" in src and "开放协作" in src
    assert "不崇拜工具，不迷信模型，不设限于技术" in src
    assert "求真" in src and "探索" in src and "创造" in src and "协作" in src and "责任" in src
    # AI 融入组织四条
    assert "研发 AI 协作制度" in src and "统一智慧体协作网络" in src
    # canon 走 GROWTH+MUTABLE（总裁可修订；FOUNDATION 会锁死 upsert）
    assert "'GROWTH', 'PRIVATE', 'CONFIRMED_BY_USER'" in src


def test_culture_upsert_by_section():
    assert "ON CONFLICT (section) DO UPDATE" in ROUTES_SOURCE


def test_persona_canon_carries_culture_embodiment():
    import json
    from pathlib import Path

    canon = json.loads((ROOT / "seed/life_history/shen_xinmo_personality.json")
                       .read_text(encoding="utf-8"))
    traits = {t["key"]: t for t in canon["traits"]}
    assert "corporate_culture_embodyment" in traits
    t = traits["corporate_culture_embodyment"]
    assert t["domain"] == "WORK"
    value = t["value"]
    # 她作为总裁 embody 的文化要素齐全
    for key in ("brand", "manifesto", "group_spirit", "pillars", "mission",
                "vision", "values", "internal_spirit", "ai_in_org", "embodyment"):
        assert key in value, key
    assert value["internal_spirit"] == "不崇拜工具，不迷信模型，不设限于技术。"
    # 言谈规则：自然体现、不背口号
    rules = t.get("rules") or {}
    assert "expression" in rules
