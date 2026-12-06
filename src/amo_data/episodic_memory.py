"""情景经历记忆（V4-3）：记经历而非只记事实（用户 v4.0 §6/§7）。

核心要求（v4.0）：

1. **情景记忆保留过程**：同一件事（如去咖啡店）不能只记"今天去了咖啡店"，
   要记为什么想去 / 出发前状态 / 选了哪家 / 花多久 / 到店做了什么 /
   实际感受 / 是否值得再去 / 有没有影响以后选择（:data:`EPISODE_ASPECTS`）。
2. **过程阶段模型**：想法产生 -> 意愿形成 -> 计划决定 -> 准备 -> 实际行动 ->
   环境反馈 -> 行动结果 -> 事后感受 -> 下一次决定（:data:`PROCESS_STAGES`），
   每阶段带时间戳与**真实时间消耗**（:class:`StageRecord`）；缺失阶段允许
   （经历未必经过全部阶段），乱序/倒流只标注异常、不自动修正。
3. **允许不确定与矛盾**：细节可带 ``uncertain`` 标记与 epistemic_status
   （054 的 USER_STATED / SOURCE_VERIFIED / DERIVED / INFERRED / UNKNOWN）；
   同一 aspect 的不同取值**并存**于 conflict_group（复用 Agent5 的
   :class:`~amo_data.memory_lifecycle.ConflictGroup` 语义），不静默覆盖。
   **模型生成的细节绝不当真实经历**：``model_generated`` 细节的 epistemic_status
   会被 :func:`enforce_epistemic_status` 强制降级为 INFERRED；整段
   ``model_synthesized`` 的经历 :attr:`Episode.is_firsthand` 恒为 False。
4. **保留原始证据**：经历与每个阶段/细节都可回链 :class:`SourcePointer`
   （复用 Agent5 类型）；:func:`trace_episode_sources` 支持"摘要回溯原文"。

与现有模块的接口对齐（只消费/复用，不修改对方文件）：

- Agent5 ``memory_lifecycle``：复用 :class:`SourcePointer`、:class:`ConflictGroup`、
  :func:`conflict_group_id`、:func:`lowest_verification`、
  :data:`TRACEABLE_SOURCE_TABLES`、:class:`FragmentEvent`；
  :meth:`Episode.to_fragment` 把情景经历变成巩固管线可直接消费的片段
  （``consolidate()`` 读取 memory_items 中 ``source_type <> 'CONSOLIDATION'``
  的行，因此 :func:`persist_episode` 写入的经历行天然可被巩固）。
- Agent3 ``memory_events``：:meth:`Episode.to_event_payload` 产出带
  title/summary/body 文本键的 payload（``extract_candidates`` 可扫描），
  并给出 ``suggested_dedup_key`` 供 ``ingest_event`` 幂等消费；
  :data:`PIPELINE_EPISTEMIC_TO_STORE` 与 Agent3 的 ``EPISTEMIC_STATUS_TO_STORE``
  词汇对齐（observed->USER_STATED / inferred->INFERRED / unconfirmed->UNKNOWN），
  另含 054 的 SOURCE_VERIFIED / DERIVED。
- 054 迁移：memory_items 已有 ``epistemic_status`` / ``conflict_group`` 列；
  经历行以 ``source_type='EPISODE_RECORD'``、``memory_type='EPISODE'`` 写入，
  阶段链与证据指针序列化进 ``source_ref``（jsonb），原始行只增不改不删。

纯逻辑部分（阶段模型、时间消耗、epistemic 标记、矛盾并存、回溯）不依赖数据库，
可直接单测；异步持久化层沿用 ``memory_lifecycle`` 的 asyncpg 连接风格。
已知缺口见 :data:`GAPS`。
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from uuid import UUID, uuid4

from amo_data.memory_lifecycle import (
    TRACEABLE_SOURCE_TABLES,
    ConflictGroup,
    FragmentEvent,
    SourcePointer,
    conflict_group_id,
    lowest_verification,
)

__all__ = [
    "EPISODE_ASPECTS",
    "EPISODE_MEMORY_TYPE",
    "EPISODE_SOURCE_TYPE",
    "DEFAULT_DOMAIN",
    "ENFORCE_DEMOTE_FROM",
    "EPISTEMIC_RANK",
    "EPISTEMIC_STATUSES",
    "EPISTEMIC_TO_VERIFICATION",
    "PIPELINE_EPISTEMIC_TO_STORE",
    "PROCESS_STAGE_LABELS",
    "PROCESS_STAGES",
    "Episode",
    "EpisodeDetail",
    "EpisodeSourceTrace",
    "IdempotentPersist",
    "StageRecord",
    "build_stage",
    "detail_is_firsthand",
    "enforce_epistemic_status",
    "episode_conflicts",
    "episode_request_hash",
    "fetch_episode_sources",
    "parse_timestamp",
    "persist_episode",
    "persist_episode_idempotent",
    "record_episode",
    "render_episode",
    "trace_episode_sources",
    "unreliable_details",
    "weakest_epistemic",
    "GAPS",
]


# ---------------------------------------------------------------------------
# 契约常量（与 054 迁移 / Agent3 / Agent5 对齐）
# ---------------------------------------------------------------------------

#: 054 memory_items.epistemic_status / facts.epistemic_status 的 CHECK 值。
EPISTEMIC_STATUSES: tuple[str, ...] = (
    "USER_STATED",
    "SOURCE_VERIFIED",
    "DERIVED",
    "INFERRED",
    "UNKNOWN",
)

#: epistemic_status 信任排序（越大越可信）。经历以用户亲述为最高证据；
#: DERIVED 表示由带指针的原始记录派生；INFERRED 是推断（含模型生成）；
#: UNKNOWN 最低。排序只用于"取最弱"的保守聚合，绝不用于自动提升。
EPISTEMIC_RANK: dict[str, int] = {
    "SOURCE_VERIFIED": 4,
    "USER_STATED": 4,
    "DERIVED": 3,
    "INFERRED": 2,
    "UNKNOWN": 1,
}

#: Agent3 管线词汇 -> 054 存储词汇。与 memory_events.EPISTEMIC_STATUS_TO_STORE
#: 对齐（observed/inferred/unconfirmed），并补 054 的 SOURCE_VERIFIED/DERIVED。
PIPELINE_EPISTEMIC_TO_STORE: dict[str, str] = {
    "observed": "USER_STATED",
    "inferred": "INFERRED",
    "unconfirmed": "UNKNOWN",
    "source_verified": "SOURCE_VERIFIED",
    "derived": "DERIVED",
}

#: epistemic_status -> memory_items.verification 的**保守**映射：
#: 自动记录绝不产出 CONFIRMED_*（是否确认由人工/存储层把关），
#: 聚合时经 Agent5 lowest_verification 取最弱，永不高于最弱证据。
EPISTEMIC_TO_VERIFICATION: dict[str, str] = {
    "USER_STATED": "OBSERVED",
    "SOURCE_VERIFIED": "OBSERVED",
    "DERIVED": "INFERRED",
    "INFERRED": "INFERRED",
    "UNKNOWN": "UNCONFIRMED",
}

#: 模型生成内容绝不允许达到的 epistemic_status（:func:`enforce_epistemic_status`
#: 把这些状态降级为 INFERRED）。
ENFORCE_DEMOTE_FROM: frozenset[str] = frozenset({"USER_STATED", "SOURCE_VERIFIED"})

#: 过程阶段（v4.0 §6/§7）：想法产生->意愿形成->计划决定->准备->实际行动->
#: 环境反馈->行动结果->事后感受->下一次决定。顺序即因果期望序。
PROCESS_STAGES: tuple[str, ...] = (
    "idea",
    "intention",
    "plan",
    "prepare",
    "act",
    "feedback",
    "result",
    "feeling",
    "next_decision",
)

PROCESS_STAGE_LABELS: dict[str, str] = {
    "idea": "想法产生",
    "intention": "意愿形成",
    "plan": "计划决定",
    "prepare": "准备",
    "act": "实际行动",
    "feedback": "环境反馈",
    "result": "行动结果",
    "feeling": "事后感受",
    "next_decision": "下一次决定",
}

#: v4.0 §6 情景经历的八个 aspect（去咖啡店例子的全过程字段）。
#: 自定义 aspect 亦允许（record_episode 的 details 参数）。
EPISODE_ASPECTS: tuple[str, ...] = (
    "why",                # 为什么想去
    "pre_state",          # 出发前状态
    "choice",             # 选了哪家
    "duration",           # 花多久（用户口径；阶段真实耗时见 StageRecord）
    "actions",            # 到店做了什么
    "feeling",            # 实际感受
    "worth_revisiting",   # 是否值得再去
    "future_influence",   # 有没有影响以后选择
)

EPISODE_SOURCE_TYPE = "EPISODE_RECORD"
EPISODE_MEMORY_TYPE = "EPISODE"

#: memory_items 中经历行可被 Agent5 巩固管线消费（source_type <> 'CONSOLIDATION'
#: 即入选 fragment）；source_type 取值与既有 'CONSOLIDATION' 家族区分。
DEFAULT_DOMAIN = "GENERAL"

# timeline_events/memory_items 的正文列名（回溯原文时用）。
_BODY_COLUMN: dict[str, str] = {"memory_items": "content", "timeline_events": "narrative"}


# ---------------------------------------------------------------------------
# 纯逻辑：时间戳 / epistemic 守卫
# ---------------------------------------------------------------------------


def parse_timestamp(value: object) -> datetime | None:
    """宽松解析 ISO 时间戳（datetime 或字符串；'Z' 视为 UTC；naive 按 UTC）。

    无法解析返回 None——时间未知是允许的不确定状态，不抛错、不猜测。
    """
    if value is None:
        return None
    if isinstance(value, datetime):
        stamp = value
    else:
        text = str(value).strip()
        if not text:
            return None
        try:
            stamp = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp.astimezone(timezone.utc)


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat()


def enforce_epistemic_status(status: str, *, model_generated: bool = False) -> str:
    """epistemic_status 守卫：模型生成的内容绝不保留 USER_STATED/SOURCE_VERIFIED。

    这是 v4.0"不能把模型生成的细节当真实经历"的硬边界：调用方即使误标，
    ``model_generated=True`` 的细节也会被强制降级为 INFERRED（推断），
    由下游（is_firsthand / unreliable_details / 渲染告警）继续隔离。
    """
    status = str(status or "UNKNOWN").upper()
    if status not in EPISTEMIC_STATUSES:
        raise ValueError(f"unknown epistemic_status: {status!r}; expected {EPISTEMIC_STATUSES}")
    if model_generated and status in ENFORCE_DEMOTE_FROM:
        return "INFERRED"
    return status


def weakest_epistemic(statuses: Sequence[str]) -> str:
    """保守聚合：取最弱 epistemic_status（空输入 -> UNKNOWN）。"""
    statuses = [str(s).upper() for s in statuses if s]
    if not statuses:
        return "UNKNOWN"
    weakest = min(EPISTEMIC_RANK.get(s, 0) for s in statuses)
    if weakest == 0:
        return "UNKNOWN"
    return next(s for s in statuses if EPISTEMIC_RANK.get(s, 0) == weakest)


# ---------------------------------------------------------------------------
# 数据模型：阶段 / 细节 / 情景经历
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class StageRecord:
    """过程阶段的一条记录：阶段名 + 真实时间戳 + 时间消耗 + epistemic 标记。

    - ``started_at``/``ended_at``：ISO-8601 UTC 字符串；可为 None（时间未知，
      是允许的不确定状态，不猜测、不补造）。
    - ``duration_seconds``：真实时间消耗（秒）。缺省时由时间戳相减得出；
      显式值与时间戳推算不一致时保留显式值并置 ``duration_conflict``
      （矛盾并存，不静默修正）。负值在构造时拒绝。
    - ``epistemic_status``：该阶段陈述的认识论状态（054 词汇）。
      INFERRED/UNKNOWN 的耗时视为估计（``duration_is_estimate``）。
    - ``time_anomaly``：时间异常标注（如 end 早于 start），保留原始值。
    - ``source_pointer``：本阶段证据的回链（可回溯原文）。
    """

    stage: str
    started_at: str | None = None
    ended_at: str | None = None
    duration_seconds: float | None = None
    epistemic_status: str = "UNKNOWN"
    note: str | None = None
    source_pointer: SourcePointer | None = None
    time_anomaly: str | None = None
    duration_conflict: bool = False

    @property
    def has_timestamps(self) -> bool:
        return self.started_at is not None

    @property
    def duration_known(self) -> bool:
        return self.duration_seconds is not None

    @property
    def duration_is_estimate(self) -> bool:
        """耗时不是用户/来源确认的真实消耗，而是推断或未知（估计值）。"""
        return self.duration_known and self.epistemic_status in {"INFERRED", "UNKNOWN"}

    def to_dict(self) -> dict[str, object]:
        return {
            "stage": self.stage,
            "started_at": self.started_at,
            "ended_at": self.ended_at,
            "duration_seconds": self.duration_seconds,
            "epistemic_status": self.epistemic_status,
            "note": self.note,
            "source_pointer": self.source_pointer.to_dict() if self.source_pointer else None,
            "time_anomaly": self.time_anomaly,
            "duration_conflict": self.duration_conflict,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> "StageRecord":
        pointer = data.get("source_pointer")
        return cls(
            stage=str(data.get("stage") or ""),
            started_at=data.get("started_at"),  # type: ignore[arg-type]
            ended_at=data.get("ended_at"),  # type: ignore[arg-type]
            duration_seconds=(  # type: ignore[arg-type]
                float(data["duration_seconds"])
                if data.get("duration_seconds") is not None
                else None
            ),
            epistemic_status=str(data.get("epistemic_status") or "UNKNOWN"),
            note=data.get("note"),  # type: ignore[arg-type]
            source_pointer=(
                SourcePointer.from_dict(pointer)
                if isinstance(pointer, Mapping)
                else None
            ),
            time_anomaly=data.get("time_anomaly"),  # type: ignore[arg-type]
            duration_conflict=bool(data.get("duration_conflict") or False),
        )


@dataclass(frozen=True)
class EpisodeDetail:
    """经历的一个 aspect 级细节（为什么/选了哪家/感受……）。

    - ``epistemic_status``：054 词汇；INFERRED/UNKNOWN 的细节不得当真实经历。
    - ``uncertain``：显式不确定标记（如"大概""也许"）。
    - ``model_generated``：模型生成细节——构造时强制降级为 INFERRED，
      且 :func:`detail_is_firsthand` 永远为 False。
    - ``conflict_group``：与同 aspect 的矛盾细节共享的组 id（并存不覆盖）。
    - ``source_pointer`` / ``excerpt``：原始证据回链与原文摘录。
    """

    aspect: str
    value: str
    epistemic_status: str = "UNKNOWN"
    confidence: float | None = None
    uncertain: bool = False
    model_generated: bool = False
    conflict_group: str | None = None
    source_pointer: SourcePointer | None = None
    excerpt: str | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "aspect": self.aspect,
            "value": self.value,
            "epistemic_status": self.epistemic_status,
            "confidence": self.confidence,
            "uncertain": self.uncertain,
            "model_generated": self.model_generated,
            "conflict_group": self.conflict_group,
            "source_pointer": self.source_pointer.to_dict() if self.source_pointer else None,
            "excerpt": self.excerpt,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> "EpisodeDetail":
        pointer = data.get("source_pointer")
        confidence = data.get("confidence")
        return cls(
            aspect=str(data.get("aspect") or ""),
            value=str(data.get("value") or ""),
            epistemic_status=str(data.get("epistemic_status") or "UNKNOWN"),
            confidence=float(confidence) if confidence is not None else None,  # type: ignore[arg-type]
            uncertain=bool(data.get("uncertain") or False),
            model_generated=bool(data.get("model_generated") or False),
            conflict_group=data.get("conflict_group"),  # type: ignore[arg-type]
            source_pointer=(
                SourcePointer.from_dict(pointer) if isinstance(pointer, Mapping) else None
            ),
            excerpt=data.get("excerpt"),  # type: ignore[arg-type]
        )


def _parse_uuid(value: object) -> UUID | None:
    if value is None:
        return None
    try:
        return value if isinstance(value, UUID) else UUID(str(value))
    except (TypeError, ValueError):
        return None


def _coerce_pointer(value: object) -> SourcePointer | None:
    if value is None:
        return None
    if isinstance(value, SourcePointer):
        return value
    if isinstance(value, Mapping):
        return SourcePointer.from_dict(value)
    raise TypeError(f"cannot coerce source pointer: {value!r}")


def _dedup_pointers(pointers: Sequence[SourcePointer]) -> tuple[SourcePointer, ...]:
    seen: set[tuple[str, str]] = set()
    out: list[SourcePointer] = []
    for pointer in pointers:
        key = (pointer.source_table, pointer.source_id)
        if key in seen:
            continue
        seen.add(key)
        out.append(pointer)
    return tuple(out)


@dataclass(frozen=True)
class Episode:
    """一段完整的情景经历（v4.0 §6/§7：过程 + 细节 + 证据 + 认识论标记）。

    不可变：修正/补充以新经历或新 revision 追加（原始证据只增不改不删，§6）。
    """

    episode_id: str
    title: str
    owner_entity_id: str | None
    domain: str | None
    stages: tuple[StageRecord, ...]
    details: tuple[EpisodeDetail, ...]
    source_pointers: tuple[SourcePointer, ...]
    recorded_at: str | None = None
    partition: str = "GROWTH"
    visibility: str = "PRIVATE"
    model_synthesized: bool = False

    # -- 过程阶段 ------------------------------------------------------------

    @property
    def ordered_stages(self) -> tuple[StageRecord, ...]:
        """按因果期望序（PROCESS_STAGES）排序；同名阶段保持稳定次序。"""
        order = {name: index for index, name in enumerate(PROCESS_STAGES)}
        return tuple(sorted(self.stages, key=lambda s: order.get(s.stage, len(order))))

    @property
    def missing_stages(self) -> tuple[str, ...]:
        """未覆盖的过程阶段（经历允许不经过全部阶段，只标注不补造）。"""
        present = {stage.stage for stage in self.stages}
        return tuple(name for name in PROCESS_STAGES if name not in present)

    # -- 时间消耗 ------------------------------------------------------------

    def _stage_bounds(self) -> tuple[datetime | None, datetime | None]:
        starts = [parse_timestamp(s.started_at) for s in self.stages]
        ends = [
            parse_timestamp(s.ended_at) or parse_timestamp(s.started_at) for s in self.stages
        ]
        starts = [t for t in starts if t is not None]
        ends = [t for t in ends if t is not None]
        if not starts or not ends:
            return None, None
        return min(starts), max(ends)

    @property
    def span_seconds(self) -> float | None:
        """整段经历的跨度（首个阶段开始 -> 末个阶段结束）；无时间戳为 None。"""
        first, last = self._stage_bounds()
        if first is None or last is None:
            return None
        return (last - first).total_seconds()

    @property
    def stage_duration_sum(self) -> float | None:
        """各阶段真实耗时合计；一个耗时都没有时为 None（全未知不假装 0）。"""
        known = [s.duration_seconds for s in self.stages if s.duration_seconds is not None]
        return sum(known) if known else None

    @property
    def duration_coverage(self) -> float | None:
        """已知耗时的阶段占比（0..1）；无阶段为 None。低于 1 说明耗时信息不全。"""
        if not self.stages:
            return None
        known = sum(1 for s in self.stages if s.duration_known)
        return known / len(self.stages)

    @property
    def event_start(self) -> str | None:
        first, _ = self._stage_bounds()
        return _iso(first) if first else None

    @property
    def event_end(self) -> str | None:
        _, last = self._stage_bounds()
        return _iso(last) if last else None

    def time_anomalies(self) -> tuple[str, ...]:
        """时间异常标注（保留原始数据，只标注不修正）：

        - 阶段自身异常（end 早于 start 等）；
        - 因果序违例：后面的过程阶段反而先开始（想法晚于行动等）；
        - 有结束无开始。
        """
        anomalies: list[str] = []
        for stage in self.stages:
            if stage.time_anomaly:
                anomalies.append(f"{stage.stage}: {stage.time_anomaly}")
            if stage.ended_at and not stage.started_at:
                anomalies.append(f"{stage.stage}: missing_start")
        order = {name: index for index, name in enumerate(PROCESS_STAGES)}
        known = [
            (order.get(stage.stage, len(order)), stage.stage, parse_timestamp(stage.started_at))
            for stage in self.stages
            if parse_timestamp(stage.started_at) is not None
        ]
        for i in range(len(known)):
            for j in range(i + 1, len(known)):
                order_i, name_i, start_i = known[i]
                order_j, name_j, start_j = known[j]
                if start_j is None or start_i is None:
                    continue
                if order_j > order_i and start_j < start_i:
                    anomalies.append(
                        f"causality: {name_j}(后段) started before {name_i}(前段)"
                    )
        return tuple(anomalies)

    # -- 认识论 / 矛盾 -------------------------------------------------------

    @property
    def epistemic_statuses(self) -> tuple[str, ...]:
        statuses = [s.epistemic_status for s in self.stages]
        statuses += [d.epistemic_status for d in self.details]
        return tuple(statuses)

    @property
    def weakest_epistemic(self) -> str:
        """整段经历的认识论水位 = 最弱环节（保守，绝不向上取）。"""
        return weakest_epistemic(self.epistemic_statuses)

    @property
    def is_firsthand(self) -> bool:
        """能否当**真实经历**使用。

        False 的情形（v4.0 硬边界）：整段为模型重构（model_synthesized），
        或全程没有任何 USER_STATED/SOURCE_VERIFIED 的阶段/细节（纯推断）。
        """
        if self.model_synthesized:
            return False
        return any(
            status in {"USER_STATED", "SOURCE_VERIFIED"} for status in self.epistemic_statuses
        )

    @property
    def verification(self) -> str:
        """映射到 memory_items.verification 的保守标签（经 Agent5 lowest_verification）。"""
        labels = [EPISTEMIC_TO_VERIFICATION.get(s, "UNCONFIRMED") for s in self.epistemic_statuses]
        return lowest_verification(labels)

    @property
    def conflict_groups(self) -> tuple[ConflictGroup, ...]:
        """同 aspect 不同取值的矛盾组（并存，不静默覆盖；复用 Agent5 语义）。"""
        return tuple(episode_conflicts(self))

    @property
    def has_conflicts(self) -> bool:
        return bool(self.conflict_groups)

    def aspect_values(self, aspect: str) -> tuple[EpisodeDetail, ...]:
        return tuple(d for d in self.details if d.aspect == aspect)

    def detail(self, aspect: str) -> EpisodeDetail | None:
        """某 aspect 的第一条细节（矛盾时只取第一条；全量用 aspect_values）。"""
        for detail in self.details:
            if detail.aspect == aspect:
                return detail
        return None

    @property
    def confidence(self) -> float | None:
        """细节置信度的最小值；任一细节无置信度则整体为 None（最低信任）。"""
        if not self.details:
            return None
        if any(d.confidence is None for d in self.details):
            return None
        return min(d.confidence for d in self.details)  # type: ignore[type-arg]

    def epistemic_profile(self) -> dict[str, object]:
        """认识论画像：各状态计数、最弱状态、是否真实经历、矛盾与不可信面。"""
        counts: dict[str, int] = {status: 0 for status in EPISTEMIC_STATUSES}
        for status in self.epistemic_statuses:
            counts[status] = counts.get(status, 0) + 1
        return {
            "counts": counts,
            "weakest": self.weakest_epistemic,
            "is_firsthand": self.is_firsthand,
            "model_synthesized": self.model_synthesized,
            "has_conflicts": self.has_conflicts,
            "conflict_groups": [group.to_dict() for group in self.conflict_groups],
            "unreliable_aspects": sorted(
                {d.aspect for d in unreliable_details(self, include_episode_level=False)}
            ),
        }

    # -- 序列化 / 下游接口 ----------------------------------------------------

    def to_dict(self) -> dict[str, object]:
        return {
            "episode_id": self.episode_id,
            "title": self.title,
            "owner_entity_id": self.owner_entity_id,
            "domain": self.domain,
            "recorded_at": self.recorded_at,
            "partition": self.partition,
            "visibility": self.visibility,
            "model_synthesized": self.model_synthesized,
            "stages": [stage.to_dict() for stage in self.ordered_stages],
            "details": [detail.to_dict() for detail in self.details],
            "source_pointers": [p.to_dict() for p in self.source_pointers],
            "epistemic_profile": self.epistemic_profile(),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> "Episode":
        return cls(
            episode_id=str(data.get("episode_id") or ""),
            title=str(data.get("title") or ""),
            owner_entity_id=data.get("owner_entity_id"),  # type: ignore[arg-type]
            domain=data.get("domain"),  # type: ignore[arg-type]
            recorded_at=data.get("recorded_at"),  # type: ignore[arg-type]
            partition=str(data.get("partition") or "GROWTH"),
            visibility=str(data.get("visibility") or "PRIVATE"),
            model_synthesized=bool(data.get("model_synthesized") or False),
            stages=tuple(
                StageRecord.from_dict(item) for item in data.get("stages") or ()  # type: ignore[union-attr]
                if isinstance(item, Mapping)
            ),
            details=tuple(
                EpisodeDetail.from_dict(item)
                for item in data.get("details") or ()  # type: ignore[union-attr]
                if isinstance(item, Mapping)
            ),
            source_pointers=tuple(
                SourcePointer.from_dict(item)
                for item in data.get("source_pointers") or ()  # type: ignore[union-attr]
                if isinstance(item, Mapping)
            ),
        )

    def to_fragment(self) -> FragmentEvent:
        """变成 Agent5 巩固管线可消费的片段（consolidate() 的输入形态）。

        source_id 使用 episode_id；若经历已持久化到 memory_items，调用方应
        以返回的行 id 为准（见 persist_episode）。
        """
        return FragmentEvent(
            source_table="memory_items",
            source_id=self.episode_id,
            owner_entity_id=self.owner_entity_id,
            domain=self.domain or DEFAULT_DOMAIN,
            title=self.title,
            body=render_episode(self),
            recorded_at=self.recorded_at,
            confidence=self.confidence,
            verification=self.verification,
            visibility=self.visibility,
            partition=self.partition,
            source_type=EPISODE_SOURCE_TYPE,
            source_ref=json.dumps(
                {"source_type": EPISODE_SOURCE_TYPE, "episode_id": self.episode_id},
                ensure_ascii=False,
            ),
        )

    def to_event_payload(self) -> dict[str, object]:
        """变成 Agent3 事件管线可消费的 payload（ingest_event/extract_candidates）。

        payload 带 title/summary/body 文本键（extract_candidates 可扫描）；
        ``suggested_dedup_key`` 供 ingest_event 幂等消费；event_type 建议值
        由调用方最终决定（七类事件由 054 CHECK 约束）。
        """
        body = render_episode(self)
        has_stated = any(
            s in {"USER_STATED", "SOURCE_VERIFIED"} for s in self.epistemic_statuses
        )
        return {
            "episode_id": self.episode_id,
            "title": self.title,
            "summary": body[:300],
            "body": body,
            "stages": [stage.to_dict() for stage in self.ordered_stages],
            "details": [detail.to_dict() for detail in self.details],
            "source_pointers": [p.to_dict() for p in self.source_pointers],
            "epistemic_profile": self.epistemic_profile(),
            "owner_entity_id": self.owner_entity_id,
            "domain": self.domain,
            "recorded_at": self.recorded_at,
            "suggested_event_type": "ConversationTurn" if has_stated else "TaskCompleted",
            "suggested_dedup_key": f"episode:{self.episode_id}",
        }

    def to_memory_item_row(self, *, importance: int = 50) -> dict[str, object]:
        """memory_items 行形态（jsonb 字段已序列化为字符串）。

        epistemic_status/conflict_group 用 054 新增列；完整阶段链与证据指针
        存 source_ref（jsonb），保证摘要可回溯原文。
        """
        body = render_episode(self)
        precision = self._event_precision()
        clarity = self._clarity()
        conflict_group = self.conflict_groups[0].group_id if self.conflict_groups else None
        emotional = {
            "episodic": {
                "episode_id": self.episode_id,
                "span_seconds": self.span_seconds,
                "duration_coverage": self.duration_coverage,
                "feeling": (self.detail("feeling").value if self.detail("feeling") else None),
                "worth_revisiting": (
                    self.detail("worth_revisiting").value if self.detail("worth_revisiting") else None
                ),
                "model_synthesized": self.model_synthesized,
            }
        }
        return {
            "owner_entity_id": self.owner_entity_id,
            "memory_type": EPISODE_MEMORY_TYPE,
            "domain": self.domain or DEFAULT_DOMAIN,
            "title": self.title,
            "summary": body[:300],
            "content": body,
            "event_precision": precision,
            "event_start": self.event_start,
            "event_end": self.event_end,
            "clarity": clarity,
            "importance": importance,
            "emotional_context": json.dumps(emotional, ensure_ascii=False),
            "partition": self.partition,
            "visibility": self.visibility,
            "verification": self.verification,
            "confidence": self.confidence,
            "source_type": EPISODE_SOURCE_TYPE,
            "source_ref": json.dumps(self.to_dict(), ensure_ascii=False),
            "epistemic_status": self.weakest_epistemic,
            "conflict_group": conflict_group,
            "recorded_at": self.recorded_at,
        }

    def _event_precision(self) -> str:
        # memory_items.event_precision 无 UNKNOWN；有完整精确时间戳才用
        # DATETIME，否则 RANGE（与 Agent5 摘要同策略：取最少误导的合法值）。
        if self.stages and all(
            s.started_at and s.ended_at for s in self.stages
        ):
            return "DATETIME"
        return "RANGE"

    def _clarity(self) -> str:
        if self.model_synthesized:
            return "VAGUE"
        has_time = any(s.has_timestamps for s in self.stages)
        if self.is_firsthand and has_time:
            return "CLEAR"
        if has_time:
            return "PARTIAL"
        return "UNKNOWN"


@dataclass(frozen=True)
class EpisodeSourceTrace:
    """经历回溯原文的结果（§2.3 回溯语义在情景层的应用）。"""

    episode_id: str
    found: list[dict[str, object]]
    missing: list[SourcePointer]

    @property
    def broken_links(self) -> bool:
        return bool(self.missing)

    @property
    def complete(self) -> bool:
        return not self.missing


# ---------------------------------------------------------------------------
# 纯逻辑：构造阶段 / 记录经历
# ---------------------------------------------------------------------------

_DURATION_CONFLICT_TOLERANCE_SECONDS = 1.0


def build_stage(
    stage: str,
    *,
    started_at: object = None,
    ended_at: object = None,
    duration_seconds: object = None,
    epistemic_status: str = "UNKNOWN",
    note: str | None = None,
    source_pointer: object = None,
) -> StageRecord:
    """构造一个过程阶段记录（纯逻辑；校验 + 时间消耗解析）。

    - ``stage`` 必须是 :data:`PROCESS_STAGES` 之一；
    - 显式 ``duration_seconds`` 不得为负（ValueError）；
    - 未给耗时时由 started_at/ended_at 推算；两者并存且相差超过 1s 时
      保留显式值并置 ``duration_conflict=True``（矛盾并存，不静默修正）；
    - end 早于 start：保留原始值并标注 ``time_anomaly='end_before_start'``；
    - 时间未知：duration 为 None（允许的不确定状态）。
    """
    if stage not in PROCESS_STAGES:
        raise ValueError(
            f"unknown process stage: {stage!r}; expected one of {PROCESS_STAGES}"
        )
    status = enforce_epistemic_status(epistemic_status)
    start = parse_timestamp(started_at)
    end = parse_timestamp(ended_at)

    anomaly: str | None = None
    if start and end and end < start:
        anomaly = "end_before_start"

    duration: float | None = None
    duration_conflict = False
    if duration_seconds is not None:
        duration = float(duration_seconds)
        if duration < 0:
            raise ValueError(f"negative duration_seconds for stage {stage!r}: {duration}")
    if duration is None and start and end:
        duration = (end - start).total_seconds()
    if (
        duration_seconds is not None
        and start
        and end
        and abs((end - start).total_seconds() - float(duration_seconds))
        > _DURATION_CONFLICT_TOLERANCE_SECONDS
    ):
        # 显式自报耗时与时间戳推算不符：两者都是"经历"，并存标注。
        duration_conflict = True

    return StageRecord(
        stage=stage,
        started_at=_iso(start) if start else None,
        ended_at=_iso(end) if end else None,
        duration_seconds=duration,
        epistemic_status=status,
        note=note,
        source_pointer=_coerce_pointer(source_pointer),
        time_anomaly=anomaly,
        duration_conflict=duration_conflict,
    )


def _coerce_detail(value: object, *, default_status: str) -> EpisodeDetail:
    if isinstance(value, EpisodeDetail):
        return value
    if isinstance(value, str):
        value = {"aspect": "custom", "value": value}
    if not isinstance(value, Mapping):
        raise TypeError(f"cannot coerce episode detail: {value!r}")
    aspect = str(value.get("aspect") or "custom")
    detail = EpisodeDetail(
        aspect=aspect,
        value=str(value.get("value") or ""),
        epistemic_status=str(value.get("epistemic_status") or default_status),
        confidence=(
            float(value["confidence"]) if value.get("confidence") is not None else None  # type: ignore[arg-type]
        ),
        uncertain=bool(value.get("uncertain") or False),
        model_generated=bool(value.get("model_generated") or False),
        conflict_group=value.get("conflict_group"),  # type: ignore[arg-type]
        source_pointer=_coerce_pointer(value.get("source_pointer")),
        excerpt=value.get("excerpt"),  # type: ignore[arg-type]
    )
    return replace(
        detail,
        epistemic_status=enforce_epistemic_status(
            detail.epistemic_status, model_generated=detail.model_generated
        ),
    )


def _coerce_stage(value: object) -> StageRecord:
    if isinstance(value, StageRecord):
        return value
    if not isinstance(value, Mapping):
        raise TypeError(f"cannot coerce stage record: {value!r}")
    return build_stage(
        str(value.get("stage") or ""),
        started_at=value.get("started_at"),
        ended_at=value.get("ended_at"),
        duration_seconds=value.get("duration_seconds"),
        epistemic_status=str(value.get("epistemic_status") or "UNKNOWN"),
        note=value.get("note"),  # type: ignore[arg-type]
        source_pointer=value.get("source_pointer"),
    )


def record_episode(
    *,
    title: str,
    owner_entity_id: str | None = None,
    domain: str | None = None,
    why: object = None,
    pre_state: object = None,
    choice: object = None,
    duration: object = None,
    actions: object = None,
    feeling: object = None,
    worth_revisiting: object = None,
    future_influence: object = None,
    details: Sequence[object] = (),
    stages: Sequence[object] = (),
    source_pointers: Sequence[object] = (),
    recorded_at: object = None,
    partition: str = "GROWTH",
    visibility: str = "PRIVATE",
    model_synthesized: bool = False,
    episode_id: str | None = None,
    default_detail_status: str = "USER_STATED",
) -> Episode:
    """记录一段情景经历的全过程（v4.0 §6/§7 的入口）。

    八个 aspect 快捷参数（why/pre_state/choice/duration/actions/feeling/
    worth_revisiting/future_influence）与 ``details`` 序列均可传：

    - 纯字符串：视为用户亲述，默认 ``default_detail_status='USER_STATED'``
      （保守调用方可改为 'UNKNOWN'）；
    - Mapping/EpisodeDetail：可显式给 ``epistemic_status`` / ``uncertain`` /
      ``model_generated`` / ``source_pointer`` / ``excerpt``。

    认识论守卫：``model_generated=True`` 的细节即使声称 USER_STATED 也会被
    降级为 INFERRED（:func:`enforce_epistemic_status`），绝不当真实经历。

    矛盾治理：同 aspect 不同取值自动分配同一 ``conflict_group``（Agent5
    :func:`conflict_group_id`），全部细节并存保留，不静默覆盖。

    证据回链：显式 ``source_pointers`` 与阶段/细节内嵌指针自动去重合并，
    支持 :func:`trace_episode_sources` 回溯原文。
    """
    if not str(title or "").strip():
        raise ValueError("episode title must be a non-empty string")
    default_status = enforce_epistemic_status(default_detail_status)

    raw_details: list[EpisodeDetail] = []
    for aspect, value in (
        ("why", why),
        ("pre_state", pre_state),
        ("choice", choice),
        ("duration", duration),
        ("actions", actions),
        ("feeling", feeling),
        ("worth_revisiting", worth_revisiting),
        ("future_influence", future_influence),
    ):
        if value is None:
            continue
        if isinstance(value, str) or not isinstance(value, Mapping):
            raw_details.append(_coerce_detail({"aspect": aspect, "value": value},
                                                default_status=default_status))
        else:
            merged = dict(value)
            merged.setdefault("aspect", aspect)
            raw_details.append(_coerce_detail(merged, default_status=default_status))
    for value in details:
        raw_details.append(_coerce_detail(value, default_status=default_status))

    stage_records = tuple(_coerce_stage(value) for value in stages)

    episode_id_value = str(episode_id) if episode_id else f"ep-{uuid4().hex[:16]}"

    # 矛盾并存：同 aspect 不同取值 -> 同一 conflict_group（不覆盖、不裁决）。
    by_aspect: dict[str, list[EpisodeDetail]] = {}
    for detail in raw_details:
        by_aspect.setdefault(detail.aspect, []).append(detail)
    assigned: list[EpisodeDetail] = []
    for aspect, group in by_aspect.items():
        distinct = sorted({detail.value for detail in group})
        if len(distinct) >= 2:
            group_id = conflict_group_id(episode_id_value, aspect, distinct)
            assigned.extend(replace(detail, conflict_group=group_id) for detail in group)
        else:
            assigned.extend(group)
    final_details = tuple(assigned)

    # 证据回链自动收集：显式指针优先，再并入阶段/细节内嵌指针（去重保序）。
    pointers: list[SourcePointer] = [
        _coerce_pointer(value) for value in source_pointers  # type: ignore[misc]
    ]
    pointers = [p for p in pointers if p is not None]
    for stage in stage_records:
        if stage.source_pointer is not None:
            pointers.append(stage.source_pointer)
    for detail in final_details:
        if detail.source_pointer is not None:
            pointers.append(detail.source_pointer)

    recorded = parse_timestamp(recorded_at)
    return Episode(
        episode_id=episode_id_value,
        title=str(title),
        owner_entity_id=str(owner_entity_id) if owner_entity_id else None,
        domain=str(domain) if domain else None,
        stages=stage_records,
        details=final_details,
        source_pointers=_dedup_pointers(pointers),
        recorded_at=_iso(recorded) if recorded else None,
        partition=partition,
        visibility=visibility,
        model_synthesized=bool(model_synthesized),
    )


# ---------------------------------------------------------------------------
# 纯逻辑：矛盾 / 可信性 / 回溯 / 渲染
# ---------------------------------------------------------------------------


def episode_conflicts(episode: Episode) -> list[ConflictGroup]:
    """同 aspect 不同取值的矛盾组（并存；member_ids 形如 ``aspect#序号``）。

    重复值（相同取值的冗余细节）不算矛盾，交给去重/合并逻辑。
    """
    by_aspect: dict[str, list[tuple[int, EpisodeDetail]]] = {}
    for index, detail in enumerate(episode.details):
        by_aspect.setdefault(detail.aspect, []).append((index, detail))

    groups: list[ConflictGroup] = []
    for aspect, members in sorted(by_aspect.items()):
        distinct = sorted({detail.value for _, detail in members})
        if len(distinct) < 2:
            continue
        member_ids = [f"{aspect}#{index}" for index, _ in sorted(members)]
        groups.append(
            ConflictGroup(
                group_id=conflict_group_id(episode.episode_id, aspect, distinct),
                subject_id=episode.episode_id,
                predicate=aspect,
                domain=episode.domain,
                member_ids=tuple(member_ids),
            )
        )
    return groups


def detail_is_firsthand(detail: EpisodeDetail, *, episode_firsthand: bool = True) -> bool:
    """单条细节能否当真实经历呈现。

    False：模型生成；INFERRED/UNKNOWN；DERIVED 但无原始证据回链（无来源的
    派生不算证据）；或整段经历为模型重构。
    """
    if not episode_firsthand or detail.model_generated:
        return False
    if detail.epistemic_status in {"USER_STATED", "SOURCE_VERIFIED"}:
        return True
    if detail.epistemic_status == "DERIVED":
        return detail.source_pointer is not None
    return False


def unreliable_details(
    episode: Episode, *, include_episode_level: bool = True
) -> tuple[EpisodeDetail, ...]:
    """不得当真实经历呈现的细节（INFERRED/UNKNOWN/模型生成/无证据 DERIVED）。

    ``include_episode_level=True`` 时，整段模型重构的经历其全部细节均列入。
    """
    episode_firsthand = episode.is_firsthand if include_episode_level else (
        not episode.model_synthesized
    )
    return tuple(
        detail
        for detail in episode.details
        if not detail_is_firsthand(detail, episode_firsthand=episode_firsthand)
    )


def render_episode(episode: Episode, *, max_detail_chars: int = 160) -> str:
    """把经历渲染为可回溯的叙述文本（巩固/事件管线消费；摘要回溯原文的载体）。

    输出包含：阶段时间线（时间戳 + 真实耗时 + epistemic 标记）、各 aspect
    细节（状态 + 不确定/矛盾标注）、证据指针清单、时间异常与模型重构告警。
    渲染是确定性的（不含当前时间），便于测试与幂等比对。
    """
    lines: list[str] = []
    header = (
        f"[episode {episode.episode_id}] {episode.title} "
        f"(recorded_at={episode.recorded_at or 'unknown'}, partition={episode.partition}, "
        f"visibility={episode.visibility}, model_synthesized={episode.model_synthesized})"
    )
    lines.append(header)

    lines.append("-- 过程阶段（想法产生->…->下一次决定）--")
    if episode.ordered_stages:
        for stage in episode.ordered_stages:
            label = PROCESS_STAGE_LABELS.get(stage.stage, stage.stage)
            start = stage.started_at or "时间未知"
            end = f" -> {stage.ended_at}" if stage.ended_at else ""
            if stage.duration_known:
                cost = f"耗时 {stage.duration_seconds:g}s"
                if stage.duration_is_estimate:
                    cost += "(估计)"
                if stage.duration_conflict:
                    cost += "(与时间戳推算矛盾，并存)"
            else:
                cost = "耗时未知"
            anomaly = f" ⚠{stage.time_anomaly}" if stage.time_anomaly else ""
            pointer = (
                f" [证据 {stage.source_pointer.source_table}:"
                f"{stage.source_pointer.source_id}]"
                if stage.source_pointer
                else ""
            )
            note = f" —— {stage.note}" if stage.note else ""
            lines.append(
                f"- {label}({stage.stage}): {start}{end}, {cost} "
                f"[{stage.epistemic_status}]{anomaly}{pointer}{note}"
            )
    else:
        lines.append("- （未记录阶段）")
    if episode.missing_stages:
        lines.append(f"- 未覆盖阶段: {', '.join(episode.missing_stages)}（允许，不补造）")

    lines.append("-- 经历细节 --")
    if episode.details:
        for detail in episode.details:
            excerpt = detail.value
            if len(excerpt) > max_detail_chars:
                excerpt = excerpt[:max_detail_chars] + "…"
            flags: list[str] = []
            if detail.uncertain:
                flags.append("不确定")
            if detail.model_generated:
                flags.append("模型生成")
            if detail.conflict_group:
                flags.append(f"矛盾组 {detail.conflict_group}")
            if not detail_is_firsthand(
                detail, episode_firsthand=not episode.model_synthesized
            ):
                flags.append("非真实经历，不得当作用户经历陈述")
            confidence = f", conf={detail.confidence:g}" if detail.confidence is not None else ""
            pointer = (
                f" [证据 {detail.source_pointer.source_table}:{detail.source_pointer.source_id}]"
                if detail.source_pointer
                else ""
            )
            excerpt_flag = f"（{', '.join(flags)}）" if flags else ""
            lines.append(
                f"- {detail.aspect} = {excerpt} [{detail.epistemic_status}{confidence}]"
                f"{excerpt_flag}{pointer}"
            )
    else:
        lines.append("- （无细节）")

    groups = episode.conflict_groups
    if groups:
        lines.append("-- 矛盾并存（未裁决，均保留）--")
        for group in groups:
            lines.append(
                f"- {group.predicate}: {len(group.member_ids)} 个取值并存 "
                f"[{group.group_id}]（{', '.join(group.member_ids)}）"
            )

    if episode.source_pointers:
        lines.append("-- 证据指针（可回溯原文）--")
        for pointer in episode.source_pointers:
            stamp = f" @ {pointer.recorded_at}" if pointer.recorded_at else ""
            label = f" {pointer.label}" if pointer.label else ""
            lines.append(f"- {pointer.source_table}:{pointer.source_id}{stamp}{label}")

    anomalies = episode.time_anomalies()
    if anomalies:
        lines.append("-- 时间异常（标注，不修正）--")
        lines.extend(f"- {item}" for item in anomalies)

    if episode.span_seconds is not None or episode.stage_duration_sum is not None:
        coverage = episode.duration_coverage
        coverage_text = f"{coverage:.0%}" if coverage is not None else "未知"
        lines.append(
            f"总耗时: span={episode.span_seconds if episode.span_seconds is not None else '未知'}s, "
            f"阶段耗时合计={episode.stage_duration_sum if episode.stage_duration_sum is not None else '未知'}s, "
            f"已知耗时阶段占比={coverage_text}"
        )
    if episode.model_synthesized:
        lines.append("⚠ 本经历为模型重构，不得当作真实经历（v4.0 硬边界）")
    return "\n".join(lines)


def trace_episode_sources(
    episode: Episode,
    resolver=None,
) -> EpisodeSourceTrace:
    """把经历回溯到原始证据（§2.3 回溯语义；缺原文时标注 broken_links）。

    ``resolver`` 把 :class:`SourcePointer` 映射为原始行（dict/Mapping）；
    原文缺失时返回 None -> 计入 ``missing``（原始证据只增不删，缺失即事故）。
    不给 resolver 时返回指针本身，仍可证明证据链完整。
    """
    found: list[dict[str, object]] = []
    missing: list[SourcePointer] = []
    for pointer in episode.source_pointers:
        if resolver is None:
            found.append(dict(pointer.to_dict()))
            continue
        row = resolver(pointer)
        if row is None:
            missing.append(pointer)
        else:
            found.append(dict(row))
    return EpisodeSourceTrace(
        episode_id=episode.episode_id,
        found=found,
        missing=missing,
    )


# ---------------------------------------------------------------------------
# 异步持久化层（asyncpg 连接；与 memory_lifecycle / memory_events 同风格）
# ---------------------------------------------------------------------------

_INSERT_SQL = """
INSERT INTO memory_items (
    owner_entity_id, memory_type, domain, title, summary, content,
    event_precision, event_start, event_end, clarity, importance,
    emotional_context, partition, visibility, verification, confidence,
    source_type, source_ref, epistemic_status, conflict_group, recorded_at
) VALUES (
    $1, $2, $3, $4, $5, $6,
    $7, $8::timestamptz, $9::timestamptz, $10, $11,
    $12::jsonb, $13, $14, $15, $16,
    $17, $18, $19, $20,
    COALESCE($21::timestamptz, now())
) RETURNING id
"""


async def persist_episode(conn, episode: Episode, *, owner_entity_id: str | None = None) -> str:
    """把经历写入 memory_items（source_type='EPISODE_RECORD'），返回行 id。

    - owner 取 ``owner_entity_id`` 参数或 :attr:`Episode.owner_entity_id`；
      两者皆无则 ValueError（memory_items.owner_entity_id NOT NULL）。
    - 只 INSERT，不 UPDATE/DELETE 任何既有行；重复写入由调用方以
      dedup/episode_id 控制（本层不做幂等，事件管线侧有 dedup_key 机制）。
    - 需要 054 迁移（epistemic_status/conflict_group 列）；旧 schema 上会报错，
      这是有意的显式失败（见 GAPS）。
    """
    owner = _parse_uuid(owner_entity_id or episode.owner_entity_id)
    if owner is None:
        raise ValueError(
            "persist_episode requires an owner_entity_id (uuid) on the episode or argument"
        )
    row = episode.to_memory_item_row()
    recorded = parse_timestamp(row["recorded_at"])
    # asyncpg 对 $n::timestamptz 参数要求 datetime 对象（ISO 字符串会 DataError）。
    event_start = parse_timestamp(row["event_start"])
    event_end = parse_timestamp(row["event_end"])
    params = (
        owner,
        row["memory_type"],
        row["domain"],
        row["title"],
        row["summary"],
        row["content"],
        row["event_precision"],
        event_start,
        event_end,
        row["clarity"],
        row["importance"],
        row["emotional_context"],
        row["partition"],
        row["visibility"],
        row["verification"],
        row["confidence"],
        row["source_type"],
        row["source_ref"],
        row["epistemic_status"],
        row["conflict_group"],
        recorded,
    )
    record = await conn.fetchrow(_INSERT_SQL, *params)
    if record is None:
        raise RuntimeError("persist_episode: INSERT RETURNING produced no row")
    return str(record["id"])


def episode_request_hash(payload: Mapping[str, Any]) -> str:
    """幂等载荷哈希（与 write_routes 的 request_hash 同语义）。

    规范化 JSON（sort_keys + 紧凑分隔符）后 sha256；``dedup_key`` /
    ``idempotency_key`` 本身不参与哈希——同一 dedup_key 配不同内容应判
    ``idempotency_key_payload_mismatch``（409），而不是静默复用旧行。
    """
    material = {
        key: value
        for key, value in dict(payload).items()
        if key not in {"dedup_key", "idempotency_key"}
    }
    canonical = json.dumps(
        material, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class IdempotentPersist:
    """幂等持久化结果：created=False 表示命中既有行（未新增）。"""

    memory_item_id: str | None
    created: bool
    existing_request_hash: str | None = None


_INSERT_IDEMPOTENT_SQL = """
INSERT INTO memory_items (
    owner_entity_id, memory_type, domain, title, summary, content,
    event_precision, event_start, event_end, clarity, importance,
    emotional_context, partition, visibility, verification, confidence,
    source_type, source_ref, epistemic_status, conflict_group, recorded_at,
    idempotency_key, request_hash
) VALUES (
    $1, $2, $3, $4, $5, $6,
    $7, $8::timestamptz, $9::timestamptz, $10, $11,
    $12::jsonb, $13, $14, $15, $16,
    $17, $18, $19, $20,
    COALESCE($21::timestamptz, now()),
    $22, $23
)
ON CONFLICT (owner_entity_id, idempotency_key)
    WHERE idempotency_key IS NOT NULL
