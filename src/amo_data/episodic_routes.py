"""情景经历记忆 HTTP 路由（V4-3 集成层，深化版）。

把 :mod:`amo_data.episodic_memory` 接到数据平台 HTTP 面：

- ``POST /v1/episodic/record`` —— record_episode + 幂等持久化 + 检索镜像：
  记录一段经历的全过程（why/pre_state/choice/duration/actions/feeling/
  worth_revisiting/future_influence + 扩展 aspect location/companions/cost +
  9 过程阶段 + epistemic_status + 证据指针），落库 memory_items
  （``source_type='EPISODE_RECORD'``，054 的 epistemic_status/conflict_group 列，
  011 的 idempotency_key/request_hash 幂等列），并镜像一行
  ``retrieval_documents``（``source_type='EPISODE'``，含 jieba zh_tokens）：
    * ① FTS/向量召回的数据源（search_vector/search_vector_zh/embedding）；
    * ④ 与主动记忆召回协同：/v1/memory/retrieve（autonomous_recall 扫描全部
      source_type）自动把情景经历纳入 FTS/向量/实体三路召回，无需改动召回侧。
- ``GET /v1/episodic/retrieve?subject_id=&query=&limit=`` —— FTS（simple +
  Jieba zh 双路 ts_rank）＋向量（embedding 列存在且本地编码模型可用时，
  可降级）两路并行，经 Agent4 ``rrf_fuse`` 融合；两路皆空时回退
  memory_items ILIKE（覆盖未镜像的历史行）。每条结果附 source_ref 解析出的
  完整 episode 结构（阶段链/细节/证据指针，可回溯原文）。

幂等（②）：``dedup_key`` 走 memory_items 的 idempotency_key（011 部分唯一
索引）＋ request_hash 载荷哈希（与 write_routes.create_memory 同语义：同键
同载荷返回既有行 created=false；同键异载荷 409 idempotency_key_payload_mismatch）。
dedup_key 同时决定确定性 episode_id（``ep-<sha256前16>``），重放不产生新身份。

风格对齐 :mod:`amo_data.memory_routes`：auth scope、薄异步壳 + 纯逻辑 helper
（单测直接覆盖）；memory_retrieval 的解析/融合函数在模块级导入（漂移时由
调用侧 ImportError 显式暴露，与同仓库模块同生命周期）。
"""

from __future__ import annotations

import hashlib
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
    episode_request_hash,
    parse_timestamp,
    persist_episode,
    persist_episode_idempotent,
    record_episode,
    render_episode,
)
from amo_data.memory_retrieval import (
    RetrievalCandidate,
    _encode_query_vector,
    _retrieval_has_embedding_column,
    parse_query,
    rrf_fuse,
)
from amo_data.permissions import resolve_read_visibility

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

#: ③ 扩展 aspect（地点/同伴/花费……）：并入 details，任意自定义 aspect
#: 仍可经 details 传入；v4.0 规范八项保持不变。
EXTENDED_ASPECT_FIELDS: tuple[str, ...] = ("location", "companions", "cost")

#: record 请求的全部字段（request_to_payload 用 getattr 提取，兼容无
#: model_dump 的替身对象）。
REQUEST_FIELDS: tuple[str, ...] = (
    "title",
    "owner_entity_id",
    "domain",
    *ASPECT_FIELDS,
    *EXTENDED_ASPECT_FIELDS,
    "details",
    "stages",
    "source_pointers",
    "recorded_at",
    "partition",
    "visibility",
    "model_synthesized",
    "dedup_key",
)

#: retrieval_documents 镜像的 source_type（④：/v1/memory/retrieve 自动召回）。
EPISODE_INDEX_SOURCE_TYPE = "EPISODE"


