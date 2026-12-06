"""Motivation read interface: POST /v1/motivation/intend.

Bridges the pure motivation engine (``amo_data.motivation``) to the plugin
life simulation (Agent10). The plugin assembles its current state (mood/energy/
money/weather/interests/past + optional needs/time_of_day/resource limits/
fallbacks) and this endpoint returns the **ranked intentions**, each carrying:

- ``drivers`` with ``evidence`` (traceable back to the exact state key that
  produced it — no fabricated richness);
- ``evaluation`` with ``decision`` / ``change_type`` / ``plan_change_reason``
  (资金不足/店关门/距离远/时间不够 → 改计划或放弃，附中文原因).

DB-free by design: the computation is pure logic over the request body; the
only database touch is the bearer-token auth lookup inside ``require_scope``.
Nothing is written to the production database.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from amo_data.auth import Principal, require_scope
from amo_data.motivation import (
    ConstraintEvaluation,
    Intention,
    evaluate_constraints,
    form_intention,
    rank_intentions,
    state_fingerprint,
)

router = APIRouter(prefix="/v1/motivation", tags=["motivation"])


# ---------------------------------------------------------------------------
# request / response models
# ---------------------------------------------------------------------------


class MotivationIntendRequest(BaseModel):
    """State dimensions the plugin sends (all optional; missing → no driver)."""

    mood: dict[str, float] = Field(default_factory=dict)
    """FEEL_DIMS-like emotion readings (joy/sadness/.../desire_*), 0-100."""
    energy: float | None = None
    """精力 0-100（top-level convenience override）."""
    money: float | None = None
    """可用资金（resources.money）."""
    weather: str = ""
    """天气（rain/snow/...）→ environment.weather."""
    interests: list[dict[str, Any]] = Field(default_factory=list)
    """兴趣记录（domain/item/intensity/verification）."""
    past: list[dict[str, Any]] = Field(default_factory=list)
    """近期经历（id/place/valence/importance/recency_days）."""
    yesterday_unresolved: list[dict[str, Any]] = Field(default_factory=list)
    """昨日未竟意愿（label/reason/kind）→ 引擎加 continuity 驱动，今天承接."""
    needs: dict[str, float] = Field(default_factory=dict)
    """需求读数（hunger/thirst/energy/fatigue），0-100."""
    time_of_day: str = ""
    """时段（morning/afternoon/evening/night）→ environment.time_of_day."""
    max_distance_km: float | None = None
    """可接受距离上限（resources）."""
    time_budget_min: float | None = None
    """可用时间预算（分钟）（resources）."""
    fallbacks: list[dict[str, Any]] = Field(default_factory=list)
    """候选替代（含 attrs: cost/distance_km/open/duration_min）."""
    now: datetime | None = None
    """可选评估时刻；缺省为服务器当前 UTC 时间."""


class MotivationDriverOut(BaseModel):
    source: str
    label: str
    weight: float
    evidence: dict[str, Any] = Field(default_factory=dict)


class MotivationCheckOut(BaseModel):
    kind: str
    passed: bool
    detail: dict[str, Any] = Field(default_factory=dict)
    reason: str | None = None


class MotivationEvaluationOut(BaseModel):
    decision: str
    change_type: str | None = None
    plan_change_reason: str | None = None
    checks: list[MotivationCheckOut] = Field(default_factory=list)
    revised: dict[str, Any] | None = None


class MotivationIntentionOut(BaseModel):
    intention_id: str
    kind: str
    label: str
    score: float
    stage: str
    drivers: list[MotivationDriverOut] = Field(default_factory=list)
    attrs: dict[str, Any] = Field(default_factory=dict)
    evaluation: MotivationEvaluationOut | None = None


class MotivationIntendResponse(BaseModel):
    fingerprint: str
    evaluated_at: datetime
    top: MotivationIntentionOut | None = None
    intentions: list[MotivationIntentionOut] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# pure helpers (unit-testable without FastAPI/DB)
# ---------------------------------------------------------------------------


def _state_from_request(request: MotivationIntendRequest) -> dict[str, Any]:
    """Map the request body onto the motivation engine's ``state`` mapping."""
    state: dict[str, Any] = {}
    if request.mood:
        state["feel"] = dict(request.mood)
    if request.needs:
        state["needs"] = dict(request.needs)
    if request.energy is not None:
        state["energy"] = request.energy
    environment: dict[str, Any] = {}
    if request.weather:
        environment["weather"] = request.weather
    if request.time_of_day:
        environment["time_of_day"] = request.time_of_day
    if environment:
        state["environment"] = environment
    if request.interests:
        state["interests"] = list(request.interests)
    if request.past:
        state["past_experiences"] = list(request.past)
    if request.yesterday_unresolved:
        state["yesterday_unresolved"] = list(request.yesterday_unresolved)
    return state


