"""V4-1 纯逻辑单测：人格不重生 / 情绪由经历驱动 / 情绪·身体·表达三分 / 内外分离。

不连数据库、不走网络、无随机：所有时间通过注入时钟固定，所有变化都带经历来源。
"""

import copy
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from amo_data.persona_state import (
    BASE_INTENSITY,
    CARRYOVER_RATIO,
    EMOTION_TONES,
    MOOD_LADDER,
    PERSONA_STATE_DDL,
    PERSONA_STATE_TABLES,
    EmotionState,
    EmotionStateMachine,
    ExperienceEvent,
    ExpressionStyleTracker,
    PersonaStateEngine,
    PhysicalStateTracker,
    StablePersona,
    TraitRecord,
    TransitionRecord,
)

ROOT = Path(__file__).parents[1]
CANON = json.loads((ROOT / "seed/life_history/shen_xinmo_personality.json").read_text())

BASE = datetime(2026, 12, 6, 10, 0, tzinfo=timezone.utc)


class Clock:
    """可注入的确定性时钟。"""

    def __init__(self, start: datetime) -> None:
        self.now_value = start

    def __call__(self) -> datetime:
        return self.now_value

    def advance(self, **kwargs) -> None:
        self.now_value += timedelta(**kwargs)


def make_engine() -> tuple[PersonaStateEngine, Clock]:
    clock = Clock(BASE)
    persona = StablePersona.from_canon(CANON, now=BASE)
    return PersonaStateEngine(persona, now=clock), clock


# ---------------------------------------------------------------------------
# 1. 人格稳定：读取不重生、不虚构缺失特征、微调带审计
# ---------------------------------------------------------------------------
def test_canon_persona_loads_without_regeneration():
    persona = StablePersona.from_canon(CANON, now=BASE)
    snapshot_a = persona.snapshot()
    snapshot_b = persona.snapshot()
    assert snapshot_a == snapshot_b  # 重复读取结果完全一致（不每轮重新生成）
    assert snapshot_a["trait_count"] == CANON["trait_count"] == 14
    assert snapshot_a["foundation_count"] == 14

    core = persona.trait("core_temperament")
    assert core is not None
    assert core.partition == "FOUNDATION" and core.mutability == "IMMUTABLE"
    assert persona.trait("no_such_trait") is None  # 缺失特征不虚构

    # 独立重新装载同一 canon 得到同一快照；引擎反复快照也不改动人格。
    assert StablePersona.from_canon(CANON, now=BASE).snapshot() == snapshot_a
    engine, _ = make_engine()
    before = engine.persona.snapshot()
    engine.internal_snapshot()
    engine.external_expression_hint()
    assert engine.persona.snapshot() == before


def test_slow_drift_requires_experience_source_and_is_audited():
    engine, _ = make_engine()
    persona = engine.persona
    persona.add_trait(
        TraitRecord(
            trait_id="沈心沫::late_night_snack::v1",
            subject_id="沈心沫",
            domain="HABIT",
            key="late_night_snack",
            partition="GROWTH",
            mutability="SLOW_DRIFT",
            value={"habit": "深夜想吃甜的"},
            source_ref="test",
        )
    )

    with pytest.raises(ValueError):
        persona.apply_slow_drift(
            "late_night_snack", {"habit": "x"}, trigger_event_ref="   "
        )
    with pytest.raises(ValueError):
        persona.apply_slow_drift("ghost_trait", {"x": 1}, trigger_event_ref="memory_events:e1")

    audit = persona.apply_slow_drift(
        "late_night_snack",
        {"habit": "深夜想吃酸的"},
        trigger_event_ref="memory_events:evt-9",
        reason="最近被投喂柠檬",
        now=BASE,
    )
    assert audit.trigger_event_ref == "memory_events:evt-9"
    assert audit.change_kind == "SLOW_DRIFT"
    assert audit.old_value == {"habit": "深夜想吃甜的"}
    assert audit.new_value == {"habit": "深夜想吃酸的"}
    assert persona.trait("late_night_snack").value == {"habit": "深夜想吃酸的"}
    assert persona.trait("late_night_snack").revision == 1
    assert len(persona.audit_log()) == 1


