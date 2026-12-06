"""Unit tests for amo_data.motivation — pure logic, no database, no randomness.

Covers the v4.0 mandates:

1. motivation synthesis: interests + needs + emotions + energy + environment +
   past experiences → intention, with every driver traceable to its evidence;
2. constraint evaluation: money / distance / opening / time → EXECUTE, or
   REVISE with a human-readable ``plan_change_reason``, or DROP with reason;
3. life-detail persistence: important / recurring / decision-influencing →
   PERSIST, ordinary → EPHEMERAL;
4. intention ≠ action, plan ≠ occurrence: FORMED → PLANNED → ACTED/ABANDONED,
   and a DROP produces no plan.

Determinism is asserted explicitly (same input → same ids/drivers), which is
the anti-fabrication guarantee: nothing is randomly generated.
"""

from datetime import datetime, timezone

import pytest

from amo_data.motivation import (
    CHANGE_TYPES,
    CONSTRAINT_KINDS,
    DECISIONS,
    DRIVER_SOURCES,
    INTENTION_STAGES,
    OUTCOME_STAGES,
    PERSISTENCE_LEVELS,
    ConstraintCheck,
    ConstraintEvaluation,
    Driver,
    Intention,
    MicroExperience,
    Outcome,
    PersistDecision,
    Plan,
    _continuity_kind,
    evaluate_constraints,
    form_intention,
    micro_experience,
    micro_experience_from_outcome,
    plan_intention,
    rank_intentions,
    record_outcome,
    should_persist,
    state_fingerprint,
)

NOW = datetime(2026, 12, 6, 3, 50, tzinfo=timezone.utc)
OPEN_AT = datetime(2026, 12, 6, 9, 0, tzinfo=timezone.utc)


def _make_intention(kind="GO_OUT", label="想出门走走", *, attrs=None, score=0.5) -> Intention:
    return Intention(
        intention_id=f"intent-{kind}-{label}",
        kind=kind,
        label=label,
        score=score,
        drivers=(Driver("ENVIRONMENT", "test", 0.5, {"state_key": "test"}),),
        attrs=dict(attrs or {}),
        stage="FORMED",
    )


# ---------------------------------------------------------------------------
# 1. motivation synthesis
# ---------------------------------------------------------------------------


RICH_STATE = {
    "interests": [
        {
            "domain": "READING",
            "item": "与墨辞烟一起读书",
            "intensity": 80,
            "verification": "USER_CONFIRMED",
        },
    ],
    "needs": {"hunger": 90},
    "feel": {"sadness": 70},
    "energy": 20,
    "environment": {"time_of_day": "night"},
    "past_experiences": [
        {"id": "exp-1", "place": "图书馆", "valence": 0.8, "importance": 0.9, "recency_days": 2},
    ],
}


def test_form_intention_combines_all_sources_with_traceable_evidence():
    ranked = rank_intentions(RICH_STATE, now=NOW)
    assert ranked, "a state with drivers must yield at least one intention"
    top = form_intention(RICH_STATE, now=NOW)

    # score is a bounded willingness, not an arbitrary number
    assert 0.0 <= top.score <= 1.0
    assert top.stage == "FORMED"

    # every driver carries evidence pointing back at the state
    for driver in top.drivers:
        assert driver.source in DRIVER_SOURCES
        assert isinstance(driver.evidence, dict)
        assert "state_key" in driver.evidence or "rule" in driver.evidence

    # across the whole ranked pool all six sources are represented
    pool_sources = {d.source for i in ranked for d in i.drivers}
    assert pool_sources == set(DRIVER_SOURCES)

    # the interest driver traces back to the canon item
    interest_drivers = [d for i in ranked for d in i.drivers if d.source == "INTEREST"]
    assert interest_drivers
    assert interest_drivers[0].evidence["item"] == "与墨辞烟一起读书"
    assert interest_drivers[0].evidence["state_key"] == "interests[0]"


