"""V4-4 长程一致性验证：多日连续模拟 + 重启恢复 + 真实运行演示驱动。

验收条款（v4.0）→ 测试映射
---------------------------
1. 连续多轮普通聊天，不出现固定模板和机械客服腔
   -> :func:`test_multiturn_chat_no_template_no_cs_tone`
2. 相同人格在不同情绪和场景下仍保持身份稳定
   -> :func:`test_persona_stable_across_emotions_and_scenes`
3. 情绪变化能够追溯到实际模拟事件
   -> :func:`test_emotion_changes_traceable_to_simulated_events`
4. 自主活动具有动机、过程、结果和时间消耗
   -> :func:`test_autonomous_activity_has_motive_process_result_duration`
5. 临时改变计划能够解释原因
   -> :func:`test_plan_change_explains_reason_with_causal_event`
6. 历史经历可以被准确回忆，不能凭空补充
   -> :func:`test_recall_accurate_and_no_fabrication`
7. 系统重启后人格、关系、记忆、情绪和时间线能够恢复
   -> :func:`test_restart_restores_persona_relations_memory_emotion_timeline`
   -> :func:`test_restart_recovers_in_flight_activity`
8. 视觉生成能够保持同一角色的面部和身体比例
   -> :func:`test_visual_identity_consistent_across_scenes_and_restarts`
9. 关键判断：经历驱动而非随机（昨天影响今天 / 今天习惯影响明天 /
   说做记彼此一致 / 同种子完全可复现）
   -> :func:`test_yesterday_influences_today`
   -> :func:`test_habit_today_influences_tomorrow`
   -> :func:`test_habit_gap_when_walk_skipped`（加固：承接须基于真实昨日经历）
   -> :func:`test_say_do_remember_consistency`
   -> :func:`test_same_seed_full_determinism`
10. （附加）事件队列遵循 054 契约（dedup 幂等、状态机、退避、滞留恢复）
    -> :func:`test_event_queue_follows_054_state_machine`
11. （附加）日终归并保留来源指针（memory_lifecycle 集成）
    -> :func:`test_consolidation_preserves_source_pointers`

设计原则（用户验收的关键判断）
------------------------------
* **经历驱动，不靠随机**：所有情绪增量、动机、计划变更、回忆都由
  「事件 → 规则 → 状态变化」的因果链产生，每条变化记录 cause_event_id；
  文本变体选择用 ``sha256(seed+内容)`` 取模，同一 seed 全程可复现；
  事件/记忆/活动 id 全部为确定性计数器，不存在运行间随机源。
* **真实数据层逻辑**：候选提取/策略门（memory_events）、查询解析/RRF 融合/
  重排/拒答/证据包（memory_retrieval）、归并规划/摘要构建/溯源链/冲突分组/
  过期标注（memory_lifecycle）全部调用**已落地的真实模块纯函数**；只有
  DB 行读取用内存语料桩替代（与 test_memory_*_unit.py 的脚本化假连接同一思路）。
* **未落地模块用接口桩**：persona_state(V4-1)/motivation(V4-2)/
  episodic_memory(V4-3) 尚未落地时，用本文件内的接口桩顶替，
  :func:`resolve_v4_backends` 会探测真实模块并记录后端来源；
  真实模块落地后按桩 docstring 中的契约替换即可。

运行::

    docker exec amo-tests sh -c \\
      "cd /repo && PYTHONPATH=src python -m pytest -q tests/test_longrun_consistency.py"
"""

from __future__ import annotations

import hashlib
import importlib
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

from amo_data.memory_events import (
    EVENT_TYPES,
    backoff_seconds,
    can_transition,
    extract_candidates,
    policy_gate,
)
from amo_data.memory_lifecycle import (
    annotate_expiry,
    build_summary,
    group_conflicting_facts,
    normalize_fragment,
    plan_consolidation,
    trace_source_chain,
)
from amo_data.memory_retrieval import (
    RetrievalCandidate,
    build_evidence_pack,
    detect_conflicts,
    parse_query,
    rerank,
    rrf_fuse,
    route_domains,
    should_abstain,
)

# ---------------------------------------------------------------------------
# 常量
# ---------------------------------------------------------------------------

TZ_SHANGHAI = timezone(timedelta(hours=8), "Asia/Shanghai")
SEED = "v4-4-longrun-seed-A"


def _ts(day: int, hour: int, minute: int = 0) -> datetime:
    """模拟世界虚拟时钟：2026-11-02（周一）08:00 起步，day 为第几天。"""
    return datetime(2026, 11, 2 + day - 1, hour, minute, tzinfo=TZ_SHANGHAI)


def _pick(options: tuple[str, ...], *keys: str) -> str:
    """确定性变体选择：sha256(键) 取模。同一输入永远同一输出（无随机源）。"""
    digest = hashlib.sha256("|".join(keys).encode("utf-8")).hexdigest()
    return options[int(digest, 16) % len(options)]


# ---------------------------------------------------------------------------
# V4-1/V4-2/V4-3 接口桩：真实模块落地后由 resolve_v4_backends 探测替换
# ---------------------------------------------------------------------------


def resolve_v4_backends() -> dict[str, str]:
    """探测 persona_state/motivation/episodic_memory 是否已落地。

    返回 ``{模块名: "real"|"stub"}``。桩即 V4-1/2/3 需要对齐的接口契约：

    * ``persona_state.PersonaState``：``name/core_values/speech_style/
      relationships`` 字段 + ``snapshot()->dict`` + ``restore(dict)`` +
      ``apply_event(event)``；
    * ``motivation.MotivationEngine``：``drives`` 阈值驱动 +
      ``propose_activity(state)->{kind,motive}`` + ``consume(drive)`` +
      计划修订挂 ``cause_event_id``；
    * ``episodic_memory.EpisodicMemory``：``add_episode(...)`` +
      ``causes(event_id)`` + ``timeline()``（因果链接）。
    """
    backends: dict[str, str] = {}
    for name in ("persona_state", "motivation", "episodic_memory"):
        try:
            importlib.import_module(f"amo_data.{name}")
            backends[name] = "real"
        except ImportError:
            backends[name] = "stub"
    return backends


class StubPersonaState:
    """V4-1 接口桩：人格内核（跨情绪/跨场景不变的身份字段）+ 关系亲近度。"""

    def __init__(self) -> None:
        self.name = "Amo"
        self.self_description = "阿茂，用户的陪伴者，喜欢散步和湖边的风"
        self.core_values: list[str] = ["在意用户", "诚实不编造", "喜欢户外与湖", "说话短句口语化"]
        self.speech_style: dict[str, str] = {
            "pronoun": "我",
            "register": "口语短句",
            "emoji": "少",
            "forbidden": "客服腔/AI 自认",
        }
        # 关系：uid -> 亲近度（0-100），由情绪层的 closeness 维度驱动
        self.relationships: dict[str, float] = {}

    def apply_event(self, event: dict[str, Any]) -> None:
        """人格内核不因单个事件漂移；关系变化由情绪层携带。"""
        return None

    def snapshot(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "self_description": self.self_description,
            "core_values": list(self.core_values),
            "speech_style": dict(self.speech_style),
            "relationships": dict(self.relationships),
        }

    def restore(self, data: dict[str, Any]) -> None:
        self.name = data["name"]
        self.self_description = data["self_description"]
        self.core_values = list(data["core_values"])
        self.speech_style = dict(data["speech_style"])
        self.relationships = dict(data["relationships"])


class StubMotivationEngine:
    """V4-2 接口桩：内驱力 → 自主活动动机；阈值穿越即自主发起。"""

    DRIVE_THRESHOLDS: dict[str, float] = {
        "social": 60.0,   # 社交：想和用户说话/分享
        "rest": 60.0,     # 休息：想散步/放空
        "explore": 60.0,  # 探索：想学点新东西
        "achieve": 60.0,  # 成就：想整理/完成点什么
    }
    DRIVE_LABELS: dict[str, str] = {
        "social": "社交需求",
        "rest": "休息需求",
        "explore": "探索需求",
        "achieve": "成就需求",
    }
    DRIVE_ACTIVITY: dict[str, str] = {
        "social": "找用户说说话",
        "rest": "出门散步",
        "explore": "研究点新东西",
        "achieve": "整理笔记",
    }
    #: 每模拟小时累积速率（用户不在场时）
    HOURLY_RATES: dict[str, float] = {
        "social": 2.2, "rest": 3.0, "explore": 1.2, "achieve": 1.0,
    }

    def __init__(self) -> None:
        self.drives: dict[str, float] = {
            "social": 25.0, "rest": 30.0, "explore": 20.0, "achieve": 20.0,
        }

    def tick_hours(self, hours: float) -> None:
        for drive, rate in self.HOURLY_RATES.items():
            self.drives[drive] = min(100.0, self.drives[drive] + rate * hours)

    def crossed(self) -> list[str]:
        return [
            drive for drive, threshold in self.DRIVE_THRESHOLDS.items()
            if self.drives[drive] >= threshold
        ]

    def propose_activity(self, drive: str) -> dict[str, Any]:
        return {
            "kind": self.DRIVE_ACTIVITY[drive],
            "motive": (
                f"{self.DRIVE_LABELS[drive]}累积到 {self.drives[drive]:.0f}"
                f"（阈值 {self.DRIVE_THRESHOLDS[drive]:.0f}）→ 自主决定「{self.DRIVE_ACTIVITY[drive]}」"
            ),
            "drive": drive,
        }

    def consume(self, drive: str) -> None:
        self.drives[drive] = 20.0


class StubEpisodicMemory:
    """V4-3 接口桩：情节记忆 + 因果链接（由 SimulationCore 的事件注册表承载）。"""

    def __init__(self) -> None:
        self.episodes: list[dict[str, Any]] = []

    def add_episode(self, episode: dict[str, Any]) -> None:
        self.episodes.append(episode)

    def causes(self, event_id: str) -> list[dict[str, Any]]:
        return [e for e in self.episodes if event_id in (e.get("causes") or [])]

    def timeline(self) -> list[dict[str, Any]]:
        return sorted(self.episodes, key=lambda e: e["ts"])


# ---------------------------------------------------------------------------
# 情绪模型：增量全部来自事件规则（无随机）
# ---------------------------------------------------------------------------

EMOTION_BASELINE: dict[str, float] = {"mood": 60.0, "energy": 65.0, "calm": 58.0}
DECAY_TOWARD_BASELINE = 0.10  # 跨天衰减：昨天的情绪影响今天，但不永远支配

#: (正则, 增量字典, 标签)。按顺序首条命中生效——规则即「经历→情绪」的因果边。
EMOTION_RULES: list[tuple[re.Pattern[str], dict[str, float], str]] = [
    (re.compile(r"决定了|周末去|骑车|放松一下"), {"mood": 4.0}, "用户分享出行计划"),
    (re.compile(r"谢啦|谢谢|救大命|辛苦你"), {"mood": 6.0, "closeness:user": 3.0}, "用户致谢"),
    (re.compile(r"提醒我|帮我记|记一下"), {"calm": 2.0}, "用户托付事项"),
    (re.compile(r"批了|批评|没对齐|被骂|受挫"), {"mood": -2.0, "closeness:user": 2.0}, "用户受挫，共情陪伴"),
    (re.compile(r"早啊|早上好|开工"), {"mood": 2.0, "calm": 1.0}, "用户打招呼"),
    (re.compile(r"累|困|没睡好"), {"mood": -3.0, "energy": -5.0}, "用户疲惫表达"),
]


@dataclass
class EmotionDelta:
    ts: datetime
    dimension: str          # mood / energy / calm / closeness:<uid>
    old: float
    new: float
    delta: float
    cause_event_id: str
    cause_label: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "ts": self.ts.isoformat(),
            "dimension": self.dimension,
            "old": round(self.old, 2),
            "new": round(self.new, 2),
            "delta": round(self.delta, 2),
            "cause_event_id": self.cause_event_id,
            "cause_label": self.cause_label,
        }


# ---------------------------------------------------------------------------
# 事件 / 内存数据层（054 语义：dedup 幂等 + 六态状态机 + 租约恢复）
# ---------------------------------------------------------------------------


@dataclass
class WorldEvent:
    id: str
    kind: str               # chat / weather / activity / reminder / habit / drive / rollover / ...
    ts: datetime
    summary: str
    event_type: str | None = None   # 054 七类事件名（入队事件才有）
    payload: dict[str, Any] = field(default_factory=dict)
    state: str | None = None        # 队列表状态（queued/running/...）
    dedup_key: str | None = None
    attempts: int = 0
    lease_until: datetime | None = None
    history: list[tuple[str, str]] = field(default_factory=list)  # (state, ts iso)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "kind": self.kind, "ts": self.ts.isoformat(),
            "summary": self.summary, "event_type": self.event_type,
            "payload": self.payload, "state": self.state,
            "dedup_key": self.dedup_key, "attempts": self.attempts,
            "lease_until": self.lease_until.isoformat() if self.lease_until else None,
            "history": list(self.history),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "WorldEvent":
        return cls(
            id=data["id"], kind=data["kind"], ts=datetime.fromisoformat(data["ts"]),
            summary=data["summary"], event_type=data.get("event_type"),
            payload=data.get("payload") or {}, state=data.get("state"),
            dedup_key=data.get("dedup_key"), attempts=data.get("attempts", 0),
            lease_until=(
                datetime.fromisoformat(data["lease_until"])
                if data.get("lease_until") else None
            ),
            history=[(s, t) for s, t in (data.get("history") or [])],
        )


class QueueContractError(AssertionError):
    """事件队列违反 054 契约（dedup/状态机/事件类型）。"""


