"""V4-1 深化：情绪跨天/跨重启连续（迟滞/衰减/承接）＋人格 GROWTH 演化＋表达风格适配。

纯逻辑：注入时钟 + canon 装载，无数据库、无随机。
"""

import json
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from amo_data.persona_state import (
    BASE_INTENSITY,
    CARRYOVER_HORIZON_HOURS,
    CARRYOVER_RATIO,
    EXPRESSION_STYLE_MATRIX,
    HYSTERESIS_BLEND,
    EmotionState,
    EmotionStateMachine,
    ExperienceEvent,
    PersonaStateEngine,
    StablePersona,
    TraitRecord,
    canonical_trait_id,
    resolve_expression_style,
)

ROOT = Path(__file__).parents[1]
CANON = json.loads((ROOT / "seed/life_history/shen_xinmo_personality.json").read_text())
BASE = datetime(2026, 12, 6, 10, 0, tzinfo=timezone.utc)


class Clock:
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
# ① 情绪跨天/跨重启连续：迟滞 / 衰减 / 承接昨天→今天
# ---------------------------------------------------------------------------
def test_carryover_across_long_gap_keeps_yesterday_alive():
    engine, clock = make_engine()
    engine.apply_experience(
        ExperienceEvent(event_ref="memory_events:c1", valence=0.8, arousal=0.8)
    )
    clock.advance(hours=CARRYOVER_HORIZON_HOURS + 2)  # 跨期（隔夜）
    engine.emotion.refresh(clock())
    state = engine.emotion.state
    assert state.emotion == "joy"  # 标签承接
    assert abs(state.intensity - (BASE_INTENSITY + (0.8 - BASE_INTENSITY) * CARRYOVER_RATIO)) < 1e-6
    assert state.carryover_count == 1
    assert state.carryover_from == "memory_events:c1"  # 承接来源可追溯
    assert state.source_event_ref == "memory_events:c1"


def test_short_gap_uses_plain_decay_without_carryover():
    engine, clock = make_engine()
    engine.apply_experience(
        ExperienceEvent(event_ref="memory_events:c2", valence=0.8, arousal=0.8)
    )
    clock.advance(hours=CARRYOVER_HORIZON_HOURS - 2)  # 短间隔：正常半衰期衰减
    engine.emotion.refresh(clock())
    state = engine.emotion.state
    expected = BASE_INTENSITY + (0.8 - BASE_INTENSITY) * 0.5 ** (
        (CARRYOVER_HORIZON_HOURS - 2) / 6.0
    )
    assert abs(state.intensity - expected) < 1e-3
    assert state.carryover_count == 0


def test_carryover_survives_restart_simulation():
    """重启连续：persist 快照（to_dict）→ 新机器重建 → 次日首次 refresh 承接一致。"""
    machine = EmotionStateMachine()
    machine.apply_experience(
        ExperienceEvent(event_ref="memory_events:r1", valence=0.8, arousal=0.8), now=BASE
    )
    dump = machine.state.to_dict()  # 模拟持久化（DB 行 / JSON 通路）
    machine2 = EmotionStateMachine(EmotionState.from_dict(dump))
    machine2.refresh(BASE + timedelta(hours=8))  # 次日重启后首次 refresh
    state = machine2.state
    assert state.emotion == "joy"
    assert abs(state.intensity - (BASE_INTENSITY + (0.8 - BASE_INTENSITY) * CARRYOVER_RATIO)) < 1e-6
    assert state.carryover_count == 1
    # 再跨一天：承接口逐日递减（余韵淡化，不是一次性重置）。
    machine2.refresh(BASE + timedelta(hours=32))
    assert machine2.state.carryover_count == 2
    assert machine2.state.intensity < (BASE_INTENSITY + (0.8 - BASE_INTENSITY) * CARRYOVER_RATIO)