def test_form_intention_is_deterministic_and_not_random():
    first = form_intention(RICH_STATE, now=NOW)
    second = form_intention(RICH_STATE, now=NOW)
    assert first.intention_id == second.intention_id
    assert first.drivers == second.drivers
    assert first.label == second.label
    # ranked order is stable too
    assert [i.intention_id for i in rank_intentions(RICH_STATE)] == [
        i.intention_id for i in rank_intentions(RICH_STATE)
    ]


def test_different_state_yields_different_intention():
    a = form_intention({"needs": {"hunger": 95}}, now=NOW)
    b = form_intention({"environment": {"time_of_day": "night"}}, now=NOW)
    assert a.kind != b.kind
    assert a.intention_id != b.intention_id


def test_empty_state_is_idle_and_still_traceable():
    ranked = rank_intentions({}, now=NOW)
    assert len(ranked) == 1
    idle = ranked[0]
    assert idle.kind == "IDLE"
    assert idle.score == 0.0
    assert idle.drivers[0].evidence["rule"] == "fallback_no_drivers"


def test_bad_weather_suppresses_go_out_without_deleting_the_idea():
    state = {"feel": {"joy": 90}, "environment": {"weather": "rain"}}
    ranked = rank_intentions(state, now=NOW)
    go_out = next(i for i in ranked if i.kind == "GO_OUT")
    # the idea exists (she still thought about it) but its score is reduced
    suppressors = [d for d in go_out.drivers if d.weight < 0]
    assert suppressors
    assert suppressors[0].evidence["rule"] == "bad_weather_suppress_go_out"


def test_state_fingerprint_changes_with_state():
    assert state_fingerprint({"a": 1}) != state_fingerprint({"a": 2})
    assert state_fingerprint({"a": 1}) == state_fingerprint({"a": 1})


# ---------------------------------------------------------------------------
# 2. constraint evaluation → execute / revise-with-reason / drop
# ---------------------------------------------------------------------------


def test_all_constraints_pass_executes_without_reason():
    intention = _make_intention(
        attrs={"cost": 20, "distance_km": 2, "open": True, "duration_min": 30}
    )
    result = evaluate_constraints(
        intention,
        {"money": 50, "max_distance_km": 10, "time_budget_min": 60},
        now=NOW,
    )
    assert result.decision == "EXECUTE"
    assert result.decision in DECISIONS
    assert result.plan_change_reason is None
    assert result.revised is None
    assert all(c.passed for c in result.checks)


def test_no_constraint_data_never_fabricates_a_failure():
    result = evaluate_constraints(_make_intention(attrs={}), {"money": 50}, now=NOW)
    assert result.decision == "EXECUTE"
    assert result.checks == ()


def test_money_insufficient_revises_to_cheaper_alternative_with_reason():
    intention = _make_intention(attrs={"cost": 50, "open": True})
    fallback = _make_intention("EAT", "想吃点东西", attrs={"cost": 15, "open": True}, score=0.3)
    result = evaluate_constraints(intention, {"money": 20, "fallbacks": [fallback]}, now=NOW)
    assert result.decision == "REVISE"
    assert result.change_type == "SUBSTITUTE"
    assert result.change_type in CHANGE_TYPES
    assert "资金不足" in result.plan_change_reason
    assert "50" in result.plan_change_reason and "20" in result.plan_change_reason
    assert result.revised is not None
    assert result.revised.attrs["cost"] <= 20


def test_money_insufficient_no_fallback_drops_with_reason():
    intention = _make_intention(attrs={"cost": 50})
    result = evaluate_constraints(intention, {"money": 20}, now=NOW)
    assert result.decision == "DROP"
    assert result.change_type == "DROP"
    assert "资金不足" in result.plan_change_reason
    assert result.revised is None


def test_venue_closed_shifts_to_next_opening_with_reason():
    intention = _make_intention(attrs={"open": False, "venue": "咖啡馆", "opens_at": OPEN_AT})
    result = evaluate_constraints(intention, {}, now=NOW)
    assert result.decision == "REVISE"
    assert result.change_type == "SHIFT_TIME"
    assert "店已关门" in result.plan_change_reason
    assert "咖啡馆" in result.plan_change_reason
    assert result.revised is not None
    assert result.revised.attrs["deferred_until"] == OPEN_AT.isoformat()