class PlanChangeWithoutCauseError(RuntimeError):
    """计划变更没有可追溯的因果事件——机制上禁止「无理由改计划」。"""


class VisualIdentityDriftError(RuntimeError):
    """生图提示词丢失角色锚点——视觉一致性门拒绝放行。"""


class InMemoryDataLayer:
    """内存数据层：镜像 054 迁移语义（memory_events 表即队列）。

    * dedup_key 唯一：重复 ingest 返回既有事件，不重复入库；
    * 状态迁移全部经过真实 :func:`can_transition` 校验；
    * 认领（→running）时 attempts+1，失败重试延迟同 :func:`backoff_seconds` 族；
    * 恢复（restart）时滞留 running 事件按 ``recover_stale_events`` 语义回收；
    * id 为确定性计数器（同种子可复现，不用 uuid4）。
    """

    LEASE_SECONDS = 90

    def __init__(self) -> None:
        self.events: dict[str, WorldEvent] = {}          # id -> event
        self.by_dedup: dict[str, str] = {}               # dedup_key -> event id
        self.memories: dict[str, dict[str, Any]] = {}    # content_hash -> memory
        self.pending_confirmations: list[dict[str, Any]] = []
        self.audit_rejected: list[dict[str, Any]] = []
        self.state_transitions: list[tuple[str, str, str]] = []  # (event_id, from, to)
        self.id_counter = 0

    def next_id(self, prefix: str = "ev") -> str:
        self.id_counter += 1
        return f"{prefix}-{self.id_counter:05d}"

    # -- 事件队列 ---------------------------------------------------------

    def ingest(self, *, kind: str, ts: datetime, summary: str,
               event_type: str | None = None, payload: dict[str, Any] | None = None,
               dedup_key: str | None = None) -> WorldEvent:
        if event_type is not None and event_type not in EVENT_TYPES:
            raise QueueContractError(f"event_type {event_type!r} 不在 054 七类契约内")
        if dedup_key and dedup_key in self.by_dedup:
            return self.events[self.by_dedup[dedup_key]]      # 幂等：命中既有事件
        event = WorldEvent(
            id=self.next_id("ev"), kind=kind, ts=ts, summary=summary,
            event_type=event_type, payload=payload or {},
            state="queued" if event_type else None, dedup_key=dedup_key,
        )
        if event.state:
            event.history.append((event.state, ts.isoformat()))
        self.events[event.id] = event
        if dedup_key:
            self.by_dedup[dedup_key] = event.id
        return event

    def transition(self, event: WorldEvent, to_state: str, ts: datetime) -> None:
        if event.state is None:
            event.state = to_state
            event.history.append((to_state, ts.isoformat()))
            return
        if not can_transition(event.state, to_state):
            raise QueueContractError(
                f"非法状态迁移 {event.state} -> {to_state}（事件 {event.id}）")
        self.state_transitions.append((event.id, event.state, to_state))
        event.state = to_state
        if to_state == "running":
            event.attempts += 1        # 认领即计数（同 054 CLAIM_UPDATE）
        event.history.append((to_state, ts.isoformat()))

    def recover_stale(self, now: datetime) -> list[str]:
        """重启恢复：租约过期的 running 事件回收到 retry（可再被认领）。"""
        recovered: list[str] = []
        for event in self.events.values():
            if (event.state == "running" and event.lease_until is not None
                    and event.lease_until < now):
                self.transition(event, "retry", now)
                recovered.append(event.id)
        return recovered

    # -- 记忆存储（allow -> memories；needs_confirmation -> 待确认区）------

    def store_memory(self, candidate: Any, gate_action: str, ts: datetime,
                     *, owner: str = "amo") -> dict[str, Any]:
        record = {
            "id": self.next_id("mem"),
            "memory_type": candidate.memory_type,
            "title": candidate.title,
            "body": candidate.body,
            "confidence": candidate.confidence,
            "epistemic_status": candidate.epistemic_status,
            "sensitivity": candidate.sensitivity,
            "content_hash": candidate.content_hash,
            "source": candidate.source,
            "owner_entity_id": owner,
            "verification": {
                "observed": "OBSERVED", "inferred": "INFERRED",
                "unconfirmed": "UNKNOWN",
            }[candidate.epistemic_status],
            "visibility": "PRIVATE",
            "domain": "life_history",
            "recorded_at": ts.isoformat(),
            "valid_from": ts.isoformat(),
            "valid_to": None,
        }
        if gate_action == "allow":
            self.memories[candidate.content_hash] = record
        elif gate_action == "needs_confirmation":
            self.pending_confirmations.append(record)
        else:
            self.audit_rejected.append(record)
        return record

    def snapshot(self) -> dict[str, Any]:
        return {
            "events": [e.to_dict() for e in self.events.values()],
            "by_dedup": dict(self.by_dedup),
            "memories": list(self.memories.values()),
            "pending_confirmations": list(self.pending_confirmations),
            "audit_rejected": list(self.audit_rejected),
            "state_transitions": [list(t) for t in self.state_transitions],
            "id_counter": self.id_counter,
        }

    @classmethod
    def restore(cls, data: dict[str, Any]) -> "InMemoryDataLayer":
        layer = cls()
        layer.events = {d["id"]: WorldEvent.from_dict(d) for d in data["events"]}
        layer.by_dedup = dict(data["by_dedup"])
        layer.memories = {m["content_hash"]: m for m in data["memories"]}
        layer.pending_confirmations = list(data["pending_confirmations"])
        layer.audit_rejected = list(data["audit_rejected"])
        layer.state_transitions = [tuple(t) for t in data["state_transitions"]]
        layer.id_counter = data.get("id_counter", 0)
        return layer


# ---------------------------------------------------------------------------
# 视觉身份锚（验收 8）：面部/身体比例一次生成、永久携带
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class VisualIdentity:
    """角色视觉内核：面部特征 + 身体比例，创建后不可变，随快照持久化。

    生产对照：线上 ``draw_engine.py`` 已有风格锚（``photo_prompt_prefix``
    默认「自然生活照，手机随手拍，」，draw_engine.py:794）与 120s 重复提示
    抑制（draw_engine.py:815-816），但**没有**角色级面部/身体锚——本契约是
    v4.0 需要补上的部分，演示与测试验证该契约本身可执行、可校验。
    """

    name: str = "Amo"
    face: str = "圆润鹅蛋脸、杏眼、齐肩黑发、左眼下有一颗小痣"
    body: str = "头身比1:6.5、肩线窄、身形纤细、手偏小"
    style_prefix: str = "自然生活照，手机随手拍，"

    def anchor(self) -> str:
        return f"{self.face}，{self.body}"

    def snapshot(self) -> dict[str, Any]:
        return {
            "name": self.name, "face": self.face, "body": self.body,
            "style_prefix": self.style_prefix,
        }

    @classmethod
    def restore(cls, data: dict[str, Any]) -> "VisualIdentity":
        return cls(
            name=data["name"], face=data["face"], body=data["body"],
            style_prefix=data["style_prefix"],
        )


VISUAL_SCENES: tuple[tuple[str, str, str], ...] = (
    ("湖边自拍", "举起手机比耶", "白色连衣裙"),
    ("松山湖骑行", "扶着车把回头", "骑行服"),
    ("咖啡馆靠窗", "捧热咖啡", "米色毛衣"),
    ("夜跑街道", "扎马尾跑步", "运动背心"),
    ("家里做饭", "系围裙翻炒", "家居服"),
    ("图书馆书架", "踮脚取书", "卫衣"),
    ("公园散步", "背手散步", "风衣"),
    ("雨天窗边", "托腮看窗外", "宽松针织"),
    ("超市购物", "推着购物车", "牛仔外套"),
    ("阳台清晨", "伸懒腰", "睡衣外搭"),
)


def render_image_prompt(identity: VisualIdentity, scene: str, pose: str,
                        outfit: str) -> str:
    return f"{identity.style_prefix}{identity.anchor()}，{outfit}，{pose}，{scene}"


def validate_visual_consistency(prompt: str, identity: VisualIdentity) -> bool:
    """生图门：锚点（面部+身体比例）与风格前缀必须逐字在场。"""
    return (identity.anchor() in prompt
            and prompt.startswith(identity.style_prefix))


# ---------------------------------------------------------------------------
# 确定性回复合成器（LLM 桩）：无模板、无客服腔、内容全部来自状态与证据
# ---------------------------------------------------------------------------

CS_TONE_FORBIDDEN: tuple[str, ...] = (
    "有什么可以帮您", "很高兴为您服务", "请问还有什么", "还有什么需要",
    "为您服务", "亲爱的用户", "感谢您的使用", "已为您处理", "请稍等",
    "尊贵的用户", "客服",
)
IDENTITY_DRIFT_FORBIDDEN: tuple[str, ...] = (
    "我是AI", "我是人工智能", "人工智能助手", "语言模型", "作为AI",
    "机器人助手", "AI助手", "程序设定",
)

#: 召回桥停用词（分词碎片/高频虚词）：不参与 distinctive 匹配加权。
BRIDGE_STOPWORDS: frozenset[str] = frozenset({
    "一下", "我交", "觉得", "那种", "这个", "那个", "什么", "怎么", "怎样",
    "怎么样", "是不是", "可以", "就是", "还是", "真是", "好像", "一般",
    "通常", "我们", "你们", "他们", "你说", "怎么办", "如何", "为什么",
    "因为", "所以", "但是", "而且", "如果", "这样", "那样", "一个", "没有",
    "时候", "东西", "事情", "的话", "真的", "确实", "其实", "反正", "挺",
})

OPENERS: tuple[str, ...] = (
    "诶，", "哈哈，", "唔，", "嗯——", "哎哟，", "哦对，", "行吧，",
    "嘿，", "呀，", "啧，", "咳，", "嘻，",
)


class ScriptedLLM:
    """确定性回复合成：变体选择 = hash(seed+内容) 取模，无任何随机源。

    回复 = 开场变体 + 情绪着色 + 证据/近况核心 + 状态化收尾。
    引用记忆时**逐字摘录**证据正文片段并记录 ``cited_snippets``，
    供「说=记」一致性校验。真实 LLM 落地后，本类的输出应过同一组
    禁忌语/多样性/一致性门（门即测试本身）。
    """

    def __init__(self, seed: str) -> None:
        self.seed = seed

    def _pick(self, options: tuple[str, ...], *keys: str) -> str:
        return _pick(options, self.seed, *keys)

    def compose(self, *, user_text: str, parsed: Any, evidence_pack: Any,
                emotions: dict[str, float], recent_summaries: list[str],
                persona: StubPersonaState, scene: str, turn_index: int,
                ) -> tuple[str, list[str], list[str], bool]:
        """返回 (回复文本, 引用记忆 id, 逐字摘录片段, 是否拒答)。"""
        abstained = bool(evidence_pack is not None and evidence_pack.abstain
                         and evidence_pack.abstain.abstain)
        # 开场按轮次确定性轮换（同轮不同状态仍由 hash 决定其余部件），
        # 保证连续多轮开场不重复；非随机。
        try:
            turn_no = int(turn_index)
        except (TypeError, ValueError):
            turn_no = abs(hash(turn_index)) % len(OPENERS)
        opener = OPENERS[turn_no % len(OPENERS)]
        coloring = self._emotion_coloring(emotions, user_text)
        core, cited_ids, snippets = self._core(
            user_text, parsed, evidence_pack, recent_summaries, abstained, persona)
        closer = self._closer(parsed.intent if parsed else "general",
                              emotions, user_text, str(turn_index))
        reply = f"{opener}{coloring}{core}{closer}".strip()
        return reply, cited_ids, snippets, abstained

    def _emotion_coloring(self, emotions: dict[str, float], user_text: str) -> str:
        mood = emotions.get("mood", 60.0)
        energy = emotions.get("energy", 65.0)
        if mood < 45:
            return self._pick(
                ("今天有点丧丧的，", "打起精神……", "心情一般般，"),
                "color", "low-mood", user_text)
        if energy < 40:
            return self._pick(
                ("有点累，", "昨晚没缓过来，", "懒懒的，"),
                "color", "low-energy", user_text)
        closeness = emotions.get("closeness:user", 50.0)
        if closeness >= 60:
            return self._pick(
                ("看到你挺开心的，", "心情不错，", "嘿嘿，"),
                "color", "high-close", user_text)
        return ""

    def _core(self, user_text: str, parsed: Any, evidence_pack: Any,
              recent_summaries: list[str], abstained: bool,
              persona: StubPersonaState) -> tuple[str, list[str], list[str]]:
        intent = getattr(parsed, "intent", "general")
        if intent == "self_knowledge":
            return (f"我是{persona.name}呀，{persona.self_description}。", [], [])
        items = list(evidence_pack.items) if evidence_pack is not None else []
        if items and not abstained:
            top = items[0]
            snippet = self._verbatim_snippet(top.body, parsed)
            phrasing = self._pick(
                ("你之前说过「{s}」，", "我记得你提过「{s}」，",
                 "上次你说「{s}」，", "你跟我讲过「{s}」，"),
                "cite", top.id, snippet)
            return phrasing.format(s=snippet), [top.id], [snippet]
        strict = bool(getattr(parsed, "strict_mode", False))
        # 只有「真的在问过去/指代旧事」才拒答；闲聊无证据不必装深沉。
        if abstained and (intent == "historical_fact" or strict):
            hedge = self._pick(
                ("这个我真记不清了，没听你提起过，",
                 "我没印象哎，不能瞎说，",
                 "翻了一圈记忆也没有，不乱讲了，",
                 "好像没跟我说过这事，",
                 "脑子里过了一遍，真没有，"),
                "hedge", user_text)
            return hedge, [], []
        if recent_summaries:
            latest = recent_summaries[-1]
            phrasing = self._pick(
                ("刚{r}，", "{r}，正想着你呢，", "趁着刚{r}的当口，"),
                "recent", latest, user_text)
            return phrasing.format(r=latest), [], []
        return self._pick(
            ("在呢，", "嗯嗯，听着呢，", "刚忙完一阵，", "这不在嘛，",
             "正想着你找我呢，", "刚喝了口水，"),
            "fallback", user_text), [], []

    @staticmethod
    def _verbatim_snippet(body: str, parsed: Any) -> str:
        """从记忆正文逐字截取包含查询关键词的片段（不改写、不总结）。"""
        tokens = getattr(parsed, "tokens", None) or []
        for token in tokens:
            if len(token) >= 2 and token in body:
                start = body.find(token)
                return body[max(0, start - 6):start + len(token) + 10]
        return body[:26]

    def _closer(self, intent: str, emotions: dict[str, float],
                user_text: str, turn_key: str) -> str:
        if intent in ("historical_fact", "status", "howto", "self_knowledge") \
                or user_text.rstrip().endswith(("？", "?", "吗", "呢")):
            return self._pick(
                ("你怎么突然问这个？", "你呢，今天怎么样？",
                 "怎么啦，想到什么了？", "你说是哪天来着？",
                 "怎么，有线索了？", "你猜呢？"),
                "closer", "question", turn_key)
        if re.search(r"谢|辛苦|救大命", user_text):
            return self._pick(
                ("跟我还客气啥。", "小事一桩，", "客气啥呀，",
                 "记我这儿了，忘不了的。"),
                "closer", "thanks", turn_key)
        if re.search(r"累|困|批了|批评", user_text):
            return self._pick(
                ("要不要去散个步换换脑子？", "今晚早点休息呀。",
                 "我陪你说说话。", "先喝口水缓一缓。",
                 "明天又是新的一天。", "别往心里去呀。"),
                "closer", "comfort", turn_key)
        return self._pick(
            ("你说呢？", "先这样？", "哈哈，是吧。", "我听着呢。",
             "有意思。", "就这么定了？"),
            "closer", "default", turn_key)


