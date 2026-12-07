"""Context Retrieval Engine HTTP 路由（main.py 注册后，webui/SDK 入口真正调到引擎实现）。

接线缺口修复（2026-12-07 审计）：webui.py 早已配置 ``/v1/context/retrieve`` 操作入口，
但引擎模块 ``context_retrieval.py``（065 五类表）没有任何路由暴露——入口调到的是
routes.py 的旧 FTS 检索。本模块把引擎门面 ``ContextRetrievalEngine`` 的五步流程注册为：

    POST /v1/context/retrieve   步骤①-④：识别 → 双检索合并 → 组装 → 模型 payload
    POST /v1/context/recognize  步骤①：话题/人物/指代识别（纯逻辑，无 DB）
    POST /v1/context/assemble   步骤③：上下文组装（来源保留分节 + token 预算）
    POST /v1/context/update     步骤⑤：记忆更新计划（dry-run）与执行（入库/事件/
                                摘要失效/关系提炼/向量刷新；可附挂会话摘要）

路径冲突说明：``/v1/context/retrieve`` 与 routes.py 旧 FTS 路由同路径同方法。
main.py 中本路由先于 routes.router 注册，FastAPI 按注册顺序首个匹配生效，
因此 webui/SDK 入口命中引擎实现。响应为旧契约超集：``items``/``count``/
``request_id`` 保留（SDK ``compat.search`` 消费 title/body/verification/source_ref），
另增 recognized/sections/rendered_text/model_payload 与逐条来源标注
（原文 RAW_MESSAGE 与模型摘要 MODEL_SUMMARY 分开，摘要强制“模型生成·非原文”）。

Embedder 解析（模型无关）：优先本地真实向量模型（AMO_DATA_LOCAL_EMBEDDING_MODEL_PATH，
bge-small-zh-v1.5，512 维）；未配置/不可用时回退 ``HashingEmbedder`` 确定性兜底，
响应 ``embedder`` 字段如实声明所用模型与回退原因。
"""

from __future__ import annotations

import hashlib
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Annotated, Any, AsyncIterator, Literal, Mapping

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from amo_data.auth import Principal, require_scope
from amo_data.context_retrieval import (
    SOURCE_ENTITY_RELATION,
    SOURCE_MEMORY_EVENT,
    SOURCE_MODEL_SUMMARY,
    SOURCE_RAW_MESSAGE,
    ContextItem,
    ContextRetrievalEngine,
    ContextSection,
    Embedder,
    EmbeddingRecord,
    HashingEmbedder,
    MemoryUpdatePlan,
    MergeConfig,
    MessageTurn,
    PersonHint,
    PostgresContextStore,
    RelationRecord,
    SummaryRecord,
    assemble_context,
    plan_memory_update,
    recognize_context,
    window_since,
)
from amo_data.db import database

router = APIRouter(prefix="/v1/context", tags=["context-engine"])

_TIME_WINDOWS = Literal["last_turns", "last_day", "last_week"]


# ---------------------------------------------------------------------------
# 请求模型（webui 扁平字段 + 原始 JSON 覆盖；旧 webui/SDK 字段兼容接收）
# ---------------------------------------------------------------------------


class ContextEngineRetrieveRequest(BaseModel):
    """POST /v1/context/retrieve 请求体。"""

    query: str = Field(min_length=1, max_length=4000)
    conversation_id: str = ""
    speaker: str = ""
    recipient: str = ""
    time_window: _TIME_WINDOWS = "last_week"
    recent_turns: int = Field(default=20, ge=1, le=100)
    limit: int = Field(default=12, ge=1, le=50)
    budget_tokens: int = Field(default=2400, ge=200, le=20000)
    include_payload: bool = True
    system_prompt: str = ""
    known_persons: list[dict[str, Any]] = Field(default_factory=list)
    # 旧契约字段（webui/SDK 沿用；引擎不按此过滤，仅回显供审计）。
    scope_type: str = "PRIVATE"
    domains: list[str] = Field(default_factory=list)
    entity_ids: list[str] = Field(default_factory=list)
    visibility: list[str] = Field(default_factory=list)


