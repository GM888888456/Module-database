"""情景经历记忆 HTTP 路由（V4-3 集成层）。

把 :mod:`amo_data.episodic_memory` 接到数据平台 HTTP 面：

- ``POST /v1/episodic/record`` —— record_episode + persist_episode：
  记录一段经历的全过程（why/pre_state/choice/duration/actions/feeling/
  worth_revisiting/future_influence + 9 过程阶段 + epistemic_status +
  证据指针），落库 memory_items（source_type='EPISODE_RECORD'，054 的
  epistemic_status/conflict_group 列）。
- ``GET /v1/episodic/retrieve?subject_id=&query=&limit=`` —— 按主体 +
  关键词召回情景经历行（含 source_ref 里的完整阶段链，可回溯原文）。

风格对齐 :mod:`amo_data.memory_routes`：auth scope、请求模型 + 薄异步壳；
请求→Episode 映射、行→结果映射为纯逻辑 helper，可直接单测（不依赖 DB）。
模块导入在 handler 内按需解析（与 memory_routes 同一降级策略）。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from amo_data.auth import Principal, require_scope
from amo_data.db import database
from amo_data.episodic_memory import (
    EPISODE_SOURCE_TYPE,
    Episode,
    persist_episode,
    record_episode,
    render_episode,
)

router = APIRouter(prefix="/v1/episodic", tags=["episodic-memory"])

#: v4.0 §6 的八个 aspect（请求字段名与 record_episode 快捷参数一致）。
ASPECT_FIELDS: tuple[str, ...] = (
    "why",
    "pre_state",
    "choice",
    "duration",
    "actions",
    "feeling",
    "worth_revisiting",
    "future_influence",
)

#: record 请求的全部字段（request_to_payload 用 getattr 提取，兼容无
#: model_dump 的替身对象）。
REQUEST_FIELDS: tuple[str, ...] = (
    "title",
    "owner_entity_id",
    "domain",
    *ASPECT_FIELDS,
    "details",
    "stages",
    "source_pointers",
    "recorded_at",
    "partition",
    "visibility",
    "model_synthesized",
)


class EpisodeRecordRequest(BaseModel):
    """POST /v1/episodic/record 请求体。

    每个 aspect 可传纯字符串（视为用户亲述，默认 USER_STATED）或对象
    ``{value, epistemic_status, uncertain, model_generated, confidence,
    source_pointer, excerpt}``；stages 为过程阶段列表；source_pointers 为
    证据指针列表（回溯原文）。
    """

    title: str = Field(min_length=1, max_length=200)
    owner_entity_id: str | None = None
    domain: str | None = None
    why: Any = None
    pre_state: Any = None
    choice: Any = None
    duration: Any = None
    actions: Any = None
    feeling: Any = None
    worth_revisiting: Any = None
    future_influence: Any = None
    details: list[dict[str, Any]] = Field(default_factory=list)
    stages: list[dict[str, Any]] = Field(default_factory=list)
    source_pointers: list[dict[str, Any]] = Field(default_factory=list)
    recorded_at: str | None = None
    partition: str = "GROWTH"
    visibility: str = "PRIVATE"
    model_synthesized: bool = False


# ---------------------------------------------------------------------------
# 纯逻辑 helper（单测直接覆盖；HTTP 层只做校验/落库/序列化）
# ---------------------------------------------------------------------------


def request_to_payload(request: Any) -> dict[str, Any]:
    """请求对象 -> 纯 dict（pydantic model / 替身对象 / Mapping 均可）。"""
    if isinstance(request, Mapping):
        return dict(request)
    if hasattr(request, "model_dump"):
        try:
            return request.model_dump()
        except Exception:  # pragma: no cover - 替身对象兜底
            pass
    return {name: getattr(request, name, None) for name in REQUEST_FIELDS}


def build_episode_from_payload(payload: Mapping[str, Any]) -> Episode:
    """请求 dict -> :class:`Episode`（v4.0 全过程；非法输入 ValueError）。

    None/缺失的 aspect 自动跳过；stages/details/source_pointers 接受列表或
    其他可迭代（元素为 Mapping/数据实例，由 record_episode 强制转换）。
    """
    if not isinstance(payload, Mapping):
        raise TypeError("payload must be a mapping")
    kwargs: dict[str, Any] = {
        "title": payload.get("title"),
        "owner_entity_id": payload.get("owner_entity_id"),
        "domain": payload.get("domain"),
        "recorded_at": payload.get("recorded_at"),
        "partition": str(payload.get("partition") or "GROWTH"),
        "visibility": str(payload.get("visibility") or "PRIVATE"),
        "model_synthesized": bool(payload.get("model_synthesized") or False),
        "details": list(payload.get("details") or ()),
        "stages": list(payload.get("stages") or ()),
        "source_pointers": list(payload.get("source_pointers") or ()),
    }
    for aspect in ASPECT_FIELDS:
        value = payload.get(aspect)
        if value is not None:
            kwargs[aspect] = value
    return record_episode(**kwargs)


def _iso_or_none(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def episode_record_response(episode: Episode, memory_item_id: str) -> dict[str, Any]:
    """record 成功响应：行 id + 认识论画像 + 渲染文本（插件可直接展示）。"""
    text = render_episode(episode)
    return {
        "episode_id": episode.episode_id,
        "memory_item_id": memory_item_id,
        "title": episode.title,
        "verification": episode.verification,
        "epistemic_status": episode.weakest_epistemic,
        "is_firsthand": episode.is_firsthand,
        "stages_recorded": len(episode.stages),
        "stages_missing": list(episode.missing_stages),
        "conflict_groups": [group.group_id for group in episode.conflict_groups],
        "source_pointers": [pointer.to_dict() for pointer in episode.source_pointers],
        "text": text[:4000],
    }


_RETRIEVE_SQL = """
SELECT id, title, summary, content, event_start, event_end, verification,
       epistemic_status, conflict_group, source_type, source_ref, recorded_at