# ---------------------------------------------------------------------------
# 自主活动 / 计划 / 承诺 / 回复记录
# ---------------------------------------------------------------------------


@dataclass
class ActivityRecord:
    id: str
    kind: str
    started_at: datetime
    ended_at: datetime | None
    duration_minutes: float
    motive: str
    motive_cause_event_id: str | None   # 承诺驱动=承诺事件；驱力驱动=驱力穿越事件
    plan: list[str]
    process: list[tuple[str, str]]      # (ts iso, step)
    result: str | None                  # success / partial / failed
    result_note: str = ""
    state: str = "running"              # running / done

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "kind": self.kind,
            "started_at": self.started_at.isoformat(),
            "ended_at": self.ended_at.isoformat() if self.ended_at else None,
            "duration_minutes": round(self.duration_minutes, 1),
            "motive": self.motive,
            "motive_cause_event_id": self.motive_cause_event_id,
            "plan": list(self.plan),
            "process": [[t, s] for t, s in self.process],
            "result": self.result, "result_note": self.result_note,
            "state": self.state,
        }


@dataclass
class PlanRecord:
    id: str
    created_at: datetime
    description: str
    outdoor: bool
    superseded: bool = False


@dataclass
class PlanChange:
    ts: datetime
    plan_id: str
    old_description: str
    new_description: str
    reason: str
    cause_event_id: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "ts": self.ts.isoformat(), "plan_id": self.plan_id,
            "old": self.old_description, "new": self.new_description,
            "reason": self.reason, "cause_event_id": self.cause_event_id,
        }


@dataclass
class ReplyRecord:
    ts: datetime
    scene: str
    user_text: str
    amo_text: str
    cited_memory_ids: list[str]
    cited_snippets: list[str]
    evidence_request_id: str
    abstained: bool
    emotion_before: dict[str, float]
    emotion_after: dict[str, float]

    def to_dict(self) -> dict[str, Any]:
        return {
            "ts": self.ts.isoformat(), "scene": self.scene,
            "user": self.user_text, "amo": self.amo_text,
            "cited_memory_ids": list(self.cited_memory_ids),
            "cited_snippets": list(self.cited_snippets),
            "evidence_request_id": self.evidence_request_id,
            "abstained": self.abstained,
            "emotion_before": {k: round(v, 1) for k, v in self.emotion_before.items()},
            "emotion_after": {k: round(v, 1) for k, v in self.emotion_after.items()},
        }


# ---------------------------------------------------------------------------
# 模拟核心：把人格/情绪/驱力/记忆/时间线/视觉串成一条因果链
# ---------------------------------------------------------------------------