def test_foundation_drift_appends_growth_version_without_overwriting():
    engine, _ = make_engine()
    persona = engine.persona
    foundation = persona.trait("core_temperament")
    old_value = copy.deepcopy(foundation.value)

    audit = persona.apply_slow_drift(
        "core_temperament",
        {"traits": ["更温柔一点"]},
        trigger_event_ref="memory_events:evt-7",
        reason="长期相处后的自然变化",
        now=BASE,
    )
    assert audit.change_kind == "GROWTH_VERSION"

    versions = persona.versions_of("core_temperament")
    assert len(versions) == 2
    base_record = next(r for r in versions if r.version == 1)
    # canon 规则：FOUNDATION 原始人格不可被覆盖。
    assert base_record.value == old_value
    assert base_record.partition == "FOUNDATION"

    growth = persona.trait("core_temperament")
    assert growth.version == 2
    assert growth.partition == "GROWTH"
    assert growth.mutability == "SLOW_DRIFT"
    assert growth.supersedes == base_record.trait_id
    assert growth.value == {"traits": ["更温柔一点"]}


# ---------------------------------------------------------------------------
# 2. 情绪连续：经历驱动、确定性、持续与衰减、mood 长期累积
# ---------------------------------------------------------------------------
def test_emotion_changes_only_through_experience_events():
    engine, _ = make_engine()
    assert engine.emotion.state.to_dict() == engine.emotion.state.to_dict()  # 无随机抖动
    assert engine.emotion.state.emotion == "calm"
    assert engine.emotion.state.intensity == BASE_INTENSITY
    assert engine.emotion.history() == []

    with pytest.raises(ValueError):
        ExperienceEvent(event_ref="   ")
    with pytest.raises(ValueError):
        ExperienceEvent(event_ref="x", valence=1.5)
    with pytest.raises(ValueError):
        ExperienceEvent(event_ref="x", arousal=2.0)

    result = engine.apply_experience(
        ExperienceEvent(event_ref="memory_events:e1", description="被夸了", valence=0.8, arousal=0.7)
    )
    assert result["emotion_changed"] is True
    assert result["to_emotion"] == "joy"

    state = engine.emotion.state
    assert state.emotion == "joy" and state.intensity == 0.7
    assert state.source_event_ref == "memory_events:e1"
    assert "memory_events:e1" in state.changed_because
    assert "被夸了" in state.changed_because

    transitions = engine.emotion.history()
    assert len(transitions) == 1
    assert transitions[0].trigger_event_ref == "memory_events:e1"
    assert transitions[0].from_emotion == "calm" and transitions[0].to_emotion == "joy"

    # 重放同一经历 → 完全相同的结果（确定性，无随机伪造）。
    engine.apply_experience(
        ExperienceEvent(event_ref="memory_events:e1", description="被夸了", valence=0.8, arousal=0.7)
    )
    assert engine.emotion.state.emotion == "joy"
    assert engine.emotion.state.intensity == 0.7
    assert len(engine.emotion.history()) == 2
    assert engine.emotion.history()[-1].from_emotion == "joy"


def test_emotion_persists_decays_and_is_replaced_by_later_experience():
    engine, clock = make_engine()
    engine.apply_experience(
        ExperienceEvent(event_ref="memory_events:e1", description="今天被夸了", valence=0.8, arousal=0.7)
    )
    assert engine.emotion.state.intensity == 0.7

    clock.advance(hours=2)
    engine.emotion.refresh(clock())
    mid = engine.emotion.state
    assert mid.emotion == "joy"  # 开心事持续一段时间
    assert abs(mid.intensity - (BASE_INTENSITY + 0.6 * 0.5 ** (2 / 6))) < 1e-3
    assert mid.source_event_ref == "memory_events:e1"  # 衰减不改来源

    mid_intensity = mid.intensity  # 快照数值（state 是可变引用，advance 后会变）
    clock.advance(hours=24)
    engine.emotion.refresh(clock())
    late = engine.emotion.state
    # 跨天承接：不完全衰掉，保留上期强度的 CARRYOVER_RATIO（昨天的开心事今天仍有余韵）
    assert abs(late.intensity - (BASE_INTENSITY + (mid_intensity - BASE_INTENSITY) * CARRYOVER_RATIO)) < 1e-3
    assert late.carryover_count == 1
    assert late.carryover_from == "memory_events:e1"
    assert late.emotion == "joy"

    # 之后的不愉快经历慢慢覆盖（新来源），但历史不被抹掉。
    engine.apply_experience(
        ExperienceEvent(event_ref="memory_events:e2", description="被怼了", valence=-0.6, arousal=0.6)
    )
    state = engine.emotion.state
    assert state.emotion == "sadness" and state.intensity == 0.6
    assert state.source_event_ref == "memory_events:e2"
    assert "memory_events:e2" in state.changed_because

    history = engine.emotion.history()
    assert [t.trigger_event_ref for t in history] == ["memory_events:e1", "memory_events:e2"]
    assert history[1].from_emotion == "joy" and history[1].to_emotion == "sadness"