class ContextRecognizeRequest(BaseModel):
    """POST /v1/context/recognize 请求体（步骤①，纯逻辑）。"""

    text: str = Field(min_length=1, max_length=4000)
    known_persons: list[dict[str, Any]] = Field(default_factory=list)
    recent_speakers: list[str] = Field(default_factory=list)
    max_topics: int = Field(default=8, ge=1, le=30)


class ContextAssembleRequest(BaseModel):
    """POST /v1/context/assemble 请求体（步骤③；items 为 ContextItem 形状字典）。"""

    items: list[dict[str, Any]] = Field(default_factory=list)
    persona_block: str = ""
    budget_tokens: int = Field(default=2400, ge=50, le=20000)
    max_per_section: int = Field(default=12, ge=1, le=100)


class ContextUpdateRequest(BaseModel):
    """POST /v1/context/update 请求体（步骤⑤：新对话入库 + 记忆更新）。"""

    conversation_id: str = Field(min_length=1, max_length=200)
    turn_index: int = Field(ge=0)
    content: str = Field(min_length=1, max_length=30000)
    speaker: str = ""
    speaker_id: str | None = None
    speaker_role: Literal["user", "assistant", "system", "tool"] = "user"
    recipient: str = ""
    recipient_entity_id: str | None = None
    occurred_at: datetime | None = None
    # 可选：附挂会话阶段摘要（模型生成层，向量按 MODEL_SUMMARY 与原文分开入库）。
    summary: str | None = None
    summary_stage: str = ""
    start_turn: int | None = Field(default=None, ge=0)
    end_turn: int | None = Field(default=None, ge=0)
    source_message_ids: list[str] = Field(default_factory=list)
    generated_by: str = ""
    generator_kind: Literal["MODEL", "HUMAN", "SYSTEM"] = "MODEL"
    # 可选：人物关系候选（subject 必须为 entities 表 UUID）。
    relation_hints: list[dict[str, Any]] = Field(default_factory=list)
    embed: bool = True
    execute: bool = True


# ---------------------------------------------------------------------------
# 序列化辅助
# ---------------------------------------------------------------------------


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _item_to_dict(item: ContextItem) -> dict[str, Any]:
    """ContextItem → JSON（引擎来源字段 + 旧响应契约兼容字段）。"""
    return {
        "id": item.id,
        "source_kind": item.source_kind,
        "source_table": item.source_table,
        "source_id": item.source_id,
        "provenance_tag": item.provenance_tag(),
        "is_model_generated": item.is_model_generated,
        "generated_by": item.generated_by,
        "generated_at": _iso(item.generated_at),
        "title": item.title,
        "body": item.body,
        "occurred_at": _iso(item.occurred_at),
        "speaker": item.speaker,
        "speaker_role": item.speaker_role,
        "recipient": item.recipient,
        "conversation_id": item.conversation_id,
        "turn_index": item.turn_index,
        "relevance": item.relevance,
        "temporal_rank": item.temporal_rank,
        "score": item.score,
        "corroborated": item.corroborated,
        # 旧 /v1/context/retrieve 契约（SDK compat.search 消费）：原文消息是
        # 观察记录（OBSERVED），模型摘要是推断（INFERRED）——绝不冒充已确认事实。
        "verification": "INFERRED" if item.is_model_generated else "OBSERVED",
        "source_ref": (
            f"{item.source_table}#{item.source_id[:8]}"
            if item.source_id
            else item.source_table
        ),
        # 知识图谱多跳（066）：hop/via/anchor/node_type 等交叉引用溯源信息。
        "metadata": dict(item.metadata),
    }