FROM memory_items
WHERE deleted_at IS NULL
  AND source_type = $1
  AND ($2::uuid IS NULL OR owner_entity_id = $2::uuid)
  AND (title ILIKE $3 OR summary ILIKE $4 OR content ILIKE $5)
ORDER BY COALESCE(event_start, recorded_at) DESC
LIMIT $6
"""


def row_to_retrieve_result(row: Mapping[str, Any]) -> dict[str, Any]:
    """memory_items 行 -> 召回结果（source_ref 可解析时附完整 episode 结构）。"""

    def get(key: str) -> Any:
        try:
            return row[key]
        except (KeyError, IndexError, TypeError):
            return None

    result: dict[str, Any] = {
        "id": str(get("id")) if get("id") is not None else None,
        "title": get("title"),
        "summary": get("summary"),
        "content": get("content"),
        "event_start": _iso_or_none(get("event_start")),
        "event_end": _iso_or_none(get("event_end")),
        "verification": get("verification"),
        "epistemic_status": get("epistemic_status"),
        "conflict_group": get("conflict_group"),
        "recorded_at": _iso_or_none(get("recorded_at")),
    }
    raw_ref = get("source_ref")
    if isinstance(raw_ref, str) and raw_ref.strip():
        try:
            parsed = json.loads(raw_ref)
        except ValueError:
            parsed = None
        if isinstance(parsed, dict):
            # 含 stages/details/source_pointers：摘要可回溯原文。
            result["episode"] = parsed
    return result


def _parse_subject_id(value: Any) -> UUID | None:
    if value is None or str(value).strip() == "":
        return None
    try:
        return UUID(str(value))
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="subject_id must be a uuid")


# ---------------------------------------------------------------------------
# HTTP 层（薄壳：校验 -> 纯逻辑 -> 落库/查询 -> 序列化）
# ---------------------------------------------------------------------------


@router.post("/record")
async def record_episodic(
    request: EpisodeRecordRequest,
    principal: Annotated[Principal, Depends(require_scope("data:write:memory"))],
) -> dict[str, Any]:
    """记录一段情景经历（v4.0 §6/§7 全过程），返回行 id 与认识论画像。"""
    try:
        episode = build_episode_from_payload(request_to_payload(request))
    except (TypeError, ValueError) as error:
        raise HTTPException(status_code=422, detail=str(error))
    try:
        async with database.connection() as conn:
            memory_item_id = await persist_episode(conn, episode)
    except (TypeError, ValueError) as error:
        raise HTTPException(status_code=422, detail=str(error))
    return episode_record_response(episode, memory_item_id)


@router.get("/retrieve")
async def retrieve_episodic(
    query: Annotated[str, Query(min_length=1, max_length=500)],
    principal: Annotated[Principal, Depends(require_scope("data:read"))],
    subject_id: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> dict[str, Any]:
    """按主体（可选）+ 关键词召回情景经历；每条附可回溯原文的 episode 结构。"""
    owner = _parse_subject_id(subject_id)
    like = f"%{str(query)}%"
    async with database.connection() as conn:
        rows = await conn.fetch(
            _RETRIEVE_SQL,
            EPISODE_SOURCE_TYPE,
            owner,
            like,
            like,
            like,
            int(limit),
        )
    items = [row_to_retrieve_result({key: row[key] for key in row.keys()}) for row in rows]
    return {
        "query": query,
        "subject_id": str(owner) if owner else None,
        "count": len(items),
        "items": items,
    }