def test_mood_shifts_only_with_accumulated_experience():
    engine, _ = make_engine()
    engine.apply_experience(ExperienceEvent(event_ref="memory_events:m1", valence=0.9))
    assert engine.emotion.state.mood == MOOD_LADDER[2] == "平稳"
    engine.apply_experience(ExperienceEvent(event_ref="memory_events:m2", valence=0.9))
    assert engine.emotion.state.mood == "平稳"  # 单件事不推动 mood
    engine.apply_experience(ExperienceEvent(event_ref="memory_events:m3", valence=0.9))
    assert engine.emotion.state.mood == "轻快"  # 长期累积才移动一格


# ---------------------------------------------------------------------------
# 3. 三分面独立：情绪 / 身体状态 / 表达行为（累≠不开心，安静≠生气）
# ---------------------------------------------------------------------------
def test_emotion_physical_and_expression_facets_are_independent():
    engine, _ = make_engine()

    with pytest.raises(ValueError):
        ExperienceEvent(event_ref="", kind="physical")

    result = engine.apply_experience(
        ExperienceEvent(
            event_ref="memory_events:p1", kind="physical", magnitude=0.8, description="熬夜整理档案"
        )
    )
    assert result["emotion_changed"] is False and result["physical_updated"] is True
    assert engine.physical.snapshot()["fatigue"] == 0.8
    assert engine.emotion.state.emotion == "calm"  # 累 ≠ 不开心
    assert engine.emotion.history() == []  # 身体事件不产生情绪 transition

    engine.set_expression_style("quiet_focus", source_ref="memory_events:p2", reason="深夜想安静")
    assert engine.expression.snapshot()["style"] == "quiet_focus"
    with pytest.raises(ValueError):
        engine.expression.set_style("chatty", source_ref="  ")

    hint = engine.external_expression_hint()
    assert hint["tone"] == EMOTION_TONES["calm"]
    assert not any(word in hint["tone"] for word in ("不开心", "生气", "低落"))
    assert any("≠" in item for item in hint["avoid_misread"])
    assert any("累" in note for note in hint["notes"])

    # 开心的经历也不改写身体状态（三分面互不越界）。
    engine.apply_experience(
        ExperienceEvent(event_ref="memory_events:e1", valence=0.8, arousal=0.7)
    )
    assert engine.physical.snapshot()["fatigue"] == 0.8
    assert engine.emotion.state.emotion == "joy"


# ---------------------------------------------------------------------------
# 4. 内外分离：internal_snapshot 完整 vs external_expression_hint 自然表达
# ---------------------------------------------------------------------------
def _assert_string_only(obj) -> None:
    if isinstance(obj, dict):
        for key, value in obj.items():
            assert isinstance(key, str)
            assert key not in (
                "intensity",
                "source_event_ref",
                "mood_pressure",
                "changed_because",
                "behavior_effect",
                "duration_minutes",
            )
            _assert_string_only(value)
    elif isinstance(obj, list):
        for value in obj:
            _assert_string_only(value)
    else:
        assert isinstance(obj, str), obj