def _item_from_dict(raw: Mapping[str, Any]) -> ContextItem:
    """JSON → ContextItem（assemble 入口；缺失字段取默认，来源字段如实保留）。"""

    def _parse_dt(value: Any) -> datetime | None:
        if isinstance(value, datetime):
            return value
        if isinstance(value, str) and value:
            try:
                return datetime.fromisoformat(value.replace("Z", "+00:00"))
            except ValueError:
                return None
        return None

    turn_index = raw.get("turn_index")
    relevance = raw.get("relevance")
    return ContextItem(
        id=str(raw.get("id") or ""),
        source_kind=str(raw.get("source_kind") or SOURCE_RAW_MESSAGE),
        source_table=str(raw.get("source_table") or "messages"),
        source_id=str(raw.get("source_id") or raw.get("id") or ""),
        title=str(raw.get("title") or ""),
        body=str(raw.get("body") or ""),
        occurred_at=_parse_dt(raw.get("occurred_at")),
        speaker=str(raw.get("speaker") or ""),
        speaker_role=str(raw.get("speaker_role") or ""),
        recipient=str(raw.get("recipient") or ""),
        conversation_id=str(raw.get("conversation_id") or ""),
        turn_index=turn_index if isinstance(turn_index, int) else None,
        relevance=float(relevance) if relevance is not None else None,
        score=float(raw.get("score") or 0.0),
        corroborated=bool(raw.get("corroborated")),
        is_model_generated=bool(raw.get("is_model_generated")),
        generated_by=str(raw.get("generated_by") or ""),
        generated_at=_parse_dt(raw.get("generated_at")),
    )


def _section_to_dict(section: ContextSection) -> dict[str, Any]:
    return {
        "kind": section.kind,
        "title": section.title,
        "note": section.note,
        "token_estimate": section.token_estimate,
        "items": [_item_to_dict(item) for item in section.items],
    }


def _person_from_dict(raw: Mapping[str, Any]) -> PersonHint:
    return PersonHint(
        entity_id=str(raw.get("entity_id") or ""),
        name=str(raw.get("name") or ""),
        aliases=tuple(str(alias) for alias in (raw.get("aliases") or ())),
    )


def _relation_from_dict(raw: Mapping[str, Any]) -> RelationRecord:
    subject = str(raw.get("subject_entity_id") or "")
    if not _is_uuid(subject):
        raise HTTPException(
            status_code=422,
            detail="relation_hints.subject_entity_id 必须是 entities 表 UUID",
        )
    object_id = raw.get("object_entity_id")
    confidence = raw.get("confidence")
    return RelationRecord(
        subject_entity_id=subject,
        relation_type=str(raw.get("relation_type") or "mentioned_in_conversation"),
        appellation=str(raw.get("appellation") or ""),
        identity_label=str(raw.get("identity_label") or ""),
        object_entity_id=str(object_id) if object_id else None,
        source_kind=str(raw.get("source_kind") or "DERIVED_FROM_ENTITIES_FACTS"),
        source_ref=str(raw.get("source_ref") or ""),
        confidence=float(confidence) if confidence is not None else None,
    )


def _is_uuid(value: str) -> bool:
    try:
        uuid.UUID(value)
        return True
    except (ValueError, TypeError, AttributeError):
        return False


def _plan_to_dict(plan: MemoryUpdatePlan) -> dict[str, Any]:
    return {
        "action_count": plan.action_count,
        "messages": [
            {
                "conversation_id": turn.conversation_id,
                "turn_index": turn.turn_index,
                "speaker": turn.speaker,
                "recipient": turn.recipient,
            }
            for turn in plan.messages_to_store
        ],
        "events": [
            {
                "event_type": event.event_type,
                "dedup_key": event.dedup_key,
                "topic": event.topic,
                "summary": event.summary,
            }
            for event in plan.events_to_enqueue
        ],
        "summaries_to_invalidate": list(plan.summaries_to_invalidate),
        "relations": [
            {
                "subject_entity_id": relation.subject_entity_id,
                "relation_type": relation.relation_type,
                "appellation": relation.appellation,
                "source_kind": relation.source_kind,
            }
            for relation in plan.relations_to_extract
        ],
        "embeddings": [
            {
                "target_table": record.target_table,
                "target_kind": record.target_kind,
                "model_id": record.model_id,
                "dimensions": record.dimensions,
            }
            for record in plan.embeddings_to_refresh
        ],
        "notes": list(plan.notes),
    }