def test_venue_closed_no_alternative_drops():
    intention = _make_intention(attrs={"open": False, "venue": "书店"})
    result = evaluate_constraints(intention, {}, now=NOW)
    assert result.decision == "DROP"
    assert "店已关门" in result.plan_change_reason


def test_distance_too_far_revises_to_closer_place_with_reason():
    intention = _make_intention(attrs={"distance_km": 30})
    closer = _make_intention("VISIT", "想去公园", attrs={"distance_km": 3}, score=0.4)
    result = evaluate_constraints(
        intention, {"max_distance_km": 10, "fallbacks": [closer]}, now=NOW
    )
    assert result.decision == "REVISE"
    assert result.change_type == "SUBSTITUTE"
    assert "距离太远" in result.plan_change_reason
    assert result.revised.attrs["distance_km"] == 3


def test_distance_too_far_no_closer_fallback_drops():
    intention = _make_intention(attrs={"distance_km": 30})
    result = evaluate_constraints(intention, {"max_distance_km": 10}, now=NOW)
    assert result.decision == "DROP"
    assert "距离太远" in result.plan_change_reason


def test_time_budget_insufficient_drops_with_reason():
    intention = _make_intention(attrs={"duration_min": 120})
    result = evaluate_constraints(intention, {"time_budget_min": 30}, now=NOW)
    assert result.decision == "DROP"
    assert "时间不够" in result.plan_change_reason
    assert "120" in result.plan_change_reason and "30" in result.plan_change_reason


def test_time_budget_insufficient_reduces_scope_with_shorter_fallback():
    intention = _make_intention(attrs={"duration_min": 120})
    shorter = _make_intention("DRINK", "想喝点东西", attrs={"duration_min": 20}, score=0.3)
    result = evaluate_constraints(
        intention, {"time_budget_min": 30, "fallbacks": [shorter]}, now=NOW
    )
    assert result.decision == "REVISE"
    assert result.change_type == "REDUCE_SCOPE"
    assert "时间不够" in result.plan_change_reason


def test_checks_carry_numbers_for_traceability():
    intention = _make_intention(attrs={"cost": 50})
    result = evaluate_constraints(intention, {"money": 20}, now=NOW)
    money_check = next(c for c in result.checks if c.kind == "MONEY")
    assert isinstance(money_check, ConstraintCheck)
    assert money_check.detail == {"need": 50.0, "have": 20.0, "short": 30.0}


def test_fallbacks_accept_plain_dicts():
    intention = _make_intention(attrs={"cost": 50})
    fallback = {"kind": "EAT", "label": "想吃点东西", "score": 0.3, "attrs": {"cost": 15}}
    result = evaluate_constraints(intention, {"money": 20, "fallbacks": [fallback]}, now=NOW)
    assert result.decision == "REVISE"
    assert result.revised is not None
    assert result.revised.label == "想吃点东西"


# ---------------------------------------------------------------------------
# 3. life details: persistence decision
# ---------------------------------------------------------------------------


def test_should_persist_important_by_salience():
    decision = should_persist(salience=0.8)
    assert decision.persist is True
    assert "IMPORTANT" in decision.rules
    assert isinstance(decision, PersistDecision)


def test_should_persist_important_by_extreme_valence():
    decision = should_persist(valence=-0.9)
    assert decision.persist is True
    assert "IMPORTANT" in decision.rules


def test_should_persist_recurring_by_count_or_seen_before():
    assert "RECURRING" in should_persist(repetition_count=3).rules
    assert "RECURRING" in should_persist(seen_before=True).rules
    assert should_persist(repetition_count=1).persist is False


def test_should_persist_decision_influence():
    decision = should_persist(affects_decision=True)
    assert decision.persist is True
    assert "DECISION_INFLUENCE" in decision.rules


def test_ordinary_experience_is_ephemeral():
    decision = should_persist(salience=0.1, valence=0.0, repetition_count=0)
    assert decision.persist is False
    assert decision.rules == ()
    assert "普通日常" in decision.reason