def test_internal_snapshot_and_external_expression_hint_are_separated():
    engine, _ = make_engine()
    engine.apply_experience(
        ExperienceEvent(event_ref="memory_events:e1", description="被夸了", valence=0.8, arousal=0.7)
    )

    internal = engine.internal_snapshot()
    emotion = internal["emotion"]
    assert isinstance(emotion["intensity"], float) and emotion["intensity"] > BASE_INTENSITY
    assert emotion["source_event_ref"] == "memory_events:e1"
    assert emotion["changed_because"]
    assert emotion["duration_minutes"] >= 0
    assert isinstance(emotion["behavior_effect"], dict) and emotion["behavior_effect"]
    assert internal["persona"]["trait_count"] == 14
    assert internal["recent_transitions"]
    assert internal["physical"]["fatigue"] == 0.0
    assert internal["expression_style"]["style"] == "natural"

    external = engine.external_expression_hint()
    _assert_string_only(external)  # 外部提示无机械状态 dump（无数值、无内部字段）
    assert external["tone"] == EMOTION_TONES["joy"]
    assert external["notes"]
    assert external["register"]  # 来自 VOICE canon 的稳定语域

    # 内外来自同一状态：强经历改变情绪后，外部语气随之自然变化
    # （arousal 0.5 → 事件强度 0.5 ≥ 迟滞阈值，足以切换标签）。
    engine.apply_experience(
        ExperienceEvent(event_ref="memory_events:e3", valence=-0.3, arousal=0.5)
    )
    assert engine.external_expression_hint()["tone"] == EMOTION_TONES["annoyance"]
    assert engine.internal_snapshot()["emotion"]["emotion"] == "annoyance"


# ---------------------------------------------------------------------------
# 5. DDL 契约：新表齐全、纯增量、经历来源在 DB 层兜底
# ---------------------------------------------------------------------------
def test_ddl_is_additive_and_pins_experience_sourced_changes():
    for table in PERSONA_STATE_TABLES:
        assert f"CREATE TABLE IF NOT EXISTS {table}" in PERSONA_STATE_DDL
    # 人格微调与情绪变化都必须带经历来源（DB 层禁止随机伪造）。
    assert PERSONA_STATE_DDL.count("trigger_event_ref text NOT NULL") >= 2
    upper = PERSONA_STATE_DDL.upper()
    assert "DROP TABLE" not in upper
    assert "ALTER TABLE" not in upper


def _bypass_validation_event(event_ref: str) -> ExperienceEvent:
    """绕过构造校验的遗留事件对象（模拟旧数据/脏输入），用于验证入口自身兜底。"""
    event = object.__new__(ExperienceEvent)
    object.__setattr__(event, "event_ref", event_ref)
    return event


def test_facet_trackers_reject_unsourced_updates():
    machine = EmotionStateMachine()
    with pytest.raises(ValueError):
        machine.apply_experience(_bypass_validation_event("  "), now=BASE)
    assert machine.state.emotion == "calm"  # 被拒绝后状态不变

    physical = PhysicalStateTracker()
    with pytest.raises(ValueError):
        physical.record(_bypass_validation_event(""), now=BASE)
    assert physical.state.fatigue == 0.0

    expression = ExpressionStyleTracker()
    with pytest.raises(ValueError):
        expression.set_style("x", source_ref=" ")


# ---------------------------------------------------------------------------
# 6. JSON 通路 round-trip：to_dict → from_dict → 等值（不依赖 DB 完整重建）
# ---------------------------------------------------------------------------
def test_trait_record_json_round_trip():
    record = TraitRecord(
        trait_id="沈心沫::outdoor_love::v2",
        subject_id="沈心沫",
        domain="INTEREST",
        key="outdoor_love",
        version=2,
        partition="GROWTH",
        mutability="IMMUTABLE",
        value={"level": 0.9, "tags": ["湖", "散步"]},
        expression_rules={"max_len": 40},
        contexts=["private", "outdoor"],
        revision=3,
        source_ref="memory_events:evt-1",
        verification="USER_STATED",
        supersedes="沈心沫::outdoor_love::v1",
        created_at=BASE,
        updated_at=BASE + timedelta(hours=2),
    )
    payload = json.loads(json.dumps(record.to_dict(), ensure_ascii=False))
    restored = TraitRecord.from_dict(payload)
    assert restored == record