def test_weak_event_hysteresis_does_not_flip_label():
    engine, clock = make_engine()
    engine.apply_experience(
        ExperienceEvent(event_ref="memory_events:h1", valence=0.8, arousal=0.8)
    )
    engine.apply_experience(
        ExperienceEvent(event_ref="memory_events:h2", valence=0.2)
    )  # 弱事件：calm 映射、强度 0.3 < 迟滞阈值
    state = engine.emotion.state
    assert state.emotion == "joy"  # 小输入不翻状态
    assert abs(state.intensity - (0.8 + (0.3 - 0.8) * HYSTERESIS_BLEND)) < 1e-6  # 只推移一半
    assert state.source_event_ref == "memory_events:h2"  # 仍由经历驱动
    history = engine.emotion.history()
    assert len(history) == 2
    assert history[-1].trigger_event_ref == "memory_events:h2"
    assert history[-1].to_emotion == "joy"


def test_explicit_hint_bypasses_hysteresis():
    engine, clock = make_engine()
    engine.apply_experience(
        ExperienceEvent(event_ref="memory_events:x1", valence=0.8, arousal=0.8)
    )  # joy 0.8
    engine.apply_experience(
        ExperienceEvent(event_ref="memory_events:x2", valence=0.1, emotion_hint="sadness")
    )  # 显式弱信号：仍切换标签（权威信号），强度按迟滞外规则
    state = engine.emotion.state
    assert state.emotion == "sadness"
    assert state.intensity == max(0.3, 0.8 * 0.5)  # max(事件值, 旧值一半)


def test_strong_event_flips_label_with_smoothing():
    engine, clock = make_engine()
    engine.apply_experience(
        ExperienceEvent(event_ref="memory_events:s1", valence=-0.6, arousal=0.5)
    )  # sadness 0.6
    engine.apply_experience(
        ExperienceEvent(event_ref="memory_events:s2", valence=0.8, arousal=1.0)
    )  # 强 joy：切换标签，强度保留旧值一半以上（max(1.0, 0.3)=1.0）
    state = engine.emotion.state
    assert state.emotion == "joy"
    assert state.intensity == 1.0

    # 同标签强事件：旧值一半高于事件强度时，取保留值（渐变不跳变）。
    engine2, _ = make_engine()
    engine2.apply_experience(
        ExperienceEvent(event_ref="memory_events:s3", valence=0.6, arousal=1.0)
    )  # joy 1.0
    engine2.apply_experience(
        ExperienceEvent(event_ref="memory_events:s4", valence=0.5, arousal=0.45)
    )  # joy 0.45 → max(0.45, 1.0*0.5)=0.5
    state2 = engine2.emotion.state
    assert state2.emotion == "joy"
    assert state2.intensity == 0.5


# ---------------------------------------------------------------------------
# ② 人格 GROWTH 演化：经历→trait 漂移（FOUNDATION 不变＋审计）
# ---------------------------------------------------------------------------
def test_partial_drift_is_incremental_and_audited():
    persona = StablePersona(subject_id="s")
    persona.add_trait(TraitRecord(
        trait_id="s::snack::v1", subject_id="s", domain="HABIT", key="snack",
        partition="GROWTH", mutability="SLOW_DRIFT",
        value={"sweetness": 0.4, "items": ["甜的"]}, revision=0, source_ref="test",
    ))
    audit = persona.apply_partial_drift(
        "snack", {"sweetness": 1.0, "items": ["酸的", "甜的"]},
        trigger_event_ref="memory_events:d1", step=0.5,
    )
    trait = persona.trait("snack")
    assert trait.value["sweetness"] == 0.7  # 0.4 + (1.0-0.4)*0.5
    assert trait.value["items"] == ["甜的", "酸的"]  # 追加去重、保持原序
    assert trait.revision == 1
    assert audit.change_kind == "SLOW_DRIFT"
    assert audit.delta["step"] == 0.5
    assert audit.delta["proposed"]["sweetness"] == 1.0
    assert audit.delta["previous"] == {"sweetness": 0.4, "items": ["甜的"]}

    # 第二次同类经历继续累积（渐进性＝多次经历叠加）。
    persona.apply_partial_drift(
        "snack", {"sweetness": 1.0}, trigger_event_ref="memory_events:d2", step=0.5
    )
    assert persona.trait("snack").value["sweetness"] == 0.85  # 0.7 + 0.3*0.5
    assert len(persona.audit_log()) == 2