class EpisodeRecordRequest(BaseModel):
    """POST /v1/episodic/record 请求体。

    每个 aspect 可传纯字符串（视为用户亲述，默认 USER_STATED）或对象
    ``{value, epistemic_status, uncertain, model_generated, confidence,
    source_pointer, excerpt}``；stages 为过程阶段列表；source_pointers 为
    证据指针列表（回溯原文）；``dedup_key`` 提供幂等（重复提交不新增行）。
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
    location: Any = None
    companions: Any = None
    cost: Any = None
    details: list[dict[str, Any]] = Field(default_factory=list)
    stages: list[dict[str, Any]] = Field(default_factory=list)
    source_pointers: list[dict[str, Any]] = Field(default_factory=list)
    recorded_at: str | None = None
    partition: str = "GROWTH"
    visibility: str = "PRIVATE"
    model_synthesized: bool = False
    dedup_key: str | None = None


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


def episode_id_for_dedup(dedup_key: str | None) -> str | None:
    """dedup_key -> 确定性 episode_id（重放同一经历身份不变）。"""
    if not dedup_key:
        return None
    digest = hashlib.sha256(str(dedup_key).encode("utf-8")).hexdigest()
    return f"ep-{digest[:16]}"


def _coerce_extended_aspect(name: str, value: Any) -> dict[str, Any]:
    """扩展 aspect -> details 元素（字符串或 {value, ...} 对象均可）。"""
    if isinstance(value, str) or not isinstance(value, Mapping):
        return {"aspect": name, "value": value}
    merged = dict(value)
    merged.setdefault("aspect", name)
    return merged


def build_episode_from_payload(
    payload: Mapping[str, Any], *, episode_id: str | None = None
) -> Episode:
    """请求 dict -> :class:`Episode`（v4.0 全过程；非法输入 ValueError）。

    None/缺失的 aspect 自动跳过；扩展 aspect（location/companions/cost）
    并入 details；stages/details/source_pointers 接受列表或其他可迭代。
    """
    if not isinstance(payload, Mapping):
        raise TypeError("payload must be a mapping")
    extra_details = list(payload.get("details") or ())
    for name in EXTENDED_ASPECT_FIELDS:
        value = payload.get(name)
        if value is not None:
            extra_details.append(_coerce_extended_aspect(name, value))
    kwargs: dict[str, Any] = {
        "title": payload.get("title"),
        "owner_entity_id": payload.get("owner_entity_id"),
        "domain": payload.get("domain"),
        "recorded_at": payload.get("recorded_at"),
        "partition": str(payload.get("partition") or "GROWTH"),
        "visibility": str(payload.get("visibility") or "PRIVATE"),
        "model_synthesized": bool(payload.get("model_synthesized") or False),
        "details": extra_details,
        "stages": list(payload.get("stages") or ()),
        "source_pointers": list(payload.get("source_pointers") or ()),
        "episode_id": episode_id,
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


def episode_record_response(
    episode: Episode, memory_item_id: str, *, created: bool = True
) -> dict[str, Any]:
    """record 成功响应：行 id + 认识论画像 + 阶段/aspect 细节 + 渲染文本。"""
    text = render_episode(episode)
    aspects: dict[str, list[str]] = {}
    for detail in episode.details:
        aspects.setdefault(detail.aspect, []).append(detail.value)
    return {
        "episode_id": episode.episode_id,
        "memory_item_id": memory_item_id,
        "created": created,
        "title": episode.title,
        "verification": episode.verification,
        "epistemic_status": episode.weakest_epistemic,
        "is_firsthand": episode.is_firsthand,
        "confidence": episode.confidence,
        "stages": [stage.to_dict() for stage in episode.ordered_stages],
        "stages_recorded": len(episode.stages),
        "stages_missing": list(episode.missing_stages),
        "time_anomalies": list(episode.time_anomalies()),
        "duration_conflict_stages": [
            stage.stage for stage in episode.stages if stage.duration_conflict
        ],
        "aspects": aspects,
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
  AND visibility = ANY($2::text[])
  AND ($3::uuid IS NULL OR owner_entity_id = $3::uuid)
  AND (title ILIKE $4 OR summary ILIKE $5 OR content ILIKE $6)
ORDER BY COALESCE(event_start, recorded_at) DESC
LIMIT $7
"""