def test_trait_record_from_dict_defaults_and_none_fields():
    minimal = TraitRecord.from_dict({
        "trait_id": "t::k::v1", "subject_id": "t", "domain": "D", "key": "k",
    })
    assert minimal.version == 1
    assert minimal.partition == "GROWTH"
    assert minimal.mutability == "SLOW_DRIFT"
    assert minimal.value == {}
    assert minimal.contexts == []
    assert minimal.verification is None
    assert minimal.supersedes is None
    assert minimal.created_at is None


def test_emotion_state_json_round_trip():
    state = EmotionState(
        emotion="joy",
        intensity=0.7,
        mood="up",
        mood_pressure=0.25,
        source_event_ref="memory_events:e1",
        since=BASE,
        last_changed_at=BASE + timedelta(minutes=30),
        last_decay_at=BASE + timedelta(hours=1),
        mood_updated_at=BASE + timedelta(minutes=40),
        changed_because="被夸了",
        behavior_effect={"speech": "短句"},
        revision=2,
    )
    payload = json.loads(json.dumps(state.to_dict(), ensure_ascii=False))
    restored = EmotionState.from_dict(payload)
    assert restored == state


def test_emotion_state_from_dict_defaults():
    restored = EmotionState.from_dict({})
    assert restored.emotion == "calm"
    assert restored.intensity == BASE_INTENSITY
    assert restored.since is None
    assert restored.last_decay_at is None


def test_transition_record_json_round_trip():
    transition = TransitionRecord(
        at=BASE,
        from_emotion="calm",
        from_intensity=BASE_INTENSITY,
        to_emotion="joy",
        to_intensity=0.7,
        trigger_event_ref="memory_events:e1",
        trigger_kind="experience",
        reason="被夸了",
    )
    payload = json.loads(json.dumps(transition.to_dict(), ensure_ascii=False))
    restored = TransitionRecord.from_dict(payload)
    assert restored == transition


def test_transition_record_from_dict_optional_fields_none():
    restored = TransitionRecord.from_dict({
        "at": BASE.isoformat(),
        "from_emotion": None,
        "from_intensity": None,
        "to_emotion": "calm",
        "to_intensity": BASE_INTENSITY,
        "trigger_event_ref": "memory_events:e2",
        "trigger_kind": "physical",
        "reason": "",
    })
    assert restored.from_emotion is None
    assert restored.from_intensity is None
    assert restored.at == BASE


def test_persona_full_rebuild_from_json_without_db():
    """canon 装载 → snapshot → JSON → from_dict → restore → snapshot 等值。"""
    engine, _ = make_engine()
    before = engine.persona.snapshot()
    payload = json.loads(json.dumps(before, ensure_ascii=False))
    rebuilt = StablePersona(subject_id=payload["subject_id"])
    rebuilt.restore([TraitRecord.from_dict(d) for d in payload["traits"]])
    assert rebuilt.snapshot() == before


def test_emotion_machine_rebuild_from_json_without_db():
    """经历驱动的情绪状态 + 迁移历史，经 JSON 完整重建后行为一致。"""
    engine, clock = make_engine()
    engine.apply_experience(
        ExperienceEvent(event_ref="memory_events:e1", description="被夸了",
                        valence=0.8, arousal=0.7))
    clock.advance(hours=3)
    engine.emotion.refresh(clock())          # 确定性衰减后再重建
    state_payload = json.loads(
        json.dumps(engine.emotion.state.to_dict(), ensure_ascii=False))
    transitions_payload = json.loads(
        json.dumps([t.to_dict() for t in engine.emotion.history()],
                   ensure_ascii=False))

    rebuilt_machine = EmotionStateMachine()
    rebuilt_machine.restore(EmotionState.from_dict(state_payload))
    rebuilt_machine.restore_transitions(
        [TransitionRecord.from_dict(d) for d in transitions_payload])

    assert rebuilt_machine.state == engine.emotion.state
    assert rebuilt_machine.history() == engine.emotion.history()
    # 重建后继续经历驱动：同一时刻刷新，衰减行为与原件一致
    clock.advance(hours=3)
    engine.emotion.refresh(clock())
    rebuilt_machine.refresh(clock())
    assert rebuilt_machine.state == engine.emotion.state
    assert rebuilt_machine.state.intensity == engine.emotion.state.intensity