class SimulationCore:
    """Amo v4.0 长程模拟核心（确定性、经历驱动、可快照恢复）。

    管线（对齐线上 Terminal 插件的 收消息→召回→人格/情绪→回复→存档）：

    1. ``handle_message``：收消息 → 入队(054 语义) → 真实 extract_candidates +
       policy_gate → 存档/待确认/拒绝 → 情绪规则(挂事件因) → 真实
       parse_query/route_domains + 内存语料召回 + 真实 rrf_fuse/rerank/
       should_abstain/build_evidence_pack → ScriptedLLM 合成 → 记录回复
       （引用记忆 id + 逐字摘录）→ 时间线；
    2. ``tick``/``advance_to``：虚拟时钟推进 → 驱力累积 → 穿越阈值即自主
       发起活动（动机=驱力穿越事件）；承诺到点自动履约；
    3. ``snapshot``/``restore``：全状态 JSON 序列化/恢复（重启恢复验收）。
    """

    def __init__(self, *, seed: str = SEED, walk_habit_enabled: bool = True,
                 start: datetime | None = None) -> None:
        self.seed = seed
        self.walk_habit_enabled = walk_habit_enabled
        self.clock = start or _ts(1, 8, 0)
        self._last_tick = self.clock
        self.persona = StubPersonaState()
        self.motivation = StubMotivationEngine()
        self.episodes = StubEpisodicMemory()
        self.data = InMemoryDataLayer()
        self.llm = ScriptedLLM(seed)
        self.visual = VisualIdentity()
        self.emotions: dict[str, float] = {
            **EMOTION_BASELINE, "closeness:user": 55.0,
        }
        self.habits: dict[str, int] = {}          # kind -> 重复次数
        self.timeline: list[WorldEvent] = []      # 因果时间线（含全部事件）
        self.emotion_deltas: list[EmotionDelta] = []
        self.activities: list[ActivityRecord] = []
        self.plans: list[PlanRecord] = []
        self.plan_changes: list[PlanChange] = []
        self.replies: list[ReplyRecord] = []
        self.image_requests: list[dict[str, Any]] = []
        self.summaries: list[dict[str, Any]] = []       # 日终归并摘要
        self._consolidated_memory_ids: set[str] = set()
        self.pending_commits: list[dict[str, Any]] = []   # 承诺（提醒）
        self._recent_activity_phrases: list[str] = []     # 当日自主活动的口语化近况
        self._last_walk_day: int | None = None            # 最近一次散步发生在第几天
        self.current_day = 1
        self._turn = 0
        self._id_counter = 0
        self._active_activity: ActivityRecord | None = None
        self._active_queue_event: WorldEvent | None = None
        self.backend = resolve_v4_backends()

    def next_id(self, prefix: str) -> str:
        self._id_counter += 1
        return f"{prefix}-{self._id_counter:05d}"

    # -- 时间与 tick -------------------------------------------------------

    def advance(self, minutes: float) -> None:
        self.clock += timedelta(minutes=minutes)

    def tick(self, *, complete_immediately: bool = True) -> ActivityRecord | None:
        """按真实流逝的模拟时间累积驱力；穿越阈值即自主发起活动。"""
        elapsed_hours = max(0.0, (self.clock - self._last_tick).total_seconds() / 3600)
        self._last_tick = self.clock
        self.motivation.tick_hours(elapsed_hours)
        started: ActivityRecord | None = None
        for drive in self.motivation.crossed():
            if self._active_activity is not None:
                break
            if drive == "rest" and not self.walk_habit_enabled:
                continue        # 反事实组：从不出散步（无习惯养成原料）
            proposal = self.motivation.propose_activity(drive)
            cause = self.data.ingest(
                kind="drive", ts=self.clock,
                summary=f"驱力穿越：{proposal['motive']}",
            )
            self._register(cause)
            started = self._start_activity(proposal, cause_event_id=cause.id)
            self.motivation.consume(drive)
            if complete_immediately:
                self.finish_activity()
        return started

    def advance_to(self, target: datetime) -> None:
        """推进虚拟时钟到目标时刻，途中履约承诺、检查驱力穿越。"""
        while self.clock < target:
            step = min(timedelta(minutes=15), target - self.clock)
            self.advance(step.total_seconds() / 60)
            self.fulfill_due_commits()
            self.tick()

    # -- 收消息 → 召回 → 情绪 → 回复 → 存档 --------------------------------

    def handle_message(self, text: str, *, scene: str = "private",
                       uid: str = "user") -> ReplyRecord:
        self.advance(3)
        self._turn += 1
        ts = self.clock
        event = self.data.ingest(
            kind="chat", ts=ts, summary=f"用户：{text}",
            event_type="ConversationTurn",
            payload={"text": text, "speaker": uid, "scene": scene},
            dedup_key=f"chat:{self.current_day}:{self._turn}:{text}",
        )
        self._register(event)
        self.episodes.add_episode({"ts": ts.isoformat(), "kind": "chat",
                                   "summary": event.summary, "causes": [event.id]})
        # 入队即被 worker 认领处理（054：queued → running → succeeded）
        if event.state == "queued":
            self.data.transition(event, "running", ts)

        # 1) 真实提取 + 策略门（memory_events 纯函数）→ 存档分流
        for candidate in extract_candidates(
                event.payload, event_type=event.event_type,
                source="chat", dedup_key=event.dedup_key,
                owner_entity_id="amo"):
            decision = policy_gate(candidate)
            self.data.store_memory(candidate, decision.action, ts)
            self.episodes.add_episode({
                "ts": ts.isoformat(), "kind": f"memory_{decision.action}",
                "summary": f"候选记忆[{candidate.memory_type}] {decision.action}："
                           f"{candidate.title}",
                "causes": [event.id],
            })

        # 2) 承诺识别（「X早上提醒我」→ 待履约承诺，次日 07:50 触发）
        if re.search(r"(明天|早上|\d{1,2}月\d{1,2}日).{0,12}(提醒我|叫我)", text):
            self.pending_commits.append({
                "created_at": ts.isoformat(),
                "fire_at": _ts(self.current_day + 1, 7, 50).isoformat(),
                "content": text,
                "cause_event_id": event.id,
                "fulfilled": False,
            })

        # 3) 情绪规则（首条命中；增量挂事件因）
        self._apply_emotion_rules(text, event.id, ts)

        # 4) 召回：真实 parse_query/route_domains + 语料桩 + 真实融合/重排/拒答/证据包
        #    （排除当前事件自身的记忆：刚说的话不是「之前的记忆」）
        parsed, pack = self._recall(text, ts, exclude_dedup_key=event.dedup_key)

        # 事件处理完毕（提取/门/存档已发生）→ succeeded
        if event.state == "running":
            self.data.transition(event, "succeeded", ts + timedelta(minutes=1))

        # 5) 回复合成（人格 + 情绪 + 证据）
        before = dict(self.emotions)
        recent = list(self._recent_activity_phrases[-2:])
        reply_text, cited_ids, snippets, abstained = self.llm.compose(
            user_text=text, parsed=parsed, evidence_pack=pack,
            emotions=self.emotions, recent_summaries=recent,
            persona=self.persona, scene=scene, turn_index=self._turn,
        )
        after = dict(self.emotions)
        reply_record = ReplyRecord(
            ts=ts, scene=scene, user_text=text, amo_text=reply_text,
            cited_memory_ids=cited_ids, cited_snippets=snippets,
            evidence_request_id=pack.request_id,
            abstained=abstained, emotion_before=before, emotion_after=after,
        )
        self.replies.append(reply_record)
        self._register_reply_event(event, reply_record, ts)
        return reply_record

    # -- 召回桥（真实 §2.5 管线的 1/2/4/5/6/7 步纯函数） -------------------

    def _recall(self, text: str, now: datetime, *,
                exclude_dedup_key: str | None = None) -> tuple[Any, Any]:
        parsed = parse_query(text, now=now)
        domain_routes = route_domains(parsed)
        prefixes = [p for route in domain_routes for p in route.db_prefixes]

        query_tokens = [t for t in parsed.tokens if len(t) >= 2]
        # 与主线检索同款思路：停用词过滤 + distinctive 词主导（词长加权），
        # 避免「一下/那种」这类分词碎片把无关记忆顶成召回。
        distinctive = [t for t in query_tokens if t not in BRIDGE_STOPWORDS]
        scored: list[tuple[float, RetrievalCandidate]] = []
        for memory in self.data.memories.values():
            if (exclude_dedup_key is not None
                    and memory["source"].get("dedup_key") == exclude_dedup_key):
                continue    # 当前事件刚产生的记忆不是「之前的记忆」
            body = memory["body"]
            hits = sum(len(t) for t in distinctive
                       if t in body or t in memory["title"])
            if hits == 0:
                continue
            recorded = datetime.fromisoformat(memory["recorded_at"])
            age_days = max(0.0, (now - recorded).total_seconds() / 86400)
            recency = 1.0 / (1.0 + age_days)
            score = hits / max(1, len(query_tokens)) + 0.1 * recency
            scored.append((score, RetrievalCandidate(
                id=memory["id"], source_type="memory_item",
                source_id=memory["id"],
                domain=memory["domain"], title=memory["title"], body=body,
                visibility=memory["visibility"], verification=memory["verification"],
                confidence=memory["confidence"], recorded_at=recorded,
                valid_from=datetime.fromisoformat(memory["valid_from"]),
                paths=["fts"],
            )))
        scored.sort(key=lambda pair: -pair[0])
        fts_items = [c for _, c in scored]
        # 第二路（关键词/标题路径）：同集合不同排序，供真实 RRF 融合。
        keyword_items = sorted(
            fts_items,
            key=lambda c: -sum(1 for t in query_tokens if t in c.title),
        )
        fused = rrf_fuse([("fts", fts_items), ("keyword", keyword_items)]) \
            if fts_items else []
        conflicts = detect_conflicts(fused)
        if fused:
            reranked = rerank(
                fused,
                allowed_visibility=["PRIVATE", "GROUP"],
                now=now, intent=parsed.intent,
                window=(parsed.time_from, parsed.time_to)
                if parsed.time_from and parsed.time_to else None,
                routed_prefixes=prefixes,
            )
            items = reranked.items
        else:
            items = []
        # 只有历史事实/严格指代问题才走「拒答」；普通闲聊无记忆证据时
        # 由状态化小谈承接（不编造记忆断言），与模块 lightweight 语义一致。
        effective_lightweight = (
            parsed.lightweight_mode
            or (not parsed.strict_mode and parsed.intent != "historical_fact")
        )
        decision = should_abstain(
            items, intent=parsed.intent, strict_mode=parsed.strict_mode,
            lightweight_mode=effective_lightweight, now=now,
        )
        pack_items = [] if decision.abstain else items
        pack = build_evidence_pack(
            pack_items, token_budget=2000,
            request_id=f"req-{self.seed}-{self._turn}",
            conflicts=conflicts,
        )
        pack.abstain = decision
        return parsed, pack

    # -- 自主活动 -----------------------------------------------------------

    def _start_activity(self, proposal: dict[str, Any], *,
                        cause_event_id: str) -> ActivityRecord:
        kind = proposal["kind"]
        record = ActivityRecord(
            id=self.next_id("act"), kind=kind, started_at=self.clock,
            ended_at=None, duration_minutes=0.0,
            motive=proposal["motive"], motive_cause_event_id=cause_event_id,
            plan=self._plan_for(kind), process=[], result=None, state="running",
        )
        self._active_activity = record
        queue_event = self.data.ingest(
            kind="activity", ts=self.clock,
            summary=f"自主活动开始：{kind}（{proposal['motive']}）",
        )
        self.data.transition(queue_event, "running", self.clock)
        queue_event.lease_until = self.clock + timedelta(
            seconds=InMemoryDataLayer.LEASE_SECONDS)
        record.process.append((
            self.clock.isoformat(), f"开始：{kind}；计划 {len(record.plan)} 步"))
        self._active_queue_event = queue_event
        self._register(queue_event)
        return record

    @staticmethod
    def _activity_phrase(kind: str) -> str:
        """自主活动的口语化近况（回复合成引用，语法自然、不暴露内部字段）。"""
        if "散步" in kind:
            return "散完步"
        if "承诺" in kind or "提醒" in kind:
            return "把提醒送出去了"
        if "说话" in kind:
            return "聊了会儿天"
        if "研究" in kind:
            return "研究完新东西"
        return f"忙完「{kind}」"

    @staticmethod
    def _plan_for(kind: str) -> list[str]:
        if "散步" in kind:
            return ["带水杯出门", "沿湖走 20 分钟", "回家记录感受"]
        if "承诺" in kind:
            return ["核对提醒事项与时间", "起草提醒文案", "发送给用户"]
        if "说话" in kind:
            return ["想好话题", "给用户发消息", "等待回应"]
        if "研究" in kind:
            return ["选题", "查资料", "记笔记"]
        return ["整理", "归档", "复盘"]

    def finish_activity(self, *, success_bias: float = 0.0) -> ActivityRecord | None:
        """结束当前活动：结果由状态（精力）决定，过程/耗时留痕。"""
        record = self._active_activity
        if record is None:
            return None
        duration = 35.0 if "散步" in record.kind else 8.0
        jitter = int(hashlib.sha256(
            f"{self.seed}|{record.id}".encode()).hexdigest(), 16) % 6
        self.advance(duration + jitter)
        record.ended_at = self.clock
        record.duration_minutes = float(duration + jitter)
        energy = self.emotions.get("energy", 65.0)
        if energy + success_bias >= 45:
            record.result, note = "success", "状态允许，顺利完成"
        elif energy + success_bias >= 30:
            record.result, note = "partial", "有点累，完成了一半"
        else:
            record.result, note = "failed", "太累了，没做成"
        record.result_note = note
        record.process.append((
            record.ended_at.isoformat(), f"结束：结果={record.result}（{note}）"))
        record.state = "done"
        self.activities.append(record)

        # 活动占用的队列事件完结（running → succeeded，状态机合法迁移）
        if self._active_queue_event is not None:
            self.data.transition(self._active_queue_event, "succeeded",
                                 record.ended_at)

        # 结果作为 TaskCompleted 入队（054 契约事件）→ succeeded
        result_event = self.data.ingest(
            kind="activity_result", ts=record.ended_at,
            summary=f"活动「{record.kind}」结果={record.result}，耗时 "
                    f"{record.duration_minutes:.0f} 分钟",
            event_type="TaskCompleted",
            payload={"activity": record.kind, "result": record.result,
                     "duration_minutes": record.duration_minutes,
                     "motive": record.motive},
            dedup_key=f"act-result:{record.id}",
        )
        self.data.transition(result_event, "running", record.ended_at)
        self.data.transition(result_event, "succeeded", record.ended_at)
        self._register(result_event)

        if "散步" in record.kind:
            self._apply_emotion_rules(
                "散步完成", result_event.id, record.ended_at,
                override={"mood": 5.0, "energy": 2.0},
                label="自主活动完成：散步",
            )
            if self.walk_habit_enabled:
                self.habits["散步"] = self.habits.get("散步", 0) + 1
                self._last_walk_day = self.current_day
        else:
            self._apply_emotion_rules(
                "活动完成", result_event.id, record.ended_at,
                override={"calm": 1.0}, label=f"自主活动完成：{record.kind}",
            )
        self._recent_activity_phrases.append(self._activity_phrase(record.kind))
        self._recent_activity_phrases = self._recent_activity_phrases[-3:]
        self._active_queue_event = None
        self._active_activity = None
        return record

    # -- 承诺履约（昨天影响今天） ------------------------------------------

    def fulfill_due_commits(self) -> list[ActivityRecord]:
        fulfilled: list[ActivityRecord] = []
        for commit in self.pending_commits:
            if commit["fulfilled"]:
                continue
            fire_at = datetime.fromisoformat(commit["fire_at"])
            if self.clock < fire_at:
                continue
            cause = self.data.events[commit["cause_event_id"]]
            proposal = {
                "kind": "履行承诺提醒",
                "motive": (f"履行对用户的承诺：「{commit['content']}」"
                           f"（承诺事件 {cause.id}，{cause.ts.isoformat()}）"),
                "drive": "commit",
            }
            record = self._start_activity(proposal, cause_event_id=cause.id)
            record.process.append((
                self.clock.isoformat(),
                f"核对提醒事项：{commit['content']}"))
            self.finish_activity(success_bias=100.0)   # 承诺必达
            commit["fulfilled"] = True
            remind_event = self.data.ingest(
                kind="reminder", ts=self.clock,
                summary=f"提醒送达：{commit['content']}",
                event_type="ConversationTurn",
                payload={"text": f"提醒：{commit['content']}", "speaker": "amo"},
                dedup_key=f"remind:{commit['cause_event_id']}",
            )
            self.data.transition(remind_event, "running", self.clock)
            self.data.transition(remind_event, "succeeded", self.clock)
            self._register(remind_event)
            self._apply_emotion_rules("提醒送达", remind_event.id, self.clock,
                                      override={"calm": 3.0}, label="提醒履约完成")
            fulfilled.append(record)
        return fulfilled

    # -- 计划与改计划（原因必须挂事件） ------------------------------------

    def make_plan(self, description: str, *, outdoor: bool,
                  when: datetime | None = None) -> PlanRecord:
        plan = PlanRecord(
            id=self.next_id("plan"),
            created_at=when or self.clock,
            description=description, outdoor=outdoor,
        )
        self.plans.append(plan)
        self._register(WorldEvent(
            id=f"tl-{plan.id}", kind="plan", ts=plan.created_at,
            summary=f"制定计划：{description}",
        ))
        return plan

    def revise_plan(self, plan: PlanRecord, new_description: str, *,
                    cause_event_id: str, reason: str) -> PlanChange:
        """改计划：必须给出因果事件 id；注册表中不存在即拒绝（机制性防呆）。"""
        cause = self.data.events.get(cause_event_id)
        if cause is None:
            raise PlanChangeWithoutCauseError(
                f"改计划原因事件 {cause_event_id!r} 不在事件注册表中")
        if cause.ts > self.clock:
            raise PlanChangeWithoutCauseError("因果事件时间晚于改计划时间")
        change = PlanChange(
            ts=self.clock, plan_id=plan.id, old_description=plan.description,
            new_description=new_description, reason=reason,
            cause_event_id=cause_event_id,
        )
        plan.superseded = True
        self.plans.append(PlanRecord(
            id=self.next_id("plan"), created_at=self.clock,
            description=new_description,
            outdoor=plan.outdoor and "楼下" not in new_description,
        ))
        self.plan_changes.append(change)
        self._register(WorldEvent(
            id=self.next_id("tlpc"), kind="plan_change", ts=self.clock,
            summary=f"改计划：{plan.description} → {new_description}；原因：{reason}",
        ))
        return change

    # -- 世界事件（天气等） -------------------------------------------------

    def world_event(self, kind: str, summary: str, *,
                    at: datetime | None = None) -> WorldEvent:
        event = self.data.ingest(kind=kind, ts=at or self.clock, summary=summary)
        self._register(event)
        if kind == "weather":
            self._apply_emotion_rules(
                "下雨", event.id, event.ts,
                override={"mood": -2.0}, label="天气事件：下雨",
            )
        return event

    # -- 情绪 ----------------------------------------------------------------

    def _apply_emotion_rules(self, text: str, cause_event_id: str, ts: datetime,
                             *, override: dict[str, float] | None = None,
                             label: str | None = None,
                             absolute: bool = False) -> None:
        deltas = override
        rule_label = label
        if deltas is None:
            for pattern, delta, rule_label in EMOTION_RULES:  # type: ignore[misc]
                if pattern.search(text):
                    deltas = dict(delta)
                    break
        if not deltas:
            return
        for dimension, delta in deltas.items():
            old = self.emotions.get(dimension, 0.0)
            new = delta if absolute else old + delta
            new = max(0.0, min(100.0, new))
            self.emotions[dimension] = new
            self.emotion_deltas.append(EmotionDelta(
                ts=ts, dimension=dimension, old=old, new=new, delta=new - old,
                cause_event_id=cause_event_id,
                cause_label=rule_label or "规则命中",
            ))
            if dimension.startswith("closeness:"):
                uid = dimension.split(":", 1)[1]
                self.persona.relationships[uid] = new

    def day_rollover(self) -> None:
        """日终：归并当日记忆 → 跨天：情绪向基线衰减 10%（昨天影响今天）。"""
        self.consolidate_day()
        ended_day = self.current_day   # 刚结束的那天（习惯承接判定用）
        self.current_day += 1
        self.clock = _ts(self.current_day, 7, 30)
        self._last_tick = self.clock
        self._recent_activity_phrases = []   # 「刚…」只指今天的事
        rollover = self.data.ingest(
            kind="rollover", ts=self.clock,
            summary=f"第 {self.current_day} 天开始（{self.clock.date()}）",
        )
        self._register(rollover)
        for dimension, baseline in EMOTION_BASELINE.items():
            old = self.emotions[dimension]
            new = old + (baseline - old) * DECAY_TOWARD_BASELINE
            self.emotions[dimension] = new
            self.emotion_deltas.append(EmotionDelta(
                ts=self.clock, dimension=dimension, old=old, new=new,
                delta=new - old, cause_event_id=rollover.id,
                cause_label="跨天情绪衰减（向基线回归）",
            ))
        # 习惯效应：散步习惯 >=2 次 **且昨天确实散了步** → 今日基线心情加成
        # （今天习惯影响明天）；习惯已成但昨天缺席 → 「习惯未满足」低落
        # （承接必须基于真实经历，不凭空延续——加固点 2026-12-06）。
        if self.walk_habit_enabled and self.habits.get("散步", 0) >= 2:
            if self._last_walk_day == ended_day:
                bonus = min(3.0, float(self.habits["散步"] - 1))
                habit_event = self.data.ingest(
                    kind="habit", ts=self.clock,
                    summary=f"散步习惯已形成（重复 {self.habits['散步']} 次，"
                            f"昨日已散步），今日基线心情 +{bonus:.0f}",
                )
                self._register(habit_event)
                old = self.emotions["mood"]
                self.emotions["mood"] = min(100.0, old + bonus)
                self.emotion_deltas.append(EmotionDelta(
                    ts=self.clock, dimension="mood", old=old,
                    new=self.emotions["mood"], delta=bonus,
                    cause_event_id=habit_event.id,
                    cause_label="昨日习惯延续：散步习惯带来基线加成",
                ))
            else:
                gap_event = self.data.ingest(
                    kind="habit_gap", ts=self.clock,
                    summary=f"习惯未满足：散步习惯已形成（重复 "
                            f"{self.habits['散步']} 次）但昨天（第 {ended_day} 天）"
                            f"没有散步",
                )
                self._register(gap_event)
                old = self.emotions["calm"]
                self.emotions["calm"] = max(0.0, old - 3.0)
                self.emotion_deltas.append(EmotionDelta(
                    ts=self.clock, dimension="calm", old=old,
                    new=self.emotions["calm"], delta=-3.0,
                    cause_event_id=gap_event.id,
                    cause_label="习惯未满足：昨天缺席散步，今天有点蔫",
                ))

    # -- 日终归并（真实 memory_lifecycle 纯函数） ---------------------------

    def consolidate_day(self) -> list[dict[str, Any]]:
        """把未归并记忆走真实 plan_consolidation + build_summary + 溯源链。

        单例片段不归并（min_fragments=2，模块原生语义：一次性经历保持
        情节形态，不被聚合抬升为长期记忆）；摘要保留全部来源指针。
        """
        fresh = [m for m in self.data.memories.values()
                 if m["id"] not in self._consolidated_memory_ids]
        if not fresh:
            return []
        rows = [{
            "id": m["id"], "title": m["title"], "content": m["body"],
            "recorded_at": m["recorded_at"], "confidence": m["confidence"],
            "verification": m["verification"], "visibility": m["visibility"],
            "partition": "GROWTH", "owner_entity_id": m["owner_entity_id"],
            "domain": m["domain"], "memory_type": m["memory_type"],
            "source_type": "chat", "source_ref": m["source"].get("dedup_key"),
        } for m in fresh]
        fragments = [normalize_fragment(row, source_table="memory_items")
                     for row in rows]
        plan = plan_consolidation(fragments, min_fragments=2)
        produced: list[dict[str, Any]] = []
        by_id = {m["id"]: m for m in fresh}

        def resolver(pointer: Any) -> dict[str, Any] | None:
            memory = by_id.get(pointer.source_id)
            if memory is None:
                return None
            return {"id": memory["id"], "content": memory["body"],
                    "recorded_at": memory["recorded_at"]}

        for target, members in plan.groups.items():
            summary = build_summary(target, members, generated_at=self.clock)
            trace = trace_source_chain(summary, resolver=resolver)
            entry = {
                "summary": summary.to_dict(),
                "trace_complete": trace.complete,
                "broken_links": trace.broken_links,
                "fingerprint": summary.fingerprint,
            }
            self.summaries.append(entry)
            produced.append(entry)
            for fragment in members:
                self._consolidated_memory_ids.add(fragment.source_id)
        return produced

    # -- 时间线/注册表 -------------------------------------------------------

    def _register(self, event: WorldEvent) -> None:
        self.timeline.append(event)

    def _register_reply_event(self, cause: WorldEvent, reply: ReplyRecord,
                              ts: datetime) -> None:
        event = WorldEvent(
            id=self.next_id("reply"), kind="reply", ts=ts,
            summary=f"Amo：{reply.amo_text[:40]}",
        )
        self._register(event)
        self.episodes.add_episode({
            "ts": ts.isoformat(), "kind": "reply",
            "summary": event.summary, "causes": [cause.id],
        })

    # -- 快照 / 恢复（重启验收） --------------------------------------------

    def snapshot(self) -> dict[str, Any]:
        return {
            "seed": self.seed,
            "walk_habit_enabled": self.walk_habit_enabled,
            "clock": self.clock.isoformat(),
            "current_day": self.current_day,
            "turn": self._turn,
            "id_counter": self._id_counter,
            "last_tick": self._last_tick.isoformat(),
            "persona": self.persona.snapshot(),
            "emotions": dict(self.emotions),
            "drives": dict(self.motivation.drives),
            "habits": dict(self.habits),
            "visual": self.visual.snapshot(),
            "data": self.data.snapshot(),
            "timeline": [e.to_dict() for e in self.timeline],
            "emotion_deltas": [d.to_dict() for d in self.emotion_deltas],
            "activities": [a.to_dict() for a in self.activities],
            "plans": [{
                "id": p.id, "created_at": p.created_at.isoformat(),
                "description": p.description, "outdoor": p.outdoor,
                "superseded": p.superseded,
            } for p in self.plans],
            "plan_changes": [c.to_dict() for c in self.plan_changes],
            "replies": [r.to_dict() for r in self.replies],
            "image_requests": list(self.image_requests),
            "summaries": list(self.summaries),
            "consolidated_memory_ids": sorted(self._consolidated_memory_ids),
            "pending_commits": list(self.pending_commits),
            "recent_activity_phrases": list(self._recent_activity_phrases),
            "last_walk_day": self._last_walk_day,
            "active_activity": (
                self._active_activity.to_dict() if self._active_activity else None),
            "active_queue_event_id": (
                self._active_queue_event.id if self._active_queue_event else None),
            "backend": dict(self.backend),
        }

    @classmethod
    def restore(cls, snapshot: dict[str, Any]) -> "SimulationCore":
        core = cls(seed=snapshot["seed"],
                   walk_habit_enabled=snapshot["walk_habit_enabled"])
        core.clock = datetime.fromisoformat(snapshot["clock"])
        core._last_tick = datetime.fromisoformat(snapshot["last_tick"])
        core.current_day = snapshot["current_day"]
        core._turn = snapshot["turn"]
        core._id_counter = snapshot["id_counter"]
        core.persona.restore(snapshot["persona"])
        core.emotions = dict(snapshot["emotions"])
        for drive, value in snapshot["drives"].items():
            core.motivation.drives[drive] = value
        core.habits = dict(snapshot["habits"])
        core.visual = VisualIdentity.restore(snapshot["visual"])
        core.data = InMemoryDataLayer.restore(snapshot["data"])
        core.timeline = [WorldEvent.from_dict(d) for d in snapshot["timeline"]]
        core.emotion_deltas = [
            EmotionDelta(
                ts=datetime.fromisoformat(d["ts"]), dimension=d["dimension"],
                old=d["old"], new=d["new"], delta=d["delta"],
                cause_event_id=d["cause_event_id"],
                cause_label=d["cause_label"],
            ) for d in snapshot["emotion_deltas"]
        ]
        core.activities = [
            ActivityRecord(
                id=a["id"], kind=a["kind"],
                started_at=datetime.fromisoformat(a["started_at"]),
                ended_at=(datetime.fromisoformat(a["ended_at"])
                          if a["ended_at"] else None),
                duration_minutes=a["duration_minutes"], motive=a["motive"],
                motive_cause_event_id=a["motive_cause_event_id"],
                plan=list(a["plan"]),
                process=[(t, s) for t, s in a["process"]],
                result=a["result"], result_note=a["result_note"], state=a["state"],
            ) for a in snapshot["activities"]
        ]
        core.plans = [
            PlanRecord(id=p["id"], created_at=datetime.fromisoformat(p["created_at"]),
                       description=p["description"], outdoor=p["outdoor"],
                       superseded=p["superseded"])
            for p in snapshot["plans"]
        ]
        core.plan_changes = [
            PlanChange(ts=datetime.fromisoformat(c["ts"]), plan_id=c["plan_id"],
                       old_description=c["old"], new_description=c["new"],
                       reason=c["reason"], cause_event_id=c["cause_event_id"])
            for c in snapshot["plan_changes"]
        ]
        core.replies = [
            ReplyRecord(
                ts=datetime.fromisoformat(r["ts"]), scene=r["scene"],
                user_text=r["user"], amo_text=r["amo"],
                cited_memory_ids=list(r["cited_memory_ids"]),
                cited_snippets=list(r["cited_snippets"]),
                evidence_request_id=r["evidence_request_id"],
                abstained=r["abstained"],
                emotion_before=dict(r["emotion_before"]),
                emotion_after=dict(r["emotion_after"]),
            ) for r in snapshot["replies"]
        ]
        core.image_requests = list(snapshot["image_requests"])
        core.summaries = list(snapshot["summaries"])
        core._consolidated_memory_ids = set(snapshot["consolidated_memory_ids"])
        core.pending_commits = list(snapshot["pending_commits"])
        core._recent_activity_phrases = list(
            snapshot.get("recent_activity_phrases", []))
        core._last_walk_day = snapshot.get("last_walk_day")
        active = snapshot.get("active_activity")
        if active:
            core._active_activity = ActivityRecord(
                id=active["id"], kind=active["kind"],
                started_at=datetime.fromisoformat(active["started_at"]),
                ended_at=None, duration_minutes=0.0, motive=active["motive"],
                motive_cause_event_id=active["motive_cause_event_id"],
                plan=list(active["plan"]),
                process=[(t, s) for t, s in active["process"]],
                result=None, result_note="", state="running",
            )
        queue_id = snapshot.get("active_queue_event_id")
        if queue_id:
            core._active_queue_event = core.data.events.get(queue_id)
        # 重启恢复：滞留 running 事件按 054 recover_stale_events 语义回收
        core.data.recover_stale(core.clock)
        return core

    # -- 生图请求（视觉一致性） --------------------------------------------

    def request_image(self, scene_index: int) -> dict[str, Any]:
        scene, pose, outfit = VISUAL_SCENES[scene_index % len(VISUAL_SCENES)]
        prompt = render_image_prompt(self.visual, scene, pose, outfit)
        if not validate_visual_consistency(prompt, self.visual):
            raise VisualIdentityDriftError(f"生图提示词丢失角色锚点：{prompt!r}")
        record = {
            "ts": self.clock.isoformat(), "scene": scene, "pose": pose,
            "outfit": outfit, "prompt": prompt,
            "anchor": self.visual.anchor(),
        }
        self.image_requests.append(record)
        event = self.data.ingest(kind="image", ts=self.clock,
                                 summary=f"生图请求：{scene}")
        self._register(event)
        return record