#: FTS 路（retrieval_documents 镜像；simple + Jieba zh 双路 ts_rank，
#: 与 memory_retrieval._fts_path 同模式，限定 source_type='EPISODE'）。
_EPISODE_FTS_SQL = """
SELECT d.id, d.source_id, d.domain, d.title, d.body, d.partition, d.visibility,
       d.verification, d.source_ref, d.confidence, d.valid_from, d.valid_to,
       d.recorded_at, d.updated_at, d.entity_ids,
       GREATEST(
           ts_rank(d.search_vector, plainto_tsquery('simple', $3)),
           ts_rank(d.search_vector_zh, to_tsquery('simple', $4))
       ) AS fts_rank
FROM retrieval_documents d
WHERE d.source_type = $2
  AND d.visibility = ANY($1::text[])
  AND (d.search_vector @@ plainto_tsquery('simple', $3)
       OR d.search_vector_zh @@ to_tsquery('simple', $4))
  {subject}
ORDER BY fts_rank DESC, d.updated_at DESC
LIMIT $5
"""

#: 向量路（embedding 列存在且查询可编码时；<=> 余弦距离，与
#: memory_retrieval._vector_path 同模式）。
_EPISODE_VECTOR_SQL = """
SELECT d.id, d.source_id, d.domain, d.title, d.body, d.partition, d.visibility,
       d.verification, d.source_ref, d.confidence, d.valid_from, d.valid_to,
       d.recorded_at, d.updated_at, d.entity_ids
FROM retrieval_documents d
WHERE d.source_type = $2
  AND d.visibility = ANY($1::text[])
  AND d.embedding IS NOT NULL
  {subject}
ORDER BY d.embedding <=> $3::vector
LIMIT $4
"""

#: 检索镜像行（①数据源 + ④与 /v1/memory/retrieve 协同）；幂等
#: ON CONFLICT (source_type, source_id) DO NOTHING（001 唯一约束）。
_INDEX_EPISODE_SQL = """
INSERT INTO retrieval_documents (
    source_type, source_id, domain, title, body, zh_tokens, partition,
    visibility, verification, source_ref, entity_ids, valid_from, valid_to,
    confidence, mutability
) VALUES (
    $1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11::uuid[],
    $12::timestamptz, $13::timestamptz, $14, $15
)
ON CONFLICT (source_type, source_id) DO NOTHING
"""


def _row_to_candidate(row: Mapping[str, Any], path: str) -> RetrievalCandidate:
    """retrieval_documents 行 -> RetrievalCandidate（rrf_fuse 输入形态）。"""

    def get(key: str) -> Any:
        try:
            return row[key]
        except (KeyError, IndexError, TypeError):
            return None

    confidence = get("confidence")
    return RetrievalCandidate(
        id=str(get("id")),
        source_type=str(get("source_type") or EPISODE_INDEX_SOURCE_TYPE),
        source_id=str(get("source_id")),
        domain=str(get("domain") or ""),
        title=str(get("title") or ""),
        body=str(get("body") or ""),
        partition=str(get("partition") or "GROWTH"),
        visibility=str(get("visibility") or "PRIVATE"),
        verification=str(get("verification") or "UNCONFIRMED"),
        mutability=get("mutability"),
        source_ref=get("source_ref"),
        confidence=float(confidence) if confidence is not None else None,
        valid_from=get("valid_from"),
        valid_to=get("valid_to"),
        recorded_at=get("recorded_at"),
        updated_at=get("updated_at"),
        entity_ids=[str(e) for e in (get("entity_ids") or ())],
        paths=[path],
    )


def _candidate_to_item(
    candidate: RetrievalCandidate,
    *,
    rrf_score: float | None = None,
    ranks: Mapping[str, int] | None = None,
    body_excerpt: int = 500,
) -> dict[str, Any]:
    """候选 -> 召回结果条目（附 source_ref 解析的完整 episode，回溯原文）。"""
    item: dict[str, Any] = {
        "id": candidate.id,
        "memory_item_id": candidate.source_id,
        "title": candidate.title,
        "body": candidate.body[:body_excerpt],
        "verification": candidate.verification,
        "recorded_at": _iso_or_none(candidate.recorded_at),
        "paths": candidate.paths,
        "episode": None,
    }
    if rrf_score is not None:
        item["rrf_score"] = round(rrf_score, 6)
    if ranks:
        item["ranks"] = dict(ranks)
    raw_ref = candidate.source_ref
    if isinstance(raw_ref, str) and raw_ref.strip():
        try:
            parsed = json.loads(raw_ref)
        except ValueError:
            parsed = None
        if isinstance(parsed, dict):
            item["episode"] = parsed
    return item