DO NOTHING
RETURNING id
"""

_SELECT_IDEMPOTENT_SQL = """
SELECT id, request_hash
FROM memory_items
WHERE owner_entity_id = $1 AND idempotency_key = $2
"""


async def persist_episode_idempotent(
    conn,
    episode: Episode,
    *,
    owner_entity_id: str | None = None,
    idempotency_key: str,
    request_hash: str | None = None,
) -> IdempotentPersist:
    """按 idempotency_key 幂等写入经历行（011 的部分唯一索引语义）。

    流程与 write_routes.create_memory 一致：先查既有行（命中即返回
    ``created=False`` + 既有 request_hash，由调用方做 409 判定）；未命中
    则 INSERT ... ON CONFLICT DO NOTHING；并发冲突（RETURNING 空）再查
    一次。只 INSERT，绝不 UPDATE/DELETE 既有行。
    """
    owner = _parse_uuid(owner_entity_id or episode.owner_entity_id)
    if owner is None:
        raise ValueError(
            "persist_episode_idempotent requires an owner_entity_id (uuid)"
        )
    if not str(idempotency_key or "").strip():
        raise ValueError("persist_episode_idempotent requires a non-empty idempotency_key")

    existing = await conn.fetchrow(_SELECT_IDEMPOTENT_SQL, owner, str(idempotency_key))
    if existing is not None:
        return IdempotentPersist(
            memory_item_id=str(existing["id"]),
            created=False,
            existing_request_hash=existing["request_hash"],
        )

    row = episode.to_memory_item_row()
    recorded = parse_timestamp(row["recorded_at"])
    # asyncpg 对 $n::timestamptz 参数要求 datetime 对象（与 persist_episode 同）。
    event_start = parse_timestamp(row["event_start"])
    event_end = parse_timestamp(row["event_end"])
    params = (
        owner,
        row["memory_type"],
        row["domain"],
        row["title"],
        row["summary"],
        row["content"],
        row["event_precision"],
        event_start,
        event_end,
        row["clarity"],
        row["importance"],
        row["emotional_context"],
        row["partition"],
        row["visibility"],
        row["verification"],
        row["confidence"],
        row["source_type"],
        row["source_ref"],
        row["epistemic_status"],
        row["conflict_group"],
        recorded,
        str(idempotency_key),
        request_hash,
    )
    record = await conn.fetchrow(_INSERT_IDEMPOTENT_SQL, *params)
    if record is not None:
        return IdempotentPersist(memory_item_id=str(record["id"]), created=True)

    # 并发冲突：另一请求已用同一 key 写入。
    raced = await conn.fetchrow(_SELECT_IDEMPOTENT_SQL, owner, str(idempotency_key))
    if raced is None:
        raise RuntimeError("persist_episode_idempotent: conflict but no existing row found")
    return IdempotentPersist(
        memory_item_id=str(raced["id"]),
        created=False,
        existing_request_hash=raced["request_hash"],
    )


async def fetch_episode_sources(conn, episode: Episode) -> EpisodeSourceTrace:
    """按证据指针取回原始行（回溯原文）；缺失即 broken_links（§6 事故）。

    表名经 :data:`TRACEABLE_SOURCE_TABLES` 白名单校验后才允许内插进 SQL
    （与 Agent5 trace_summary 同策略）；指针 id 非法 uuid 视为缺失。
    """
    found: list[dict[str, object]] = []
    missing: list[SourcePointer] = []
    for pointer in episode.source_pointers:
        table = pointer.source_table
        if table not in TRACEABLE_SOURCE_TABLES:
            missing.append(pointer)
            continue
        source_id = _parse_uuid(pointer.source_id)
        if source_id is None:
            missing.append(pointer)
            continue
        body_column = _BODY_COLUMN[table]
        # noqa: S608 — 表名/列名来自模块内白名单常量，非用户输入
        sql = (
            f"SELECT id, title, {body_column} AS body, recorded_at "
            f"FROM {table} WHERE id = $1"
        )
        row = await conn.fetchrow(sql, source_id)
        if row is None:
            missing.append(pointer)
        else:
            found.append({key: row[key] for key in row.keys()})
    return EpisodeSourceTrace(
        episode_id=episode.episode_id,
        found=found,
        missing=missing,
    )


# ---------------------------------------------------------------------------
# 已知缺口
# ---------------------------------------------------------------------------

GAPS: list[str] = [
    "无专用 episodes/episode_stages 表：阶段链与细节序列化在 memory_items.source_ref "
    "jsonb 中，无法按阶段/aspect 做 SQL 级查询；需要新迁移才能支持阶段级检索。",
    "检索侧已接：record 会镜像 retrieval_documents（source_type='EPISODE'，含 "
    "zh_tokens），/v1/memory/retrieve 与 /v1/episodic/retrieve 均可召回；但证据包"
    "仍不按 epistemic_status 过滤/加权 INFERRED 细节（unreliable_details/is_firsthand "
    "已备好，待检索侧接线），镜像 zh_tokens 依赖 jieba 可用（缺失时仅 search_vector，"
    "可由 backfill_zh_tokens 后补）。",
    "向量召回依赖 retrieval_documents.embedding 列与本地语义编码器：两者任一缺失时 "
    "/v1/episodic/retrieve 自动降级为 FTS 单路（响应 vector.status 标注原因），"
    "embedding 由异步任务生成，新经历写入后非即时可向量召回。",
    "时间消耗仅支持秒级与显式时间戳；模糊耗时（『大概一小时』）只能以 "
    "duration aspect 细节（INFERRED/uncertain）表达，无法参与计算。",
    "矛盾裁决仍走 Agent5 人工确认流程：本模块只做并存标注（conflict_group），"
    "不自动选择哪个取值胜出。",
    "persist_episode 依赖 054 迁移列（epistemic_status/conflict_group）；"
    "persist_episode_idempotent 另依赖 011 迁移列（idempotency_key/request_hash）；"
    "未迁移的库上 INSERT 会显式失败（有意的 schema 契约）。",
    "fetch_episode_sources 只覆盖 TRACEABLE_SOURCE_TABLES（memory_items/"
    "timeline_events）；指向对话原文/文档的指针暂不可回溯，需扩展白名单。",
    "episode_id 为应用层字符串（ep-<hex>；有 dedup_key 时为确定性派生），持久化后 "
    "memory_items 行 id 是另一 uuid；to_fragment 的 source_id 需调用方在持久化后"
    "替换为行 id。",
]