# ---------------------------------------------------------------------------
# Embedder 解析与存储装配（模型无关；单测可注入）
# ---------------------------------------------------------------------------


class _LocalEmbedderAdapter:
    """把 LocalSemanticEncoder（encode 接口）适配为引擎 Embedder 协议（embed）。"""

    def __init__(self, encoder: Any, dimensions: int) -> None:
        self._encoder = encoder
        self.model_id = encoder.model_id
        self.dimensions = dimensions

    def embed(self, texts: Any) -> list[list[float]]:
        return self._encoder.encode(texts)


def _resolve_embedder() -> tuple[Any, str, str]:
    """真实本地向量模型优先；未配置/不可用时 HashingEmbedder 确定性兜底。

    返回 (embedder, kind, note)；kind ∈ {local_model, hashing_fallback}。
    回退原因如实写入响应，避免“以为在用真实模型、实际是哈希兜底”的误判。
    """
    try:
        from amo_data.local_semantic import (
            MODEL_DIMENSIONS,
            get_local_semantic_encoder,
        )

        encoder = get_local_semantic_encoder()
        return (
            _LocalEmbedderAdapter(encoder, MODEL_DIMENSIONS),
            "local_model",
            "本地真实向量模型（bge-small-zh-v1.5，512 维）",
        )
    except Exception as exc:  # LocalSemanticUnavailable / ImportError 等
        return (
            HashingEmbedder(),
            "hashing_fallback",
            f"本地向量模型不可用（{exc}），回退确定性 HashingEmbedder（512 维）",
        )


@asynccontextmanager
async def _engine_store(embedder: Embedder | None) -> AsyncIterator[PostgresContextStore]:
    """打开存储连接并构造 Postgres 存储（复用 amo_data.db 连接池）。

    单测 monkeypatch 本函数注入 InMemoryContextStore，即可无 DB 跑通全部路由。
    """
    async with database.connection() as conn:
        yield PostgresContextStore(conn, embedder=embedder)


async def _known_persons_for(store: Any) -> list[PersonHint]:
    """从 entities 加载 PERSON 实体（名字+别名）供步骤①人物识别；内存存储无连接则空。"""
    conn = getattr(store, "conn", None)
    if conn is None:
        return []
    rows = await conn.fetch(
        "SELECT id, canonical_name, aliases FROM entities"
        " WHERE entity_type = 'PERSON' ORDER BY canonical_name LIMIT 500"
    )
    return [
        PersonHint(
            entity_id=str(row["id"]),
            name=row["canonical_name"],
            aliases=tuple(row["aliases"] or ()),
        )
        for row in rows
    ]


def _embedder_info(embedder: Any, kind: str, note: str) -> dict[str, Any]:
    return {
        "model_id": getattr(embedder, "model_id", ""),
        "kind": kind,
        "dimensions": getattr(embedder, "dimensions", None),
        "note": note,
    }


# ---------------------------------------------------------------------------
# 路由
# ---------------------------------------------------------------------------