def _resources_from_request(request: MotivationIntendRequest) -> dict[str, Any]:
    resources: dict[str, Any] = {}
    if request.money is not None:
        resources["money"] = request.money
    if request.max_distance_km is not None:
        resources["max_distance_km"] = request.max_distance_km
    if request.time_budget_min is not None:
        resources["time_budget_min"] = request.time_budget_min
    if request.fallbacks:
        resources["fallbacks"] = list(request.fallbacks)
    return resources


def _evaluation_out(evaluation: ConstraintEvaluation) -> MotivationEvaluationOut:
    revised = None
    if evaluation.revised is not None:
        revised = {
            "intention_id": evaluation.revised.intention_id,
            "kind": evaluation.revised.kind,
            "label": evaluation.revised.label,
            "attrs": dict(evaluation.revised.attrs),
        }
    return MotivationEvaluationOut(
        decision=evaluation.decision,
        change_type=evaluation.change_type,
        plan_change_reason=evaluation.plan_change_reason,
        checks=[
            MotivationCheckOut(
                kind=check.kind,
                passed=check.passed,
                detail=dict(check.detail),
                reason=check.reason,
            )
            for check in evaluation.checks
        ],
        revised=revised,
    )


def _intention_out(
    intention: Intention, evaluation: ConstraintEvaluation
) -> MotivationIntentionOut:
    return MotivationIntentionOut(
        intention_id=intention.intention_id,
        kind=intention.kind,
        label=intention.label,
        score=intention.score,
        stage=intention.stage,
        drivers=[
            MotivationDriverOut(
                source=driver.source,
                label=driver.label,
                weight=driver.weight,
                evidence=dict(driver.evidence),
            )
            for driver in intention.drivers
        ],
        attrs=dict(intention.attrs),
        evaluation=_evaluation_out(evaluation),
    )


# ---------------------------------------------------------------------------
# endpoint
# ---------------------------------------------------------------------------


@router.post("/intend", response_model=MotivationIntendResponse)
async def motivation_intend(
    request: MotivationIntendRequest,
    principal: Annotated[Principal, Depends(require_scope("data:read"))],
) -> MotivationIntendResponse:
    """Rank the current willingness and evaluate each against resources.

    Returns every candidate intention (highest willingness first) with its
    traceable drivers and its constraint evaluation, so the plugin can pick
    motivation-driven instead of randomly, and explain any plan change.
    """
    state = _state_from_request(request)
    resources = _resources_from_request(request)
    now = request.now or datetime.now(timezone.utc)

    ranked = rank_intentions(state, now=now)
    # form_intention is the top of the same ranking; kept for API clarity.
    top_intention = form_intention(state, now=now) if ranked else None

    intentions = [
        _intention_out(intention, evaluate_constraints(intention, resources, now=now))
        for intention in ranked
    ]
    return MotivationIntendResponse(
        fingerprint=state_fingerprint(state),
        evaluated_at=now,
        top=intentions[0] if intentions else None,
        intentions=intentions,
    )