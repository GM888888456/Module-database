# -*- coding: utf-8 -*-
"""Context Retrieval Engine 路由契约单测（无数据库、无网络）。

覆盖审计接线缺口修复（2026-12-07）：
1. main.py 注册：/v1/context/retrieve|recognize|assemble|update 四路由存在，
   且 /v1/context/retrieve 的首个匹配路由是引擎 handler（先于 routes.py 旧 FTS）；
2. 闭环字段：谁（speaker）/何时（occurred_at）/对谁（recipient）/说了啥（body）/
   前面发生啥（硬窗口+时间窗）/为何现在提（recognized 指代解析）全链路可答；
3. 来源保留：原文 RAW_MESSAGE 与模型摘要 MODEL_SUMMARY 分节、分开标注，
   摘要强制“模型生成·非原文”+生成者；旧响应契约（items/count/request_id）兼容；
4. update：dry-run 产计划不写库；执行写内存存储；重复轮次 409；
5. Embedder：HashingEmbedder 兜底（512 维、确定性）+ 本地真实模型适配协议；
6. 鉴权 scope：retrieve/recognize/assemble 需 data:read，update 需 data:write:memory。
"""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from amo_data import context_routes
from amo_data.auth import Principal, current_principal
from amo_data.context_retrieval import (
    EMBEDDING_DIMENSIONS,
    HashingEmbedder,
    InMemoryContextStore,
    cosine_similarity,
)

READ_PRINCIPAL = Principal(
    id=uuid.UUID(int=1),
    code="test-reader",
    principal_type="TEST",
    scopes=frozenset({"data:read"}),
)
WRITE_PRINCIPAL = Principal(
    id=uuid.UUID(int=2),
    code="test-writer",
    principal_type="TEST",
    scopes=frozenset({"data:read", "data:write:memory"}),
)

CONV = "conv-accept-unit"


@pytest.fixture()
def store():
    return InMemoryContextStore()


@pytest.fixture()
def client(monkeypatch, store):
    """TestClient + 内存存储 + 确定性哈希 Embedder（不打真实 DB/模型）。"""

    @asynccontextmanager
    async def _fake_store(embedder):
        yield store

    monkeypatch.setattr(context_routes, "_engine_store", _fake_store)
    monkeypatch.setattr(
        context_routes,
        "_resolve_embedder",
        lambda: (HashingEmbedder(), "hashing_fallback", "test fallback"),
    )
    app = FastAPI()
    app.include_router(context_routes.router)
    app.dependency_overrides[current_principal] = lambda: WRITE_PRINCIPAL
    return TestClient(app)


def ingest(client, index, content, **extra):
    body = {
        "conversation_id": CONV,
        "turn_index": index,
        "content": content,
        "speaker": extra.pop("speaker", "沈心墨"),
        "recipient": extra.pop("recipient", "family-group"),
        # 显式时间戳：内存存储无 DB 默认值，时间窗检索依赖 occurred_at。
        "occurred_at": (
            datetime.now(timezone.utc) - timedelta(minutes=30 - index)
        ).isoformat(),
    }
    body.update(extra)
    resp = client.post("/v1/context/update", json=body)
    assert resp.status_code == 200, resp.text
    return resp.json()


# ---------------------------------------------------------------------------
# 1. main.py 注册与路由顺序（审计缺口的核心证明）
# ---------------------------------------------------------------------------


def _iter_api_routes(routes):
    """展开 app.routes（新版 FastAPI 用 _IncludedRouter 包裹，需递归）。"""
    for route in routes:
        if hasattr(route, "original_router"):
            yield from _iter_api_routes(route.original_router.routes)
        elif hasattr(route, "routes"):
            yield from _iter_api_routes(route.routes)
        elif getattr(route, "path", None):
            yield route


def test_main_app_registers_engine_retrieve_route_first():
    from amo_data import context_routes as cr
    from amo_data.main import app

    paths = set(app.openapi()["paths"])
    for path in (
        "/v1/context/retrieve",
        "/v1/context/recognize",
        "/v1/context/assemble",
        "/v1/context/update",
    ):
        assert path in paths, path

    # 首个匹配 POST /v1/context/retrieve 的路由必须是引擎 handler（先注册先匹配），
    # 保证 webui/SDK 入口调到 context_retrieval.py 实现而非 routes.py 旧 FTS。
    matches = [
        route
        for route in _iter_api_routes(app.routes)
        if route.path == "/v1/context/retrieve" and "POST" in route.methods
    ]
    assert matches, "no POST /v1/context/retrieve route registered"
    assert matches[0].endpoint is cr.context_engine_retrieve
    # 旧 FTS 路由仍在（向后兼容），但被引擎路由遮蔽。
    assert any(
        route.endpoint.__name__ == "retrieve_context" for route in matches[1:]
    )