def test_custom_thresholds_override_defaults():
    assert should_persist(salience=0.3, thresholds={"salience": 0.2}).persist is True
    assert should_persist(salience=0.3, thresholds={"salience": 0.5}).persist is False


def test_micro_experience_is_deterministic_and_flagged():
    kwargs = dict(
        kind="wake_lingering",
        description="起床想赖一会儿",
        ts=NOW,
        valence=0.2,
        salience=0.1,
        now=NOW,
    )
    first = micro_experience(**kwargs)
    second = micro_experience(**kwargs)
    assert first.record_id == second.record_id
    assert first.persistence == "EPHEMERAL"
    assert isinstance(first, MicroExperience)

    persisted = micro_experience(
        kind="saw_new_shop", description="路上看到新店", affects_decision=True, now=NOW
    )
    assert persisted.persistence == "PERSIST"
    assert "DECISION_INFLUENCE" in persisted.persist_rules


def test_micro_experience_links_are_preserved():
    record = micro_experience(
        kind="changed_route",
        description="本想去A临时改去B",
        links={"intention_id": "intent-x", "plan_id": "plan-y"},
        now=NOW,
    )
    assert record.links == {"intention_id": "intent-x", "plan_id": "plan-y"}


# ---------------------------------------------------------------------------
# 4. intention ≠ action, plan ≠ occurrence
# ---------------------------------------------------------------------------


def test_lifecycle_formed_planned_acted():
    intention = form_intention(RICH_STATE, now=NOW)
    assert intention.stage == "FORMED"
    assert intention.stage in INTENTION_STAGES

    evaluation = evaluate_constraints(intention, {"money": 100}, now=NOW)
    assert evaluation.decision == "EXECUTE"

    plan = plan_intention(intention, evaluation, now=NOW, scheduled_for=OPEN_AT)
    assert plan is not None
    assert plan.stage == "PLANNED"
    assert plan.plan_change_reason is None

    outcome = record_outcome(plan, "ACTED", now=NOW, note="按计划做了")
    assert outcome.stage == "ACTED"
    assert outcome.stage in OUTCOME_STAGES
    assert isinstance(outcome, Outcome)


def test_drop_produces_no_plan():
    intention = _make_intention(attrs={"cost": 50})
    evaluation = evaluate_constraints(intention, {"money": 20}, now=NOW)
    assert evaluation.decision == "DROP"
    assert plan_intention(intention, evaluation, now=NOW) is None


def test_acted_outcome_persists_as_decision_influencing():
    intention = _make_intention("EAT", "想吃点东西")
    evaluation = evaluate_constraints(intention, {"money": 100}, now=NOW)
    plan = plan_intention(intention, evaluation, now=NOW)
    outcome = record_outcome(plan, "ACTED", now=NOW)
    record = micro_experience_from_outcome(intention, outcome, plan=plan, now=NOW)
    assert record.affects_decision is True
    assert record.persistence == "PERSIST"
    assert record.links["plan_id"] == plan.plan_id
    assert record.links["intention_id"] == intention.intention_id


def test_abandoned_with_constraint_reason_persists_without_reason_is_ephemeral():
    intention = _make_intention(attrs={"cost": 50})
    evaluation = evaluate_constraints(intention, {"money": 20}, now=NOW)
    # DROP → no plan at all; the reason still lives on the evaluation
    assert plan_intention(intention, evaluation, now=NOW) is None

    # an abandoned plan that carried a constraint reason is decision-relevant
    revised_plan = Plan(
        plan_id="plan-rev",
        intention_id=intention.intention_id,
        decision="REVISE",
        change_type="SUBSTITUTE",
        plan_change_reason=evaluation.plan_change_reason,
    )
    abandoned = record_outcome(revised_plan, "ABANDONED", now=NOW)
    record = micro_experience_from_outcome(intention, abandoned, plan=revised_plan, now=NOW)
    assert record.affects_decision is True
    assert record.persistence == "PERSIST"

    # an abandoned plan with no reason stays ephemeral
    plain_plan = Plan(plan_id="plan-plain", intention_id=intention.intention_id, decision="EXECUTE")
    plain_outcome = record_outcome(plain_plan, "ABANDONED", now=NOW)
    plain_record = micro_experience_from_outcome(intention, plain_outcome, plan=plain_plan, now=NOW)
    assert plain_record.affects_decision is False
    assert plain_record.persistence == "EPHEMERAL"