def test_partial_drift_on_foundation_appends_growth_not_overwrite():
    engine, _ = make_engine()
    persona = engine.persona
    original_traits = list(persona.trait("core_temperament").value["traits"])
    audit = persona.apply_partial_drift(
        "core_temperament", {"traits": ["被安抚后会软一点"]},
        trigger_event_ref="memory_events:d3",
    )
    assert audit.change_kind == "GROWTH_VERSION"
    versions = persona.versions_of("core_temperament")
    assert len(versions) == 2
    assert versions[0].value["traits"] == original_traits  # FOUNDATION 原始不动
    growth = persona.trait("core_temperament")
    assert growth.partition == "GROWTH"
    assert growth.value["traits"] == original_traits + ["被安抚后会软一点"]


def test_engine_experience_drives_trait_drift():
    engine, _ = make_engine()
    result = engine.apply_experience(ExperienceEvent(
        event_ref="memory_events:d4", valence=0.6, arousal=0.5,
        trait_key="core_temperament", drift={"traits": ["更常主动示弱"]},
    ))
    assert result["emotion_changed"] is True
    assert result["drift"] is not None
    assert result["drift"]["change_kind"] == "GROWTH_VERSION"
    assert result["drift"]["trigger_event_ref"] == "memory_events:d4"
    assert result["trait"]["version"] == 2
    assert "更常主动示弱" in result["trait"]["value"]["traits"]


def test_drift_event_requires_matching_trait_and_direction():
    with pytest.raises(ValueError):
        ExperienceEvent(event_ref="x", trait_key="k")  # 缺 drift
    with pytest.raises(ValueError):
        ExperienceEvent(event_ref="x", drift={"a": 1})  # 缺 trait_key


def test_canonical_trait_ids_are_valid_uuids_for_db_columns():
    """回归：GROWTH 追加的 trait_id 必须可直接写 persona_traits.id（uuid 列）。

    E2E 曾发现可读 id（「沈心沫::core_temperament::v2」）导致 asyncpg
    DataError: invalid UUID → 路由 500。
    """
    engine, _ = make_engine()
    for record in engine.persona.traits():
        uuid.UUID(record.trait_id)  # canon 装载的 FOUNDATION id
    engine.persona.apply_partial_drift(
        "core_temperament", {"traits": ["更温柔一点"]},
        trigger_event_ref="memory_events:u1",
    )
    growth = engine.persona.trait("core_temperament")
    uuid.UUID(growth.trait_id)  # GROWTH 追加版本 id
    # 确定性：同 (subject, key, version) 恒同 id（与 seed_persona 派生式一致）。
    assert canonical_trait_id("s", "k", 1) == canonical_trait_id("s", "k", 1)
    assert canonical_trait_id("s", "k", 1) != canonical_trait_id("s", "k", 2)


# ---------------------------------------------------------------------------
# ③ 表达风格随情绪/关系微调
# ---------------------------------------------------------------------------
def test_expression_style_adapts_to_emotion_and_relationship():
    engine, clock = make_engine()
    engine.apply_experience(
        ExperienceEvent(event_ref="memory_events:j1", valence=0.8, arousal=0.8)
    )
    intimate = engine.expression_style_for("intimate")
    assert intimate["style"] == EXPRESSION_STYLE_MATRIX["intimate"]["joy"]
    assert intimate["auto"] is True

    public = engine.expression_style_for("public")
    assert "得体礼貌" in public["style"]  # 公开层不撒娇、保持距离

    hint = engine.external_expression_hint(relationship="public")
    assert hint["style"] == public["style"]
    assert hint["relationship"] == "public"

    # 手动设定（带来源）优先于自动适配。
    engine.set_expression_style("quiet_focus", source_ref="memory_events:m1")
    adapted = engine.expression_style_for("intimate")
    assert adapted["style"] == "quiet_focus"
    assert adapted["auto"] is False

    # 未知关系层级回落 intimate；内部快照含自动适配视图。
    assert resolve_expression_style("joy", "stranger") == EXPRESSION_STYLE_MATRIX["intimate"]["joy"]
    assert "expression_style_adapted" in engine.internal_snapshot()


def test_expression_style_calm_baseline():
    engine, _ = make_engine()  # 无经历：calm
    style = engine.expression_style_for("intimate")
    assert style["style"] == EXPRESSION_STYLE_MATRIX["intimate"]["calm"]
    assert engine.external_expression_hint()["style"] == style["style"]