# ---------------------------------------------------------------------------
# 2. 闭环验收字段（谁/何时/对谁/说了啥/前面发生啥/为何提）
# ---------------------------------------------------------------------------


def test_retrieve_answers_who_when_to_whom_and_why(client, store):
    ingest(client, 0, "爷爷今天去医院做检查了，我陪他去的", speaker="沈心墨", recipient="family-group")
    ingest(client, 1, "检查结果要下午才出来，我们先回去等", speaker="林晚", recipient="family-group")
    ingest(client, 2, "好的，那我先回去做饭，晚上再问情况", speaker="沈心墨", recipient="family-group")

    resp = client.post(
        "/v1/context/retrieve",
        json={
            "query": "他之前说的那个检查，结果出来了吗",
            "conversation_id": CONV,
            "speaker": "王小虎",
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()

    # 为何现在会提到这件事：指代“他/那个”被识别并解析到最近说话人。
    recognized = body["recognized"]
    assert recognized["anaphora"], recognized
    assert recognized["resolved_anaphora"], recognized
    assert recognized["recent_speaker"] == "沈心墨"
    assert recognized["topics"]

    # 谁在什么时间、对谁说了什么：每条原文带 speaker/recipient/occurred_at。
    raw_items = [i for i in body["items"] if i["source_kind"] == "RAW_MESSAGE"]
    assert raw_items, body["items"]
    for item in raw_items:
        assert item["speaker"] in ("沈心墨", "林晚")
        assert item["recipient"] == "family-group"
        assert item["occurred_at"]
        assert item["body"]
        assert item["provenance_tag"].startswith("[原文|")
        assert item["is_model_generated"] is False
        # 旧响应契约兼容字段（SDK compat.search 消费）。
        assert item["verification"] == "OBSERVED"
        assert item["source_ref"].startswith("messages#")

    # 前面发生过什么：硬窗口（最近 20 轮）+ 时间窗都进了结果。
    assert body["counts"]["temporal"] >= 3
    assert body["counts"]["semantic"] >= 1
    assert body["has_raw_evidence"] is True

    # 分节渲染：原文节标题声明“原文，非摘要”。
    section_kinds = {s["kind"] for s in body["sections"]}
    assert "recent_raw" in section_kinds
    raw_section = next(s for s in body["sections"] if s["kind"] == "recent_raw")
    assert "原文" in raw_section["title"] and "非摘要" in raw_section["title"]

    # 步骤④：模型 payload（system 含上下文包，user 为当前消息）。
    payload = body["model_payload"]
    assert payload[-1] == {"role": "user", "content": "他之前说的那个检查，结果出来了吗"}
    system_msg = next(m for m in payload if m["role"] == "system")
    assert "最近原始聊天记录" in system_msg["content"]

    # 旧契约超集：items/count/request_id 保留。
    assert body["count"] >= len(body["items"])
    assert body["request_id"]
    assert body["retrieval_mode"] == "context_engine"


def test_retrieve_semantic_path_returns_relevance_for_exact_text(client, store):
    ingest(client, 0, "周三的方案评审会改到下午三点了")
    resp = client.post(
        "/v1/context/retrieve",
        json={"query": "周三的方案评审会改到下午三点了", "conversation_id": CONV},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    # 完全同文 → HashingEmbedder 自相似 1.0 → 语义路命中且与时间路互证。
    assert body["counts"]["semantic"] >= 1
    corroborated = [i for i in body["items"] if i["corroborated"]]
    assert corroborated, body["items"]
    assert any(i["relevance"] == pytest.approx(1.0) for i in corroborated)


# ---------------------------------------------------------------------------
# 3. 来源保留：原文 vs 模型摘要分开
# ---------------------------------------------------------------------------


def test_summary_is_separate_model_generated_layer(client, store):
    ingest(client, 0, "爷爷住院了，我们轮流去医院照顾")
    ingest(client, 1, "今晚我值班，明晚你来", speaker="林晚", recipient="family-group")
    result = ingest(
        client,
        2,
        "好，那明晚我来，顺便把降压药带上",
        summary="沈心墨与林晚商量轮流去医院照顾爷爷，明晚由沈心墨值班并带降压药。",
        summary_stage="住院照顾",
        start_turn=0,
        end_turn=1,
        generated_by="acceptance-test-model",
    )
    assert result["executed"] is True
    assert result["summary_id"]

    resp = client.post(
        "/v1/context/retrieve",
        json={"query": "去医院照顾爷爷排班", "conversation_id": CONV},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()

    summary_items = [i for i in body["items"] if i["source_kind"] == "MODEL_SUMMARY"]
    assert summary_items, body["items"]
    summary = summary_items[0]
    assert summary["is_model_generated"] is True
    assert summary["generated_by"] == "acceptance-test-model"
    assert "模型生成" in summary["provenance_tag"] and "非原文" in summary["provenance_tag"]
    assert summary["verification"] == "INFERRED"

    assert body["has_raw_evidence"] is True
    assert body["has_summary_evidence"] is True
    assert body["counts"]["model_summaries"] >= 1

    section_kinds = {s["kind"] for s in body["sections"]}
    assert "summaries" in section_kinds
    summary_section = next(s for s in body["sections"] if s["kind"] == "summaries")
    assert "模型生成" in summary_section["title"] and "非原文" in summary_section["title"]

    # 渲染文本里摘要带“非原文”前缀标记，原文节不带——两层绝不混淆。
    assert "模型生成·非原文" in body["rendered_text"]
    manifest = body["provenance_manifest"]
    assert any(m["source_kind"] == "MODEL_SUMMARY" and m["is_model_generated"] for m in manifest)
    assert any(m["source_kind"] == "RAW_MESSAGE" and not m["is_model_generated"] for m in manifest)

    # 摘要向量按 MODEL_SUMMARY 单独入库（与原文 RAW_MESSAGE 分开）。
    kinds = {record.target_kind for record in store.embeddings}
    assert "MODEL_SUMMARY" in kinds and "RAW_MESSAGE" in kinds


# ---------------------------------------------------------------------------
# 4. update：dry-run / 执行 / 重复 409 / 校验
# ---------------------------------------------------------------------------


def test_update_dry_run_produces_plan_without_writes(client, store):
    body = ingest(
        client,
        0,
        "他跟王医生说要做核磁",
        execute=False,
    )
    assert body["executed"] is False
    plan = body["plan"]
    assert plan["action_count"] >= 2
    assert plan["messages"][0]["turn_index"] == 0
    assert any(e["event_type"] == "MessageReceived" for e in plan["events"])
    assert plan["embeddings"], "embed=true 时计划应含原文向量刷新"
    assert plan["embeddings"][0]["target_kind"] == "RAW_MESSAGE"
    # dry-run 不落库。
    assert store.messages == []
    assert store.embeddings == []


def test_update_execute_writes_message_event_and_embedding(client, store):
    body = ingest(client, 7, "周末带小虎去看爷爷奶奶")
    assert body["executed"] is True
    counts = body["counts"]
    assert counts["messages"] == 1
    assert counts["events"] >= 1
    assert counts["embeddings"] == 1
    assert len(store.messages) == 1
    record = store.embeddings[0]
    assert record.target_table == "messages"
    assert record.target_kind == "RAW_MESSAGE"
    assert record.dimensions == EMBEDDING_DIMENSIONS == 512
    assert record.model_id == "hashing-512-fallback"
    assert record.target_id == store.messages[0].id


def test_update_duplicate_turn_conflicts(client, monkeypatch):
    class _ConnWithExisting:
        async def fetchval(self, query, *args):
            assert "FROM messages" in query
            return 1

    @asynccontextmanager
    async def _fake_store(embedder):
        yield SimpleNamespace(conn=_ConnWithExisting())

    monkeypatch.setattr(context_routes, "_engine_store", _fake_store)
    resp = client.post(
        "/v1/context/update",
        json={"conversation_id": CONV, "turn_index": 3, "content": "重复轮次"},
    )
    assert resp.status_code == 409
    assert "turn_already_ingested" in resp.json()["detail"]


def test_update_validates_relation_hint_and_summary_range(client):
    bad_relation = client.post(
        "/v1/context/update",
        json={
            "conversation_id": CONV,
            "turn_index": 0,
            "content": "测试",
            "relation_hints": [{"subject_entity_id": "not-a-uuid", "relation_type": "x"}],
        },
    )
    assert bad_relation.status_code == 422

    bad_range = client.post(
        "/v1/context/update",
        json={
            "conversation_id": CONV,
            "turn_index": 0,
            "content": "测试",
            "summary": "摘要",
            "start_turn": 5,
            "end_turn": 2,
        },
    )
    assert bad_range.status_code == 422


# ---------------------------------------------------------------------------
# 5. recognize / assemble 纯逻辑路由
# ---------------------------------------------------------------------------


def test_recognize_resolves_anaphora_and_persons(client):
    resp = client.post(
        "/v1/context/recognize",
        json={
            "text": "他跟王医生说要做核磁",
            "known_persons": [
                {"entity_id": "e-wang", "name": "王医生", "aliases": ["王老师"]}
            ],
            "recent_speakers": ["沈心墨"],
        },
    )
    assert resp.status_code == 200, resp.text
    recognized = resp.json()["recognized"]
    assert "他" in recognized["anaphora"]
    assert recognized["resolved_anaphora"] == ["沈心墨"]
    assert recognized["recent_speaker"] == "沈心墨"
    persons = recognized["persons"]
    assert [p["name"] for p in persons] == ["王医生"]


def test_assemble_separates_raw_and_summary_sections(client):
    resp = client.post(
        "/v1/context/assemble",
        json={
            "items": [
                {
                    "id": "m1",
                    "source_kind": "RAW_MESSAGE",
                    "source_table": "messages",
                    "source_id": "m1",
                    "body": "爷爷今天去医院做检查了",
                    "speaker": "沈心墨",
                    "recipient": "family-group",
                    "occurred_at": "2026-12-07T01:00:00+00:00",
                },
                {
                    "id": "s1",
                    "source_kind": "MODEL_SUMMARY",
                    "source_table": "conversation_summaries",
                    "source_id": "s1",
                    "title": "住院照顾",
                    "body": "家人商量轮流照顾爷爷。",
                    "is_model_generated": True,
                    "generated_by": "test-model",
                    "occurred_at": "2026-12-07T02:00:00+00:00",
                },
            ],
            "budget_tokens": 2400,
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    kinds = [s["kind"] for s in body["sections"]]
    assert "recent_raw" in kinds and "summaries" in kinds
    assert body["item_count"] == 2
    assert "模型生成·非原文" in body["rendered_text"]
    assert any(m["is_model_generated"] for m in body["provenance_manifest"])


# ---------------------------------------------------------------------------
# 6. 鉴权 scope 与 Embedder 解析
# ---------------------------------------------------------------------------


def test_routes_enforce_scopes(monkeypatch, store):
    @asynccontextmanager
    async def _fake_store(embedder):
        yield store

    monkeypatch.setattr(context_routes, "_engine_store", _fake_store)
    app = FastAPI()
    app.include_router(context_routes.router)
    app.dependency_overrides[current_principal] = lambda: Principal(
        id=uuid.UUID(int=9), code="reader", principal_type="TEST",
        scopes=frozenset({"data:read"}),
    )
    reader = TestClient(app)
    assert reader.post("/v1/context/update", json={
        "conversation_id": CONV, "turn_index": 0, "content": "x",
    }).status_code == 403
    assert reader.post("/v1/context/recognize", json={"text": "x"}).status_code == 200


def test_resolve_embedder_falls_back_to_hashing(monkeypatch):
    from amo_data.local_semantic import LocalSemanticUnavailable

    def _unavailable():
        raise LocalSemanticUnavailable("local_embedding_model_path_not_configured")

    monkeypatch.setattr("amo_data.local_semantic.get_local_semantic_encoder", _unavailable)
    embedder, kind, note = context_routes._resolve_embedder()
    assert kind == "hashing_fallback"
    assert "不可用" in note
    assert isinstance(embedder, HashingEmbedder)
    vector = embedder.embed(["爷爷去医院"])[0]
    assert len(vector) == EMBEDDING_DIMENSIONS
    # 确定性：同文同向量；不同文 cosine < 1。
    again = embedder.embed(["爷爷去医院"])[0]
    assert cosine_similarity(vector, again) == pytest.approx(1.0)
    other = embedder.embed(["周三方案评审会"])[0]
    assert cosine_similarity(vector, other) < 1.0


def test_resolve_embedder_uses_local_model_when_available(monkeypatch):
    class _FakeEncoder:
        model_id = "fake-bge"

        def encode(self, texts):
            return [[0.5] * EMBEDDING_DIMENSIONS for _ in texts]

    monkeypatch.setattr(
        "amo_data.local_semantic.get_local_semantic_encoder", lambda: _FakeEncoder()
    )
    embedder, kind, note = context_routes._resolve_embedder()
    assert kind == "local_model"
    assert embedder.model_id == "fake-bge"
    assert embedder.dimensions == EMBEDDING_DIMENSIONS
    assert embedder.embed(["测试"])[0] == [0.5] * EMBEDDING_DIMENSIONS