def row_to_retrieve_result(row: Mapping[str, Any]) -> dict[str, Any]:
    """memory_items 行 -> ILIKE 回退结果（与 _candidate_to_item 键形态一致）。"""

    def get(key: str) -> Any:
        try:
            return row[key]
        except (KeyError, IndexError, TypeError):
            return None

    result: dict[str, Any] = {
        "id": str(get("id")) if get("id") is not None else None,
        "memory_item_id": str(get("id")) if get("id") is not None else None,
        "title": get("title"),
        "body": get("content"),
        "verification": get("verification"),
        "epistemic_status": get("epistemic_status"),
        "conflict_group": get("conflict_group"),
        "event_start": _iso_or_none(get("event_start")),
        "event_end": _iso_or_none(get("event_end")),
        "recorded_at": _iso_or_none(get("recorded_at")),
        "paths": ["ilike_fallback"],
        "episode": None,
    }
    raw_ref = get("source_ref")
    if isinstance(raw_ref, str) and raw_ref.strip():
        try:
            parsed = json.loads(raw_ref)
        except ValueError:
            parsed = None
        if isinstance(parsed, dict):
            result["episode"] = parsed
    return result


def _parse_subject_id(value: Any) -> UUID | None:
    if value is None or str(value).strip() == "":
        return None
    try:
        return UUID(str(value))
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="subject_id must be a uuid")


def _zh_tokens_best_effort(text: str) -> str | None:
    """Jieba 分词镜像列（053）；jieba 不可用时返回 None（仅 search_vector）。"""
    try:
        from amo_data.routes import _zh_tokens

        return _zh_tokens(text) or None
    except Exception:  # ImportError/词典缺失等：镜像降级，回填任务可后补
        return None


# ---------------------------------------------------------------------------
# HTTP 层（薄壳：校验 -> 纯逻辑 -> 落库/镜像/召回 -> 序列化）
# ---------------------------------------------------------------------------


@router.post("/record")
async def record_episodic(
    request: EpisodeRecordRequest,
    principal: Annotated[Principal, Depends(require_scope("data:write:memory"))],
) -> dict[str, Any]:
    """记录一段情景经历（v4.0 §6/§7 全过程）；dedup_key 幂等。"""
    payload = request_to_payload(request)
    dedup_key = str(payload.get("dedup_key") or "").strip() or None
    try:
        episode = build_episode_from_payload(
            payload, episode_id=episode_id_for_dedup(dedup_key)
        )
    except (TypeError, ValueError) as error:
        raise HTTPException(status_code=422, detail=str(error))

    owner = _parse_uuid_or_422(episode.owner_entity_id)
    request_hash = episode_request_hash(payload) if dedup_key else None

    async with database.connection() as conn:
        async with conn.transaction():
            await _ensure_owner_entity(conn, owner)
            if dedup_key:
                result = await persist_episode_idempotent(
                    conn,
                    episode,
                    idempotency_key=dedup_key,
                    request_hash=request_hash,
                )
                if not result.created:
                    if result.existing_request_hash != request_hash:
                        raise HTTPException(
                            status_code=409, detail="idempotency_key_payload_mismatch"
                        )
                    existing = await _load_episode_payload(conn, result.memory_item_id)
                    return episode_record_response(
                        existing or episode, result.memory_item_id, created=False
                    )
                memory_item_id = result.memory_item_id
                created = True
            else:
                try:
                    memory_item_id = await persist_episode(conn, episode)
                except (TypeError, ValueError) as error:
                    raise HTTPException(status_code=422, detail=str(error))
                created = True
            # ①④ 检索镜像：FTS/向量数据源 + /v1/memory/retrieve 自动召回。
            # 镜像失败不阻断经历落库（fail-open 检索增强；memory_items 是正身）。
            index_warning = None
            try:
                await _index_episode_for_retrieval(conn, episode, memory_item_id)
            except Exception as error:  # noqa: BLE001 - 检索增强不得阻断写入
                index_warning = f"retrieval_index_failed: {error}"

    response = episode_record_response(episode, memory_item_id, created=created)
    if index_warning:
        response["index_warning"] = index_warning
    return response


