"""Health domain core-logic unit tests (no database required).

覆盖：病情分级（含恶化仅相邻档）、药价（频次解析 + 费用计算）、
医保（起付线/比例/封顶线结算）三组纯函数，以及深化端点的注册与
scope 结构契约、请求模型约束。
"""

import uuid

import pytest
from pydantic import ValidationError

from amo_data import health_routes as hr
from amo_data.health_routes import router


# ---------------------------------------------------------------------------
# 病情分级（condition severity grading）
# ---------------------------------------------------------------------------
def test_severity_levels_are_ordered():
    assert hr.grade_severity("MILD") == 1
    assert hr.grade_severity("MODERATE") == 2
    assert hr.grade_severity("SEVERE") == 3
    assert hr.grade_severity("CRITICAL") == 4
    levels = [hr.grade_severity(name) for name in
              ("MILD", "MODERATE", "SEVERE", "CRITICAL")]
    assert levels == sorted(levels)


def test_grade_severity_rejects_unknown_level():
    with pytest.raises(hr.HealthDomainRuleError) as excinfo:
        hr.grade_severity("TERMINAL")
    assert excinfo.value.code == "unknown_condition_severity"


def test_adjacent_deterioration_is_allowed():
    # 恶化仅相邻档：+1 档必须放行
    for current, proposed in (
        ("MILD", "MODERATE"),
        ("MODERATE", "SEVERE"),
        ("SEVERE", "CRITICAL"),
    ):
        hr.validate_severity_transition(current, proposed)


def test_skip_level_deterioration_is_rejected():
    for current, proposed in (
        ("MILD", "SEVERE"),
        ("MILD", "CRITICAL"),
        ("MODERATE", "CRITICAL"),
    ):
        with pytest.raises(hr.HealthDomainRuleError) as excinfo:
            hr.validate_severity_transition(current, proposed)
        assert excinfo.value.code == "severity_deterioration_must_be_adjacent"


def test_improvement_may_jump_levels():
    for current, proposed in (
        ("CRITICAL", "MODERATE"),
        ("CRITICAL", "MILD"),
        ("SEVERE", "MILD"),
        ("MODERATE", "MILD"),
    ):
        hr.validate_severity_transition(current, proposed)


def test_same_level_transition_is_noop():
    for level in ("MILD", "MODERATE", "SEVERE", "CRITICAL"):
        hr.validate_severity_transition(level, level)


def test_transition_classification():
    assert hr.classify_severity_transition("MILD", "SEVERE") == "DETERIORATED"
    assert hr.classify_severity_transition("CRITICAL", "MODERATE") == "IMPROVED"
    assert hr.classify_severity_transition("SEVERE", "SEVERE") == "UNCHANGED"


def test_assess_request_rejects_blank_condition():
    base = {
        "owner_entity_id": str(uuid.uuid4()),
        "condition": "慢性胃炎",
        "current_severity": "MILD",
        "proposed_severity": "MODERATE",
    }
    request = hr.ConditionAssessRequest(**base)
    assert request.condition == "慢性胃炎"
    with pytest.raises(ValidationError):
        hr.ConditionAssessRequest(**{**base, "condition": "   "})
    with pytest.raises(ValidationError):
        hr.ConditionAssessRequest(**{**base, "current_severity": "FATAL"})


# ---------------------------------------------------------------------------
# 药价（medication pricing）
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "frequency,expected",
    [
        ("QD", 1), ("BID", 2), ("TID", 3), ("QID", 4),
        (" bid ", 2), ("Bid", 2), ("  tid  ", 3),
        ("每日一次", 1), ("每日两次", 2), ("每日三次", 3), ("每日四次", 4),
        ("每日3次", 3), ("每日 2 次", 2), ("每日 四 次", 4),
        ("2次/日", 2),
        ("once daily", 1), ("twice daily", 2),
        ("Three Times A Day", 3), ("1 time daily", 1),
    ],
)
def test_parse_doses_per_day(frequency, expected):
    assert hr.parse_doses_per_day(frequency) == expected


@pytest.mark.parametrize(
    "frequency",
    ["PRN", "必要时", "Q4H", "q.d.", "", None, " irregular "],
)
def test_unsupported_frequency_returns_none(frequency):
    assert hr.parse_doses_per_day(frequency) is None


def test_compute_medication_cost():
    assert hr.compute_medication_cost_cents(150, 2, 14) == 4200
    assert hr.compute_medication_cost_cents(100, 1, 1) == 100
    assert hr.compute_medication_cost_cents(0, 3, 7) == 0
    assert hr.compute_medication_cost_cents(25, 4, 0) == 0


@pytest.mark.parametrize(
    "args",
    [(-1, 2, 7), (150, -1, 7), (150, 2, -1)],
)
def test_compute_medication_cost_rejects_negative_inputs(args):
    with pytest.raises(hr.HealthDomainRuleError) as excinfo:
        hr.compute_medication_cost_cents(*args)
    assert excinfo.value.code == "negative_medication_cost_input"


def test_cost_estimate_model_constraints():
    valid = {"frequency": "BID", "price_per_dose_cents": 150, "days": 14}
    assert hr.MedicationCostEstimateRequest(**valid).days == 14
    with pytest.raises(ValidationError):
        hr.MedicationCostEstimateRequest(**{**valid, "price_per_dose_cents": -1})
    with pytest.raises(ValidationError):
        hr.MedicationCostEstimateRequest(**{**valid, "days": 3651})
    assert hr.MedicationCostEstimateRequest(
        **{**valid, "days": 0}
    ).days == 0