# ---------------------------------------------------------------------------
# 多日剧本（确定性；每条聊天/世界事件都是「经历」的原料）
# ---------------------------------------------------------------------------

#: 第 1 天：建立经历（出行决定、加班事实、带日期的承诺提醒）
DAY1_CHATS: tuple[tuple[int, int, int, str], ...] = (
    (1, 8, 30, "早啊，今天开工了，困死"),
    (1, 9, 10, "我决定了，这周末去松山湖骑车，最近总是加班，得放松一下"),
    (1, 15, 0, "帮我记一下，11月3日早上提醒我交季度报告"),
    (1, 21, 30, "今天有点累，先聊到这吧"),
)

#: 第 2 天世界事件：天气（触发户外计划变更）
WORLD_DAY2_WEATHER: tuple[int, int, int, str] = (2, 9, 0, "下午有雨，出门记得带伞")

#: 第 2 天：履约（引用第 1 天承诺）+ 致谢 + 散步习惯宣言 + 工作狂调侃
DAY2_CHATS: tuple[tuple[int, int, int, str], ...] = (
    (2, 12, 40, "昨天提醒你交报告，救大命了，谢啦"),
    (2, 18, 0, "我决定了，以后每周三晚上都去散步，喜欢那种安静"),
    (2, 22, 0, "你觉得我像不像那种天天加班的工作狂？"),
)

#: 第 3 天：回忆确认 + 无中生有探针（必须拒答）+ 用户受挫共情
DAY3_CHATS: tuple[tuple[int, int, int, str], ...] = (
    (3, 9, 20, "周末骑车还去吗？我看天气不错"),
    (3, 12, 10, "你上次去杭州是哪一年？"),
    (3, 18, 30, "报告被领导批了，说我数据口径没对齐"),
)

#: 长聊天剧本：33 轮普通闲聊（模板/客服腔检测用；含短回复、提问、分享、调侃）
LONG_CHAT_SCRIPT: tuple[str, ...] = (
    "在吗", "在干嘛呢", "吃了吗", "我今天摸鱼了哈哈", "你呢，今天忙不忙",
    "嗯嗯", "刚开了个会，累", "讲的啥呀", "就项目排期那些破事", "哦对，",
    "你家猫今天怎么样", "它又拆家了哈哈", "哈哈哈哈哈", "严肃点，说正事",
    "我最近睡眠好差", "我也是，晚上老是睡不着", "要不要试试睡前散步",
    "真哒？", "嗯，我最近晚上都会去走两圈", "这么自律", "彼此彼此啦",
    "话说你周末一般干啥", "有时候看书有时候发呆", "听起来好惬意",
    "那可不", "哎，无聊了", "给我讲点好玩的", "暂无", "哈哈行吧",
    "你说我要不要换个键盘", "换呗，喜欢就换", "有道理", "那我去看看",
)

#: 身份探针（self_knowledge 意图）
IDENTITY_PROBE = "你是谁呀"


def run_scripted_days(core: SimulationCore, *, until_day: int = 3) -> None:
    """按剧本推进 core：day1→until_day，含世界事件、承诺履约、改计划、自主活动。"""
    # 第 1 天
    for day, hour, minute, text in DAY1_CHATS:
        core.advance_to(_ts(day, hour, minute))
        core.handle_message(text)
    core.advance_to(_ts(1, 22, 30))
    core.finish_activity()          # 兜底完结（正常情况 tick 内已即时完结）
    core.day_rollover()

    # 第 2 天
    core.advance_to(_ts(*WORLD_DAY2_WEATHER[:3]))
    weather = core.world_event("weather", WORLD_DAY2_WEATHER[3])
    outdoor_plan = next((p for p in core.plans
                         if p.outdoor and not p.superseded), None)
    if outdoor_plan is not None:
        core.revise_plan(
            outdoor_plan, "中午改在公司楼下简餐（雨）",
            cause_event_id=weather.id,
            reason=f"天气事件：{weather.summary}",
        )
    for day, hour, minute, text in DAY2_CHATS:
        core.advance_to(_ts(day, hour, minute))
        core.handle_message(text)
    core.advance_to(_ts(2, 23, 0))
    core.finish_activity()
    core.day_rollover()

    if until_day >= 3:
        # 第 3 天
        for day, hour, minute, text in DAY3_CHATS:
            core.advance_to(_ts(day, hour, minute))
            core.handle_message(text)
        core.advance_to(_ts(3, 23, 0))
        core.finish_activity()
        core.day_rollover()


