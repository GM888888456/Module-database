"""Intrinsic motivation engine and micro-experience model (Amo v4.0 §4/§5/§6).

Pure logic, DB-free, stdlib only — mirrors the pure-helper style of
``memory_lifecycle.py`` so it can be unit-tested without a database.

v4.0 requirements implemented here:

- §4 intrinsic motivation: ``form_intention(state)`` combines interests, needs,
  emotions, energy, environment and past experiences into the current
  willingness (``Intention``). Every contributing factor is a ``Driver``
  carrying ``evidence`` that points back at the exact state key / experience
  record that produced it, so nothing is randomly fabricated (the consistency
  requirement: motivation must be traceable to state/experience).
- §4 constraint evaluation: ``evaluate_constraints(intention, resources)``
  checks money / distance / opening hours / time budget and either approves
  execution or produces a revised plan plus a human-readable
  ``plan_change_reason`` ("资金不足：…", "店已关门：…", "距离太远：…").
  She may hold several ideas (``rank_intentions``) but not every idea is
  executed: a DROP produces no plan, only a reason.
- §5 life details: ``micro_experience(...)`` records small ordinary daily
  events (woke up wanting to linger, wanted a drink, forgot something, saw a
  new shop, changed route, weather turned bad, went home to rest, a small
  thing triggered a memory); ``should_persist(...)`` decides whether an
  experience is important / recurring / decision-influencing (→ PERSIST) or
  ordinary (→ EPHEMERAL). Not every experience becomes a permanent memory.
- §6 intention ≠ action, plan ≠ occurrence: stages
  FORMED (意愿) → PLANNED (计划) → ACTED / ABANDONED / FAILED (发生/未发生).
  ``plan_intention`` only creates a Plan when constraints pass or revise;
  ``record_outcome`` records what actually happened.

Determinism: no ``random`` anywhere. Candidate ordering, ids and revisions are
pure functions of the input state/resources, so identical inputs yield
identical outputs (unit-tested) and every decision is traceable to evidence.

Interface with the live plugin (Agent10 owns schedule/wander/human_state;
this module is data-model/engine only and must not be edited there):

- Plugin side assembles ``state``:
  * ``human_state.feel_snapshot()`` FEEL_DIMS → ``state["feel"]``
    (keys: joy/anger/sadness/fear/love/disgust/surprise/desire_*/hunger/energy);
  * ``human_state.physiology_info()`` energy/fatigue/hunger_drive →
    ``state["needs"]`` (hunger/energy/fatigue/thirst, 0-100);
  * canon interests (``seed/life_history/shen_xinmo_interests.json``) →
    ``state["interests"]`` (domain/item/intensity/verification);
  * schedule/weather/venue data → ``state["environment"]`` and per-intention
    ``attrs`` (cost/distance_km/open/opens_at/duration_min);
  * recent lived experiences → ``state["past_experiences"]``
    (id/place/valence/importance/recency_days);
  * unresolved intentions carried from yesterday (``life_timeline``'s
    ``carry_forward_unresolved``) → ``state["yesterday_unresolved"]``
    (list of {label, reason, kind}); the engine adds a mild EXPERIENCE
    "continuity_carry_forward" driver so unfinished wishes resurface today
    (v4.0 生活节奏：昨天→今天一致).
- Plugin side consumes:
  * ``rank_intentions()`` replaces ``wander.pick_destination()``'s random pick
    (motivation-driven, not random);
  * ``evaluate_constraints()`` runs before committing a destination;
    ``plan_change_reason`` is the explanation string used in messages;
  * ``micro_experience()`` + ``should_persist()`` decide what enters the
    diary / memory pipeline (Agent5's ``memory_events`` / ``memory_items``).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

__all__ = [
    "CHANGE_TYPES",
    "CONSTRAINT_KINDS",
    "DECISIONS",
    "DRIVER_SOURCES",
    "INTENTION_STAGES",
    "OUTCOME_STAGES",
    "PERSISTENCE_LEVELS",
    "PERSIST_THRESHOLD_DEFAULTS",
    "ConstraintCheck",
    "ConstraintEvaluation",
    "Driver",
    "Intention",
    "MicroExperience",
    "Outcome",
    "PersistDecision",
    "Plan",
    "evaluate_constraints",
    "form_intention",
    "micro_experience",
    "micro_experience_from_outcome",
    "plan_intention",
    "rank_intentions",
    "record_outcome",
    "should_persist",
    "state_fingerprint",
    "GAPS",
]


# ---------------------------------------------------------------------------
# constants
# ---------------------------------------------------------------------------

DRIVER_SOURCES: tuple[str, ...] = (
    "INTEREST",
    "NEED",
    "EMOTION",
    "ENERGY",
    "ENVIRONMENT",
    "EXPERIENCE",
)

# §6 lifecycle: 意愿(FORMED) → 计划(PLANNED) → 发生(ACTED)/未发生(ABANDONED/FAILED)
INTENTION_STAGES: tuple[str, ...] = ("FORMED", "PLANNED", "ACTED", "ABANDONED", "FAILED")
OUTCOME_STAGES: tuple[str, ...] = ("ACTED", "ABANDONED", "FAILED")

CONSTRAINT_KINDS: tuple[str, ...] = ("MONEY", "DISTANCE", "OPEN", "TIME")
DECISIONS: tuple[str, ...] = ("EXECUTE", "REVISE", "DROP")
CHANGE_TYPES: tuple[str, ...] = ("SUBSTITUTE", "SHIFT_TIME", "REDUCE_SCOPE", "DROP")

PERSISTENCE_LEVELS: tuple[str, ...] = ("PERSIST", "EPHEMERAL")

# §5 persistence thresholds: important / recurring / decision-influencing.
PERSIST_THRESHOLD_DEFAULTS: dict[str, float] = {
    "salience": 0.6,      # 重要：显著度 ≥ 0.6
    "valence": 0.7,       # 或情绪强度 |valence| ≥ 0.7
    "repetition": 2,      # 反复：出现 ≥ 2 次（或 seen_before）
}

# kind → default human-readable label（候选合并时取权重最高者的标签）
KIND_LABELS: dict[str, str] = {
    "EAT": "想吃点东西",
    "DRINK": "想喝点东西",
    "REST": "想休息",
    "GO_OUT": "想出门走走",
    "STAY_HOME": "想待在家里",
    "COMFORT": "想被安慰",
    "COOL_DOWN": "想一个人静静",
    "VISIT": "想出去看看",
    "TALK": "想找人说说话",
    "WANT_COMPANY": "想有人陪着",
    "PURSUE_INTEREST": "想做喜欢的事",
    "RETURN_TO": "想去曾经去过的地方",
    "AVOID": "想避开",
    "VISIT_NEW_SHOP": "想去看看那家新店",
    "IDLE": "没什么特别想做的事",
}

# FEEL_DIMS（与插件 human_state.FEEL_DIMS 对齐）→ (kind, 阈值, 标签)。
# 刻度 0-100，50=平常；≥阈值才算"高于常态"的情绪驱动。
_EMOTION_RULES: tuple[tuple[str, int, str, str], ...] = (
    ("sadness", 60, "COMFORT", "心情低落，想被安慰"),
    ("joy", 70, "GO_OUT", "心情不错，想出门走走"),
    ("anger", 60, "COOL_DOWN", "有点火大，想一个人静静"),
    ("fear", 60, "STAY_HOME", "心里发怵，想待在家里"),
    ("desire_tongue", 60, "EAT", "想吃点东西"),
    ("desire_eye", 60, "VISIT", "想出去看看"),
    ("desire_mind", 60, "TALK", "想找人说说话"),
    ("desire_body", 60, "WANT_COMPANY", "想有人陪着"),
    ("desire_ear", 55, "TALK", "想听人哄哄"),
)

# needs → (key, 阈值, 方向, kind, 标签)。方向 high=≥阈值触发，low=≤阈值触发。
_NEED_RULES: tuple[tuple[str, int, str, str, str], ...] = (
    ("hunger", 60, "high", "EAT", "饿了想吃点东西"),
    ("thirst", 60, "high", "DRINK", "想喝点东西"),
    ("energy", 30, "low", "REST", "精力不足，想休息"),
    ("fatigue", 70, "high", "REST", "太累了，想休息"),
)


# ---------------------------------------------------------------------------
# data models
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Driver:
    """A single traceable contribution to an intention.

    ``evidence`` must point back at the state key / experience record that
    produced it (``state_key``, plus the observed value and the rule that
    fired), so every motivation can be explained without fabrication.
    """

    source: str  # DRIVER_SOURCES
    label: str
    weight: float  # may be negative for suppressors (e.g. bad weather)
    evidence: Mapping[str, Any]


@dataclass(frozen=True)
class Intention:
    """A formed willingness (意愿). Stage stays FORMED until planned/acted."""

    intention_id: str
    kind: str
    label: str
    score: float  # 0..1 overall willingness
    drivers: tuple[Driver, ...]
    attrs: Mapping[str, Any] = field(default_factory=dict)
    # conventional attrs keys: cost, distance_km, open, opens_at, duration_min,
    # venue/name, deferred_until — supplied by the caller (plugin venue data),
    # the engine only evaluates them, never invents them.
    stage: str = "FORMED"
    created_at: datetime | None = None
    provenance: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ConstraintCheck:
    """One constraint verdict; ``detail`` carries the numbers for traceability."""

    kind: str  # CONSTRAINT_KINDS
    passed: bool
    detail: Mapping[str, Any]
    reason: str | None = None


@dataclass(frozen=True)
class ConstraintEvaluation:
    """Outcome of evaluating an intention against resources.

    ``decision`` EXECUTE → the intention may be planned; REVISE → a revised
    intention plus ``plan_change_reason`` explains the change; DROP → no plan,
    only the reason (想法可以有，但不是每个都执行).
    """

    intention_id: str
    decision: str  # DECISIONS
    checks: tuple[ConstraintCheck, ...]
    revised: Intention | None = None
    change_type: str | None = None  # CHANGE_TYPES
    plan_change_reason: str | None = None
    evaluated_at: datetime | None = None


@dataclass(frozen=True)
class Plan:
    """A planned action (计划). Exists only when constraints passed/revised."""

    plan_id: str
    intention_id: str
    stage: str = "PLANNED"
    decision: str = "EXECUTE"
    change_type: str | None = None
    plan_change_reason: str | None = None
    target: Intention | None = None
    scheduled_for: datetime | None = None


@dataclass(frozen=True)
class Outcome:
    """What actually happened (发生/未发生). Plan ≠ occurrence."""

    outcome_id: str
    plan_id: str
    stage: str  # OUTCOME_STAGES
    detail: Mapping[str, Any] = field(default_factory=dict)
    at: datetime | None = None


@dataclass(frozen=True)
class PersistDecision:
    """``should_persist`` result: which rules fired and why."""

    persist: bool
    rules: tuple[str, ...]  # IMPORTANT / RECURRING / DECISION_INFLUENCE
    reason: str | None


@dataclass(frozen=True)
class MicroExperience:
    """A small ordinary daily experience (生活细节).

    ``persistence`` is decided by ``should_persist``; ordinary experiences stay
    EPHEMERAL (not permanently remembered), only important / recurring /
    decision-influencing ones are PERSISTed.
    """

    record_id: str
    kind: str
    description: str
    ts: datetime | None
    valence: float  # -1..1
    salience: float  # 0..1 importance
    repetition_count: int
    seen_before: bool
    affects_decision: bool
    links: Mapping[str, Any]  # e.g. intention_id / plan_id / experience_id
    tags: tuple[str, ...]
    persistence: str  # PERSISTENCE_LEVELS
    persist_rules: tuple[str, ...]
    persist_reason: str | None
    created_at: datetime | None


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _stable_id(prefix: str, *parts: Any) -> str:
    """Deterministic id from the contributing factors (no wall clock, no rng)."""
    payload = json.dumps((prefix, *parts), ensure_ascii=False, sort_keys=True, default=str)
    return f"{prefix}-{hashlib.sha1(payload.encode('utf-8')).hexdigest()[:12]}"


def state_fingerprint(state: Mapping[str, Any]) -> str:
    """Stable fingerprint of a state mapping, for provenance/traceability."""
    payload = json.dumps(state, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:16]


def _num(value: Any, default: float | None = None) -> float | None:
    if value is None:
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _clamp(value: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, value))


def _iso(value: Any) -> str:
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def _as_list(value: Any) -> list[Any]:
    if isinstance(value, (list, tuple)):
        return list(value)
    return []


def _normalized_needs(state: Mapping[str, Any]) -> dict[str, Any]:
    """Merge needs from state["needs"], state["feel"] and top-level energy.

    Precedence: top-level ``state["energy"]`` > ``state["needs"][k]`` >
    ``state["feel"][k]`` (the plugin's FEEL_DIMS include hunger/energy).
    """
    raw_needs = state.get("needs")
    needs: dict[str, Any] = dict(raw_needs) if isinstance(raw_needs, Mapping) else {}
    feel = _normalized_feel(state)
    for dim in ("hunger", "energy"):
        if dim not in needs and dim in feel:
            needs[dim] = feel[dim]
    top_energy = _num(state.get("energy"))
    if top_energy is not None:
        needs["energy"] = top_energy
    return needs


def _normalized_feel(state: Mapping[str, Any]) -> dict[str, Any]:
    for key in ("feel", "emotion", "emotions"):
        value = state.get(key)
        if isinstance(value, Mapping):
            return dict(value)
    return {}


def _interest_weight(item: Mapping[str, Any]) -> float:
    for key in ("intensity", "weight", "strength"):
        value = _num(item.get(key))
        if value is None:
            continue
        if 0 < value <= 1:
            return value
        if 1 < value <= 100:
            return value / 100.0
    return 0.5


def _interest_weight_rule(item: Mapping[str, Any]) -> str:
    for key in ("intensity", "weight", "strength"):
        if _num(item.get(key)) is not None:
            return f"explicit:{key}"
    return "default:0.5"


def _coerce_intention(value: Any) -> Intention | None:
    """Accept Intention objects or plain dicts (plugin-side fallbacks)."""
    if isinstance(value, Intention):
        return value
    if isinstance(value, Mapping):
        attrs = value.get("attrs")
        drivers = tuple(value.get("drivers") or ())
        return Intention(
            intention_id=str(
                value.get("intention_id")
                or _stable_id("intent", value.get("kind"), value.get("label"))
            ),
            kind=str(value.get("kind") or "UNKNOWN"),
            label=str(value.get("label") or ""),
            score=_clamp(_num(value.get("score"), 0.0)),
            drivers=drivers,  # type: ignore[arg-type]
            attrs=dict(attrs) if isinstance(attrs, Mapping) else {},
            stage="FORMED",
        )
    return None


def _best_fallback(candidates: list[Intention], key: Any) -> Intention | None:
    if not candidates:
        return None
    return min(candidates, key=key)


def _defer(intention: Intention, when: Any, now: datetime) -> Intention:
    """Same intention pushed to the next opening time (SHIFT_TIME revision)."""
    attrs = dict(intention.attrs)
    attrs["deferred_until"] = _iso(when)
    return Intention(
        intention_id=_stable_id("intent", "defer", intention.intention_id, _iso(when)),
        kind=intention.kind,
        label=intention.label,
        score=intention.score,
        drivers=intention.drivers,
        attrs=attrs,
        stage="FORMED",
        created_at=now,
        provenance=dict(intention.provenance),
    )


# ---------------------------------------------------------------------------
# §4 motivation engine
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _Candidate:
    kind: str
    label: str
    weight: float
    driver: Driver


def _candidate_pool(state: Mapping[str, Any]) -> list[_Candidate]:
    """Derive candidate intentions from state; every one is traceable.

    No randomness: the pool is a pure function of the state mapping.
    """
    cands: list[_Candidate] = []

    # --- interests (canon: shen_xinmo_interests.json) ---
    for i, item in enumerate(_as_list(state.get("interests"))):
        if not isinstance(item, Mapping):
            continue
        name = str(item.get("item") or item.get("domain") or "").strip()
        if not name:
            continue
        weight = _interest_weight(item)
        cands.append(
            _Candidate(
                kind="PURSUE_INTEREST",
                label=f"想做「{name}」",
                weight=weight,
                driver=Driver(
                    "INTEREST",
                    f"兴趣：{name}",
                    weight,
                    {
                        "state_key": f"interests[{i}]",
                        "item": name,
                        "domain": item.get("domain"),
                        "verification": item.get("verification"),
                        "weight_rule": _interest_weight_rule(item),
                    },
                ),
            )
        )

    # --- needs ---
    needs = _normalized_needs(state)
    for key, threshold, direction, kind, label in _NEED_RULES:
        value = _num(needs.get(key))
        if value is None:
            continue
        if direction == "high":
            hit = value >= threshold
            span = max(1.0, 100.0 - threshold)
            base = (value - threshold) / span
        else:
            hit = value <= threshold
            span = max(1.0, threshold)
            base = (threshold - value) / span
        if not hit:
            continue
        weight = _clamp(0.2 + 0.6 * _clamp(base))
        cands.append(
            _Candidate(
                kind,
                label,
                weight,
                Driver(
                    "NEED",
                    f"需求：{label}",
                    weight,
                    {
                        "state_key": f"needs.{key}",
                        "value": value,
                        "threshold": threshold,
                        "direction": direction,
                    },
                ),
            )
        )

    # --- emotions (FEEL_DIMS scale 0-100, 50 = normal) ---
    feel = _normalized_feel(state)
    for dim, threshold, kind, label in _EMOTION_RULES:
        value = _num(feel.get(dim))
        if value is None or value < threshold:
            continue
        span = max(1.0, 100.0 - threshold)
        weight = _clamp(0.3 + 0.5 * _clamp((value - threshold) / span))
        cands.append(
            _Candidate(
                kind,
                label,
                weight,
                Driver(
                    "EMOTION",
                    f"情绪：{label}",
                    weight,
                    {
                        "state_key": f"feel.{dim}",
                        "value": value,
                        "threshold": threshold,
                    },
                ),
            )
        )

    # --- energy (top-level convenience override; also emits an ENERGY driver) ---
    energy = _num(state.get("energy"))
    if energy is not None:
        if energy <= 30:
            cands.append(
                _Candidate(
                    "REST",
                    "精力不足，想休息",
                    0.5,
                    Driver(
                        "ENERGY",
                        "精力：不足",
                        0.5,
                        {"state_key": "energy", "value": energy, "rule": "low_energy_rest"},
                    ),
                )
            )
        elif energy >= 80:
            cands.append(
                _Candidate(
                    "GO_OUT",
                    "精力充沛，想出门走走",
                    0.4,
                    Driver(
                        "ENERGY",
                        "精力：充沛",
                        0.4,
                        {"state_key": "energy", "value": energy, "rule": "high_energy_boost"},
                    ),
                )
            )

    # --- environment ---
    env = state.get("environment")
    env = env if isinstance(env, Mapping) else {}
    tod = str(env.get("time_of_day") or "").strip().lower()
    if tod == "night":
        cands.append(
            _Candidate(
                "REST",
                "夜深了，想休息",
                0.7,
                Driver(
                    "ENVIRONMENT",
                    "环境：夜深",
                    0.7,
                    {"state_key": "environment.time_of_day", "value": "night"},
                ),
            )
        )
    weather = str(env.get("weather") or "").strip().lower()
    if weather in ("rain", "snow", "storm", "thunderstorm"):
        cands.append(
            _Candidate(
                "STAY_HOME",
                "天气不好，想待在家里",
                0.6,
                Driver(
                    "ENVIRONMENT",
                    "环境：天气差",
                    0.6,
                    {"state_key": "environment.weather", "value": weather},
                ),
            )
        )
        cands.append(
            _Candidate(
                "GO_OUT",
                "天气不好，先不出门",
                -0.5,
                Driver(
                    "ENVIRONMENT",
                    "环境：抑制出门",
                    -0.5,
                    {
                        "state_key": "environment.weather",
                        "value": weather,
                        "rule": "bad_weather_suppress_go_out",
                    },
                ),
            )
        )
    obs = env.get("observations")
    obs = obs if isinstance(obs, Mapping) else {}
    if obs.get("saw_new_shop") or obs.get("new_shop_seen"):
        cands.append(
            _Candidate(
                "VISIT_NEW_SHOP",
                "看到一家新店，想去看看",
                0.6,
                Driver(
                    "ENVIRONMENT",
                    "环境：看到新店",
                    0.6,
                    {
                        "state_key": "environment.observations.saw_new_shop",
                        "value": True,
                    },
                ),
            )
        )
    if obs.get("weather_worse") or obs.get("rain_started"):
        cands.append(
            _Candidate(
                "STAY_HOME",
                "天气变差了，想回家",
                0.5,
                Driver(
                    "ENVIRONMENT",
                    "环境：天气变差",
                    0.5,
                    {
                        "state_key": "environment.observations.weather_worse",
                        "value": True,
                    },
                ),
            )
        )

    # --- past experiences ---
    for i, exp in enumerate(_as_list(state.get("past_experiences"))):
        if not isinstance(exp, Mapping):
            continue
        recency = _num(exp.get("recency_days"))
        importance = _num(exp.get("importance"), 0.0)
        valence = _num(exp.get("valence"), 0.0)
        place = str(exp.get("place") or "").strip()
        if recency is not None and recency <= 7 and importance >= 0.6 and valence > 0.2:
            weight = _clamp(0.3 + 0.5 * importance)
            label = f"想去{place}" if place else "想重温最近的开心经历"
            cands.append(
                _Candidate(
                    "RETURN_TO",
                    label,
                    weight,
                    Driver(
                        "EXPERIENCE",
                        f"经历：{label}",
                        weight,
                        {
                            "state_key": f"past_experiences[{i}]",
                            "id": exp.get("id"),
                            "place": place,
                            "valence": valence,
                            "importance": importance,
                            "recency_days": recency,
                        },
                    ),
                )
            )
        if recency is not None and recency <= 3 and valence <= -0.5:
            weight = 0.4
            label = f"想避开{place}" if place else "想躲开最近不愉快的事"
            cands.append(
                _Candidate(
                    "AVOID",
                    label,
                    weight,
                    Driver(
                        "EXPERIENCE",
                        f"经历：{label}",
                        weight,
                        {
                            "state_key": f"past_experiences[{i}]",
                            "id": exp.get("id"),
                            "place": place,
                            "valence": valence,
                            "recency_days": recency,
                        },
                    ),
                )
            )

    # --- 未竟意愿承接（昨天→今天连续性，v4.0 生活节奏）---
    # state["yesterday_unresolved"]：昨天「计划未发生/被改计划」的意愿
    # （life_timeline.carry_forward_unresolved 产出）。今天对同类事温和提升
    # 意愿——没做成/没去成的事，今天更想完成它。可追溯到具体那条未竟记录。
    for i, item in enumerate(
        _as_list(state.get("yesterday_unresolved") or state.get("unresolved"))
    ):
        if not isinstance(item, Mapping):
            continue
        label = str(item.get("label") or item.get("item") or "").strip()
        reason = str(item.get("reason") or "").strip()
        kind = _continuity_kind(label, item.get("kind"))
        if not kind:
            continue
        weight = 0.25  # 承接是温和提升，不压过当下更强的需求/情绪
        cands.append(
            _Candidate(
                kind,
                ("接着昨天没做成：" + label) if label else KIND_LABELS.get(kind, "想再做一次"),
                weight,
                Driver(
                    "EXPERIENCE",
                    f"经历：未竟意愿承接（{label or kind}）",
                    weight,
                    {
                        "state_key": f"yesterday_unresolved[{i}]",
                        "label": label,
                        "reason": reason,
                        "origin_kind": item.get("kind"),
                        "rule": "continuity_carry_forward",
                    },
                ),
            )
        )

    return cands


def _continuity_kind(label: str, origin_kind: Any = None) -> str | None:
    """未竟意愿 → 今天要承接的引擎 kind（关键词口径与插件 INTENT_KEYWORDS 一致）。"""
    if origin_kind:
        candidate = str(origin_kind).strip().upper()
        if candidate in KIND_LABELS:
            return candidate
    text = str(label or "")
    if not text:
        return None
    for keywords, kind in (
        (("公园", "散步", "走走", "出门", "出去", "看看", "骑车"), "GO_OUT"),
        (("休息", "歇", "躺", "窝", "静静", "在家", "家里", "睡"), "REST"),
        (("吃", "饭", "喝", "饿", "做点"), "EAT"),
        (("书", "读", "看剧", "电影", "影音"), "PURSUE_INTEREST"),
        (("朋友", "聊", "说话", "聚", "陪", "哄"), "TALK"),
        (("购物", "买", "商场", "超市", "菜市", "逛"), "VISIT"),
    ):
        if any(word in text for word in keywords):
            return kind
    # 想做的事没做成 → 今天更想出门把它完成（默认承接为 GO_OUT）
    return "GO_OUT"


def _intention_id(kind: str, label: str, drivers: tuple[Driver, ...]) -> str:
    payload = {
        "kind": kind,
        "label": label,
        "drivers": [
            {
                "source": d.source,
                "label": d.label,
                "weight": round(d.weight, 4),
                "evidence": {k: d.evidence[k] for k in sorted(d.evidence)},
            }
            for d in drivers
        ],
    }
    return _stable_id("intent", payload)


def _merge_candidates(
    cands: list[_Candidate], provenance: Mapping[str, Any]
) -> list[Intention]:
    """Merge candidates by kind; rank by score desc, then kind, then id."""
    by_kind: dict[str, list[_Candidate]] = {}
    for cand in cands:
        by_kind.setdefault(cand.kind, []).append(cand)
    merged: list[Intention] = []
    for kind, group in by_kind.items():
        group.sort(key=lambda c: (-c.weight, c.label))
        drivers = tuple(c.driver for c in group)
        score = _clamp(sum(c.weight for c in group))
        merged.append(
            Intention(
                intention_id=_intention_id(kind, group[0].label, drivers),
                kind=kind,
                label=group[0].label,
                score=score,
                drivers=drivers,
                attrs={},
                stage="FORMED",
                provenance=dict(provenance),
            )
        )
    merged.sort(key=lambda i: (-i.score, i.kind, i.intention_id))
    return merged


def rank_intentions(state: Mapping[str, Any], *, now: datetime | None = None) -> list[Intention]:
    """All candidate intentions ranked by willingness (highest first).

    The plugin uses this instead of a random destination pick: the top
    intention is the current willingness, the rest are ideas she may hold but
    not necessarily execute.
    """
    state = state if isinstance(state, Mapping) else {}
    provenance = {
        "state_keys": sorted(str(k) for k in state.keys()),
        "fingerprint": state_fingerprint(state),
    }
    merged = _merge_candidates(_candidate_pool(state), provenance)
    if not merged:
        merged = [
            Intention(
                intention_id=_stable_id("intent", "idle", provenance["fingerprint"]),
                kind="IDLE",
                label=KIND_LABELS["IDLE"],
                score=0.0,
                drivers=(
                    Driver(
                        "ENVIRONMENT",
                        "state 中没有可追溯的动机因子",
                        0.0,
                        {"state_key": None, "rule": "fallback_no_drivers"},
                    ),
                ),
                attrs={},
                stage="FORMED",
                created_at=now,
                provenance=provenance,
            )
        ]
    return merged


def form_intention(state: Mapping[str, Any], *, now: datetime | None = None) -> Intention:
    """The current willingness (当前意愿): the top-ranked candidate intention."""
    return rank_intentions(state, now=now)[0]


# ---------------------------------------------------------------------------
# §4 constraint evaluation
# ---------------------------------------------------------------------------


def evaluate_constraints(
    intention: Intention,
    resources: Mapping[str, Any],
    *,
    now: datetime | None = None,
) -> ConstraintEvaluation:
    """Check money / distance / opening hours / time budget against resources.

    Returns EXECUTE (may be planned), REVISE (revised intention +
    ``plan_change_reason`` explaining the change) or DROP (no plan, reason
    only). Fallback alternatives may be supplied via ``resources["fallbacks"]``
    (Intention objects or plain dicts); the engine picks deterministically
    (cheapest / closest / open / shortest) and never invents a target.
    """
    resources = resources if isinstance(resources, Mapping) else {}
    now = now or datetime.now(timezone.utc)
    money = _num(resources.get("money"), _num(resources.get("cash")))
    max_dist = _num(resources.get("max_distance_km"))
    budget = _num(resources.get("time_budget_min"))
    fallbacks = [
        f
        for f in (_coerce_intention(v) for v in _as_list(resources.get("fallbacks")))
        if f is not None
    ]
    attrs = intention.attrs if isinstance(intention.attrs, Mapping) else {}

    checks: list[ConstraintCheck] = []

    cost = _num(attrs.get("cost"))
    if cost is not None and money is not None and money < cost:
        checks.append(
            ConstraintCheck(
                "MONEY",
                False,
                {"need": cost, "have": money, "short": cost - money},
                f"资金不足：原计划需要 {cost:g} 元，现在只有 {money:g} 元",
            )
        )

    dist = _num(attrs.get("distance_km"))
    if dist is not None and max_dist is not None and dist > max_dist:
        checks.append(
            ConstraintCheck(
                "DISTANCE",
                False,
                {"need": dist, "limit": max_dist},
                f"距离太远：原计划 {dist:g} 公里，超过可接受上限 {max_dist:g} 公里",
            )
        )

    if attrs.get("open") is False:
        venue = str(attrs.get("venue") or attrs.get("name") or intention.label)
        checks.append(
            ConstraintCheck(
                "OPEN",
                False,
                {"venue": venue, "open": False},
                f"店已关门：{venue} 当前不营业",
            )
        )

    dur = _num(attrs.get("duration_min"))
    if dur is not None and budget is not None and dur > budget:
        checks.append(
            ConstraintCheck(
                "TIME",
                False,
                {"need": dur, "budget": budget},
                f"时间不够：原计划需要 {dur:g} 分钟，可用时间只有 {budget:g} 分钟",
            )
        )

    failed = [c for c in checks if not c.passed]
    if not failed:
        return ConstraintEvaluation(
            intention_id=intention.intention_id,
            decision="EXECUTE",
            checks=tuple(checks),
            evaluated_at=now,
        )

    first = failed[0]
    revised: Intention | None = None
    change_type: str | None = None
    reason = first.reason or ""

    if first.kind == "MONEY":
        affordable = [
            f
            for f in fallbacks
            if _num(f.attrs.get("cost")) is None or _num(f.attrs.get("cost")) <= (money or 0.0)
        ]
        best = _best_fallback(
            affordable,
            key=lambda f: (
                _num(f.attrs.get("cost"))
                if _num(f.attrs.get("cost")) is not None
                else float("inf"),
                -f.score,
                f.intention_id,
            ),
        )
        if best is not None:
            revised = best
            change_type = "SUBSTITUTE"
            new_cost = _num(best.attrs.get("cost"))
            suffix = f"（约 {new_cost:g} 元）" if new_cost is not None else ""
            reason = f"{reason}；改为{best.label}{suffix}"
        else:
            change_type = "DROP"
            reason = f"{reason}，也没有更便宜的替代"
    elif first.kind == "DISTANCE":
        closer = [
            f
            for f in fallbacks
            if _num(f.attrs.get("distance_km")) is not None
            and dist is not None
            and _num(f.attrs.get("distance_km")) < dist
        ]
        best = _best_fallback(
            closer,
            key=lambda f: (_num(f.attrs.get("distance_km")) or 0.0, -f.score, f.intention_id),
        )
        if best is not None:
            revised = best
            change_type = "SUBSTITUTE"
            new_dist = _num(best.attrs.get("distance_km"))
            reason = f"{reason}；改为更近的{best.label}（约 {new_dist:g} 公里）"
        else:
            change_type = "DROP"
            reason = f"{reason}，也没有更近的替代"
    elif first.kind == "OPEN":
        open_fallbacks = [f for f in fallbacks if f.attrs.get("open") is not False]
        best = _best_fallback(open_fallbacks, key=lambda f: (-f.score, f.intention_id))
        opens_at = attrs.get("opens_at")
        if best is not None:
            revised = best
            change_type = "SUBSTITUTE"
            reason = f"{reason}；改去{best.label}"
        elif opens_at is not None:
            revised = _defer(intention, opens_at, now)
            change_type = "SHIFT_TIME"
            reason = f"{reason}，改到下次营业（{_iso(opens_at)}）再去"
        else:
            change_type = "DROP"
            reason = f"{reason}，也没有替代去处"
    elif first.kind == "TIME":
        shorter = [
            f
            for f in fallbacks
            if _num(f.attrs.get("duration_min")) is None
            or _num(f.attrs.get("duration_min")) <= (budget or 0.0)
        ]
        best = _best_fallback(
            shorter,
            key=lambda f: (
                _num(f.attrs.get("duration_min"))
                if _num(f.attrs.get("duration_min")) is not None
                else float("inf"),
                -f.score,
                f.intention_id,
            ),
        )
        if best is not None:
            revised = best
            change_type = "REDUCE_SCOPE"
            reason = f"{reason}；改为更短的安排：{best.label}"
        else:
            change_type = "DROP"
            reason = f"{reason}，也无法缩短或推迟"

    decision = "REVISE" if revised is not None else "DROP"
    return ConstraintEvaluation(
        intention_id=intention.intention_id,
        decision=decision,
        checks=tuple(checks),
        revised=revised,
        change_type=change_type,
        plan_change_reason=reason,
        evaluated_at=now,
    )


# ---------------------------------------------------------------------------
# §6 intention ≠ action, plan ≠ occurrence
# ---------------------------------------------------------------------------


def plan_intention(
    intention: Intention,
    evaluation: ConstraintEvaluation,
    *,
    now: datetime | None = None,
    scheduled_for: datetime | None = None,
) -> Plan | None:
    """Create a Plan (计划) only when constraints passed or produced a revision.

    A DROP yields no plan — the idea exists but is not executed, with the
    reason carried on the evaluation.
    """
    if evaluation.decision == "DROP":
        return None
    target = evaluation.revised or intention
    return Plan(
        plan_id=_stable_id(
            "plan",
            target.intention_id,
            evaluation.decision,
            evaluation.change_type,
            _iso(scheduled_for),
        ),
        intention_id=intention.intention_id,
        stage="PLANNED",
        decision=evaluation.decision,
        change_type=evaluation.change_type,
        plan_change_reason=evaluation.plan_change_reason,
        target=target,
        scheduled_for=scheduled_for,
    )


def record_outcome(
    plan: Plan,
    outcome: str,
    *,
    now: datetime | None = None,
    note: str = "",
) -> Outcome:
    """Record what actually happened (发生/未发生). Plan ≠ occurrence."""
    if outcome not in OUTCOME_STAGES:
        raise ValueError(f"unknown outcome stage: {outcome!r}")
    now = now or datetime.now(timezone.utc)
    return Outcome(
        outcome_id=_stable_id("outcome", plan.plan_id, outcome, note),
        plan_id=plan.plan_id,
        stage=outcome,
        detail={"note": note},
        at=now,
    )


# ---------------------------------------------------------------------------
# §5 life details: micro experiences + persistence decision
# ---------------------------------------------------------------------------


def should_persist(
    *,
    salience: float = 0.0,
    valence: float = 0.0,
    repetition_count: int = 0,
    seen_before: bool = False,
    affects_decision: bool = False,
    thresholds: Mapping[str, Any] | None = None,
) -> PersistDecision:
    """Decide whether a micro experience deserves a permanent record.

    PERSIST when important (salience/valence above threshold), recurring
    (repetition_count/seen_before) or decision-influencing (affects_decision);
    otherwise EPHEMERAL — most daily life is small and ordinary.
    """
    th = dict(PERSIST_THRESHOLD_DEFAULTS)
    if isinstance(thresholds, Mapping):
        for key in th:
            value = _num(thresholds.get(key))
            if value is not None:
                th[key] = value

    rules: list[str] = []
    if salience >= th["salience"] or abs(valence) >= th["valence"]:
        rules.append("IMPORTANT")
    if repetition_count >= int(th["repetition"]) or seen_before:
        rules.append("RECURRING")
    if affects_decision:
        rules.append("DECISION_INFLUENCE")

    if rules:
        labels = {
            "IMPORTANT": "重要经历",
            "RECURRING": "反复出现",
            "DECISION_INFLUENCE": "影响后续决定",
        }
        reason = (
            "、".join(labels[r] for r in rules)
            + f"（salience {salience:g}、|valence| {abs(valence):g}、"
            + f"repetition {repetition_count}、seen_before {seen_before}、"
            + f"affects_decision {affects_decision}）"
        )
        return PersistDecision(True, tuple(rules), reason)
    return PersistDecision(
        False,
        (),
        "普通日常细节：不重要、不反复、不影响后续决定，不留长期记录",
    )


def micro_experience(
    kind: str,
    description: str = "",
    *,
    ts: datetime | None = None,
    valence: float = 0.0,
    salience: float = 0.0,
    repetition_count: int = 0,
    seen_before: bool = False,
    affects_decision: bool = False,
    links: Mapping[str, Any] | None = None,
    tags: Any = None,
    now: datetime | None = None,
    thresholds: Mapping[str, Any] | None = None,
) -> MicroExperience:
    """Record one small ordinary daily experience (生活细节).

    ``links`` ties the experience back to its cause (intention_id / plan_id /
    experience_id) so persistence is traceable, never fabricated.
    """
    now = now or datetime.now(timezone.utc)
    ts = ts or now
    valence = _clamp(valence, -1.0, 1.0)
    salience = _clamp(salience, 0.0, 1.0)
    decision = should_persist(
        salience=salience,
        valence=valence,
        repetition_count=repetition_count,
        seen_before=seen_before,
        affects_decision=affects_decision,
        thresholds=thresholds,
    )
    links_dict = dict(links) if isinstance(links, Mapping) else {}
    tags_tuple = tuple(str(t) for t in (tags or ()))
    record_id = _stable_id(
        "micro",
        kind,
        description,
        round(valence, 4),
        round(salience, 4),
        repetition_count,
        seen_before,
        affects_decision,
        {k: links_dict[k] for k in sorted(links_dict)},
        tags_tuple,
    )
    return MicroExperience(
        record_id=record_id,
        kind=str(kind),
        description=str(description),
        ts=ts,
        valence=valence,
        salience=salience,
        repetition_count=int(repetition_count),
        seen_before=bool(seen_before),
        affects_decision=bool(affects_decision),
        links=links_dict,
        tags=tags_tuple,
        persistence="PERSIST" if decision.persist else "EPHEMERAL",
        persist_rules=decision.rules,
        persist_reason=decision.reason,
        created_at=now,
    )


def micro_experience_from_outcome(
    intention: Intention,
    outcome: Outcome,
    *,
    plan: Plan | None = None,
    description: str | None = None,
    now: datetime | None = None,
    thresholds: Mapping[str, Any] | None = None,
) -> MicroExperience:
    """Bridge the lifecycle into the life-detail model.

    An ACTED outcome affects future decisions (→ PERSIST via
    DECISION_INFLUENCE); an ABANDONED/FAILED outcome persists only when the
    plan carried a constraint-driven ``plan_change_reason`` (e.g. 资金不足/店
    关门), because that reason should inform later planning. No valence or
    salience is invented here — the caller may override via ``description``
    and the flags on ``micro_experience``.
    """
    acted = outcome.stage == "ACTED"
    reason = getattr(plan, "plan_change_reason", None)
    affects = acted or bool(reason)
    if acted:
        kind = f"outcome:acted:{intention.kind}"
        desc = description or f"按计划做了「{intention.label}」"
    else:
        kind = f"outcome:{outcome.stage.lower()}:{intention.kind}"
        suffix = f"（{reason}）" if reason else ""
        desc = description or f"打算做「{intention.label}」但最终没做{suffix}"
    links: dict[str, Any] = {
        "intention_id": intention.intention_id,
        "outcome_id": outcome.outcome_id,
    }
    if plan is not None:
        links["plan_id"] = plan.plan_id
    return micro_experience(
        kind,
        desc,
        valence=0.0,
        salience=0.0,
        affects_decision=affects,
        links=links,
        now=now,
        thresholds=thresholds,
    )


# ---------------------------------------------------------------------------
# known gaps
# ---------------------------------------------------------------------------

GAPS: tuple[str, ...] = (
    "G1: no DB persistence yet — this module is pure logic; the plugin must "
    "serialize Intention/Plan/Outcome/MicroExperience into memory_events / "
    "memory_items (Agent5) when wiring it in.",
    "G2: interest weights default to 0.5 when canon lacks intensity; needs "
    "calibration against shen_xinmo_personality.json / interests canon.",
    "G3: venue cost/distance/opening data must come from the plugin venue "
    "registry (Agent10); the engine evaluates attrs but never fabricates them.",
    "G4: emotion→kind mapping is a first-pass table; thresholds (60/70/55) "
    "need tuning against the FEEL_GAIN scale and personality canon.",
    "G5: no time-of-day schedule integration — schedule_engine (Agent10) owns "
    "when intentions may be planned; this module only evaluates willingness.",
)