@router.post("/retrieve")
async def context_engine_retrieve(
    request: ContextEngineRetrieveRequest,
    principal: Annotated[Principal, Depends(require_scope("data:read"))],
) -> dict[str, Any]:
    """POST /v1/context/retrieve —— 引擎全流程（步骤①识别→②双检索合并→③组装→④payload）。

    返回完整历史经历（最近轮次硬窗口 + 时间窗 + 语义向量），非孤立关键词；
    每条结果带来源标注（谁/何时/对谁/说了啥），原文与模型摘要分节分开。
    """
    embedder, embedder_kind, embedder_note = _resolve_embedder()
    async with _engine_store(embedder) as store:
        persons = (
            [_person_from_dict(person) for person in request.known_persons]
            or await _known_persons_for(store)
        )
        engine = ContextRetrievalEngine(
            store,
            embedder=embedder,
            merge_config=MergeConfig(
                hard_window_turns=request.recent_turns,
                max_items=max(40, request.limit),
            ),
            recent_turns=request.recent_turns,
            time_window=request.time_window,
            budget_tokens=request.budget_tokens,
            known_persons=persons,
            system_prompt=request.system_prompt,
        )
        result = await engine.run(
            request.query,
            conversation_id=request.conversation_id,
            speaker=request.speaker,
            recipient=request.recipient,
        )
    merged_dicts = [_item_to_dict(item) for item in result.merged_items]
    return {
        "request_id": str(uuid.uuid4()),
        "engine": "context_retrieval",
        "retrieval_mode": "context_engine",
        "query": request.query,
        "conversation_id": request.conversation_id,
        "echo_request": {
            "scope_type": request.scope_type,
            "domains": request.domains,
            "entity_ids": request.entity_ids,
            "visibility": request.visibility,
        },
        "embedder": _embedder_info(embedder, embedder_kind, embedder_note),
        "time_window": {
            "window": request.time_window,
            "since": _iso(window_since(request.time_window)),
            "recent_turns": request.recent_turns,
        },
        "recognized": result.recognized.to_dict(),
        "counts": {
            "temporal": result.temporal_count,
            "semantic": result.semantic_count,
            "merged": len(result.merged_items),
            "raw_messages": sum(
                1 for item in result.merged_items if item.source_kind == SOURCE_RAW_MESSAGE
            ),
            "model_summaries": sum(
                1 for item in result.merged_items if item.source_kind == SOURCE_MODEL_SUMMARY
            ),
            "events": sum(
                1 for item in result.merged_items if item.source_kind == SOURCE_MEMORY_EVENT
            ),
            "relations": sum(
                1 for item in result.merged_items
                if item.source_kind == SOURCE_ENTITY_RELATION
            ),
            # 知识图谱多跳（066）：顺交叉引用带出的关联节点数。
            "cross_refs": result.cross_ref_count,
            "bundle_items": result.bundle.item_count,
            "token_estimate": result.bundle.token_estimate,
        },
        "has_raw_evidence": result.has_raw_evidence,
        "has_summary_evidence": result.has_summary_evidence,
        "items": merged_dicts[: request.limit],
        "sections": [_section_to_dict(section) for section in result.bundle.sections],
        "rendered_text": result.bundle.rendered_text,
        "provenance_manifest": [dict(entry) for entry in result.bundle.provenance_manifest],
        "model_payload": result.model_payload if request.include_payload else [],
        "count": len(result.merged_items),
    }


@router.post("/recognize")
async def context_engine_recognize(
    request: ContextRecognizeRequest,
    principal: Annotated[Principal, Depends(require_scope("data:read"))],
) -> dict[str, Any]:
    """POST /v1/context/recognize —— 步骤①：话题/人物/指代识别（纯逻辑，无 DB）。"""
    recognized = recognize_context(
        request.text,
        known_persons=[
            _person_from_dict(person) for person in request.known_persons
        ],
        recent_speakers=request.recent_speakers,
        max_topics=request.max_topics,
    )
    return {"request_id": str(uuid.uuid4()), "recognized": recognized.to_dict()}


@router.post("/assemble")
async def context_engine_assemble(
    request: ContextAssembleRequest,
    principal: Annotated[Principal, Depends(require_scope("data:read"))],
) -> dict[str, Any]:
    """POST /v1/context/assemble —— 步骤③：上下文组装（来源保留分节 + token 预算）。

    items 为 ContextItem 形状字典（原文/摘要来源字段如实保留）；空 items 返回空包。
    """
    bundle = assemble_context(
        [_item_from_dict(raw) for raw in request.items],
        persona_block=request.persona_block,
        budget_tokens=request.budget_tokens,
        max_per_section=request.max_per_section,
    )
    return {
        "request_id": str(uuid.uuid4()),
        "sections": [_section_to_dict(section) for section in bundle.sections],
        "rendered_text": bundle.rendered_text,
        "token_estimate": bundle.token_estimate,
        "item_count": bundle.item_count,
        "provenance_manifest": [dict(entry) for entry in bundle.provenance_manifest],
    }