async def _ensure_owner_entity(conn, owner: UUID) -> None:
    """owner 实体必须存在（memory_items.owner_entity_id FK；友好 422 而非 500）。"""
    record = await conn.fetchrow("SELECT 1 FROM entities WHERE id = $1", owner)
    if record is None:
        raise HTTPException(status_code=422, detail="unknown_owner_entity")


async def _load_episode_payload(conn, memory_item_id: str) -> Episode | None:
    """按行 id 读回 episode 结构（幂等命中时重建响应；解析失败返回 None）。"""
    row = await conn.fetchrow(
        "SELECT source_ref FROM memory_items WHERE id = $1",
        _parse_uuid_or_none(memory_item_id),
    )
    if row is None:
        return None
    raw = row["source_ref"]
    if not isinstance(raw, str):
        return None
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    try:
        return Episode.from_dict(data)
    except (TypeError, ValueError, KeyError):
        return None


async def _index_episode_for_retrieval(conn, episode: Episode, memory_item_id: str) -> None:
    """写 retrieval_documents 镜像行（FTS zh_tokens + 向量数据源 + 协同召回）。"""
    body = render_episode(episode)
    owner = _parse_uuid(episode.owner_entity_id)
    await conn.execute(
        _INDEX_EPISODE_SQL,
        EPISODE_INDEX_SOURCE_TYPE,
        _parse_uuid(memory_item_id),
        episode.domain or "GENERAL",
        episode.title,
        body,
        _zh_tokens_best_effort(f"{episode.title} {body}"),
        episode.partition,
        episode.visibility,
        episode.verification,
        json.dumps(episode.to_dict(), ensure_ascii=False),
        [owner] if owner is not None else [],
        # asyncpg 对 $n::timestamptz 参数要求 datetime 对象。
        parse_timestamp(episode.event_start),
        parse_timestamp(episode.event_end),
        episode.confidence,
        "APPEND_ONLY",
    )