# ---------------------------------------------------------------------------
# 医保（medical insurance）
# ---------------------------------------------------------------------------
def test_reimbursement_below_deductible_pays_nothing():
    result = hr.compute_insurance_reimbursement(
        total_cost_cents=500, coverage_ratio=0.8, deductible_cents=1000
    )
    assert result.applied_deductible_cents == 500
    assert result.reimbursable_cents == 0
    assert result.out_of_pocket_cents == 500
    assert result.remaining_cap_cents is None


def test_reimbursement_applies_deductible_then_ratio():
    result = hr.compute_insurance_reimbursement(
        total_cost_cents=3000, coverage_ratio=0.7, deductible_cents=1000
    )
    assert result.applied_deductible_cents == 1000
    assert result.reimbursable_cents == 1400
    assert result.out_of_pocket_cents == 1600


def test_reimbursement_is_clamped_by_annual_cap():
    result = hr.compute_insurance_reimbursement(
        total_cost_cents=10000, coverage_ratio=0.8,
        deductible_cents=0, cap_cents=5000, used_cap_cents=0,
    )
    assert result.reimbursable_cents == 5000
    assert result.remaining_cap_cents == 0
    assert result.out_of_pocket_cents == 5000


def test_reimbursement_uses_remaining_cap_only():
    result = hr.compute_insurance_reimbursement(
        total_cost_cents=5000, coverage_ratio=1.0,
        cap_cents=10000, used_cap_cents=9000,
    )
    assert result.reimbursable_cents == 1000
    assert result.remaining_cap_cents == 0
    assert result.out_of_pocket_cents == 4000


def test_reimbursement_zero_when_cap_already_exhausted():
    result = hr.compute_insurance_reimbursement(
        total_cost_cents=8000, coverage_ratio=0.9,
        cap_cents=5000, used_cap_cents=6000,
    )
    assert result.remaining_cap_cents == 0
    assert result.reimbursable_cents == 0
    assert result.out_of_pocket_cents == 8000


def test_reimbursement_zero_ratio_and_no_cap():
    zero = hr.compute_insurance_reimbursement(
        total_cost_cents=2000, coverage_ratio=0.0, deductible_cents=500
    )
    assert zero.reimbursable_cents == 0
    assert zero.out_of_pocket_cents == 2000
    uncapped = hr.compute_insurance_reimbursement(
        total_cost_cents=2000, coverage_ratio=0.5
    )
    assert uncapped.reimbursable_cents == 1000
    assert uncapped.remaining_cap_cents is None


@pytest.mark.parametrize(
    "kwargs",
    [
        {"total_cost_cents": -1, "coverage_ratio": 0.5},
        {"total_cost_cents": 100, "coverage_ratio": 1.5},
        {"total_cost_cents": 100, "coverage_ratio": -0.1},
        {"total_cost_cents": 100, "coverage_ratio": 0.5, "deductible_cents": -5},
        {"total_cost_cents": 100, "coverage_ratio": 0.5, "cap_cents": -1},
        {"total_cost_cents": 100, "coverage_ratio": 0.5, "used_cap_cents": -1},
    ],
)
def test_insurance_reimbursement_rejects_invalid_inputs(kwargs):
    expected = (
        "coverage_ratio_out_of_range"
        if "coverage_ratio" in kwargs and not 0.0 <= kwargs["coverage_ratio"] <= 1.0
        else "negative_insurance_input"
    )
    with pytest.raises(hr.HealthDomainRuleError) as excinfo:
        hr.compute_insurance_reimbursement(**kwargs)
    assert excinfo.value.code == expected


def test_insurance_assess_model_constraints():
    valid = {"total_cost_cents": 3000, "coverage_ratio": 0.7}
    assert hr.InsuranceAssessRequest(**valid).deductible_cents == 0
    with pytest.raises(ValidationError):
        hr.InsuranceAssessRequest(**{**valid, "coverage_ratio": 1.2})
    with pytest.raises(ValidationError):
        hr.InsuranceAssessRequest(**{**valid, "total_cost_cents": -100})


# ---------------------------------------------------------------------------
# 深化端点注册与 scope 结构契约（无需 DB）
# ---------------------------------------------------------------------------
def _dependency_scopes(route) -> set[str]:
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


def _routes_by_key() -> dict[tuple[str, str], object]:
    mapped: dict[tuple[str, str], object] = {}
    for route in router.routes:
        for method in getattr(route, "methods", None) or set():
            mapped[(method, route.path)] = route
    return mapped


def test_deepened_endpoints_registered_with_correct_scopes():
    routes = _routes_by_key()
    assert ("POST", "/v1/health/conditions/assess") in routes
    assert ("POST", "/v1/health/medications/cost-estimates") in routes
    assert ("POST", "/v1/health/insurance/assess") in routes
    assert "data:write:domain:health" in _dependency_scopes(
        routes[("POST", "/v1/health/conditions/assess")]
    )
    for key in (
        ("POST", "/v1/health/medications/cost-estimates"),
        ("POST", "/v1/health/insurance/assess"),
    ):
        assert "data:read:domain:health" in _dependency_scopes(routes[key]), key


def test_core_crud_endpoints_still_registered():
    routes = _routes_by_key()
    expected = {
        ("POST", "/v1/health/records"),
        ("GET", "/v1/health/records"),
        ("GET", "/v1/health/records/{record_id}"),
        ("POST", "/v1/health/appointments"),
        ("GET", "/v1/health/appointments"),
        ("PATCH", "/v1/health/appointments/{appointment_id}"),
        ("POST", "/v1/health/medications"),
        ("GET", "/v1/health/medications"),
        ("PATCH", "/v1/health/medications/{medication_id}"),
    }
    assert expected <= set(routes)