#!/usr/bin/env python3
"""Context Retrieval Engine 真实 HTTP 闭环验收脚本（审计接线修复验收用）。

对着**真实运行中的服务实例**（建议临时实例，勿打生产端口）发真实 HTTP 请求，
验证 webui 入口 `/v1/context/retrieve` 真正调到 context_retrieval.py 引擎实现，
且闭环可答「谁在什么时间、对谁说了什么、前面发生过什么、为什么现在会提到这件事」。

流程：
  1. owner DSN 发放验收专用 principal+token（与生产 provision 同形）；
  2. POST /v1/entities 建 PERSON 实体（真实 UUID，供人物识别/关系提炼回指）；
  3. POST /v1/context/update 入库对话轮次（原文层：说话人/接收对象/时间）；
  4. POST /v1/context/update 附挂模型摘要（MODEL_SUMMARY 向量与原文分开入库）；
  5. POST /v1/context/update 新轮次超出摘要覆盖 → 旧摘要 STALE + 关系提炼；
  6. POST /v1/context/retrieve 闭环断言（指代解析/完整历史/来源分开/payload/旧契约）；
  7. POST /v1/context/recognize、/v1/context/assemble、409 重复轮次、dry-run；
  8. 只读 DB 校验：messages/memory_embeddings(512 维)/conversation_summaries 状态迁移/
     memory_events/entity_relations + 存储层向量检索冒烟。

DSN 从环境变量读取（绝不硬编码）：
  AMO_DATA_TEST_OWNER_DSN   owner 连接（发放凭证 + 只读校验；回退 AMO_DATA_DATABASE_URL）
用法::

    AMO_DATA_TEST_OWNER_DSN=postgresql://amo_data:***@host/amo_data \
    python3 tools/accept_context_engine_http.py --base-url http://127.0.0.1:8091
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import asyncpg
import httpx

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "src"))

from amo_data.context_retrieval import (  # noqa: E402
    SQL_SEMANTIC_SEARCH,
    HashingEmbedder,
)

OWNER_DSN = (
    os.getenv("AMO_DATA_TEST_OWNER_DSN") or os.getenv("AMO_DATA_DATABASE_URL") or ""
)

RESULTS: list[tuple[bool, str, str]] = []


def check(ok: bool, name: str, evidence: str = "") -> bool:
    RESULTS.append((bool(ok), name, evidence))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" — {evidence}" if evidence else ""))
    return bool(ok)


def section(title: str) -> None:
    print(f"\n=== {title} ===")


# ---------------------------------------------------------------------------
# 验收对话语料（真实家庭场景：谁/何时/对谁/说了啥，前后因果连贯）
# ---------------------------------------------------------------------------

NOW = datetime.now(timezone.utc)


def ago(days: float, minutes: int = 0) -> str:
    return (NOW - timedelta(days=days, minutes=minutes)).isoformat()


STORY: dict[int, dict[str, Any]] = {
    0: {
        "speaker": "沈心墨", "speaker_role": "user", "recipient": "family-group",
        "occurred_at": ago(3, 30),
        "content": "爸昨天住院了，今天做了CT，医生说问题不大，先观察几天。",
    },
    1: {
        "speaker": "林晚", "speaker_role": "user", "recipient": "family-group",
        "occurred_at": ago(2, 10),
        "content": "那我今晚把换洗衣物和爱吃的带去，白班你上，夜班我来补。",
    },
    2: {
        "speaker": "沈心墨", "speaker_role": "user", "recipient": "family-group",
        "occurred_at": ago(1, 40),
        "content": "好，那白班我来，周末你接班补觉，别让爸觉得我们轮流熬夜。",
    },
    3: {
        "speaker": "沈心墨", "speaker_role": "user", "recipient": "family-group",
        "occurred_at": ago(0, 90),
        "content": "王医生说药要加量，每天早晨量一次血压记下来，复诊时带给他看。",
    },
    4: {
        "speaker": "沈心墨", "speaker_role": "user", "recipient": "family-group",
        "occurred_at": ago(0, 60),
        "content": "小虎问爷爷什么时候能回家，等王医生复诊确认了我再告诉你们。",
    },
    5: {
        "speaker": "林晚", "speaker_role": "user", "recipient": "family-group",
        "occurred_at": ago(0, 30),
        "content": "你之前提的那个方案，等你忙完爷爷这边再细说，我不着急。",
    },
    6: {
        "speaker": "沈心墨", "speaker_role": "user", "recipient": "family-group",
        "occurred_at": ago(0, 15),
        "content": "好，方案材料我晚上发你，爷爷的血压记录我已经建好表格了。",
    },
    7: {
        "speaker": "沈心墨", "speaker_role": "user", "recipient": "family-group",
        "occurred_at": ago(0, 5),
        "content": "复诊约在下周二上午，王医生说恢复得好就能接爷爷出院。",
    },
}

#: 第 3 轮入库时附挂的模型摘要（覆盖 0-2 轮；生成者如实标注）。
SUMMARY_TEXT = "爷爷住院观察，医生说问题不大；沈心墨与林晚商量值班照顾排班。"
SUMMARY_GENERATOR = "acceptance-qwen3-max"

#: 检索查询：含指代（他/那个）——验证「为什么现在会提到这件事」可解析；
#: 且与摘要词面充分重叠（HashingEmbedder 余弦 ≥ 合并门槛 0.30，实测 0.36）。
RETRIEVE_QUERY = "他之前说的那个检查报告，医生怎么讲的？住院值班照顾排班值班照顾有着落吗"


async def provision_token(conn: asyncpg.Connection) -> tuple[str, str]:
    """owner 侧发放验收凭证（与生产 provision 流程同形：principals+api_credentials）。"""
    code = f"ctx-accept-{uuid.uuid4().hex[:10]}"
    token = f"ctx-accept-token:{uuid.uuid4().hex}"
    principal_id = await conn.fetchval(
        "INSERT INTO principals(code, display_name, principal_type)"
        " VALUES ($1, 'Context Engine HTTP Acceptance', 'PLUGIN') RETURNING id",
        code,
    )
    await conn.execute(
        "INSERT INTO api_credentials(principal_id, token_hash, scopes)"
        " VALUES ($1, $2, $3)",
        principal_id,
        hashlib.sha256(token.encode("utf-8")).digest(),
        [
            "data:read",
            "data:write:memory",
            "data:write:entity",
            "data:write:domain:entity",
        ],
    )
    return token, code


async def main() -> int:
    parser = argparse.ArgumentParser(description="Context Retrieval Engine HTTP 闭环验收")
    parser.add_argument(
        "--base-url",
        default=os.getenv("AMO_CTX_ACCEPT_BASE_URL", "http://127.0.0.1:8091"),
    )
    args = parser.parse_args()
    if not OWNER_DSN:
        print("缺少 AMO_DATA_TEST_OWNER_DSN（或 AMO_DATA_DATABASE_URL）", file=sys.stderr)
        return 2

    base = args.base_url.rstrip("/")
    conversation_id = f"ctx-accept-{uuid.uuid4().hex[:12]}"
    print(f"服务: {base} · 验收会话: {conversation_id}")

    owner = await asyncpg.connect(OWNER_DSN)
    try:
        # -- 1. 发放凭证（先于 HTTP 客户端构造，Authorization 随客户端生效） ----
        section("1. provision 验收凭证（owner DSN）")
        token, principal_code = await provision_token(owner)
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {token}",
        }
        check(True, "principal+token 发放", principal_code)

        async with httpx.AsyncClient(base_url=base, timeout=30.0, headers=headers) as http:
            # -- 0. 服务存活 --------------------------------------------------
            section("0. 服务存活")
            health = await http.get("/health/ready")
            check(health.status_code == 200, "GET /health/ready", f"HTTP {health.status_code}")

            # -- 2. 建 PERSON 实体 ----------------------------------------------
            section("2. POST /v1/entities（真实实体 UUID）")
            entity_ids: dict[str, str] = {}
            for name, aliases in (("王医生", ["王老师", "王大夫"]), ("沈心墨", ["心墨"])):
                resp = await http.post(
                    "/v1/entities",
                    json={
                        "entity_type": "PERSON",
                        "canonical_name": name,
                        "aliases": aliases,
                        "domain": "entity",
                        "visibility": "PRIVATE",
                        "verification": "UNCONFIRMED",
                        "source_ref": f"acceptance:{conversation_id}",
                    },
                )
                body = resp.json() if resp.status_code == 200 else {}
                entity_ids[name] = body.get("id", "")
                check(
                    resp.status_code == 200 and body.get("id"),
                    f"创建实体 {name}",
                    f"HTTP {resp.status_code} id={str(body.get('id'))[:8]}",
                )
            if not all(entity_ids.values()):
                print("实体创建失败（检查鉴权/scope），终止", file=sys.stderr)
                return 1

            async def ingest_turn(index: int, **overrides: Any) -> dict[str, Any]:
                turn = STORY[index]
                payload = {
                    "conversation_id": conversation_id,
                    "turn_index": index,
                    "speaker": turn["speaker"],
                    "speaker_role": turn["speaker_role"],
                    "recipient": turn["recipient"],
                    "occurred_at": turn["occurred_at"],
                    "content": turn["content"],
                }
                payload.update(overrides)
                resp = await http.post("/v1/context/update", json=payload)
                body = (
                    resp.json()
                    if resp.headers.get("content-type", "").startswith("application/json")
                    else {}
                )
                return {"status": resp.status_code, "body": body}

            # -- 3. 入库对话轮次（0-2 轮，纯原文） ------------------------------
            section("3. POST /v1/context/update（原文入库 turn 0-2）")
            for index in (0, 1, 2):
                result = await ingest_turn(index)
                body = result["body"]
                check(
                    result["status"] == 200
                    and body.get("executed") is True
                    and body.get("counts", {}).get("messages") == 1
                    and body.get("counts", {}).get("embeddings") == 1,
                    f"轮次 {index} 入库+原文向量（RAW_MESSAGE）",
                    f"HTTP {result['status']} counts={body.get('counts')}",
                )

            # -- 4. 第 3 轮 + 附挂模型摘要（API 路径） ---------------------------
            section("4. POST /v1/context/update（turn 3 + 模型摘要附挂）")
            message_rows = await owner.fetch(
                "SELECT id, turn_index FROM messages WHERE conversation_id = $1"
                " ORDER BY turn_index",
                conversation_id,
            )
            known_ids = [str(row["id"]) for row in message_rows]
            result = await ingest_turn(
                3,
                summary=SUMMARY_TEXT,
                summary_stage="住院照顾排班",
                start_turn=0,
                end_turn=2,
                source_message_ids=known_ids,
                generated_by=SUMMARY_GENERATOR,
            )
            body = result["body"]
            summary_id = body.get("summary_id")
            check(
                result["status"] == 200
                and body.get("counts", {}).get("messages") == 1
                and summary_id,
                "turn 3 入库 + 模型摘要入库（生成者如实标注）",
                f"HTTP {result['status']} summary_id={str(summary_id)[:8]}",
            )
            sum_emb = await owner.fetchval(
                """
                SELECT count(*) FROM memory_embeddings
                WHERE target_table = 'conversation_summaries' AND target_id = $1
                  AND target_kind = 'MODEL_SUMMARY'
                """,
                summary_id,
            )
            check(
                sum_emb == 1,
                "摘要向量按 MODEL_SUMMARY 单独入库（与原文分开）",
                f"count={sum_emb}",
            )

            # -- 5. 新轮次：摘要失效 + 关系提炼 + 收尾 ---------------------------
            section("5. POST /v1/context/update（turn 4-7：摘要失效/关系提炼）")
            result = await ingest_turn(
                4,
                relation_hints=[
                    {
                        "subject_entity_id": entity_ids["王医生"],
                        "relation_type": "mentioned_in_conversation",
                        "appellation": "王医生",
                        "source_kind": "DERIVED_FROM_ENTITIES_FACTS",
                        "source_ref": f"acceptance:{conversation_id}",
                    }
                ],
            )
            body = result["body"]
            check(
                result["status"] == 200
                and body.get("counts", {}).get("summaries_invalidated", 0) >= 1
                and body.get("counts", {}).get("relations", 0) >= 1,
                "turn 4 触发：旧摘要失效≥1 + 关系提炼≥1",
                f"counts={body.get('counts')}",
            )
            for index in (5, 6, 7):
                result = await ingest_turn(index)
                check(
                    result["status"] == 200 and result["body"].get("executed") is True,
                    f"轮次 {index} 入库",
                    f"HTTP {result['status']}",
                )
            stale_state = await owner.fetchval(
                "SELECT state FROM conversation_summaries WHERE id = $1", summary_id
            )
            check(stale_state == "STALE", "摘要状态迁移 ACTIVE→STALE（第⑤步）", str(stale_state))

            # -- 6. 闭环检索 ------------------------------------------------------
            section("6. POST /v1/context/retrieve（闭环验收）")
            resp = await http.post(
                "/v1/context/retrieve",
                json={
                    "query": RETRIEVE_QUERY,
                    "conversation_id": conversation_id,
                    "speaker": "王小虎",
                    "time_window": "last_week",
                    "limit": 20,
                },
            )
            data = resp.json() if resp.status_code == 200 else {}
            check(resp.status_code == 200, "HTTP 200", f"HTTP {resp.status_code}")
            check(
                data.get("retrieval_mode") == "context_engine",
                "命中引擎实现（非旧 FTS 路由）",
                f"retrieval_mode={data.get('retrieval_mode')}",
            )
            embedder_info = data.get("embedder", {})
            check(
                embedder_info.get("kind") in ("local_model", "hashing_fallback"),
                "Embedder 如实声明（真实模型优先，兜底注明原因）",
                f"kind={embedder_info.get('kind')} model={embedder_info.get('model_id')}"
                f" note={str(embedder_info.get('note', ''))[:60]}",
            )

            recognized = data.get("recognized", {})
            check(
                bool(recognized.get("anaphora")) and bool(recognized.get("resolved_anaphora")),
                "为何现在提：指代识别并解析到最近说话人",
                f"anaphora={recognized.get('anaphora')}"
                f" resolved={recognized.get('resolved_anaphora')}"
                f" recent_speaker={recognized.get('recent_speaker')}",
            )
            counts = data.get("counts", {})
            check(
                counts.get("temporal", 0) >= 8 and counts.get("semantic", 0) >= 1,
                "双检索都有结果（时间窗+语义向量）",
                f"temporal={counts.get('temporal')} semantic={counts.get('semantic')}"
                f" merged={counts.get('merged')}",
            )

            items = data.get("items", [])
            raw_items = [i for i in items if i.get("source_kind") == "RAW_MESSAGE"]
            summary_items = [i for i in items if i.get("source_kind") == "MODEL_SUMMARY"]
            check(len(raw_items) >= 5, "原文条目≥5（完整历史经历，非孤立关键词）", f"raw={len(raw_items)}")
            check(
                bool(raw_items)
                and all(
                    i.get("speaker") and i.get("recipient") and i.get("occurred_at") and i.get("body")
                    for i in raw_items
                ),
                "谁/何时/对谁/说了啥 字段齐全",
                f"样例 speaker={raw_items[0].get('speaker')} recipient={raw_items[0].get('recipient')}"
                f" at={raw_items[0].get('occurred_at')}" if raw_items else "",
            )
            check(
                bool(raw_items)
                and all(str(i.get("provenance_tag", "")).startswith("[原文|") for i in raw_items),
                "原文来源标注（[原文|messages#…|时间|说话人]）",
                raw_items[0].get("provenance_tag", "") if raw_items else "",
            )
            turn_indexes = {i.get("turn_index") for i in raw_items if i.get("turn_index") is not None}
            check(
                0 in turn_indexes and max(turn_indexes or {0}) >= 5,
                "前面发生啥：时间线两端都在（turn0 起因 ↔ 最新轮）",
                f"turns={sorted(turn_indexes)}",
            )
            exact = [i for i in raw_items if any(i.get("body") == t["content"] for t in STORY.values())]
            check(len(exact) >= 5, "原文逐字可回指（≥5 条与入库内容一致）", f"exact={len(exact)}")

            check(
                len(summary_items) >= 1
                and summary_items[0].get("is_model_generated") is True
                and summary_items[0].get("generated_by") == SUMMARY_GENERATOR
                and "模型生成" in summary_items[0].get("provenance_tag", "")
                and "非原文" in summary_items[0].get("provenance_tag", ""),
                "模型摘要单独标注（生成者+非原文，绝不冒充聊天记录）",
                summary_items[0].get("provenance_tag", "") if summary_items else "无摘要条目",
            )
            check(
                data.get("has_raw_evidence") is True and data.get("has_summary_evidence") is True,
                "原文/摘要证据双通道都在",
                f"raw={data.get('has_raw_evidence')} summary={data.get('has_summary_evidence')}",
            )
            section_kinds = {s.get("kind") for s in data.get("sections", [])}
            check(
                "recent_raw" in section_kinds and "summaries" in section_kinds,
                "分节渲染：原文节与摘要节分开",
                f"sections={sorted(section_kinds)}",
            )
            rendered = data.get("rendered_text", "")
            check(
                "最近原始聊天记录" in rendered and "模型生成，非原文" in rendered,
                "渲染文本两类来源声明齐全",
            )
            payload = data.get("model_payload", [])
            check(
                bool(payload)
                and payload[-1].get("role") == "user"
                and payload[-1].get("content") == RETRIEVE_QUERY
                and any(
                    m.get("role") == "system" and "最近原始聊天记录" in m.get("content", "")
                    for m in payload
                ),
                "步骤④模型 payload（system 含上下文包，user 为当前消息）",
                f"payload_len={len(payload)}",
            )
            check(
                bool(data.get("request_id")) and data.get("count", 0) >= len(items),
                "旧响应契约兼容（request_id/count/items）",
                f"count={data.get('count')} items={len(items)}",
            )

            # -- 7. 其余引擎接口 --------------------------------------------------
            section("7. recognize / assemble / 409 / dry-run")
            resp = await http.post(
                "/v1/context/recognize",
                json={
                    "text": "他跟王医生说要做核磁",
                    "known_persons": [
                        {"entity_id": entity_ids["王医生"], "name": "王医生", "aliases": ["王老师"]}
                    ],
                    "recent_speakers": ["林晚"],
                },
            )
            rec = resp.json().get("recognized", {}) if resp.status_code == 200 else {}
            check(
                resp.status_code == 200
                and rec.get("resolved_anaphora") == ["林晚"]
                and [p.get("name") for p in rec.get("persons", [])] == ["王医生"],
                "recognize：指代解析到最近说话人 + 人物匹配",
                f"resolved={rec.get('resolved_anaphora')}"
                f" persons={[p.get('name') for p in rec.get('persons', [])]}",
            )

            resp = await http.post(
                "/v1/context/assemble",
                json={
                    "items": [
                        {
                            "id": "m-1", "source_kind": "RAW_MESSAGE", "source_table": "messages",
                            "source_id": "m-1", "body": "爷爷今天出院了", "speaker": "沈心墨",
                            "recipient": "family-group", "occurred_at": NOW.isoformat(),
                        },
                        {
                            "id": "s-1", "source_kind": "MODEL_SUMMARY",
                            "source_table": "conversation_summaries", "source_id": "s-1",
                            "title": "阶段摘要", "body": "家人庆祝爷爷出院。",
                            "is_model_generated": True, "generated_by": "acceptance-model",
                            "occurred_at": NOW.isoformat(),
                        },
                    ],
                    "budget_tokens": 2400,
                },
            )
            asm = resp.json() if resp.status_code == 200 else {}
            kinds = {s.get("kind") for s in asm.get("sections", [])}
            check(
                resp.status_code == 200
                and "recent_raw" in kinds
                and "summaries" in kinds
                and "模型生成·非原文" in asm.get("rendered_text", ""),
                "assemble：原文/摘要分节 + 非原文标注",
                f"sections={sorted(kinds)}",
            )

            resp = await http.post(
                "/v1/context/update",
                json={
                    "conversation_id": conversation_id,
                    "turn_index": 0,
                    "content": STORY[0]["content"],
                },
            )
            check(resp.status_code == 409, "重复轮次 409（追加不改动）", f"HTTP {resp.status_code}")

            before = await owner.fetchval(
                "SELECT count(*) FROM messages WHERE conversation_id = $1", conversation_id
            )
            resp = await http.post(
                "/v1/context/update",
                json={
                    "conversation_id": conversation_id,
                    "turn_index": 99,
                    "content": "dry-run 不应写库",
                    "execute": False,
                },
            )
            after = await owner.fetchval(
                "SELECT count(*) FROM messages WHERE conversation_id = $1", conversation_id
            )
            plan = resp.json().get("plan", {}) if resp.status_code == 200 else {}
            check(
                resp.status_code == 200
                and plan.get("action_count", 0) >= 2
                and before == after,
                "dry-run 只产计划不写库",
                f"action_count={plan.get('action_count')} messages {before}→{after}",
            )

            # -- 8. DB 级向量路径校验 ------------------------------------------------
            section("8. DB 校验：065 五类表 + 向量检索冒烟")
            msg_count = await owner.fetchval(
                "SELECT count(*) FROM messages WHERE conversation_id = $1", conversation_id
            )
            full_row = await owner.fetchrow(
                "SELECT speaker_name, recipient, occurred_at, zh_tokens, search_vector"
                " FROM messages WHERE conversation_id = $1 ORDER BY turn_index LIMIT 1",
                conversation_id,
            )
            check(
                msg_count == 8
                and bool(full_row["speaker_name"])
                and bool(full_row["recipient"])
                and full_row["occurred_at"] is not None
                and bool(full_row["zh_tokens"])
                and full_row["search_vector"] is not None,
                "messages：8 轮全字段（说话人/接收对象/时间/双 FTS 通道）",
                f"count={msg_count}",
            )

            emb_rows = await owner.fetch(
                """
                SELECT target_kind, target_table, model_id, dimensions,
                       vector_dims(embedding) AS dims
                FROM memory_embeddings
                WHERE target_id IN (
                    SELECT id FROM messages WHERE conversation_id = $1
                ) OR (target_table = 'conversation_summaries' AND target_id = $2)
                """,
                conversation_id,
                summary_id,
            )
            raw_embs = [r for r in emb_rows if r["target_kind"] == "RAW_MESSAGE"]
            sum_embs = [r for r in emb_rows if r["target_kind"] == "MODEL_SUMMARY"]
            check(
                len(raw_embs) == 8
                and len(sum_embs) == 1
                and all(r["dimensions"] == 512 and r["dims"] == 512 for r in emb_rows),
                "memory_embeddings：原文向量×8 + 摘要向量×1，全部 512 维",
                f"raw={len(raw_embs)} summary={len(sum_embs)}"
                f" model={emb_rows[0]['model_id'] if emb_rows else '-'}",
            )

            embedder = HashingEmbedder()
            query_vector = embedder.embed([RETRIEVE_QUERY])[0]
            literal = "[" + ",".join(repr(float(v)) for v in query_vector) + "]"
            hits = await owner.fetch(SQL_SEMANTIC_SEARCH, literal, ["RAW_MESSAGE"], None, 5)
            check(
                len(hits) >= 3 and all(h["score"] is not None for h in hits),
                "向量检索冒烟：存储层余弦 Top-K 有分返回",
                f"hits={len(hits)}"
                f" top_score={round(float(hits[0]['score']), 4) if hits else '-'}",
            )

            ev_rows = await owner.fetch(
                "SELECT event_type, count(*) AS n FROM memory_events"
                " WHERE conversation_id = $1 GROUP BY event_type ORDER BY event_type",
                conversation_id,
            )
            ev_map = {r["event_type"]: r["n"] for r in ev_rows}
            check(
                ev_map.get("MessageReceived", 0) == 8
                and ev_map.get("ConversationSummarized", 0) >= 1
                and ev_map.get("RelationExtracted", 0) >= 1,
                "memory_events：三类上下文事件齐全",
                str(ev_map),
            )

            rel = await owner.fetchrow(
                """
                SELECT relation_type, appellation, source_kind, verification
                FROM entity_relations
                WHERE subject_entity_id = $1 AND source_ref LIKE $2
                LIMIT 1
                """,
                entity_ids["王医生"],
                f"%{conversation_id}%",
            )
            check(
                rel is not None
                and rel["source_kind"] == "DERIVED_FROM_ENTITIES_FACTS"
                and rel["verification"] == "UNCONFIRMED",
                "entity_relations：关系候选入库（提炼来源+待核验，不冒充确认事实）",
                f"type={rel['relation_type'] if rel else '-'}"
                f" appellation={rel['appellation'] if rel else '-'}",
            )

            summ_state = await owner.fetchrow(
                "SELECT state, generated_by, source_count, start_turn, end_turn"
                " FROM conversation_summaries WHERE id = $1",
                summary_id,
            )
            check(
                summ_state["state"] == "STALE"
                and summ_state["generated_by"] == SUMMARY_GENERATOR
                and summ_state["source_count"] == 3,
                "conversation_summaries：状态迁移+生成者+回指原文计数",
                f"state={summ_state['state']} by={summ_state['generated_by']}"
                f" sources={summ_state['source_count']}",
            )
    finally:
        await owner.close()

    # -- 汇总 ------------------------------------------------------------------
    section("汇总")
    passed = sum(1 for ok, _, _ in RESULTS if ok)
    failed = [(name, ev) for ok, name, ev in RESULTS if not ok]
    print(f"通过 {passed}/{len(RESULTS)}")
    for name, ev in failed:
        print(f"  FAILED: {name} — {ev}")
    print(f"\n验收会话: {conversation_id}（数据保留供复核） · principal: {principal_code}")
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))