@router.get("/retrieve")
async def retrieve_episodic(
    query: Annotated[str, Query(min_length=1, max_length=500)],
    principal: Annotated[Principal, Depends(require_scope("data:read"))],
    subject_id: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> dict[str, Any]:
    """FTS＋向量混合召回情景经历（rrf_fuse 融合）；皆空回退 ILIKE。

    每条附 source_ref 解析的完整 episode 结构（可回溯原文）；情景经历同时
    已被 /v1/memory/retrieve（autonomous_recall）按 source_type='EPISODE'
    纳入多路召回（协同，无需召回侧改动）。
    """
    owner = _parse_subject_id(subject_id)
    try:
        allowed_visibility = resolve_read_visibility(principal, None, scope_type="PRIVATE")
    except Exception as error:
        detail = getattr(error, "detail", None) or str(error)
        raise HTTPException(status_code=403, detail=f"visibility:{detail}")

    parsed = parse_query(query)
    raw_text = parsed.raw_text
    segmented = " ".join(parsed.tokens or ())
    seg_or_query = segmented.replace(" ", " | ") if segmented else raw_text

    rankings: list[tuple[str, list[RetrievalCandidate]]] = []
    vector_status: dict[str, Any] = {"status": "skipped", "reason": "not_attempted"}
    async with database.connection() as conn:
        # -- FTS 路（simple + Jieba zh 双路 ts_rank）--
        if owner is not None:
            fts_sql = _EPISODE_FTS_SQL.format(subject="AND d.entity_ids && $6::uuid[]")
            # $6 声明为 uuid[]：必须绑列表（asyncpg 按声明类型编码）。
            fts_params: list[Any] = [allowed_visibility, EPISODE_INDEX_SOURCE_TYPE,
                                     raw_text, seg_or_query, limit, [owner]]
        else:
            fts_sql = _EPISODE_FTS_SQL.format(subject="")
            fts_params = [allowed_visibility, EPISODE_INDEX_SOURCE_TYPE,
                          raw_text, seg_or_query, limit]
        fts_rows = await conn.fetch(fts_sql, *fts_params)
        fts_candidates = [_row_to_candidate(_as_dict(row), "fts") for row in fts_rows]
        if fts_candidates:
            rankings.append(("fts", fts_candidates))

        # -- 向量路（可降级：无 embedding 列/无本地编码模型则跳过）--
        try:
            if await _retrieval_has_embedding_column(conn):
                query_vector = _encode_query_vector(raw_text)
                if query_vector is None:
                    vector_status = {"status": "skipped", "reason": "query_embedding_unavailable"}
                else:
                    if owner is not None:
                        vector_sql = _EPISODE_VECTOR_SQL.format(
                            subject="AND d.entity_ids && $5::uuid[]"
                        )
                        vector_params: list[Any] = [allowed_visibility,
                                                    EPISODE_INDEX_SOURCE_TYPE, query_vector,
                                                    limit, [owner]]
                    else:
                        vector_sql = _EPISODE_VECTOR_SQL.format(subject="")
                        vector_params = [allowed_visibility, EPISODE_INDEX_SOURCE_TYPE,
                                         query_vector, limit]
                    vector_rows = await conn.fetch(vector_sql, *vector_params)
                    vector_candidates = [
                        _row_to_candidate(_as_dict(row), "vector") for row in vector_rows
                    ]
                    if vector_candidates:
                        rankings.append(("vector", vector_candidates))
                        vector_status = {"status": "ok", "reason": None}
                    else:
                        vector_status = {"status": "ok", "reason": "no_matches"}
            else:
                vector_status = {"status": "skipped", "reason": "embedding_column_absent"}
        except Exception as error:  # 向量路故障降级为 FTS 单路，不拖垮召回
            vector_status = {"status": "error", "reason": str(error)[:200]}

        # -- ILIKE 回退（未镜像的历史行/新列缺失时的保底）--
        if not rankings:
            ilike_params = [
                EPISODE_SOURCE_TYPE,
                allowed_visibility,
                owner,
                f"%{raw_text}%",
                f"%{raw_text}%",
                f"%{raw_text}%",
                limit,
            ]
            ilike_rows = await conn.fetch(_RETRIEVE_SQL, *ilike_params)
            items = [row_to_retrieve_result(_as_dict(row)) for row in ilike_rows]
            mode = "ilike_fallback" if items else "empty"
            return {
                "query": query,
                "subject_id": str(owner) if owner else None,
                "mode": mode,
                "count": len(items),
                "items": items,
                "vector": vector_status,
                "also_searchable_via": "/v1/memory/retrieve",
            }

    fused = rrf_fuse(rankings)
    items = [
        _candidate_to_item(item.candidate, rrf_score=item.rrf_score, ranks=item.ranks)
        for item in fused[:limit]
    ]
    modes = {path for path, _ in rankings}
    mode = "+".join(sorted(modes)) if modes else "empty"
    return {
        "query": query,
        "subject_id": str(owner) if owner else None,
        "mode": mode,
        "count": len(items),
        "items": items,
        "vector": vector_status,
        "also_searchable_via": "/v1/memory/retrieve",
    }


def _as_dict(row: Any) -> dict[str, Any]:
    """asyncpg record / dict / 测试替身 -> dict。"""
    if isinstance(row, Mapping):
        return dict(row)
    try:
        return {key: row[key] for key in row.keys()}
    except (AttributeError, TypeError):
        return dict(row)


def _parse_uuid_or_none(value: Any) -> UUID | None:
    try:
        return _parse_uuid(value)
    except Exception:
        return None


def _parse_uuid(value: Any) -> UUID | None:
    if value is None:
        return None
    try:
        return value if isinstance(value, UUID) else UUID(str(value))
    except (TypeError, ValueError):
        return None


def _parse_uuid_or_422(value: Any) -> UUID:
    owner = _parse_uuid_or_none(value)
    if owner is None:
        raise HTTPException(status_code=422, detail="owner_entity_id must be a uuid")
    return owner