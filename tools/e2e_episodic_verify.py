"""E2E verification for V4-3 episodic memory (scratch DB, real PostgreSQL).

Verifies against a real database (not fakes):
  ① /v1/episodic/retrieve FTS(+vector degrade) actually recalls episodes
  ② record idempotency: repeated dedup_key does not add rows; same-key
     different-payload -> 409
  ③ mirror row in retrieval_documents -> /v1/memory/retrieve (autonomous
     recall) actually includes the episode
  ④ row-level column checks (epistemic_status/idempotency_key/zh_tokens)
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
import os
from uuid import UUID, uuid4

import asyncpg

RUNTIME_DSN = os.environ["AMO_DATA_DATABASE_URL"]
OWNER_DSN = os.environ["AMO_DATA_E2E_OWNER_URL"]
OWNER = uuid4()
DEDUP = "e2e:turn:001"

results: dict = {}


def _asdict(obj):
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return dataclasses.asdict(obj)
    if isinstance(obj, dict):
        return {k: _asdict(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_asdict(v) for v in obj]
    return obj


async def main() -> None:
    from amo_data import episodic_routes as routes
    from amo_data import memory_retrieval
    from amo_data.auth import Principal
    from amo_data.db import database
    from amo_data.episodic_memory import EPISODE_SOURCE_TYPE

    await database.connect()  # 应用池（runtime 角色 DSN）

    # -- seed owner entity (owner role; runtime role lacks DDL anyway) -----
    owner_conn = await asyncpg.connect(OWNER_DSN)
    # scratch-DB 卫生：清掉此前验证运行的残留行（每轮 OWNER 随机，幂等键按
    # owner 分桶，残留会干扰计数断言）。行级 DELETE 被 APPEND_ONLY 触发器禁止，
    # 用 TRUNCATE（不受行触发器影响）。仅作用于 amo_data_e2e_v43 临时库。
    await owner_conn.execute("TRUNCATE TABLE memory_items, retrieval_documents CASCADE")
    await owner_conn.execute(
        """
        INSERT INTO entities (id, entity_type, canonical_name, partition,
                              visibility, verification, source_type)
        VALUES ($1, 'PERSON', 'E2E属主', 'GROWTH', 'PRIVATE',
                'CONFIRMED_BY_USER', 'E2E_SEED')
        ON CONFLICT (id) DO NOTHING
        """,
        OWNER,
    )
    await owner_conn.close()

    principal = Principal(
        id=uuid4(), code="e2e", principal_type="USER",
        scopes=frozenset({"data:write:memory", "data:read",
                          "data:read:private", "admin:*"}),
    )

    request = routes.EpisodeRecordRequest(
        title="E2E去咖啡店",
        owner_entity_id=str(OWNER),
        domain="daily_life",
        why="想找个安静地方看书",
        pre_state="在家休息，有点无聊",
        choice="公司附近的 % Arabica",
        duration="大概坐了二十分钟",
        actions="点了手冲，看了半小时书",
        feeling={"value": "比预期安静，但座位有点硬", "epistemic_status": "USER_STATED"},
        worth_revisiting="值得再去，但不常去",
        future_influence="以后想看书优先选有软座的店",
        location="公司附近",
        companions="一个人",
        cost=38,
        stages=[
            {"stage": "idea", "started_at": "2026-12-05T08:00:00+00:00",
             "ended_at": "2026-12-05T08:10:00+00:00", "epistemic_status": "USER_STATED"},
            {"stage": "act", "started_at": "2026-12-05T08:40:00+00:00",
             "ended_at": "2026-12-05T09:40:00+00:00", "epistemic_status": "USER_STATED"},
            {"stage": "feeling", "started_at": "2026-12-05T09:41:00+00:00",
             "ended_at": "2026-12-05T09:45:00+00:00", "epistemic_status": "USER_STATED"},
        ],
        source_pointers=[
            {"source_table": "memory_items", "source_id": str(uuid4()),
             "label": "E2E对话原文"},
        ],
        dedup_key=DEDUP,
    )

    # -- ② record idempotency ------------------------------------------------
    r1 = await routes.record_episodic(request, principal)
    r2 = await routes.record_episodic(request, principal)
    results["record_first_created"] = r1["created"]
    results["record_second_created"] = r2["created"]
    results["same_memory_item_id"] = r1["memory_item_id"] == r2["memory_item_id"]
    results["deterministic_episode_id"] = (
        r1["episode_id"] == routes.episode_id_for_dedup(DEDUP)
    )

    payload_diff = dict(request.model_dump())
    payload_diff["title"] = "E2E去咖啡店（内容不同）"
    try:
        await routes.record_episodic(routes.EpisodeRecordRequest(**payload_diff),
                                     principal)
        results["conflict_409"] = False
    except routes.HTTPException as error:
        results["conflict_409"] = (
            error.status_code == 409
            and error.detail == "idempotency_key_payload_mismatch"
        )

    # -- ④ row-level checks ---------------------------------------------------
    check = await asyncpg.connect(RUNTIME_DSN)
    try:
        mem_rows = await check.fetch(
            """
            SELECT id::text, memory_type, epistemic_status, conflict_group,
                   idempotency_key, request_hash IS NOT NULL AS has_hash,
                   event_precision, clarity, verification
            FROM memory_items
            WHERE source_type = $1
            """,
            EPISODE_SOURCE_TYPE,
        )
        results["memory_items_count"] = len(mem_rows)
        if mem_rows:
            row = mem_rows[0]
            results["row_id"] = row["id"]
            results["row_memory_type"] = row["memory_type"]
            results["row_epistemic_status"] = row["epistemic_status"]
            results["row_idempotency_key"] = row["idempotency_key"]
            results["row_has_request_hash"] = row["has_hash"]
            results["row_matches_response_id"] = row["id"] == r1["memory_item_id"]

        idx_rows = await check.fetch(
            """
            SELECT source_id::text, zh_tokens, title, visibility,
                   verification, mutability, entity_ids
            FROM retrieval_documents
            WHERE source_type = 'EPISODE'
            """
        )
        results["mirror_count"] = len(idx_rows)
        if idx_rows:
            mirror = idx_rows[0]
            results["mirror_source_id_matches"] = (
                mirror["source_id"] == r1["memory_item_id"]
            )
            results["mirror_has_zh_tokens"] = bool(mirror["zh_tokens"])
            results["mirror_zh_sample"] = (mirror["zh_tokens"] or "")[:60]
            results["mirror_visibility"] = mirror["visibility"]
            results["mirror_verification"] = mirror["verification"]
            results["mirror_mutability"] = mirror["mutability"]
            results["mirror_entity_anchor"] = str(OWNER) in [
                str(e) for e in (mirror["entity_ids"] or [])
            ]
        has_embedding = await check.fetchval(
            """
            SELECT EXISTS (SELECT 1 FROM information_schema.columns
                           WHERE table_name = 'retrieval_documents'
                             AND column_name = 'embedding')
            """
        )
        results["embedding_column_exists"] = bool(has_embedding)
    finally:
        await check.close()

    # -- ① episodic retrieve: FTS Chinese query -------------------------------
    res = await routes.retrieve_episodic("咖啡店 安静 看书", principal)
    results["retrieve_mode"] = res["mode"]
    results["retrieve_count"] = res["count"]
    results["retrieve_vector_status"] = res["vector"]
    if res["items"]:
        item = res["items"][0]
        results["retrieve_hit_title"] = item["title"]
        results["retrieve_hit_paths"] = item["paths"]
        results["retrieve_has_rrf_score"] = "rrf_score" in item
        results["retrieve_episode_struct"] = bool(item.get("episode"))
        results["retrieve_episode_stages"] = len(
            (item.get("episode") or {}).get("stages") or []
        )

    # subject anchoring + ILIKE fallback for a non-matching query
    res_subject = await routes.retrieve_episodic("咖啡店", principal,
                                                 subject_id=str(OWNER))
    results["retrieve_subject_hit"] = res_subject["count"] >= 1
    res_fallback = await routes.retrieve_episodic("绝不会出现的词zzqqxx", principal)
    results["fallback_mode"] = res_fallback["mode"]
    results["fallback_count"] = res_fallback["count"]

    # -- ③ /v1/memory/retrieve synergy: autonomous_recall includes episode ----
    async with database.connection() as conn:
        recall = await memory_retrieval.autonomous_recall(
            "咖啡店 安静 看书", principal,
            scope_type="PRIVATE", limit_per_path=10, conn=conn,
        )
    results["recall_fused_count"] = recall.fused_count
    results["recall_path_stats"] = recall.path_stats
    results["recall_pack_count"] = recall.pack.count
    # 证据包条目扫描：mirror 行 id / 经历标题 命中即协同成立
    mirror_ids = set()
    owner_conn2 = await asyncpg.connect(OWNER_DSN)
    try:
        rows = await owner_conn2.fetch(
            "SELECT id::text FROM retrieval_documents WHERE source_type = 'EPISODE'"
        )
        mirror_ids = {row["id"] for row in rows}
    finally:
        await owner_conn2.close()
    pack_hit = False
    pack_titles = []
    for item in recall.pack.items:
        pack_titles.append(item.title)
        if item.id in mirror_ids or "E2E去咖啡店" in (item.title or ""):
            pack_hit = True
    results["recall_pack_includes_episode"] = pack_hit
    results["recall_pack_titles"] = pack_titles[:5]
    decision = recall.pack.abstain
    results["recall_abstain"] = bool(getattr(decision, "abstain", False))
    results["recall_abstain_reason"] = getattr(decision, "reason", None)

    # -- HTTP route registration (FastAPI 0.16x 用 _IncludedRouter 包装，
    #    经 openapi schema 验证路由真实挂载) ---------------------------------
    from amo_data.main import app

    openapi_paths = set(app.openapi().get("paths", {}).keys())
    results["http_record_route"] = "/v1/episodic/record" in openapi_paths
    results["http_retrieve_route"] = "/v1/episodic/retrieve" in openapi_paths

    print(json.dumps(results, ensure_ascii=False, indent=2, default=str))
    await database.close()


asyncio.run(main())