def test_record_outcome_rejects_unknown_stage():
    plan = Plan(plan_id="plan-x", intention_id="intent-x")
    with pytest.raises(ValueError):
        record_outcome(plan, "MAYBE", now=NOW)


def test_persistence_levels_are_closed_vocabulary():
    assert set(PERSISTENCE_LEVELS) == {"PERSIST", "EPHEMERAL"}
    assert set(CONSTRAINT_KINDS) == {"MONEY", "DISTANCE", "OPEN", "TIME"}


# ---------------------------------------------------------------------------
# 未竟意愿承接（昨天→今天连续性，v4.0 生活节奏）
# ---------------------------------------------------------------------------


def test_continuity_kind_maps_label_to_engine_kind():
    assert _continuity_kind("去公园散步") == "GO_OUT"
    assert _continuity_kind("在家休息") == "REST"
    assert _continuity_kind("吃顿饭") == "EAT"
    assert _continuity_kind("找朋友聊天") == "TALK"
    assert _continuity_kind("逛商场") == "VISIT"
    # 显式 origin_kind 优先（引擎认识的 kind 直接沿用）
    assert _continuity_kind("随便什么", "GO_OUT") == "GO_OUT"
    assert _continuity_kind("", "REST") == "REST"
    # 无标签无 kind → 不承接
    assert _continuity_kind("") is None


def test_yesterday_unresolved_adds_traceable_continuity_driver():
    base = {"feel": {"joy": 50}}  # 无强驱动：joy=50 不触发 GO_OUT
    with_unresolved = {
        "feel": {"joy": 50},
        "yesterday_unresolved": [
            {"label": "去公园散步", "reason": "这趟赶不回来", "kind": "overflow"}
        ],
    }
    # 基线没有 GO_OUT
    assert all(i.kind != "GO_OUT" for i in rank_intentions(base))
    ranked = rank_intentions(with_unresolved)
    go_out = next((i for i in ranked if i.kind == "GO_OUT"), None)
    assert go_out is not None, "未竟的「去公园散步」应在今天承接出 GO_OUT 意愿"
    continuity = [
        d for d in go_out.drivers
        if d.evidence.get("rule") == "continuity_carry_forward"
    ]
    assert continuity, "承接意愿必须带 continuity 驱动（可追溯）"
    driver = continuity[0]
    assert driver.source == "EXPERIENCE"
    assert driver.evidence["state_key"] == "yesterday_unresolved[0]"
    assert driver.evidence["label"] == "去公园散步"
    assert driver.weight == 0.25  # 温和承接，不压过更强驱动


def test_continuity_does_not_outrank_stronger_need():
    # 饿（强需求）+ 昨日未竟散步 → EAT 仍排在 GO_OUT 承接之前
    state = {
        "needs": {"hunger": 95},
        "yesterday_unresolved": [{"label": "去公园散步", "kind": "overflow"}],
    }
    ranked = rank_intentions(state)
    kinds = [i.kind for i in ranked]
    assert "EAT" in kinds and "GO_OUT" in kinds
    assert kinds.index("EAT") < kinds.index("GO_OUT")


def test_continuity_accepts_unresolved_alias_and_skips_bad_items():
    state = {"unresolved": [{"label": "吃顿饭"}]}  # alias 也认
    ranked = rank_intentions(state)
    assert any(i.kind == "EAT" for i in ranked)
    # 非 dict 项被跳过，不报错
    ranked2 = rank_intentions({"yesterday_unresolved": [None, 1, {"label": "休息"}]})
    assert any(i.kind == "REST" for i in ranked2)