@router.post("/update")
async def context_engine_update(
    request: ContextUpdateRequest,
    principal: Annotated[Principal, Depends(require_scope("data:write:memory"))],
) -> dict[str, Any]:
    """POST /v1/context/update —— 步骤⑤：新对话入库 + 记忆更新计划/执行。

    execute=false 为 dry-run（只产计划不写库）；执行时：messages 原文追加、
    MessageReceived 事件入队、未覆盖新轮次的 ACTIVE 摘要置 STALE、人物关系候选
    提炼、原文向量刷新（RAW_MESSAGE）。附挂 summary 时另行写入 conversation_summaries
    并按 MODEL_SUMMARY 单独存向量（与原文严格分开）。
    """
    if request.end_turn is not None and request.start_turn is not None:
        if request.end_turn < request.start_turn:
            raise HTTPException(status_code=422, detail="end_turn 不能小于 start_turn")

    embedder: Any = None
    embedder_kind = "none"
    embedder_note = "embed=false：本次不生成/刷新向量"
    if request.embed:
        embedder, embedder_kind, embedder_note = _resolve_embedder()

    turn = MessageTurn(
        conversation_id=request.conversation_id,
        turn_index=request.turn_index,
        content=request.content,
        speaker=request.speaker,
        speaker_id=request.speaker_id,
        speaker_role=request.speaker_role,
        recipient=request.recipient,
        recipient_entity_id=request.recipient_entity_id,
        occurred_at=request.occurred_at,
    )
    relation_hints = [_relation_from_dict(raw) for raw in request.relation_hints]

    async with _engine_store(embedder) as store:
        if not request.execute:
            recognized = recognize_context(turn.content)
            active = await store.active_summaries(turn.conversation_id)
            plan = plan_memory_update(
                turn,
                recognized=recognized,
                active_summaries=active,
                embedder=embedder,
                relation_hints=relation_hints,
            )
            return {
                "executed": False,
                "request_id": str(uuid.uuid4()),
                "plan": _plan_to_dict(plan),
                "embedder": _embedder_info(embedder, embedder_kind, embedder_note),
            }

        # 追加不改动：同一 (conversation_id, turn_index) 重复入库会被存储层
        # ON CONFLICT DO NOTHING 静默跳过并导致向量目标解析失败，此处显式 409。
        conn = getattr(store, "conn", None)
        if conn is not None:
            existing = await conn.fetchval(
                "SELECT 1 FROM messages WHERE conversation_id = $1 AND turn_index = $2",
                turn.conversation_id,
                turn.turn_index,
            )
            if existing:
                raise HTTPException(
                    status_code=409,
                    detail="turn_already_ingested：该 conversation_id+turn_index 已入库",
                )

        engine = ContextRetrievalEngine(
            store,
            embedder=embedder,
            known_persons=await _known_persons_for(store),
        )
        counts = await engine.ingest_turn(turn, relation_hints=relation_hints)

        summary_id: str | None = None
        summary_text = (request.summary or "").strip()
        if summary_text:
            record = SummaryRecord(
                id="",
                conversation_id=request.conversation_id,
                summary=summary_text,
                stage=request.summary_stage,
                start_turn=request.start_turn,
                end_turn=request.end_turn,
                source_message_ids=tuple(request.source_message_ids),
                generated_by=request.generated_by,
                generator_kind=request.generator_kind,
                state="ACTIVE",
                created_at=datetime.now(timezone.utc),
            )
            summary_id = await store.add_summary(record)
            if embedder is not None and summary_id:
                vector = embedder.embed([record.summary])[0]
                await store.add_embedding(
                    EmbeddingRecord(
                        target_table="conversation_summaries",
                        target_id=summary_id,
                        target_kind=SOURCE_MODEL_SUMMARY,
                        model_id=embedder.model_id,
                        vector=tuple(vector),
                        text_hash=hashlib.sha256(
                            record.summary.encode("utf-8")
                        ).hexdigest(),
                        dimensions=len(vector),
                    )
                )
                counts["summaries"] = 1

        return {
            "executed": True,
            "request_id": str(uuid.uuid4()),
            "counts": counts,
            "summary_id": summary_id,
            "embedder": _embedder_info(embedder, embedder_kind, embedder_note),
        }