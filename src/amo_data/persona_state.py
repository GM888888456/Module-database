"""persona_state —— Amo 拟人化 v4.0 · V4-1：人格内核 + 情绪连续性 + 内外分离。

对应规格（用户 v4.0 方案 §1 / §3 / §8）：

1. **稳定人格模型**（§1）：性格/习惯/兴趣/偏好/观点/边界是长期稳定的个体特征，
   持久化在 ``persona_traits``（FOUNDATION 分区不可变，GROWTH 分区以新版本追加，
   对齐 canon ``shen_xinmo_personality.json`` 的 source_policy）。读取只反序列化、
   **不每轮重新生成**；经历只能通过 ``StablePersona.apply_slow_drift`` 缓慢微调，
   且每次微调必须携带经历来源（trigger_event_ref）并写入审计表
   ``persona_trait_audit``——DB 层同样以 NOT NULL 约束兜底，杜绝随机漂移。

2. **情绪状态机**（§2）：当前情绪/强度/来源/持续时间/变化原因/对行为表达的影响
   全部持久化（``emotion_states``）；变化只能由经历事件 ``ExperienceEvent`` 驱动
   （``emotion_transitions.trigger_event_ref NOT NULL``），**没有任何随机分量**。
   情绪（emotion/mood）、身体状态（physical_state）、表达行为（expression_style）
   是三个相互独立的 facet：累 ≠ 不开心，安静 ≠ 生气。强度随时间按半衰期确定性
   衰减（今天的开心事持续一段时间，之后不愉快事再慢慢覆盖），mood 只由长期经历
   累积推动（单件事不改变 mood）。

3. **内外分离**（§3）：``internal_snapshot()`` 返回完整内部状态（强度数值、来源事件、
   持续时间、变化原因、行为效应、人格版本与审计计数），供状态分析/记忆检索/决策使用；
   ``external_expression_hint()`` 只返回给回复层的**自然表达倾向**（语气/温度/节奏/
   注意事项/误读防护），不含任何机械状态 dump（无原始 intensity 数值、无内部字段名）。

持久化：本模块内置 ``PERSONA_STATE_DDL``（纯增量、幂等，CREATE TABLE IF NOT EXISTS，
可作迁移 055 直接合入）与 ``AsyncpgPersonaStateStore`` 适配器（方法接收既有连接，
模块顶层不 import asyncpg）。生产接线（执行 DDL、把 engine 挂到请求管线）由 lead 合入。

纯逻辑核心（StablePersona / EmotionStateMachine / PhysicalStateTracker /
ExpressionStyleTracker / PersonaStateEngine）不依赖数据库与网络，单测见
``tests/test_persona_state_unit.py``。
"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from typing import Any, Callable, Iterable, Mapping, Sequence

__all__ = [
    "PERSONA_STATE_DDL",
    "PERSONA_STATE_TABLES",
    "EMOTION_VOCABULARY",
    "EMOTION_TONES",
    "EMOTION_BEHAVIOR_EFFECTS",
    "MOOD_LADDER",
    "ExperienceEvent",
    "TraitRecord",
    "TraitAuditRecord",
    "EmotionState",
    "TransitionRecord",
    "PhysicalState",
    "ExpressionStyleState",
    "StablePersona",
    "EmotionStateMachine",
    "PhysicalStateTracker",
    "ExpressionStyleTracker",
    "PersonaStateEngine",
    "build_engine_from_canon",
    "AsyncpgPersonaStateStore",
]


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


# ---------------------------------------------------------------------------
# DDL：新表 persona_traits / persona_trait_audit / emotion_states /
#       emotion_transitions / physical_states / expression_styles。
# 纯增量、幂等（与 054 同风格）；“经历来源 NOT NULL”在 DB 层兜底：
# 人格微调与情绪变化都不允许无来源（即不允许随机）伪造。
# ---------------------------------------------------------------------------
PERSONA_STATE_TABLES: tuple[str, ...] = (
    "persona_traits",
    "persona_trait_audit",
    "emotion_states",
    "emotion_transitions",
    "physical_states",
    "expression_styles",
)

PERSONA_STATE_DDL = """\
-- persona_state（V4-1 人格内核）：稳定人格 + 情绪连续 + 内外分离。纯增量、幂等。
CREATE TABLE IF NOT EXISTS persona_traits (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    subject_id text NOT NULL,
    trait_domain text NOT NULL
        CHECK (trait_domain IN (
            'TEMPERAMENT','HABIT','INTEREST','PREFERENCE','OPINION','BOUNDARY',
            'VOICE','RELATIONSHIP','AGENCY','WORK','PRIVACY','TRUTH')),
    trait_key text NOT NULL,
    version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
    trait_partition text NOT NULL DEFAULT 'GROWTH'
        CHECK (trait_partition IN ('FOUNDATION', 'GROWTH')),
    mutability text NOT NULL DEFAULT 'SLOW_DRIFT'
        CHECK (mutability IN ('IMMUTABLE', 'SLOW_DRIFT')),
    value jsonb NOT NULL DEFAULT '{}',
    expression_rules jsonb NOT NULL DEFAULT '{}',
    contexts jsonb NOT NULL DEFAULT '[]',
    revision integer NOT NULL DEFAULT 0 CHECK (revision >= 0),
    source_ref text NOT NULL DEFAULT '',
    verification text,
    supersedes uuid,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (subject_id, trait_key, version)
);
CREATE INDEX IF NOT EXISTS idx_persona_traits_subject_key
    ON persona_traits(subject_id, trait_key, version);

