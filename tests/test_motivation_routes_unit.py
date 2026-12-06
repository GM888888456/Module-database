"""Unit tests for amo_data.motivation_routes — pure logic, no database.

Covers the integration contract for POST /v1/motivation/intend:

1. the route is registered with the right path/method/scope and wired into
   main.py;
2. the request body maps onto the motivation engine's state/resources;
3. the response carries ranked intentions, each with traceable drivers
   (evidence) and a constraint evaluation (decision / plan_change_reason);
4. plan_change_reason serialization propagates from a failing evaluation.

The handler is DB-free (pure computation over the request body), so it is
called directly with a constructed Principal — no TestClient, no asyncpg.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

import pytest

from amo_data.auth import Principal
from amo_data.motivation import evaluate_constraints, state_fingerprint
from amo_data.motivation_routes import (
    MotivationIntendRequest,
    _evaluation_out,
    _resources_from_request,
    _state_from_request,
    motivation_intend,
    router,
)

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 6, 5, 33, tzinfo=timezone.utc)
PRINCIPAL = Principal(
    id=UUID(int=1),
    code="test",
    principal_type="SERVICE",
    scopes=frozenset({"data:read"}),
)


RICH_BODY = dict(
    mood={"sadness": 70},
    energy=20,
    money=20,
    weather="rain",
    interests=[
        {"domain": "READING", "item": "与墨辞烟一起读书", "intensity": 80},
    ],
    past=[
        {"id": "e1", "place": "图书馆", "valence": 0.8, "importance": 0.9, "recency_days": 2},
    ],
    time_of_day="night",
    fallbacks=[
        {"kind": "EAT", "label": "想吃点东西", "score": 0.3, "attrs": {"cost": 15}},
    ],
    now=NOW,
)


# ---------------------------------------------------------------------------
# registration
# ---------------------------------------------------------------------------


def test_intend_route_is_registered_post_and_read_scoped():
    paths = {route.path: route for route in router.routes}
    assert "/v1/motivation/intend" in paths
    route = paths["/v1/motivation/intend"]
    assert "POST" in route.methods

    scopes: set[str] = set()

    def collect(dependant) -> None:
        for dep in dependant.dependencies:
            call = dep.call
            if hasattr(call, "__closure__") and call.__closure__:
                for cell in call.__closure__:
                    value = cell.cell_contents
                    if isinstance(value, str):
                        scopes.add(value)
            collect(dep)

    collect(route.dependant)
    assert "data:read" in scopes


def test_main_py_wires_the_motivation_router():
    source = (ROOT / "src/amo_data/main.py").read_text(encoding="utf-8")
    assert "from amo_data.motivation_routes import router as motivation_router" in source
    assert "app.include_router(motivation_router)" in source
    assert '"name": "motivation"' in source


# ---------------------------------------------------------------------------
# request → state / resources mapping
# ---------------------------------------------------------------------------


def test_state_mapping_covers_all_body_dimensions():
    request = MotivationIntendRequest(**RICH_BODY)
    state = _state_from_request(request)
    assert state["feel"] == {"sadness": 70}
    assert state["energy"] == 20
    assert state["environment"] == {"weather": "rain", "time_of_day": "night"}
    assert state["interests"] == RICH_BODY["interests"]
    assert state["past_experiences"] == RICH_BODY["past"]


def test_state_mapping_omits_absent_dimensions():
    state = _state_from_request(MotivationIntendRequest())
    assert state == {}


def test_resources_mapping():
    request = MotivationIntendRequest(**RICH_BODY)
    resources = _resources_from_request(request)
    assert resources["money"] == 20
    assert resources["fallbacks"] == RICH_BODY["fallbacks"]
    assert _resources_from_request(MotivationIntendRequest()) == {}


# ---------------------------------------------------------------------------
# end-to-end handler (DB-free)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_intend_returns_ranked_intentions_with_evidence_and_evaluation():
    request = MotivationIntendRequest(**RICH_BODY)
    response = await motivation_intend(request, PRINCIPAL)

    assert response.intentions, "a rich state must yield at least one intention"
    assert response.top is not None
    assert response.fingerprint == state_fingerprint(_state_from_request(request))
    assert response.evaluated_at == NOW

    # every intention carries traceable drivers + an evaluation
    for intention in response.intentions:
        assert intention.drivers, "each intention must expose its drivers"
        for driver in intention.drivers:
            assert driver.evidence, "each driver must carry evidence"
            assert "state_key" in driver.evidence or "rule" in driver.evidence
        assert intention.evaluation is not None
        assert intention.evaluation.decision in {"EXECUTE", "REVISE", "DROP"}

    # all six motivation sources are represented across the ranked pool
    sources = {d.source for i in response.intentions for d in i.drivers}
    assert sources == {"INTEREST", "NEED", "EMOTION", "ENERGY", "ENVIRONMENT", "EXPERIENCE"}


@pytest.mark.asyncio
async def test_intend_is_deterministic_for_same_body():
    first = await motivation_intend(MotivationIntendRequest(**RICH_BODY), PRINCIPAL)
    second = await motivation_intend(MotivationIntendRequest(**RICH_BODY), PRINCIPAL)
    assert [i.intention_id for i in first.intentions] == [i.intention_id for i in second.intentions]
    assert first.fingerprint == second.fingerprint


# ---------------------------------------------------------------------------
# plan_change_reason serialization
# ---------------------------------------------------------------------------


def test_evaluation_out_serializes_plan_change_reason():
    from amo_data.motivation import Driver, Intention

    intention = Intention(
        intention_id="intent-x",
        kind="GO_OUT",
        label="想出门走走",
        score=0.6,
        drivers=(Driver("ENVIRONMENT", "test", 0.6, {"state_key": "test"}),),
        attrs={"cost": 50, "open": True},
    )
    evaluation = evaluate_constraints(intention, {"money": 20}, now=NOW)
    assert evaluation.decision in {"REVISE", "DROP"}

    out = _evaluation_out(evaluation)
    assert out.plan_change_reason
    assert "资金不足" in out.plan_change_reason
    assert out.decision == evaluation.decision
    assert out.change_type == evaluation.change_type
    # checks carry the numbers for traceability
    assert any(check.kind == "MONEY" and not check.passed for check in out.checks)


def test_evaluation_out_execute_has_no_reason():
    from amo_data.motivation import Driver, Intention

    intention = Intention(
        intention_id="intent-y",
        kind="EAT",
        label="想吃点东西",
        score=0.5,
        drivers=(Driver("NEED", "test", 0.5, {"state_key": "needs.hunger"}),),
        attrs={"cost": 10},
    )
    evaluation = evaluate_constraints(intention, {"money": 50}, now=NOW)
    out = _evaluation_out(evaluation)
    assert out.decision == "EXECUTE"
    assert out.plan_change_reason is None
    assert out.revised is None


# ---------------------------------------------------------------------------
# 未竟意愿承接（昨天→今天）经路由贯通
# ---------------------------------------------------------------------------


def test_state_mapping_includes_yesterday_unresolved():
    request = MotivationIntendRequest(
        yesterday_unresolved=[{"label": "去公园散步", "reason": "赶不回来", "kind": "overflow"}]
    )
    state = _state_from_request(request)
    assert state["yesterday_unresolved"] == [
        {"label": "去公园散步", "reason": "赶不回来", "kind": "overflow"}
    ]
    # 缺省时不注入
    assert "yesterday_unresolved" not in _state_from_request(MotivationIntendRequest())


@pytest.mark.asyncio
async def test_intend_continuity_boosts_unresolved_intention():
    # 昨日未竟「去公园散步」→ 路由排序意愿里出现带 continuity 驱动的 GO_OUT
    request = MotivationIntendRequest(
        mood={"joy": 50},  # joy=50 不触发出门意愿
        yesterday_unresolved=[{"label": "去公园散步", "kind": "overflow"}],
        now=NOW,
    )
    response = await motivation_intend(request, PRINCIPAL)
    go_out = next((i for i in response.intentions if i.kind == "GO_OUT"), None)
    assert go_out is not None
    rules = [d.evidence.get("rule") for d in go_out.drivers]
    assert "continuity_carry_forward" in rules
    state_keys = [d.evidence.get("state_key") for d in go_out.drivers]
    assert "yesterday_unresolved[0]" in state_keys