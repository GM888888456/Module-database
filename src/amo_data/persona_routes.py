"""Persona / emotion state router（V4-1 整合：人格内核 + 情绪连续性）。

暴露 persona_state 模块的持久化状态为 HTTP 表面：
  - GET  /v1/persona/state            稳定人格特征 + 当前情绪状态 + expression_hint（回复层用）
  - GET  /v1/emotion/state            情绪/mood/强度/来源/持续时间/行为效应（含身体/表达分面）
  - POST /v1/emotion/apply-experience 经历事件驱动情绪变化（event_ref 必填，无随机）
  - POST /v1/persona/drift            缓慢微调（trigger_event_ref 必填 + 审计；FOUNDATION 不可变）

仿 memory_routes：专业模块在 handler 内惰性导入，部分落地的构建按端点降级而不是
导入期失败；persona 表尚未迁移（迁移 055 合入前）时 GET 返回中性默认（persisted=false），
POST 返回 503，不抛 500。持久化经 AsyncpgPersonaStateStore（不新建连接池）。
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from amo_data.auth import Principal, require_scope
from amo_data.db import database

router = APIRouter(tags=["persona-state"])

DEFAULT_SUBJECT_ID = "沈心沫"

# 读用既有 data:read；写复用 data:write:memory（bot 令牌已持有，经历事件与记忆写入同类）。
_READ_SCOPE = "data:read"
_WRITE_SCOPE = "data:write:memory"


# ---------------------------------------------------------------------------
# 请求模型（约束与 ExperienceEvent.apply_slow_drift 的校验对齐；422 先于业务 400）
# ---------------------------------------------------------------------------
class ApplyExperienceRequest(BaseModel):
    subject_id: str = Field(default=DEFAULT_SUBJECT_ID, min_length=1, max_length=120)
    event_ref: str = Field(min_length=1, max_length=400)
    description: str = Field(default="", max_length=2000)
    valence: float = Field(default=0.0, ge=-1.0, le=1.0)
    arousal: float = Field(default=0.0, ge=0.0, le=1.0)
    emotion_hint: str | None = Field(default=None, max_length=40)
    kind: str = Field(default="experience", pattern="^(experience|physical)$")
    magnitude: float | None = Field(default=None, ge=0.0, le=1.0)
    trait_key: str | None = Field(default=None, max_length=200)  # 同时驱动 trait 渐进漂移
    drift: dict[str, Any] | None = None  # 漂移方向（部分应用，DRIFT_STEP_RATIO 步长）


class PersonaDriftRequest(BaseModel):
    subject_id: str = Field(default=DEFAULT_SUBJECT_ID, min_length=1, max_length=120)
    trait_key: str = Field(min_length=1, max_length=200)
    new_value: dict[str, Any]
    trigger_event_ref: str = Field(min_length=1, max_length=400)
    reason: str = Field(default="", max_length=2000)


# ---------------------------------------------------------------------------
# 降级辅助：表未迁移 / 连接池未初始化时不抛 500
# ---------------------------------------------------------------------------
def _store_unavailable_errors() -> tuple[type[BaseException], ...]:
    import asyncpg

    return (asyncpg.exceptions.UndefinedTableError, RuntimeError)


def _neutral_emotion() -> dict[str, Any]:
    from amo_data.persona_state import EMOTION_BEHAVIOR_EFFECTS

    return {
        "emotion": "calm",
        "intensity": 0.1,
        "mood": "平稳",
        "source_event_ref": "",
        "changed_because": "初始状态，尚无经历事件",
        "behavior_effect": dict(EMOTION_BEHAVIOR_EFFECTS["calm"]),
        "revision": 0,
        "duration_minutes": None,
    }


def _neutral_hint() -> dict[str, Any]:
    from amo_data.persona_state import EMOTION_TONES

    return {
        "register": "自然、简洁、QQ私聊式普通话",
        "tone": EMOTION_TONES["calm"],
        "warmth": "中",
        "pacing": "自然节奏",
        "style": "natural",
        "notes": [],
        "avoid_misread": [],
        "format_forbidden": [],
    }


def _neutral_physical() -> dict[str, Any]:
    return {"fatigue": 0.0, "sleep_quality": None, "notes": "", "source_event_ref": "", "updated_at": None}


def _neutral_expression() -> dict[str, Any]:
    return {"style": "natural", "reason": "", "source_ref": "", "updated_at": None}


# ---------------------------------------------------------------------------
# 读取
# ---------------------------------------------------------------------------
@router.get("/v1/persona/state")
async def get_persona_state(
    principal: Annotated[Principal, Depends(require_scope(_READ_SCOPE))],
    subject_id: Annotated[str, Query(min_length=1, max_length=120)] = DEFAULT_SUBJECT_ID,
    relationship: Annotated[str, Query(max_length=20)] = "intimate",
) -> dict[str, Any]:
    """稳定人格特征 + 当前情绪状态 + 外部表达倾向（回复层直接消费 hint）。"""
    from amo_data.persona_state import AsyncpgPersonaStateStore, PersonaStateEngine

    try:
        async with database.connection() as conn:
            engine = await PersonaStateEngine.load(AsyncpgPersonaStateStore(), conn, subject_id)
    except _store_unavailable_errors() as exc:
        return {
            "subject_id": subject_id,
            "persisted": False,
            "note": f"persona 存储未就绪（迁移 055 未合入或连接池未初始化）：{exc}",
            "persona": {"subject_id": subject_id, "trait_count": 0, "foundation_count": 0,
                        "growth_count": 0, "audit_count": 0, "traits": []},
            "emotion": _neutral_emotion(),
            "physical": _neutral_physical(),
            "expression_style": _neutral_expression(),
            "expression_hint": {**_neutral_hint(), "relationship": relationship},
        }

    internal = engine.internal_snapshot()
    return {
        "subject_id": subject_id,
        "persisted": internal["persona"]["trait_count"] > 0,
        "persona": internal["persona"],
        "emotion": internal["emotion"],
        "physical": internal["physical"],
        "expression_style": internal["expression_style"],
        "expression_hint": engine.external_expression_hint(relationship=relationship),
    }


@router.get("/v1/emotion/state")
async def get_emotion_state(
    principal: Annotated[Principal, Depends(require_scope(_READ_SCOPE))],
    subject_id: Annotated[str, Query(min_length=1, max_length=120)] = DEFAULT_SUBJECT_ID,
) -> dict[str, Any]:
    """情绪/mood/强度/来源/持续时间/变化原因/行为效应，附身体与表达分面及转移历史。"""
    from amo_data.persona_state import AsyncpgPersonaStateStore, PersonaStateEngine

    try:
        async with database.connection() as conn:
            engine = await PersonaStateEngine.load(AsyncpgPersonaStateStore(), conn, subject_id)
    except _store_unavailable_errors() as exc:
        return {
            "subject_id": subject_id,
            "persisted": False,
            "note": f"persona 存储未就绪：{exc}",
            "emotion": _neutral_emotion(),
            "physical": _neutral_physical(),
            "expression_style": _neutral_expression(),
            "recent_transitions": [],
        }

    internal = engine.internal_snapshot()
    return {
        "subject_id": subject_id,
        "persisted": internal["persona"]["trait_count"] > 0 or bool(internal["emotion"]["source_event_ref"]),
        "emotion": internal["emotion"],
        "physical": internal["physical"],
        "expression_style": internal["expression_style"],
        "recent_transitions": internal["recent_transitions"],
    }


# ---------------------------------------------------------------------------
# 经历驱动的情绪变化（无随机；event_ref 必填）
# ---------------------------------------------------------------------------
@router.post("/v1/emotion/apply-experience")
async def apply_experience(
    request: ApplyExperienceRequest,
    principal: Annotated[Principal, Depends(require_scope(_WRITE_SCOPE))],
) -> dict[str, Any]:
    from amo_data.persona_state import (
        AsyncpgPersonaStateStore,
        ExperienceEvent,
        PersonaStateEngine,
    )

    event = ExperienceEvent(
        event_ref=request.event_ref,
        description=request.description,
        valence=request.valence,
        arousal=request.arousal,
        emotion_hint=request.emotion_hint,
        kind=request.kind,
        magnitude=request.magnitude,
        trait_key=request.trait_key,
        drift=request.drift,
    )

    store = AsyncpgPersonaStateStore()
    try:
        async with database.connection() as conn:
            engine = await PersonaStateEngine.load(store, conn, request.subject_id)
            result = engine.apply_experience(event)
            if event.kind == "physical":
                await store.save_physical_state(conn, request.subject_id, engine.physical.state)
            else:
                transition = engine.emotion.history()[-1]
                await store.append_transition(conn, request.subject_id, transition)
                await store.save_emotion_state(conn, request.subject_id, engine.emotion.state)
            # GROWTH 演化落库：trait 漂移（更新或追加 GROWTH 版本）＋审计。
            if result.get("drift") and event.trait_key:
                drift_trait = engine.persona.trait(event.trait_key)
                drift_audit = engine.persona.audit_log()[-1]
                if drift_trait is not None:
                    if drift_audit.change_kind == "GROWTH_VERSION":
                        await store.insert_trait(conn, drift_trait)
                    else:
                        await store.update_trait(conn, drift_trait)
                await store.append_audit(conn, drift_audit)
    except _store_unavailable_errors() as exc:
        raise HTTPException(status_code=503, detail=f"persona_store_unavailable: {exc}") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    internal = engine.internal_snapshot()
    return {
        "subject_id": request.subject_id,
        "applied": True,
        "result": result,
        "emotion": internal["emotion"],
        "physical": internal["physical"],
        "expression_hint": engine.external_expression_hint(),
    }


# ---------------------------------------------------------------------------
# 人格缓慢微调（带审计；FOUNDATION 不可变 → GROWTH 新版本追加）
# ---------------------------------------------------------------------------
@router.post("/v1/persona/drift")
async def drift_persona(
    request: PersonaDriftRequest,
    principal: Annotated[Principal, Depends(require_scope(_WRITE_SCOPE))],
) -> dict[str, Any]:
    from amo_data.persona_state import AsyncpgPersonaStateStore, StablePersona

    store = AsyncpgPersonaStateStore()
    try:
        async with database.connection() as conn:
            persona = StablePersona(subject_id=request.subject_id)
            persona.restore(await store.load_traits(conn, request.subject_id))
            audit = persona.apply_slow_drift(
                request.trait_key,
                request.new_value,
                trigger_event_ref=request.trigger_event_ref,
                reason=request.reason,
            )
            latest = persona.trait(request.trait_key)
            if audit.change_kind == "GROWTH_VERSION":
                await store.insert_trait(conn, latest)
            else:
                await store.update_trait(conn, latest)
            await store.append_audit(conn, audit)
    except _store_unavailable_errors() as exc:
        raise HTTPException(status_code=503, detail=f"persona_store_unavailable: {exc}") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {
        "subject_id": request.subject_id,
        "applied": True,
        "audit": audit.to_dict(),
        "trait": latest.to_dict() if latest is not None else None,
        "foundation_immutable_respected": audit.change_kind == "GROWTH_VERSION",
    }