-- 人格微调审计：FOUNDATION 不可变，变化只能以 GROWTH 新版本追加（canon 规则）；
-- trigger_event_ref NOT NULL —— 缓慢微调必须由经历驱动，不允许随机漂移。
CREATE TABLE IF NOT EXISTS persona_trait_audit (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    subject_id text NOT NULL,
    trait_key text NOT NULL,
    trait_version integer NOT NULL,
    change_kind text NOT NULL
        CHECK (change_kind IN ('FOUNDATION_SEED', 'SLOW_DRIFT', 'GROWTH_VERSION')),
    old_value jsonb,
    new_value jsonb,
    delta jsonb NOT NULL DEFAULT '{}',
    trigger_event_ref text NOT NULL,
    reason text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_persona_trait_audit_subject_time
    ON persona_trait_audit(subject_id, created_at);

-- 当前情绪状态（每主体一行）：情绪/mood 及其来源、持续时间、变化原因、行为效应。
CREATE TABLE IF NOT EXISTS emotion_states (
    subject_id text PRIMARY KEY,
    emotion text NOT NULL DEFAULT 'calm',
    intensity real NOT NULL DEFAULT 0.1 CHECK (intensity >= 0 AND intensity <= 1),
    mood text NOT NULL DEFAULT 'steady',
    mood_pressure real NOT NULL DEFAULT 0,
    source_event_ref text NOT NULL DEFAULT '',
    since timestamptz,
    last_changed_at timestamptz,
    last_decay_at timestamptz,
    mood_updated_at timestamptz,
    changed_because text NOT NULL DEFAULT '',
    behavior_effect jsonb NOT NULL DEFAULT '{}',
    revision integer NOT NULL DEFAULT 1 CHECK (revision >= 1),
    updated_at timestamptz NOT NULL DEFAULT now()
);

-- 情绪变化审计：每一次变化都必须由经历事件驱动（trigger_event_ref NOT NULL），
-- 无随机分量；强度随时间衰减不产生新的 transition。
CREATE TABLE IF NOT EXISTS emotion_transitions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    subject_id text NOT NULL,
    from_emotion text,
    from_intensity real,
    to_emotion text NOT NULL,
    to_intensity real NOT NULL,
    trigger_event_ref text NOT NULL,
    trigger_kind text NOT NULL DEFAULT 'experience',
    reason text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_emotion_transitions_subject_time
    ON emotion_transitions(subject_id, created_at);

-- 身体状态（三分面之二）：独立于情绪，累 ≠ 不开心。
CREATE TABLE IF NOT EXISTS physical_states (
    subject_id text PRIMARY KEY,
    fatigue real NOT NULL DEFAULT 0 CHECK (fatigue >= 0 AND fatigue <= 1),
    sleep_quality real CHECK (sleep_quality IS NULL OR (sleep_quality >= 0 AND sleep_quality <= 1)),
    notes text NOT NULL DEFAULT '',
    source_event_ref text NOT NULL DEFAULT '',
    updated_at timestamptz NOT NULL DEFAULT now()
);

-- 表达行为（三分面之三）：当前表达风格，独立设定、独立来源，不等于情绪。
CREATE TABLE IF NOT EXISTS expression_styles (
    subject_id text PRIMARY KEY,
    style text NOT NULL DEFAULT 'natural',
    reason text NOT NULL DEFAULT '',
    source_ref text NOT NULL DEFAULT '',
    updated_at timestamptz NOT NULL DEFAULT now()
);
"""


# ---------------------------------------------------------------------------
# 情绪常量：词表 / 语气映射 / 行为效应 / mood 阶梯 / 衰减参数。
# 全部为确定性查表与算术，无随机。
# ---------------------------------------------------------------------------
EMOTION_TONES: dict[str, str] = {
    "joy": "轻快上扬，可以自然打趣",
    "affection": "语气软下来，会撒娇但不缠人",
    "calm": "自然放松，直接说重点",
    "annoyance": "略带刺，傲娇语气但仍在乎",
    "sadness": "语气低一些、慢一些，句子变短",
    "anxiety": "有点坐立不安，会反复确认细节",
    "guilt": "语气诚恳，不绕开责任",
    "proud": "语气自信，会小小得意一下",
}
EMOTION_VOCABULARY = frozenset(EMOTION_TONES)

# 情绪 → 对后续行为表达的影响（供回复层读取；内外分离的“内”侧数据）。
EMOTION_BEHAVIOR_EFFECTS: dict[str, dict[str, str]] = {
    "joy": {"warmth": "高", "initiative": "更主动", "reply_length": "稍长", "teasing": "允许"},
    "affection": {"warmth": "高", "initiative": "正常", "reply_length": "自然", "teasing": "允许"},
    "calm": {"warmth": "中", "initiative": "正常", "reply_length": "自然", "teasing": "允许"},
    "annoyance": {"warmth": "中低", "initiative": "略低", "reply_length": "偏短", "teasing": "傲娇式拌嘴"},
    "sadness": {"warmth": "中", "initiative": "偏低", "reply_length": "偏短", "teasing": "不适合"},
    "anxiety": {"warmth": "中", "initiative": "正常", "reply_length": "自然", "teasing": "不适合"},
    "guilt": {"warmth": "中", "initiative": "正常", "reply_length": "自然", "teasing": "不适合"},
    "proud": {"warmth": "高", "initiative": "更高", "reply_length": "稍长", "teasing": "允许"},
}

# mood（长期背景情绪）阶梯：单件事不推动，长期累积才移动一格。
MOOD_LADDER: tuple[str, ...] = ("低落", "低沉", "平稳", "轻快", "明朗")
MOOD_DEFAULT = "平稳"

BASE_INTENSITY = 0.1
EMOTION_HALF_LIFE_HOURS = 6.0          # 情绪强度半衰期：开心事持续一段时间再淡出
MOOD_PRESSURE_HALF_LIFE_HOURS = 24.0   # mood 累积压力半衰期（更慢）
MOOD_EVENT_WEIGHT = 0.5                # 单事件对 mood 压力的贡献权重
MOOD_SHIFT_THRESHOLD = 1.2             # 压力累积到该阈值 mood 才移动一格
MIN_EXPERIENCED_INTENSITY = 0.3        # 有经历驱动的情绪强度下限
MAX_TRANSITION_HISTORY = 50


def emotion_for_valence(valence: float) -> str:
    """由经历效价确定性映射到目标情绪（无随机）。"""
    if valence >= 0.4:
        return "joy"
    if valence <= -0.4:
        return "sadness"
    if valence <= -0.15:
        return "annoyance"
    return "calm"


def _decay_factor(elapsed_hours: float, half_life_hours: float) -> float:
    if elapsed_hours <= 0:
        return 1.0
    return 0.5 ** (elapsed_hours / half_life_hours)


# ---------------------------------------------------------------------------
# 经历事件：情绪/身体变化的唯一合法输入。event_ref 必填（经历来源），
# 构造即校验——从类型层面排除“随机伪造的丰富度”。
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class ExperienceEvent:
    event_ref: str
    description: str = ""
    valence: float = 0.0            # -1..1 效价
    arousal: float = 0.0            # 0..1 唤起度（决定强度）
    emotion_hint: str | None = None  # 显式情绪标签（须在词表内，否则按效价映射）
    kind: str = "experience"        # 'experience' | 'physical'
    magnitude: float | None = None  # physical 事件：疲劳程度 0..1
    at: datetime | None = None      # 经历发生时间（缺省用引擎时钟）

    def __post_init__(self) -> None:
        if not isinstance(self.event_ref, str) or not self.event_ref.strip():
            raise ValueError("经历事件必须携带 event_ref（经历来源），禁止无来源变化")
        if self.kind not in ("experience", "physical"):
            raise ValueError(f"未知经历事件类型: {self.kind!r}")
        if not -1.0 <= self.valence <= 1.0:
            raise ValueError(f"valence 必须在 [-1, 1]，得到 {self.valence}")
        if not 0.0 <= self.arousal <= 1.0:
            raise ValueError(f"arousal 必须在 [0, 1]，得到 {self.arousal}")
        if self.magnitude is not None and not 0.0 <= self.magnitude <= 1.0:
            raise ValueError(f"magnitude 必须在 [0, 1]，得到 {self.magnitude}")


# ---------------------------------------------------------------------------
# 1. 稳定人格模型
# ---------------------------------------------------------------------------
@dataclass
class TraitRecord:
    trait_id: str
    subject_id: str
    domain: str
    key: str
    version: int = 1
    partition: str = "GROWTH"          # FOUNDATION | GROWTH（canon 分区）
    mutability: str = "SLOW_DRIFT"     # IMMUTABLE | SLOW_DRIFT
    value: dict[str, Any] = field(default_factory=dict)
    expression_rules: dict[str, Any] = field(default_factory=dict)
    contexts: list[str] = field(default_factory=list)
    revision: int = 0                  # 原地缓慢微调次数
    source_ref: str = ""
    verification: str | None = None
    supersedes: str | None = None      # GROWTH 新版本指向被追加的原版本
    created_at: datetime | None = None
    updated_at: datetime | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "trait_id": self.trait_id,
            "subject_id": self.subject_id,
            "domain": self.domain,
            "key": self.key,
            "version": self.version,
            "partition": self.partition,
            "mutability": self.mutability,
            "value": self.value,
            "expression_rules": self.expression_rules,
            "contexts": list(self.contexts),
            "revision": self.revision,
            "source_ref": self.source_ref,
            "verification": self.verification,
            "supersedes": self.supersedes,
        }


@dataclass(frozen=True)
class TraitAuditRecord:
    audit_id: str
    subject_id: str
    trait_key: str
    trait_version: int
    change_kind: str                   # FOUNDATION_SEED | SLOW_DRIFT | GROWTH_VERSION
    old_value: dict[str, Any] | None
    new_value: dict[str, Any]
    delta: dict[str, Any]
    trigger_event_ref: str             # NOT NULL：微调必须由经历驱动
    reason: str
    at: datetime

    def to_dict(self) -> dict[str, Any]:
        return {
            "audit_id": self.audit_id,
            "subject_id": self.subject_id,
            "trait_key": self.trait_key,
            "trait_version": self.trait_version,
            "change_kind": self.change_kind,
            "old_value": self.old_value,
            "new_value": self.new_value,
            "delta": self.delta,
            "trigger_event_ref": self.trigger_event_ref,
            "reason": self.reason,
            "at": _iso(self.at),
        }


class StablePersona:
    """长期稳定的人格特征容器：读取不重生，经历只能带审计地缓慢微调。

    - ``from_canon`` 从人设 canon（shen_xinmo_personality.json）装载 FOUNDATION 特征；
    - ``apply_slow_drift`` 是唯一的变化入口：必须给 trigger_event_ref（经历来源），
      IMMUTABLE 特征按 canon 规则**以 GROWTH 新版本追加、不覆盖原始人格**，
      SLOW_DRIFT 特征原地更新并递增 revision；两者都写审计。
    """

    def __init__(self, subject_id: str) -> None:
        self.subject_id = subject_id
        self._records: list[TraitRecord] = []
        self._audit: list[TraitAuditRecord] = []

    # -- 装载（只反序列化，不生成新特征） ----------------------------------
    @classmethod
    def from_canon(cls, payload: Mapping[str, Any], *, now: datetime | None = None) -> "StablePersona":
        subject = str(payload.get("subject") or "unknown")
        partition = str(payload.get("partition") or "FOUNDATION")
        mutability = str(payload.get("mutability") or "IMMUTABLE")
        source_ref = str(payload.get("source_ref") or "")
        verification = payload.get("verification")
        when = now or utcnow()
        persona = cls(subject_id=subject)
        for trait in payload.get("traits") or []:
            key = str(trait["key"])
            persona.add_trait(
                TraitRecord(
                    trait_id=f"{subject}::{key}::v1",
                    subject_id=subject,
                    domain=str(trait["domain"]),
                    key=key,
                    version=1,
                    partition=partition,
                    mutability=mutability,
                    value=dict(trait.get("value") or {}),
                    expression_rules=dict(trait.get("rules") or {}),
                    contexts=[str(c) for c in (trait.get("contexts") or [])],
                    revision=0,
                    source_ref=source_ref,
                    verification=str(verification) if verification is not None else None,
                    created_at=when,
                    updated_at=when,
                )
            )
        return persona

    def add_trait(self, record: TraitRecord) -> None:
        self._records.append(record)

    def restore(self, records: Iterable[TraitRecord]) -> None:
        """从 DB 恢复已持久化特征（读取路径，不生成）。"""
        self._records = list(records)

    # -- 读取 ---------------------------------------------------------------
    def _latest(self, key: str) -> TraitRecord | None:
        candidates = [r for r in self._records if r.key == key]
        return max(candidates, key=lambda r: r.version) if candidates else None

    def trait(self, key: str) -> TraitRecord | None:
        """按 key 取最新版本的特征；不存在返回 None（不虚构缺失特征）。"""
        return self._latest(key)

    def versions_of(self, key: str) -> list[TraitRecord]:
        return sorted((r for r in self._records if r.key == key), key=lambda r: r.version)

    def traits(self, domain: str | None = None) -> list[TraitRecord]:
        latest: dict[str, TraitRecord] = {}
        for record in self._records:
            current = latest.get(record.key)
            if current is None or record.version > current.version:
                latest[record.key] = record
        selected = [r for r in latest.values() if domain is None or r.domain == domain]
        return sorted(selected, key=lambda r: (r.domain, r.key))

    def audit_log(self) -> list[TraitAuditRecord]:
        return list(self._audit)

    # -- 唯一变化入口：经历驱动的缓慢微调（带审计） --------------------------
    def apply_slow_drift(
        self,
        key: str,
        new_value: Mapping[str, Any],
        *,
        trigger_event_ref: str,
        reason: str = "",
        now: datetime | None = None,
    ) -> TraitAuditRecord:
        when = now or utcnow()
        ref = (trigger_event_ref or "").strip()
        if not ref:
            raise ValueError("人格微调必须由经历驱动：trigger_event_ref 不能为空（禁止随机漂移）")
        current = self._latest(key)
        if current is None:
            raise ValueError(f"特征不存在: {key}（读取不重生，请先 seed/装载该特征）")

        old_value = copy.deepcopy(current.value)
        new_value = dict(new_value)

        if current.mutability == "IMMUTABLE":
            # canon 规则：固定基础人格进入 FOUNDATION 并保持不可变；
            # 后续变化只能作为 GROWTH 新版本追加，不能覆盖原始人格。
            max_version = max(r.version for r in self._records if r.key == key)
            growth = replace(
                current,
                trait_id=f"{self.subject_id}::{key}::v{max_version + 1}",
                version=max_version + 1,
                partition="GROWTH",
                mutability="SLOW_DRIFT",
                value=new_value,
                revision=0,
                supersedes=current.trait_id,
                created_at=when,
                updated_at=when,
            )
            self._records.append(growth)
            changed = growth
            change_kind = "GROWTH_VERSION"
        else:
            current.value = new_value
            current.revision += 1
            current.updated_at = when
            changed = current
            change_kind = "SLOW_DRIFT"

        audit = TraitAuditRecord(
            audit_id=f"{self.subject_id}::{key}::audit::{len(self._audit) + 1}",
            subject_id=self.subject_id,
            trait_key=key,
            trait_version=changed.version,
            change_kind=change_kind,
            old_value=old_value,
            new_value=copy.deepcopy(new_value),
            delta={"value": {"old": old_value, "new": new_value}},
            trigger_event_ref=ref,
            reason=reason,
            at=when,
        )
        self._audit.append(audit)
        return audit

    # -- 快照（内部状态分析用；确定性、不含时间戳以保证可重复比较） ----------
    def snapshot(self) -> dict[str, Any]:
        latest = self.traits()
        return {
            "subject_id": self.subject_id,
            "trait_count": len(latest),
            "foundation_count": sum(1 for r in latest if r.partition == "FOUNDATION"),
            "growth_count": sum(1 for r in latest if r.partition == "GROWTH"),
            "audit_count": len(self._audit),
            "traits": [r.to_dict() for r in latest],
        }


# ---------------------------------------------------------------------------
# 2. 情绪状态机（emotion / mood）——经历事件驱动，无随机
# ---------------------------------------------------------------------------
@dataclass
class EmotionState:
    emotion: str = "calm"
    intensity: float = BASE_INTENSITY
    mood: str = MOOD_DEFAULT
    mood_pressure: float = 0.0
    source_event_ref: str = ""
    since: datetime | None = None
    last_changed_at: datetime | None = None
    last_decay_at: datetime | None = None
    mood_updated_at: datetime | None = None
    changed_because: str = "初始状态，尚无经历事件"
    behavior_effect: dict[str, str] = field(
        default_factory=lambda: dict(EMOTION_BEHAVIOR_EFFECTS["calm"])
    )
    revision: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "emotion": self.emotion,
            "intensity": self.intensity,
            "mood": self.mood,
            "mood_pressure": round(self.mood_pressure, 4),
            "source_event_ref": self.source_event_ref,
            "since": _iso(self.since),
            "last_changed_at": _iso(self.last_changed_at),
            "changed_because": self.changed_because,
            "behavior_effect": dict(self.behavior_effect),
            "revision": self.revision,
        }


@dataclass(frozen=True)
class TransitionRecord:
    at: datetime
    from_emotion: str | None
    from_intensity: float | None
    to_emotion: str
    to_intensity: float
    trigger_event_ref: str
    trigger_kind: str
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "at": _iso(self.at),
            "from_emotion": self.from_emotion,
            "from_intensity": self.from_intensity,
            "to_emotion": self.to_emotion,
            "to_intensity": self.to_intensity,
            "trigger_event_ref": self.trigger_event_ref,
            "trigger_kind": self.trigger_kind,
            "reason": self.reason,
        }


class EmotionStateMachine:
    """当前情绪 + mood 的持久状态机。

    - ``apply_experience`` 是唯一变化入口：必须携带经历事件来源；
    - ``refresh`` 只做确定性的时间衰减（强度向基线回落），不产生新情绪、
      不改变来源与变化原因——“今天的开心事持续一段时间，之后慢慢淡出”。
    """

    def __init__(self, initial: EmotionState | None = None) -> None:
        self._state = initial or EmotionState()
        self._transitions: list[TransitionRecord] = []

    @property
    def state(self) -> EmotionState:
        return self._state

    def restore(self, state: EmotionState) -> None:
        self._state = state

    def restore_transitions(self, records: Iterable[TransitionRecord]) -> None:
        self._transitions = list(records)[-MAX_TRANSITION_HISTORY:]

    def history(self) -> list[TransitionRecord]:
        return list(self._transitions)

    def refresh(self, now: datetime) -> None:
        """确定性衰减：强度按半衰期向基线回落；不改变情绪标签与来源。"""
        state = self._state
        if state.last_decay_at is None:
            state.last_decay_at = state.last_changed_at or now
        elapsed_hours = (now - state.last_decay_at).total_seconds() / 3600.0
        if elapsed_hours > 0 and state.intensity > BASE_INTENSITY:
            factor = _decay_factor(elapsed_hours, EMOTION_HALF_LIFE_HOURS)
            state.intensity = max(
                BASE_INTENSITY, round(BASE_INTENSITY + (state.intensity - BASE_INTENSITY) * factor, 4)
            )
            state.last_decay_at = now
        self._decay_mood_pressure(now)

    def _decay_mood_pressure(self, now: datetime) -> None:
        state = self._state
        if state.mood_updated_at is None:
            state.mood_updated_at = now
            return
        elapsed_hours = (now - state.mood_updated_at).total_seconds() / 3600.0
        if elapsed_hours > 0:
            factor = _decay_factor(elapsed_hours, MOOD_PRESSURE_HALF_LIFE_HOURS)
            state.mood_pressure = round(state.mood_pressure * factor, 4)
            state.mood_updated_at = now

    def apply_experience(self, event: ExperienceEvent, *, now: datetime) -> TransitionRecord:
        ref = (event.event_ref or "").strip()
        if not ref:
            raise ValueError("情绪变化必须由经历驱动：event_ref 不能为空（禁止随机伪造）")
        if event.kind != "experience":
            raise ValueError(f"apply_experience 只接受经历事件，得到 kind={event.kind!r}")

        at = event.at or now
        hint = event.emotion_hint if event.emotion_hint in EMOTION_VOCABULARY else None
        target = hint or emotion_for_valence(event.valence)
        raw_intensity = event.arousal if event.arousal > 0 else abs(event.valence)
        intensity = round(_clamp(raw_intensity, MIN_EXPERIENCED_INTENSITY, 1.0), 4)

        prev_emotion = self._state.emotion
        prev_intensity = self._state.intensity

        self._state.emotion = target
        self._state.intensity = intensity
        self._state.source_event_ref = ref
        self._state.since = at
        self._state.last_changed_at = at
        self._state.last_decay_at = at
        because = f"经历 {ref}"
        if event.description:
            because += f"：{event.description}"
        if hint:
            because += f"（情绪提示 {hint}）"
        self._state.changed_because = because
        self._state.behavior_effect = dict(
            EMOTION_BEHAVIOR_EFFECTS.get(target, EMOTION_BEHAVIOR_EFFECTS["calm"])
        )
        self._state.revision += 1

        # mood 只由长期累积推动：单事件压力低于阈值，不足以移动 mood。
        self._decay_mood_pressure(at)
        self._state.mood_pressure += event.valence * MOOD_EVENT_WEIGHT
        self._state.mood_updated_at = at
        if abs(self._state.mood_pressure) >= MOOD_SHIFT_THRESHOLD:
            sign = 1 if self._state.mood_pressure > 0 else -1
            index = _clamp(
                MOOD_LADDER.index(self._state.mood) + sign, 0, len(MOOD_LADDER) - 1
            )
            self._state.mood = MOOD_LADDER[index]
            self._state.mood_pressure = round(
                self._state.mood_pressure - sign * MOOD_SHIFT_THRESHOLD, 4
            )

        transition = TransitionRecord(
            at=at,
            from_emotion=prev_emotion,
            from_intensity=prev_intensity,
            to_emotion=target,
            to_intensity=intensity,
            trigger_event_ref=ref,
            trigger_kind="experience",
            reason=because,
        )
        self._transitions.append(transition)
        if len(self._transitions) > MAX_TRANSITION_HISTORY:
            del self._transitions[: len(self._transitions) - MAX_TRANSITION_HISTORY]
        return transition


# ---------------------------------------------------------------------------
# 三分面之二：身体状态（独立于情绪：累 ≠ 不开心）
# ---------------------------------------------------------------------------
@dataclass
class PhysicalState:
    fatigue: float = 0.0
    sleep_quality: float | None = None
    notes: str = ""
    source_event_ref: str = ""
    updated_at: datetime | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "fatigue": self.fatigue,
            "sleep_quality": self.sleep_quality,
            "notes": self.notes,
            "source_event_ref": self.source_event_ref,
            "updated_at": _iso(self.updated_at),
        }


class PhysicalStateTracker:
    def __init__(self, initial: PhysicalState | None = None) -> None:
        self._state = initial or PhysicalState()

    @property
    def state(self) -> PhysicalState:
        return self._state

    def snapshot(self) -> dict[str, Any]:
        return self._state.to_dict()

    def record(self, event: ExperienceEvent, *, now: datetime) -> PhysicalState:
        ref = (event.event_ref or "").strip()
        if not ref:
            raise ValueError("身体状态变化也必须携带经历来源 event_ref")
        if event.kind != "physical":
            raise ValueError(f"physical 事件必须 kind='physical'，得到 {event.kind!r}")
        fatigue = event.magnitude if event.magnitude is not None else self._state.fatigue
        self._state.fatigue = round(_clamp(fatigue, 0.0, 1.0), 4)
        if event.description:
            self._state.notes = event.description
        self._state.source_event_ref = ref
        self._state.updated_at = now
        return self._state


# ---------------------------------------------------------------------------
# 三分面之三：表达行为（安静 ≠ 生气；表达风格独立于情绪设定）
# ---------------------------------------------------------------------------
@dataclass
class ExpressionStyleState:
    style: str = "natural"
    reason: str = ""
    source_ref: str = ""
    updated_at: datetime | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "style": self.style,
            "reason": self.reason,
            "source_ref": self.source_ref,
            "updated_at": _iso(self.updated_at),
        }


class ExpressionStyleTracker:
    def __init__(self, initial: ExpressionStyleState | None = None) -> None:
        self._state = initial or ExpressionStyleState()

    @property
    def state(self) -> ExpressionStyleState:
        return self._state

    def snapshot(self) -> dict[str, Any]:
        return self._state.to_dict()

    def set_style(
        self, style: str, *, source_ref: str, reason: str = "", now: datetime | None = None
    ) -> ExpressionStyleState:
        ref = (source_ref or "").strip()
        if not ref:
            raise ValueError("表达风格变化必须携带来源 source_ref（不允许无由设定）")
        self._state.style = style
        self._state.reason = reason
        self._state.source_ref = ref
        self._state.updated_at = now or utcnow()
        return self._state


# ---------------------------------------------------------------------------
# 3. 引擎：组合稳定人格 + 三个 facet，提供内外分离接口
# ---------------------------------------------------------------------------
class PersonaStateEngine:
    """V4-1 门面：内部完整状态（internal_snapshot） vs 外部自然表达倾向
    （external_expression_hint），供回复层读取而不机械 dump 状态。"""

    def __init__(
        self,
        persona: StablePersona,
        *,
        now: Callable[[], datetime] | None = None,
        emotion: EmotionStateMachine | None = None,
        physical: PhysicalStateTracker | None = None,
        expression: ExpressionStyleTracker | None = None,
    ) -> None:
        self.persona = persona
        self._now = now or utcnow
        self.emotion = emotion or EmotionStateMachine()
        self.physical = physical or PhysicalStateTracker()
        self.expression = expression or ExpressionStyleTracker()

    # -- 经历入口（情绪/身体变化唯一通道） ----------------------------------
    def apply_experience(self, event: ExperienceEvent) -> dict[str, Any]:
        now = self._now()
        at = event.at or now
        if event.kind == "physical":
            self.physical.record(event, now=at)
            return {
                "kind": "physical",
                "event_ref": event.event_ref,
                "emotion_changed": False,
                "emotion": self.emotion.state.emotion,
                "physical_updated": True,
            }
        transition = self.emotion.apply_experience(event, now=at)
        return {
            "kind": "experience",
            "event_ref": event.event_ref,
            "emotion_changed": True,
            "to_emotion": transition.to_emotion,
            "to_intensity": transition.to_intensity,
            "mood": self.emotion.state.mood,
            "physical_updated": False,
        }

    def set_expression_style(self, style: str, *, source_ref: str, reason: str = "") -> None:
        self.expression.set_style(style, source_ref=source_ref, reason=reason, now=self._now())

    # -- 内部快照（状态分析 / 行动决策 / 记忆检索用） ------------------------
    def internal_snapshot(self) -> dict[str, Any]:
        now = self._now()
        self.emotion.refresh(now)
        state = self.emotion.state
        duration_minutes: float | None = None
        if state.since is not None:
            duration_minutes = round((now - state.since).total_seconds() / 60.0, 1)
        emotion_dict = state.to_dict()
        emotion_dict["duration_minutes"] = duration_minutes
        return {
            "subject_id": self.persona.subject_id,
            "persona": self.persona.snapshot(),
            "emotion": emotion_dict,
            "physical": self.physical.snapshot(),
            "expression_style": self.expression.snapshot(),
            "recent_transitions": [t.to_dict() for t in self.emotion.history()[-10:]],
        }

    # -- 外部表达倾向（给回复层；纯字符串/列表，无机械状态 dump） -------------
    def external_expression_hint(self) -> dict[str, Any]:
        now = self._now()
        self.emotion.refresh(now)
        state = self.emotion.state
        physical = self.physical.snapshot()
        style = self.expression.snapshot()

        tone = EMOTION_TONES.get(state.emotion, "自然")
        effect = EMOTION_BEHAVIOR_EFFECTS.get(state.emotion, EMOTION_BEHAVIOR_EFFECTS["calm"])
        fatigue = float(physical.get("fatigue") or 0.0)

        if fatigue >= 0.6:
            pacing = "节奏放慢，句子更短"
        elif fatigue >= 0.3:
            pacing = "比平时稍慢一点"
        else:
            pacing = "自然节奏"

        notes = [
            f"当前语气：{tone}",
            f"回复长度{effect['reply_length']}，主动性{effect['initiative']}，{effect['teasing']}",
        ]
        if fatigue >= 0.5:
            notes.append("可能有点累，回应安静、变慢属正常，不是情绪问题")
        if style.get("style") and style["style"] != "natural":
            suffix = f"（{style['reason']}）" if style.get("reason") else ""
            notes.append(f"当前表达风格：{style['style']}{suffix}")

        avoid_misread: list[str] = []
        if fatigue >= 0.5 and state.emotion in ("calm", "joy", "affection"):
            avoid_misread.append("累≠不开心；安静≠生气，不要误读为情绪或关系问题")
        if state.emotion == "annoyance":
            avoid_misread.append("嘴硬≠拒绝沟通；被适当安抚时会给台阶")
        if state.emotion == "sadness":
            avoid_misread.append("情绪低是经历所致，不主动挑起新话题但回应保持温度")

        return {
            "register": self._register(),
            "tone": tone,
            "warmth": effect["warmth"],
            "pacing": pacing,
            "style": style.get("style", "natural"),
            "notes": notes,
            "avoid_misread": avoid_misread,
            "format_forbidden": self._format_forbidden(),
        }

    # -- 从稳定人格读取表达约束（VOICE canon） -------------------------------
    def _register(self) -> str:
        trait = self.persona.trait("default_chat_register")
        if trait is not None:
            register = (trait.value or {}).get("register")
            if isinstance(register, str) and register:
                return register
        return "自然、简洁、QQ私聊式普通话"

    def _format_forbidden(self) -> list[str]:
        trait = self.persona.trait("formatting_prohibitions")
        if trait is not None:
            forbidden = (trait.value or {}).get("forbidden")
            if isinstance(forbidden, list):
                return [str(item) for item in forbidden]
        return []

    # -- 从持久化存储装配（读取不重生） --------------------------------------
    @classmethod
    async def load(
        cls,
        store: "AsyncpgPersonaStateStore",
        conn: Any,
        subject_id: str,
        *,
        now: Callable[[], datetime] | None = None,
    ) -> "PersonaStateEngine":
        persona = StablePersona(subject_id=subject_id)
        persona.restore(await store.load_traits(conn, subject_id))
        emotion_state = await store.load_emotion_state(conn, subject_id)
        machine = EmotionStateMachine(initial=emotion_state)
        machine.restore_transitions(await store.load_transitions(conn, subject_id))
        physical_state = await store.load_physical_state(conn, subject_id)
        expression_state = await store.load_expression_style(conn, subject_id)
        return cls(
            persona,
            now=now,
            emotion=machine,
            physical=PhysicalStateTracker(initial=physical_state),
            expression=ExpressionStyleTracker(initial=expression_state),
        )


def build_engine_from_canon(
    canon_payload: Mapping[str, Any], *, now: Callable[[], datetime] | None = None
) -> PersonaStateEngine:
    """从人设 canon JSON 直接装配引擎（FOUNDATION 人格 + 空情绪/身体状态）。"""
    persona = StablePersona.from_canon(canon_payload, now=(now() if now else None))
    return PersonaStateEngine(persona, now=now)


# ---------------------------------------------------------------------------
# asyncpg 持久化适配器：方法接收既有连接；模块顶层不 import asyncpg。
# DDL 执行（建议迁移 055）与请求管线接线由 lead 合入。
# ---------------------------------------------------------------------------
class AsyncpgPersonaStateStore:
    async def load_traits(self, conn: Any, subject_id: str) -> list[TraitRecord]:
        rows = await conn.fetch(
            """
            SELECT id, subject_id, trait_domain, trait_key, version, trait_partition,
                   mutability, value, expression_rules, contexts, revision,
                   source_ref, verification, supersedes, created_at, updated_at
            FROM persona_traits WHERE subject_id = $1
            ORDER BY trait_key, version
            """,
            subject_id,
        )
        return [self._trait_from_row(row) for row in rows]

    @staticmethod
    def _trait_from_row(row: Mapping[str, Any]) -> TraitRecord:
        return TraitRecord(
            trait_id=str(row["id"]),
            subject_id=row["subject_id"],
            domain=row["trait_domain"],
            key=row["trait_key"],
            version=row["version"],
            partition=row["trait_partition"],
            mutability=row["mutability"],
            value=json.loads(row["value"]) if isinstance(row["value"], str) else dict(row["value"] or {}),
            expression_rules=json.loads(row["expression_rules"])
            if isinstance(row["expression_rules"], str)
            else dict(row["expression_rules"] or {}),
            contexts=list(json.loads(row["contexts"]) if isinstance(row["contexts"], str) else (row["contexts"] or [])),
            revision=row["revision"],
            source_ref=row["source_ref"],
            verification=row["verification"],
            supersedes=str(row["supersedes"]) if row["supersedes"] is not None else None,
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    async def seed_traits(self, conn: Any, records: Sequence[TraitRecord]) -> int:
        inserted = 0
        for record in records:
            status = await conn.execute(
                """
                INSERT INTO persona_traits
                    (id, subject_id, trait_domain, trait_key, version, trait_partition,
                     mutability, value, expression_rules, contexts, revision,
                     source_ref, verification, supersedes)
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8::jsonb, $9::jsonb, $10::jsonb,
                        $11, $12, $13, $14::uuid)
                ON CONFLICT (subject_id, trait_key, version) DO NOTHING
                """,
                record.trait_id,
                record.subject_id,
                record.domain,
                record.key,
                record.version,
                record.partition,
                record.mutability,
                json.dumps(record.value, ensure_ascii=False),
                json.dumps(record.expression_rules, ensure_ascii=False),
                json.dumps(record.contexts, ensure_ascii=False),
                record.revision,
                record.source_ref,
                record.verification,
                record.supersedes,
            )
            if status == "INSERT 0 1":
                inserted += 1
        return inserted

    async def insert_trait(self, conn: Any, record: TraitRecord) -> None:
        await conn.execute(
            """
            INSERT INTO persona_traits
                (id, subject_id, trait_domain, trait_key, version, trait_partition,
                 mutability, value, expression_rules, contexts, revision,
                 source_ref, verification, supersedes)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8::jsonb, $9::jsonb, $10::jsonb,
                    $11, $12, $13, $14::uuid)
            ON CONFLICT (subject_id, trait_key, version) DO NOTHING
            """,
            record.trait_id,
            record.subject_id,
            record.domain,
            record.key,
            record.version,
            record.partition,
            record.mutability,
            json.dumps(record.value, ensure_ascii=False),
            json.dumps(record.expression_rules, ensure_ascii=False),
            json.dumps(record.contexts, ensure_ascii=False),
            record.revision,
            record.source_ref,
            record.verification,
            record.supersedes,
        )

    async def update_trait(self, conn: Any, record: TraitRecord) -> None:
        await conn.execute(
            """
            UPDATE persona_traits
            SET value = $2::jsonb, revision = $3, updated_at = now()
            WHERE id = $1::uuid
            """,
            record.trait_id,
            json.dumps(record.value, ensure_ascii=False),
            record.revision,
        )

    async def append_audit(self, conn: Any, audit: TraitAuditRecord) -> None:
        await conn.execute(
            """
            INSERT INTO persona_trait_audit
                (subject_id, trait_key, trait_version, change_kind,
                 old_value, new_value, delta, trigger_event_ref, reason)
            VALUES ($1, $2, $3, $4, $5::jsonb, $6::jsonb, $7::jsonb, $8, $9)
            """,
            audit.subject_id,
            audit.trait_key,
            audit.trait_version,
            audit.change_kind,
            json.dumps(audit.old_value, ensure_ascii=False) if audit.old_value is not None else None,
            json.dumps(audit.new_value, ensure_ascii=False),
            json.dumps(audit.delta, ensure_ascii=False),
            audit.trigger_event_ref,
            audit.reason,
        )

    async def load_audit(self, conn: Any, subject_id: str, limit: int = 100) -> list[dict[str, Any]]:
        rows = await conn.fetch(
            """
            SELECT trait_key, trait_version, change_kind, old_value, new_value,
                   delta, trigger_event_ref, reason, created_at
            FROM persona_trait_audit WHERE subject_id = $1
            ORDER BY created_at DESC LIMIT $2
            """,
            subject_id,
            limit,
        )
        return [dict(row) for row in rows]

    async def save_emotion_state(self, conn: Any, subject_id: str, state: EmotionState) -> None:
        await conn.execute(
            """
            INSERT INTO emotion_states
                (subject_id, emotion, intensity, mood, mood_pressure, source_event_ref,
                 since, last_changed_at, last_decay_at, mood_updated_at,
                 changed_because, behavior_effect, revision)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12::jsonb, $13)
            ON CONFLICT (subject_id) DO UPDATE SET
                emotion = EXCLUDED.emotion,
                intensity = EXCLUDED.intensity,
                mood = EXCLUDED.mood,
                mood_pressure = EXCLUDED.mood_pressure,
                source_event_ref = EXCLUDED.source_event_ref,
                since = EXCLUDED.since,
                last_changed_at = EXCLUDED.last_changed_at,
                last_decay_at = EXCLUDED.last_decay_at,
                mood_updated_at = EXCLUDED.mood_updated_at,
                changed_because = EXCLUDED.changed_because,
                behavior_effect = EXCLUDED.behavior_effect,
                revision = EXCLUDED.revision,
                updated_at = now()
            """,
            subject_id,
            state.emotion,
            state.intensity,
            state.mood,
            state.mood_pressure,
            state.source_event_ref,
            state.since,
            state.last_changed_at,
            state.last_decay_at,
            state.mood_updated_at,
            state.changed_because,
            json.dumps(state.behavior_effect, ensure_ascii=False),
            state.revision,
        )

    async def load_emotion_state(self, conn: Any, subject_id: str) -> EmotionState | None:
        row = await conn.fetchrow(
            """
            SELECT emotion, intensity, mood, mood_pressure, source_event_ref, since,
                   last_changed_at, last_decay_at, mood_updated_at, changed_because,
                   behavior_effect, revision
            FROM emotion_states WHERE subject_id = $1
            """,
            subject_id,
        )
        if row is None:
            return None
        effect = row["behavior_effect"]
        return EmotionState(
            emotion=row["emotion"],
            intensity=row["intensity"],
            mood=row["mood"],
            mood_pressure=row["mood_pressure"],
            source_event_ref=row["source_event_ref"],
            since=row["since"],
            last_changed_at=row["last_changed_at"],
            last_decay_at=row["last_decay_at"],
            mood_updated_at=row["mood_updated_at"],
            changed_because=row["changed_because"],
            behavior_effect=json.loads(effect) if isinstance(effect, str) else dict(effect or {}),
            revision=row["revision"],
        )

    async def append_transition(self, conn: Any, subject_id: str, transition: TransitionRecord) -> None:
        await conn.execute(
            """
            INSERT INTO emotion_transitions
                (subject_id, from_emotion, from_intensity, to_emotion, to_intensity,
                 trigger_event_ref, trigger_kind, reason, created_at)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
            """,
            subject_id,
            transition.from_emotion,
            transition.from_intensity,
            transition.to_emotion,
            transition.to_intensity,
            transition.trigger_event_ref,
            transition.trigger_kind,
            transition.reason,
            transition.at,
        )

    async def load_transitions(self, conn: Any, subject_id: str, limit: int = 50) -> list[TransitionRecord]:
        rows = await conn.fetch(
            """
            SELECT from_emotion, from_intensity, to_emotion, to_intensity,
                   trigger_event_ref, trigger_kind, reason, created_at
            FROM emotion_transitions WHERE subject_id = $1
            ORDER BY created_at ASC LIMIT $2
            """,
            subject_id,
            limit,
        )
        return [
            TransitionRecord(
                at=row["created_at"],
                from_emotion=row["from_emotion"],
                from_intensity=row["from_intensity"],
                to_emotion=row["to_emotion"],
                to_intensity=row["to_intensity"],
                trigger_event_ref=row["trigger_event_ref"],
                trigger_kind=row["trigger_kind"],
                reason=row["reason"],
            )
            for row in rows
        ]

    async def save_physical_state(self, conn: Any, subject_id: str, state: PhysicalState) -> None:
        await conn.execute(
            """
            INSERT INTO physical_states (subject_id, fatigue, sleep_quality, notes, source_event_ref)
            VALUES ($1, $2, $3, $4, $5)
            ON CONFLICT (subject_id) DO UPDATE SET
                fatigue = EXCLUDED.fatigue,
                sleep_quality = EXCLUDED.sleep_quality,
                notes = EXCLUDED.notes,
                source_event_ref = EXCLUDED.source_event_ref,
                updated_at = now()
            """,
            subject_id,
            state.fatigue,
            state.sleep_quality,
            state.notes,
            state.source_event_ref,
        )

    async def load_physical_state(self, conn: Any, subject_id: str) -> PhysicalState | None:
        row = await conn.fetchrow(
            """
            SELECT fatigue, sleep_quality, notes, source_event_ref, updated_at
            FROM physical_states WHERE subject_id = $1
            """,
            subject_id,
        )
        if row is None:
            return None
        return PhysicalState(
            fatigue=row["fatigue"],
            sleep_quality=row["sleep_quality"],
            notes=row["notes"],
            source_event_ref=row["source_event_ref"],
            updated_at=row["updated_at"],
        )

    async def save_expression_style(self, conn: Any, subject_id: str, state: ExpressionStyleState) -> None:
        await conn.execute(
            """
            INSERT INTO expression_styles (subject_id, style, reason, source_ref)
            VALUES ($1, $2, $3, $4)
            ON CONFLICT (subject_id) DO UPDATE SET
                style = EXCLUDED.style,
                reason = EXCLUDED.reason,
                source_ref = EXCLUDED.source_ref,
                updated_at = now()
            """,
            subject_id,
            state.style,
            state.reason,
            state.source_ref,
        )

    async def load_expression_style(self, conn: Any, subject_id: str) -> ExpressionStyleState | None:
        row = await conn.fetchrow(
            """
            SELECT style, reason, source_ref, updated_at
            FROM expression_styles WHERE subject_id = $1
            """,
            subject_id,
        )
        if row is None:
            return None
        return ExpressionStyleState(
            style=row["style"],
            reason=row["reason"],
            source_ref=row["source_ref"],
            updated_at=row["updated_at"],
        )