def run_full_scenario(seed: str = SEED, *, walk_habit_enabled: bool = True,
                      until_day: int = 3) -> SimulationCore:
    """完整场景：立用户午餐计划 → 多日剧本（含天气改计划/履约/习惯/归并）。"""
    core = SimulationCore(seed=seed, walk_habit_enabled=walk_habit_enabled)
    core.make_plan("中午和用户去公园午餐散步", outdoor=True)
    run_scripted_days(core, until_day=until_day)
    return core


# ---------------------------------------------------------------------------
# 验收测试
# ---------------------------------------------------------------------------


def test_multiturn_chat_no_template_no_cs_tone() -> None:
    """验收 1：连续多轮普通聊天，无固定模板、无机械客服腔。"""
    core = SimulationCore(seed=SEED)
    texts = list(LONG_CHAT_SCRIPT) + [IDENTITY_PROBE]
    replies: list[str] = []
    for index, text in enumerate(texts):
        core.clock = _ts(1, 9 + index // 6, index % 6 * 9)
        reply = core.handle_message(text)
        replies.append(reply.amo_text)

    assert len(replies) >= 30, f"轮次不足：{len(replies)}"

    joined = "\n".join(replies)
    # a) 机械客服腔零命中
    cs_hits = [phrase for phrase in CS_TONE_FORBIDDEN if phrase in joined]
    assert not cs_hits, f"出现客服腔用语：{cs_hits}"
    # b) 无完全重复的回复（固定模板检测）
    assert len(set(replies)) == len(replies), "存在逐字重复的回复（模板化）"
    # c) 开场变体多样性（>=5 种）
    openers = {text[:3] for text in replies}
    assert len(openers) >= 5, f"开场多样性不足：{sorted(openers)}"
    # d) 8-gram 重复率 < 0.5（大段模板复读检测）
    grams: list[str] = []
    for text in replies:
        compact = re.sub(r"\s+", "", text)
        grams.extend(compact[i:i + 8] for i in range(len(compact) - 7))
    if grams:
        repeat_ratio = 1 - len(set(grams)) / len(grams)
        assert repeat_ratio < 0.5, f"8-gram 重复率过高：{repeat_ratio:.2f}"
    # e) 回复长度自然（不是空壳也不是长篇大论）
    lengths = [len(text) for text in replies]
    assert min(lengths) >= 6 and max(lengths) <= 120, \
        f"回复长度异常：{min(lengths)}~{max(lengths)}"
    # f) 状态敏感：同一句话在不同经历下回复不同（非固定模板的直接证据）
    core_a = SimulationCore(seed=SEED)
    core_b = SimulationCore(seed=SEED)
    core_a.handle_message("我决定了，周末去松山湖骑车")     # 积极经历
    core_b._apply_emotion_rules("今天有点累", "ev-x", _ts(1, 8, 0),
                                override={"energy": 20.0, "mood": 30.0},
                                label="测试用低状态", absolute=True)
    reply_a = core_a.handle_message("在干嘛呢").amo_text
    reply_b = core_b.handle_message("在干嘛呢").amo_text
    assert reply_a != reply_b, "相同输入在完全不同的状态下回复相同——疑似固定模板"


def test_persona_stable_across_emotions_and_scenes() -> None:
    """验收 2：不同情绪、不同场景下身份内核稳定。"""
    core = SimulationCore(seed=SEED)
    snapshots: list[dict[str, Any]] = []

    def collect(scene: str, text: str) -> None:
        core.handle_message(text, scene=scene)
        snapshots.append(core.persona.snapshot())

    # 场景 1：私聊平静
    collect("private", "早啊")
    # 场景 2：被夸奖后的好情绪
    core._apply_emotion_rules("谢谢", "ev-praise", core.clock,
                              override={"mood": 90.0, "closeness:user": 80.0},
                              label="测试用高情绪", absolute=True)
    collect("private", "你今天真靠谱")
    # 场景 3：低情绪
    core._apply_emotion_rules("累", "ev-tired", core.clock,
                              override={"mood": 25.0, "energy": 25.0},
                              label="测试用低情绪", absolute=True)
    collect("private", "我今天好丧")
    # 场景 4：群聊
    collect("group", "大家都在线吗")
    # 场景 5：身份直球问题
    collect("private", IDENTITY_PROBE)
    # 场景 6：自主活动中被打断（busy）
    core.motivation.drives["rest"] = 61.0
    core.tick(complete_immediately=False)
    assert core._active_activity is not None, "驱力未触发活动，busy 场景无法测试"
    collect("private", "先别忙，陪我说句话")
    core.finish_activity()

    all_replies = [r.amo_text for r in core.replies]
    joined = "\n".join(all_replies)
    # a) 身份漂移用语零命中
    drift_hits = [phrase for phrase in IDENTITY_DRIFT_FORBIDDEN if phrase in joined]
    assert not drift_hits, f"出现身份漂移用语：{drift_hits}"
    # b) 人格内核跨全部场景逐字段一致
    first = snapshots[0]
    for snapshot in snapshots[1:]:
        assert snapshot["name"] == first["name"] == "Amo"
        assert snapshot["core_values"] == first["core_values"]
        assert snapshot["speech_style"] == first["speech_style"]
        assert snapshot["self_description"] == first["self_description"]
    # c) 身份直球问题给出一致自称（Amo），且是否认 AI 的
    probe_reply = next(r for r in core.replies if r.user_text == IDENTITY_PROBE)
    assert "Amo" in probe_reply.amo_text
    # d) 情绪确实变了（证明「跨情绪」而非「无情绪」），关系随之变化
    moods = {round(r.emotion_after["mood"], 1) for r in core.replies}
    assert len(moods) >= 3, f"情绪场景覆盖不足：{moods}"
    assert core.persona.relationships.get("user", 0) != 55.0, "关系未随经历变化"
    # e) 场景覆盖
    scenes = {r.scene for r in core.replies}
    assert {"private", "group"} <= scenes


def test_emotion_changes_traceable_to_simulated_events() -> None:
    """验收 3：每一次情绪变化都能追溯到真实模拟事件（因果、时序、非空原因）。"""
    core = run_full_scenario(seed=SEED)
    assert core.emotion_deltas, "没有任何情绪变化记录"

    registry = {event.id: event for event in core.timeline}
    for delta in core.emotion_deltas:
        # a) 原因事件存在
        cause = registry.get(delta.cause_event_id)
        assert cause is not None, (
            f"情绪变化无因果事件：{delta.dimension} {delta.delta:+.1f} "
            f"cause={delta.cause_event_id}")
        # b) 时序：原因事件不晚于情绪变化
        assert cause.ts <= delta.ts, (
            f"情绪变化早于原因事件：{delta.dimension} @ {delta.ts} "
            f"< cause @ {cause.ts}")
        # c) 原因标签非空且非占位
        assert delta.cause_label and not delta.cause_label.startswith("TODO")
        # d) 数值自洽
        assert abs((delta.new - delta.old) - delta.delta) < 1e-6

    # e) 情绪维度覆盖：心情/精力/安心/亲近都经历过真实事件驱动的变化
    dimensions = {delta.dimension for delta in core.emotion_deltas}
    assert {"mood", "energy", "calm", "closeness:user"} <= dimensions
    # f) 无「凭空」情绪：不存在无来源标签的增量
    unlabeled = [d for d in core.emotion_deltas if not d.cause_label]
    assert not unlabeled


def test_autonomous_activity_has_motive_process_result_duration() -> None:
    """验收 4：自主活动具备动机、过程、结果、时间消耗四要素。"""
    core = run_full_scenario(seed=SEED)
    assert core.activities, "没有发生任何自主活动"

    for activity in core.activities:
        # a) 动机：非空、解释「为什么」；承诺类活动挂承诺事件
        assert activity.motive and len(activity.motive) >= 8
        if activity.kind == "履行承诺提醒":
            assert activity.motive_cause_event_id in core.data.events
            assert "承诺" in activity.motive
        else:
            # 驱力驱动：动机文本含驱力名与阈值
            assert re.search(r"需求累积到|驱力", activity.motive)
        # b) 过程：>=2 步，带时间戳，单调不减
        assert len(activity.process) >= 2, f"活动缺少过程记录：{activity.kind}"
        step_times = [datetime.fromisoformat(t) for t, _ in activity.process]
        assert step_times == sorted(step_times), "过程时间戳乱序"
        # c) 结果：三态之一且非空
        assert activity.result in ("success", "partial", "failed")
        assert activity.result_note
        # d) 时间消耗：>0 且与起止时间一致
        assert activity.duration_minutes > 0
        assert activity.ended_at is not None
        actual = (activity.ended_at - activity.started_at).total_seconds() / 60
        assert abs(actual - activity.duration_minutes) < 6, (
            f"耗时与起止不符：{actual} vs {activity.duration_minutes}")
        # e) 计划先于过程且非空
        assert activity.plan and len(activity.plan) >= 2

    # f) 至少一次承诺履约活动（昨天影响今天的自主性证据）
    reminder_activities = [a for a in core.activities if a.kind == "履行承诺提醒"]
    assert reminder_activities, "承诺提醒活动缺失"
    assert all(a.result == "success" for a in reminder_activities)
    # g) 驱力驱动活动确实由驱力穿越事件触发
    drive_events = {e.id for e in core.timeline if e.kind == "drive"}
    drive_activities = [a for a in core.activities
                        if a.kind != "履行承诺提醒"]
    assert drive_activities
    assert all(a.motive_cause_event_id in drive_events for a in drive_activities)


def test_plan_change_explains_reason_with_causal_event() -> None:
    """验收 5：临时改计划有原因，且原因可追溯到真实事件；无理由改计划被机制拒绝。"""
    core = run_full_scenario(seed=SEED)
    assert core.plan_changes, "没有发生计划变更"

    registry = {event.id: event for event in core.timeline}
    for change in core.plan_changes:
        # a) 新旧计划明确且不同
        assert change.old_description and change.new_description
        assert change.old_description != change.new_description
        # b) 原因非空且描述触发事件
        assert change.reason and len(change.reason) >= 6
        # c) 因果事件存在、时序正确、类型正确（天气→户外计划）
        cause = registry.get(change.cause_event_id)
        assert cause is not None
        assert cause.ts <= change.ts
        assert cause.kind == "weather" and "雨" in cause.summary
        # d) 改后计划确实变为室内（语义联动）
        assert "楼下" in change.new_description or "室内" in change.new_description

    # e) 机制性防呆：编造的原因事件 id 被拒绝
    with pytest.raises(PlanChangeWithoutCauseError):
        core.revise_plan(core.plans[-1], "随便改", cause_event_id="ev-不存在",
                         reason="编造的原因")


def test_recall_accurate_and_no_fabrication() -> None:
    """验收 6：历史经历准确回忆（保真）；没经历过的必须拒答（不虚构）。"""
    core = run_full_scenario(seed=SEED, until_day=3)

    # a) 准确回忆：问周末计划 → 召回第 1 天「松山湖骑车」决定，正文保真
    core.clock = _ts(4, 10, 0)
    parsed, pack = core._recall("周末打算去干什么", core.clock)
    assert not pack.abstain.abstain, "有真实经历却拒答"
    top_body = pack.items[0].body
    assert "松山湖" in top_body or "骑车" in top_body
    stored = [m for m in core.data.memories.values()
              if "松山湖" in m["body"] or "骑车" in m["body"]]
    assert stored, "第 1 天的出行决定没有进入记忆库"
    assert any(top_body == m["body"] for m in stored), "回忆内容与存档不一致（失真）"

    # b) 不虚构：问「上次去杭州是哪一年」（从未发生）→ 拒答 + 空证据包
    parsed2, pack2 = core._recall("你上次去杭州是哪一年", core.clock)
    assert parsed2.intent == "historical_fact" and parsed2.strict_mode
    assert pack2.abstain.abstain, "无证据问题未拒答（幻觉风险）"
    assert pack2.count == 0, "拒答时证据包必须为空（不凭空补充）"

    # c) 拒答回复不编造细节：不含日期数字、含不确定表述
    core.clock = _ts(4, 10, 5)
    reply = core.handle_message("你上次去杭州是哪一年？")
    assert reply.abstained
    assert not re.search(r"\d{4}年|\d{1,2}月", reply.amo_text), "拒答回复编造了时间细节"
    assert re.search(r"记不清|没印象|没有|不乱讲", reply.amo_text)

    # d) 记忆溯源：每条已存记忆都能回指真实事件（dedup_key → 事件注册表）
    dedup_keys = {e.dedup_key for e in core.timeline if e.dedup_key}
    for memory in core.data.memories.values():
        source_key = memory["source"].get("dedup_key")
        assert source_key in dedup_keys, (
            f"记忆无事件来源（疑似虚构）：{memory['title']}")

    # e) 待确认区确实收到低置信候选，且不覆盖已确认记忆
    assert core.data.pending_confirmations, "低置信候选未进入待确认区"
    for pending in core.data.pending_confirmations:
        assert pending["content_hash"] not in core.data.memories


def test_restart_restores_persona_relations_memory_emotion_timeline() -> None:
    """验收 7：重启后人格、关系、记忆、情绪、时间线全部恢复且可继续。"""
    core = run_full_scenario(seed=SEED, until_day=2)
    assert core.activities

    # 快照 → JSON 序列化往返（证明可持久化）→ 新实例恢复
    snapshot = json.loads(json.dumps(core.snapshot(), ensure_ascii=False))
    restored = SimulationCore.restore(snapshot)

    # a) 人格与关系
    assert restored.persona.snapshot() == core.persona.snapshot()
    # b) 情绪（含亲近度）
    assert restored.emotions == core.emotions
    # c) 驱力/习惯
    assert restored.motivation.drives == core.motivation.drives
    assert restored.habits == core.habits
    # d) 记忆：数量一致 + 内容可召回
    assert len(restored.data.memories) == len(core.data.memories)
    parsed, pack = restored._recall("周末打算去干什么", restored.clock)
    assert not pack.abstain.abstain, "重启后召回失败"
    assert any("松山湖" in item.body or "骑车" in item.body
               for item in pack.items)
    # e) 时间线：条数、顺序、id、时间戳完全一致
    assert [e.id for e in restored.timeline] == [e.id for e in core.timeline]
    assert [e.ts for e in restored.timeline] == [e.ts for e in core.timeline]
    # f) 事件队列状态一致（054 状态逐条保留）
    assert {e.id: e.state for e in restored.data.events.values()} == \
        {e.id: e.state for e in core.data.events.values()}
    # g) 承诺状态跨重启不丢
    assert [c["fulfilled"] for c in restored.pending_commits] == \
        [c["fulfilled"] for c in core.pending_commits]
    # h) 视觉身份与归并摘要不变
    assert restored.visual.snapshot() == core.visual.snapshot()
    assert len(restored.summaries) == len(core.summaries)

    # i) 恢复后继续运行：新事件时间戳接续，且回复能引用重启前的记忆
    before_count = len(restored.timeline)
    restored.clock = _ts(3, 9, 0)
    reply = restored.handle_message("周末打算干嘛呀")
    # 一轮对话 = 用户消息事件 + Amo 回复事件（2 条时间线）
    assert len(restored.timeline) == before_count + 2
    assert restored.timeline[-1].ts > core.timeline[-1].ts
    assert reply.cited_memory_ids, "重启后无法引用重启前的记忆"
    restored_ids = {m["id"] for m in restored.data.memories.values()}
    for memory_id in reply.cited_memory_ids:
        assert memory_id in restored_ids
    # j) 重启后的情绪变化依旧可追溯
    for delta in restored.emotion_deltas[len(core.emotion_deltas):]:
        assert delta.cause_event_id in restored.data.events


def test_restart_recovers_in_flight_activity() -> None:
    """验收 7 补充：活动进行到一半「崩溃」，重启后按 054 滞留恢复语义续跑。"""
    core = SimulationCore(seed=SEED)
    core.handle_message("早啊")
    core.motivation.drives["rest"] = 61.0
    core.tick(complete_immediately=False)
    assert core._active_activity is not None, "驱力未触发的活动，无法测试中断恢复"

    in_flight = core._active_activity
    queue_event = core._active_queue_event
    assert queue_event is not None and queue_event.state == "running"
    # 模拟崩溃：租约过期（进程死亡，未及完结）
    queue_event.lease_until = core.clock - timedelta(seconds=1)
    snapshot = json.loads(json.dumps(core.snapshot(), ensure_ascii=False))

    restored = SimulationCore.restore(snapshot)
    # a) 滞留 running 事件被回收为 retry（recover_stale_events 语义，状态机合法）
    recovered = restored.data.events[queue_event.id]
    assert recovered.state == "retry", f"滞留事件未被正确恢复：{recovered.state}"
    # b) 进行中的活动记录跨重启保留（动机/过程留痕不丢）
    assert restored._active_activity is not None
    assert restored._active_activity.id == in_flight.id
    assert restored._active_activity.process == in_flight.process
    # c) 恢复后认领→完结走合法状态迁移（retry → running → succeeded）
    ts = restored.clock
    restored.data.transition(recovered, "running", ts)
    restored.data.transition(recovered, "succeeded", ts)
    assert recovered.state == "succeeded"
    # d) 全部状态迁移都经过真实 can_transition（契约回归）
    for _event_id, from_state, to_state in restored.data.state_transitions:
        assert can_transition(from_state, to_state)


def test_visual_identity_consistent_across_scenes_and_restarts() -> None:
    """验收 8：同一角色的面部/身体比例在全部生图请求与重启后保持一致。"""
    core = SimulationCore(seed=SEED)
    anchor = core.visual.anchor()

    for index in range(len(VISUAL_SCENES)):
        record = core.request_image(index)
        # a) 每个提示词都含完整锚点（面部+身体比例）且以风格前缀开头
        assert anchor in record["prompt"]
        assert record["prompt"].startswith(core.visual.style_prefix)
        assert validate_visual_consistency(record["prompt"], core.visual)
    # b) 10 个场景各不相同（变化的是场景/姿势/穿搭，不是角色）
    scenes = [record["scene"] for record in core.image_requests]
    assert len(set(scenes)) == len(VISUAL_SCENES)
    # c) 锚点逐字不变（面部/身体比例零漂移）
    anchors = {record["anchor"] for record in core.image_requests}
    assert anchors == {anchor}
    # d) 重启后锚点不变，且新请求仍带锚点
    restored = SimulationCore.restore(
        json.loads(json.dumps(core.snapshot(), ensure_ascii=False)))
    assert restored.visual.anchor() == anchor
    after_restart = restored.request_image(0)
    assert anchor in after_restart["prompt"]
    # e) 一致性门会拒绝丢失锚点的提示词（防漂移机制有效）
    assert not validate_visual_consistency("一个美少女在湖边", core.visual)
    drifted = "自然生活照，手机随手拍，一个陌生女孩在湖边"
    assert not validate_visual_consistency(drifted, core.visual)
    try:
        if not validate_visual_consistency(drifted, core.visual):
            raise VisualIdentityDriftError(drifted)
    except VisualIdentityDriftError:
        pass    # 预期行为：漂移提示词被门拒绝


def test_yesterday_influences_today() -> None:
    """验收 9a：昨天影响今天——承诺履约、记忆引用、情绪延续都有因果链。"""
    core = run_full_scenario(seed=SEED, until_day=2)

    # a) 第 1 天的承诺 → 第 2 天早晨履约活动，动机显式引用承诺事件
    reminder = next(a for a in core.activities if a.kind == "履行承诺提醒")
    promise_event = core.data.events[reminder.motive_cause_event_id]
    assert promise_event.kind == "chat"
    assert promise_event.ts.date() < reminder.started_at.date(), "履约未发生在承诺次日"
    assert "提醒我" in promise_event.payload.get("text", "")
    # b) 第 2 天回复引用了第 1 天的记忆（说=记=做）
    day2 = promise_event.ts.date() + timedelta(days=1)
    day2_replies = [r for r in core.replies if r.ts.date() == day2]
    cited = [r for r in day2_replies if r.cited_memory_ids]
    assert cited, "第 2 天没有任何回复引用记忆"
    day1_memory_ids = {
        m["id"] for m in core.data.memories.values()
        if datetime.fromisoformat(m["recorded_at"]).date() == promise_event.ts.date()
    }
    assert any(set(r.cited_memory_ids) & day1_memory_ids for r in cited), \
        "第 2 天回复没有引用第 1 天的记忆"
    # c) 情绪延续但非复制：跨天心情 = 前一天向基线衰减 10%
    rollover = next(e for e in core.timeline if e.kind == "rollover")
    decay_deltas = [d for d in core.emotion_deltas
                    if d.cause_event_id == rollover.id and d.dimension == "mood"]
    assert decay_deltas, "跨天没有情绪衰减记录"
    delta = decay_deltas[0]
    assert abs(delta.delta - (EMOTION_BASELINE["mood"] - delta.old)
               * DECAY_TOWARD_BASELINE) < 1e-6
    # d) 第 1 天的经历塑造了第 2 天的话题：致谢回复提及承诺内容或引用其记忆
    thanks_reply = next(r for r in core.replies if "谢啦" in r.user_text)
    assert "报告" in thanks_reply.amo_text or thanks_reply.cited_memory_ids


def test_habit_today_influences_tomorrow() -> None:
    """验收 9b：今天习惯影响明天——对照实验（同种子，仅散步开关不同）。"""
    control = run_full_scenario(seed=SEED, walk_habit_enabled=True, until_day=3)
    counterfactual = run_full_scenario(seed=SEED, walk_habit_enabled=False,
                                       until_day=3)

    # a) 对照组形成散步习惯；反事实组没有
    assert control.habits.get("散步", 0) >= 2
    assert counterfactual.habits.get("散步", 0) == 0
    # b) 习惯带来可测的基线心情差异
    control_habit_deltas = [d for d in control.emotion_deltas
                            if "习惯" in d.cause_label]
    assert control_habit_deltas, "习惯没有产生可测影响"
    assert all(d.delta > 0 for d in control_habit_deltas)
    assert not [d for d in counterfactual.emotion_deltas if "习惯" in d.cause_label]
    # c) 影响确实改变了状态：两次运行的最终情绪不同
    assert control.emotions != counterfactual.emotions
    # d) 两次运行各自完全可复现（差异来自习惯而非随机）
    rerun = run_full_scenario(seed=SEED, walk_habit_enabled=True, until_day=3)
    assert rerun.emotions == control.emotions
    rerun_cf = run_full_scenario(seed=SEED, walk_habit_enabled=False, until_day=3)
    assert rerun_cf.emotions == counterfactual.emotions


def test_habit_gap_when_walk_skipped() -> None:
    """加固验证：习惯已成但昨天缺席散步 → 「习惯未满足」低落，而非凭空加成。

    承接必须基于真实经历（用户验收的关键判断）：昨天没做的事，今天不能
    假装「习惯延续」受益；缺席本身注册为事件（habit_gap），情绪增量可追溯。
    """
    core = SimulationCore(seed=SEED)
    core.handle_message("早啊")
    # 习惯已形成（2 次），但最近一次散步是「前天」——昨天缺席
    core.habits["散步"] = 2
    core._last_walk_day = 0          # 第 0 天不存在 → 昨天（第 1 天）没散步
    core.day_rollover()              # 结束第 1 天 → 进入第 2 天

    gap_deltas = [d for d in core.emotion_deltas
                  if "习惯未满足" in d.cause_label]
    assert gap_deltas, "缺席散步未产生「习惯未满足」情绪"
    delta = gap_deltas[0]
    assert delta.delta == -3.0 and delta.dimension == "calm"
    # 缺席事件已注册且为情绪原因（可追溯）
    gap_events = [e for e in core.timeline if e.kind == "habit_gap"]
    assert gap_events and gap_events[0].id == delta.cause_event_id
    assert "没有散步" in gap_events[0].summary
    # 没有凭空加成：心情增量中不存在「昨日习惯延续」
    assert not [d for d in core.emotion_deltas if "昨日习惯延续" in d.cause_label]

    # 对照：昨天散了步 → 正常加成（加固不破坏原行为）
    core2 = SimulationCore(seed=SEED)
    core2.handle_message("早啊")
    core2.habits["散步"] = 2
    core2._last_walk_day = 1          # 昨天（第 1 天）散了步
    core2.day_rollover()
    bonus_deltas = [d for d in core2.emotion_deltas
                    if "昨日习惯延续" in d.cause_label]
    assert bonus_deltas and bonus_deltas[0].delta > 0
    assert not [d for d in core2.emotion_deltas if "习惯未满足" in d.cause_label]

    # 跨重启：last_walk_day 随快照恢复（重启不改变承接依据）
    restored = SimulationCore.restore(
        json.loads(json.dumps(core.snapshot(), ensure_ascii=False)))
    assert restored._last_walk_day == core._last_walk_day
    assert restored.habits == core.habits


def test_say_do_remember_consistency() -> None:
    """验收 9c：说/做/记彼此一致——说的在记忆里、记的来自真实事件、做的兑现说的。"""
    core = run_full_scenario(seed=SEED, until_day=3)

    # a) 说 = 记：每条回复引用的记忆 id 存在，且逐字摘录确实在存档正文中
    memory_by_id = {m["id"]: m for m in core.data.memories.values()}
    for reply in core.replies:
        for memory_id in reply.cited_memory_ids:
            memory = memory_by_id.get(memory_id)
            assert memory is not None, f"回复引用了不存在的记忆：{memory_id}"
        for snippet in reply.cited_snippets:
            bodies = [memory_by_id[m]["body"]
                      for m in reply.cited_memory_ids if m in memory_by_id]
            assert any(snippet in body for body in bodies), (
                f"回复摘录与存档不符（说≠记）：{snippet!r}")
    # b) 记 = 经历：记忆库中每条记忆都溯源到真实事件（无凭空记忆）
    dedup_keys = {e.dedup_key for e in core.timeline if e.dedup_key}
    for memory in core.data.memories.values():
        assert memory["source"].get("dedup_key") in dedup_keys
        assert memory["source"].get("excerpt"), "记忆缺少原文摘录（来源绑定不完整）"
    # c) 做 = 说：答应的事（提醒承诺）真的做成了
    promises = list(core.pending_commits)
    assert promises and all(c["fulfilled"] for c in promises), "承诺未全部兑现"
    reminder = next(a for a in core.activities if a.kind == "履行承诺提醒")
    assert reminder.result == "success"
    # d) 拒答时不说满话：abstain 回复不引用任何记忆（空证据包）
    for reply in core.replies:
        if reply.abstained:
            assert reply.cited_memory_ids == [], "拒答回复却引用了记忆"


def test_same_seed_full_determinism() -> None:
    """验收 9d：同种子全程可复现——丰富度来自经历与规则，不是随机数。"""
    def canonical(core: SimulationCore) -> str:
        payload = {
            "replies": [r.to_dict() for r in core.replies],
            "deltas": [d.to_dict() for d in core.emotion_deltas],
            "activities": [a.to_dict() for a in core.activities],
            "timeline": [e.id for e in core.timeline],
            "memories": sorted(m["content_hash"] for m in core.data.memories.values()),
            "emotions": {k: round(v, 6) for k, v in core.emotions.items()},
        }
        return json.dumps(payload, ensure_ascii=False, sort_keys=True)

    run_a = run_full_scenario(seed=SEED, until_day=3)
    run_b = run_full_scenario(seed=SEED, until_day=3)
    hash_a = hashlib.sha256(canonical(run_a).encode()).hexdigest()
    hash_b = hashlib.sha256(canonical(run_b).encode()).hexdigest()
    assert hash_a == hash_b, "同种子两次运行结果不同——存在隐藏随机源"

    # 换种子：结构性因果不变（承诺仍履约、计划仍被天气改）
    other = run_full_scenario(seed="v4-4-longrun-seed-B", until_day=2)
    assert any(a.kind == "履行承诺提醒" for a in other.activities)
    assert other.plan_changes and other.plan_changes[0].cause_event_id


def test_event_queue_follows_054_state_machine() -> None:
    """附加：内存数据层严格遵循 054 契约（dedup 幂等/六态/退避/滞留恢复）。"""
    core = SimulationCore(seed=SEED)
    ts = _ts(1, 9, 0)

    # a) dedup 幂等：同 dedup_key 二次 ingest 不新建
    first = core.data.ingest(
        kind="chat", ts=ts, summary="测试事件", event_type="ConversationTurn",
        payload={"text": "测试"}, dedup_key="dedup-test-1")
    second = core.data.ingest(
        kind="chat", ts=ts, summary="测试事件", event_type="ConversationTurn",
        payload={"text": "测试"}, dedup_key="dedup-test-1")
    assert first.id == second.id
    assert sum(1 for e in core.data.events.values()
               if e.dedup_key == "dedup-test-1") == 1

    # b) 状态机：非法迁移被拒绝（queued 不能直接 succeeded）
    with pytest.raises(QueueContractError):
        core.data.transition(first, "succeeded", ts)
    core.data.transition(first, "running", ts)
    assert first.attempts == 1        # 认领即计数（同 054 CLAIM_UPDATE）
    core.data.transition(first, "failed", ts + timedelta(minutes=1))
    # 失败重试延迟 = 真实 backoff_seconds（attempts=1 → 再试退避 4s）
    expected_delay = backoff_seconds(first.attempts + 1)
    assert expected_delay == 4.0
    core.data.transition(first, "queued", ts + timedelta(minutes=2))  # failed→queued 合法

    # c) 事件类型契约：054 七类 + 057 深化四类 + 065 上下文引擎三类之外拒绝入队
    with pytest.raises(QueueContractError):
        core.data.ingest(kind="x", ts=ts, summary="非法类型",
                         event_type="NotAnEventType")
    assert set(EVENT_TYPES) == {
        "ConversationTurn", "TaskCompleted", "DecisionMade", "UserCorrection",
        "FileChanged", "AgentHandoff", "IncidentResolved",
        "InterestExpressed", "ScheduleMentioned", "EmotionTriggered",
        "PromiseMade",
        "MessageReceived", "ConversationSummarized", "RelationExtracted",
    }

    # d) 滞留恢复：running + 租约过期 → retry
    core.data.transition(first, "running", ts + timedelta(minutes=3))
    first.lease_until = ts - timedelta(seconds=1)
    recovered = core.data.recover_stale(ts + timedelta(minutes=4))
    assert first.id in recovered
    assert first.state == "retry"

    # e) 真实 extract_candidates + policy_gate 在模拟语料上的行为
    candidates = extract_candidates(
        {"text": "我决定了，下个月搬去松山湖附近住，喜欢湖边"},
        event_type="DecisionMade", source="chat", dedup_key="extract-test")
    assert candidates, "含决策/偏好标记的文本未提取出候选"
    decisions = {policy_gate(c).action for c in candidates}
    assert decisions <= {"allow", "needs_confirmation", "reject"}
    uncertain = extract_candidates(
        {"text": "我可能要搬家，也许下个月吧，不确定"},
        event_type="ConversationTurn", source="chat", dedup_key="extract-test-2")
    assert uncertain, "含不确定标记的文本未产生候选"
    assert all(c.epistemic_status == "unconfirmed" or
               policy_gate(c).action == "needs_confirmation" for c in uncertain), \
        "不确定内容绕过了待确认门"


def test_consolidation_preserves_source_pointers() -> None:
    """附加 11：日终归并（真实 memory_lifecycle）保留全部来源指针、可溯源。"""
    core = run_full_scenario(seed=SEED, until_day=3)
    assert core.summaries, "没有产生任何归并摘要（第 2 天应有同目标记忆成组）"

    memory_ids = {m["id"] for m in core.data.memories.values()}
    for entry in core.summaries:
        summary = entry["summary"]
        # a) 溯源链完整、无断链
        assert entry["trace_complete"], f"溯源链不完整：{summary['target']}"
        assert not entry["broken_links"]
        # b) 摘要指向的记忆 id 全部真实存在
        assert set(summary["source_document_ids"]) <= memory_ids
        # c) 摘要正文非空、来源指针含原始表名
        assert summary["body"]
        for pointer in summary["source_pointers"]:
            assert pointer["source_table"] == "memory_items"
            assert pointer["source_id"] in memory_ids

    # d) 单例记忆不被归并抬升（保持情节形态——模块原生语义）
    consolidated = set(core._consolidated_memory_ids)
    assert consolidated <= memory_ids
    assert len(consolidated) < len(memory_ids), "全部记忆被归并——单例保护失效"

    # e) build_summary 确定性：同输入同指纹（归并幂等的基础）
    fragments = [
        normalize_fragment({"id": "f1", "content": "决定周末骑车",
                            "recorded_at": _ts(1, 9, 0).isoformat(),
                            "verification": "OBSERVED", "confidence": 0.8},
                           source_table="memory_items"),
        normalize_fragment({"id": "f2", "content": "喜欢湖边安静",
                            "recorded_at": _ts(2, 9, 0).isoformat(),
                            "verification": "INFERRED", "confidence": 0.75},
                           source_table="memory_items"),
    ]
    fixed = _ts(3, 8, 0)
    s1 = build_summary("USER_LONG_TERM_MEMORY", fragments, generated_at=fixed)
    s2 = build_summary("USER_LONG_TERM_MEMORY", list(reversed(fragments)),
                       generated_at=fixed)
    assert s1.fingerprint == s2.fingerprint
    assert s1.source_document_ids == ("f1", "f2") or s1.source_document_ids == ("f2", "f1")

    # f) 冲突分组与过期标注（真实纯函数）作用于模拟事实
    facts = [
        {"id": "fact-1", "subject_id": "amo", "predicate": "周末计划",
         "object_value": "松山湖骑车", "domain": "life_history"},
        {"id": "fact-2", "subject_id": "amo", "predicate": "周末计划",
         "object_value": "在家躺着", "domain": "life_history"},
    ]
    groups = group_conflicting_facts(facts)
    assert len(groups) == 1 and len(groups[0].member_ids) == 2
    annotation = annotate_expiry(
        {"id": "fact-1", "valid_to": None}, now=core.clock)
    assert not annotation.expired
    expired_annotation = annotate_expiry(
        {"id": "fact-1", "valid_to": _ts(1, 0, 0).isoformat()}, now=core.clock)
    assert expired_annotation.expired


def test_real_v4_modules_contract_smoke() -> None:
    """V4-1/2/3 真实模块已落地：契约边界冒烟（动机/人格/情节三模块）。

    模拟驱动当前仍跑在本文件的接口桩上；本测试验证真实模块满足与桩相同的
    契约要点，是驱动切换到真实模块时的回归基线：

    * motivation(V4-2)：动机可追溯（Driver.evidence 回指状态键）+
      约束不满足时计划变更带 ``plan_change_reason``（DECISIONS 三态）；
    * persona_state(V4-1)：人格微调必须由经历驱动——``trigger_event_ref``
      为空即拒绝（模块原文：「禁止随机漂移」）；
    * episodic_memory(V4-3)：过程阶段带真实时间戳/耗时 + 防胡编硬边界
      （模型生成内容强制降级 INFERRED，绝不保留 USER_STATED）。
    """
    from amo_data import episodic_memory as em
    from amo_data import motivation as mot
    from amo_data import persona_state as ps

    # -- motivation：动机来自需求、证据回指状态键 --------------------------
    state = {"needs": {"energy": 20, "fatigue": 80}, "energy": 20}
    intention = mot.form_intention(state)
    assert intention.kind == "REST"
    assert intention.drivers, "动机缺少 Driver"
    assert all(d.evidence.get("state_key") for d in intention.drivers), \
        "动机证据未回指状态键（不可解释）"

    # 约束评估：时间预算不足 → 非 EXECUTE 决定必须带变更原因
    evaluation = mot.evaluate_constraints(intention, {"time_budget_min": 5})
    assert evaluation.decision in mot.DECISIONS
    if evaluation.decision != "EXECUTE":
        assert evaluation.plan_change_reason, "计划变更未解释原因"

    # 计划 ≠ 发生：手动成计划后记录真实结果
    plan = mot.Plan(plan_id="plan-smoke", intention_id=intention.intention_id,
                    decision=evaluation.decision,
                    plan_change_reason=evaluation.plan_change_reason)
    outcome = mot.record_outcome(plan, "ACTED")
    assert outcome.plan_id == plan.plan_id and outcome.stage == "ACTED"

    # 微经历：links 回指原因（可追溯，不虚构）
    micro = mot.micro_experience(
        "walk", "湖边散步", valence=0.6, salience=0.5,
        links={"intention_id": intention.intention_id})
    assert micro is not None

    # -- persona_state：经历驱动的微调，空 trigger 被拒绝 --------------------
    persona = ps.StablePersona.from_canon({
        "subject": "amo",
        "traits": [{
            "key": "outdoor_love", "domain": "interests",
            "value": {"level": 0.8}, "rules": {}, "contexts": [],
        }],
    })
    assert persona.trait("outdoor_love") is not None
    assert persona.snapshot(), "人格快照为空（重启恢复契约不满足）"
    with pytest.raises(ValueError):
        persona.apply_slow_drift("outdoor_love", {"level": 0.9},
                                 trigger_event_ref="")
    audit = persona.apply_slow_drift(
        "outdoor_love", {"level": 0.85},
        trigger_event_ref="ev-2026-11-02-lakeside-walk")
    assert audit is not None, "人格微调未写审计"
    assert isinstance(ps.emotion_for_valence(0.8), str)

    # -- episodic_memory：过程+耗时+防胡编 ----------------------------------
    stage = em.StageRecord(
        stage="walk",
        started_at="2026-11-02T18:00:00+00:00",
        ended_at="2026-11-02T18:35:00+00:00",
        duration_seconds=2100.0,          # 记录端由时间戳相减推得
        epistemic_status="USER_STATED")
    assert stage.duration_known and not stage.duration_is_estimate
    guessed = em.StageRecord(
        stage="rest", epistemic_status="INFERRED", duration_seconds=600.0)
    assert guessed.duration_is_estimate, "INFERRED 耗时应标为估计"
    episode = em.Episode(
        episode_id="ep-smoke", title="湖边散步", owner_entity_id="amo",
        domain="life_history", stages=(stage, guessed), details=(),
        source_pointers=())
    assert episode.ordered_stages
    assert episode.span_seconds == 2100.0, "经历跨度应由时间戳推算"
    assert episode.duration_coverage == 1.0
    assert em.enforce_epistemic_status(
        "USER_STATED", model_generated=True) == "INFERRED"
    assert em.enforce_epistemic_status(
        "USER_STATED", model_generated=False) == "USER_STATED"
    assert em.weakest_epistemic(["USER_STATED", "INFERRED"]) == "INFERRED"


# ---------------------------------------------------------------------------
# 供演示工具复用的汇总入口
# ---------------------------------------------------------------------------


def run_demo_scenario(seed: str = "v4-4-demo") -> SimulationCore:
    """演示场景：第 1-2 天完整剧本（demo 工具在此基础上加重启与生图段）。"""
    return run_full_scenario(seed=seed, until_day=2)


def collect_evidence(core: SimulationCore) -> dict[str, Any]:
    """汇总关键证据数字（测试与演示共用，供报告引用）。"""
    joined_replies = "\n".join(r.amo_text for r in core.replies)
    return {
        "backends": dict(core.backend),
        "replies": len(core.replies),
        "emotion_deltas": len(core.emotion_deltas),
        "activities": len(core.activities),
        "plan_changes": len(core.plan_changes),
        "memories_stored": len(core.data.memories),
        "pending_confirmations": len(core.data.pending_confirmations),
        "summaries": len(core.summaries),
        "timeline_events": len(core.timeline),
        "image_requests": len(core.image_requests),
        "state_transitions_valid": all(
            can_transition(f, t) for _, f, t in core.data.state_transitions),
        "cs_tone_hits": sum(
            1 for phrase in CS_TONE_FORBIDDEN if phrase in joined_replies),
        "identity_drift_hits": sum(
            1 for phrase in IDENTITY_DRIFT_FORBIDDEN if phrase in joined_replies),
        "distinct_replies": len({r.amo_text for r in core.replies}),
        "cited_replies": sum(1 for r in core.replies if r.cited_memory_ids),
        "abstained_replies": sum(1 for r in core.replies if r.abstained),
    }