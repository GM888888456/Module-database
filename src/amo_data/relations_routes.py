"""关系模块完整接口（/panel 关系工作区 + 插件 dashboard 的数据面）。

2026-12-06 新增（迁移 060）：对照 astrbot_plugin_private_companion 的
「关系与权限」「关系与记忆」两页后端，把关系模块从简易版补成完整版。

读取（tag ``relations``，scope ``data:read``，可见性走 resolve_read_visibility）：

- ``GET /v1/relations/graph``         图谱节点 + 带权重的边（限流，canvas 渲染）
- ``GET /v1/relations/entities``      实体目录（搜索/类型过滤 + 分页 + 度数/记忆数）
- ``GET /v1/relations/people/{id}``   人物档案：实体 + 事实 + 出入边 + 理解记录 +
                                      互动 + 记忆 + 分组 + 变迁 + 授权
- ``GET /v1/relations/groups``        分组（群/组织实体 + 成员）+ 可见性矩阵
- ``GET /v1/relations/group-memory``  群记忆：group_memory_items 主档 +
                                      记忆库 GROUP 可见性条目（source 区分）
- ``GET /v1/relations/transitions``   关系变迁 feed（记录/边/授权/群记忆）
- ``GET /v1/relations/grants``        关系权限清单（活跃授权 + 默认授权）

写入（关系域写 scope ``data:write:relationship``；群记忆 ``data:write:group``）：

- ``POST /v1/relations/records``                 提出关系理解记录（PROPOSED）
- ``POST /v1/relations/records/{id}/command``    review/adopt/revise/retract
                                                 （CAS revision；revise 追加对照组）
- ``POST /v1/relations/interactions``            互动入账（幂等）+ 边权重更新
- ``POST /v1/relations/grants``                  授权（upsert：一人一条活跃授权）
- ``POST /v1/relations/grants/{id}/revoke``      撤回授权
- ``POST /v1/relations/group-memory``            群公共陈述（PENDING）
- ``POST /v1/relations/group-memory/{id}/command`` review/dismiss/retract/flag_safety/clear_safety

状态机与 repo ledger 一致：proposed → reviewed → adopted → retract；
revise 回到 proposed 并升 revision（对照组进 relation_record_revisions）；
所有状态变迁追加进 relation_transitions（审阅回执 + 关系变迁同一张表）。
"""

from __future__ import annotations

import json
from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from amo_data.auth import Principal, require_scope
from amo_data.db import database
from amo_data.permissions import resolve_read_visibility

router = APIRouter(prefix="/v1/relations", tags=["relations"])

READ_SCOPE = "data:read"
WRITE_SCOPE = "data:write:relationship"
GROUP_WRITE_SCOPE = "data:write:group"

# 图谱默认/上限节点数：canvas 静态渲染，600 节点 + 1500 边在内联布局下无卡顿。
GRAPH_DEFAULT_LIMIT = 400
GRAPH_MAX_LIMIT = 800
GRAPH_DEFAULT_EDGE_LIMIT = 1200
GRAPH_MAX_EDGE_LIMIT = 2400

# 群/组织类实体：分组视图里算「群」。成员 = 与群实体有边的实体。
GROUP_ENTITY_TYPES = ("GROUP", "GROUP_CHAT", "COMMUNITY", "ORGANIZATION", "TEAM")

# verification → 审阅状态（关系与记忆页的状态机口径）。
STATE_BY_VERIFICATION = {
    "PROPOSED": "pending",
    "UNCONFIRMED": "pending",
    "INFERRED": "pending",
    "OBSERVED": "reviewed",
    "CONFIRMED_BY_USER": "adopted",
    "CONFIRMED_BY_ADMIN": "adopted",
    "DISPUTED": "disputed",
    "REJECTED": "retracted",
    "SUPERSEDED": "retracted",
}

# repo ledger 的状态机：命令 → (允许的当前状态, 目标状态)。
RECORD_COMMANDS: dict[str, tuple[frozenset[str], str]] = {
    "review": (frozenset({"PROPOSED"}), "REVIEWED"),
    "adopt": (frozenset({"REVIEWED"}), "ADOPTED"),  # repo：采用必须有归因审阅
    "retract": (frozenset({"PROPOSED", "REVIEWED", "ADOPTED"}), "RETRACTED"),
}
GROUP_MEMORY_COMMANDS: dict[str, tuple[frozenset[str], str | None]] = {
    "review": (frozenset({"PENDING"}), "REVIEWED"),
    "dismiss": (frozenset({"PENDING"}), "DISMISSED"),
    "retract": (frozenset({"PENDING", "REVIEWED"}), "RETRACTED"),
}


def _jsonable(value: Any) -> Any:
    """asyncpg Decimal/UUID/datetime → JSON 友好类型。"""
    if value is None:
        return None
    if isinstance(value, UUID):
        return str(value)
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if hasattr(value, "__float__") and not isinstance(value, (int, float, str, bool)):
        try:
            return float(value)
        except (TypeError, ValueError):
            return str(value)
    return value


def _rows(records) -> list[dict]:
    return [{k: _jsonable(v) for k, v in dict(row).items()} for row in records]


async def _ensure_entities_exist(conn, entity_ids: list[UUID]) -> None:
    missing = await conn.fetch(
        "SELECT id FROM entities WHERE id = ANY($1::uuid[]) AND deleted_at IS NULL",
        list(dict.fromkeys(entity_ids)),
    )
    if len({str(row["id"]) for row in missing}) != len(dict.fromkeys(entity_ids)):
        raise HTTPException(status_code=422, detail="entity_not_found")


async def _transition(
    conn,
    *,
    target_type: str,
    target_id: UUID,
    from_state: str | None,
    to_state: str | None,
    action: str,
    principal: Principal,
    reason: str | None = None,
    source_ref: str | None = None,
    metadata: dict | None = None,
) -> None:
    await conn.execute(
        """
        INSERT INTO relation_transitions (
            target_type, target_id, from_state, to_state, action,
            actor, reason, source_ref, metadata
        ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9::jsonb)
        """,
        target_type, target_id, from_state, to_state, action,
        principal.code, reason, source_ref, json.dumps(metadata or {}, ensure_ascii=False),
    )


async def _audit(
    conn,
    *,
    principal: Principal,
    action: str,
    resource_type: str,
    resource_id: UUID,
    metadata: dict,
) -> None:
    await conn.execute(
        """
        INSERT INTO audit_events (
            principal_id, action, resource_type, resource_id,
            outcome, request_id, metadata
        ) VALUES ($1,$2,$3,$4,'ALLOW',$5,$6::jsonb)
        """,
        principal.id, action, resource_type, str(resource_id), str(uuid4()),
        json.dumps(metadata, ensure_ascii=False),
    )


# ──────────────────────────────── 读取面 ────────────────────────────────


@router.get("/graph")
async def relations_graph(
    principal: Annotated[Principal, Depends(require_scope(READ_SCOPE))],
    limit: int = Query(default=GRAPH_DEFAULT_LIMIT, ge=1, le=GRAPH_MAX_LIMIT),
    edge_limit: int = Query(default=GRAPH_DEFAULT_EDGE_LIMIT, ge=1, le=GRAPH_MAX_EDGE_LIMIT),
    q: str | None = None,
) -> dict:
    """图谱数据：实体节点 + 带权重的关系边。q 按名称/别名过滤节点。"""
    allowed = resolve_read_visibility(principal)
    async with database.connection() as conn:
        if q and q.strip():
            pattern = "%" + q.strip()[:80] + "%"
            node_rows = await conn.fetch(
                """
                SELECT id, entity_type, canonical_name, aliases, visibility,
                       verification, partition, recorded_at
                FROM entities
                WHERE deleted_at IS NULL
                  AND visibility = ANY($1::text[])
                  AND verification NOT IN ('REJECTED','SUPERSEDED')
                  AND (canonical_name ILIKE $2
                       OR EXISTS (SELECT 1 FROM unnest(aliases) a WHERE a ILIKE $2))
                ORDER BY recorded_at DESC
                LIMIT $3
                """,
                allowed, pattern, limit,
            )
        else:
            node_rows = await conn.fetch(
                """
                SELECT id, entity_type, canonical_name, aliases, visibility,
                       verification, partition, recorded_at
                FROM entities
                WHERE deleted_at IS NULL
                  AND visibility = ANY($1::text[])
                  AND verification NOT IN ('REJECTED','SUPERSEDED')
                ORDER BY recorded_at DESC
                LIMIT $2
                """,
                allowed, limit,
            )
        edge_rows = await conn.fetch(
            """
            SELECT id, from_entity_id, to_entity_id, relation_type, directionality,
                   status, visibility, verification, weight, interaction_count,
                   last_interacted_at, recorded_at
            FROM relationships
            WHERE visibility = ANY($1::text[])
              AND verification NOT IN ('REJECTED','SUPERSEDED')
            ORDER BY recorded_at DESC
            LIMIT $2
            """,
            allowed, edge_limit,
        )
    nodes = _rows(node_rows)
    edges = _rows(edge_rows)
    node_ids = {node["id"] for node in nodes}
    # 节点被 limit 截掉时丢掉悬空边，前端不必再判空。
    if q and q.strip():
        edges = [e for e in edges if e["from_entity_id"] in node_ids or e["to_entity_id"] in node_ids]
    return {
        "nodes": nodes,
        "edges": edges,
        "node_total_capped": len(nodes) >= limit,
        "edge_total_capped": len(edges) >= edge_limit,
        "group_entity_types": list(GROUP_ENTITY_TYPES),
    }


@router.get("/entities")
async def relations_entities(
    principal: Annotated[Principal, Depends(require_scope(READ_SCOPE))],
    q: str | None = None,
    entity_type: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict:
    """实体目录：搜索 + 类型过滤 + 分页；带度数（关系数）与记忆条数。"""
    allowed = resolve_read_visibility(principal)
    conditions = ["e.deleted_at IS NULL", "e.visibility = ANY($1::text[])"]
    args: list[object] = [allowed]

    def _next(value):
        args.append(value)
        return f"${len(args)}"

    if q and q.strip():
        pattern = _next("%" + q.strip()[:80] + "%")
        conditions.append(
            f"(e.canonical_name ILIKE {pattern} "
            f"OR EXISTS (SELECT 1 FROM unnest(e.aliases) a WHERE a ILIKE {pattern}))"
        )
    if entity_type and entity_type.strip():
        conditions.append(f"e.entity_type = {_next(entity_type.strip()[:60])}")
    where = " AND ".join(conditions)

    async with database.connection() as conn:
        total_row = await conn.fetchrow(
            f"SELECT count(*) AS n FROM entities e WHERE {where}", *args
        )
        rows = await conn.fetch(
            f"""
            SELECT e.id, e.entity_type, e.canonical_name, e.aliases, e.visibility,
                   e.verification, e.partition, e.confidence, e.recorded_at,
                   (SELECT count(*) FROM relationships r
                     WHERE (r.from_entity_id = e.id OR r.to_entity_id = e.id)
                       AND r.verification NOT IN ('REJECTED','SUPERSEDED')) AS degree,
                   (SELECT count(*) FROM memory_items m
                     WHERE m.deleted_at IS NULL
                       AND (m.owner_entity_id = e.id OR e.id = ANY(m.participants))) AS memory_count
            FROM entities e
            WHERE {where}
            ORDER BY degree DESC, e.recorded_at DESC
            LIMIT {_next(limit)} OFFSET {_next(offset)}
            """,
            *args,
        )
    return {"items": _rows(rows), "total": int(total_row["n"]) if total_row else 0}


@router.get("/people/{entity_id}")
async def relations_person(
    entity_id: UUID,
    principal: Annotated[Principal, Depends(require_scope(READ_SCOPE))],
) -> dict:
    """人物档案：实体 + 事实 + 出/入关系 + 理解记录 + 互动 + 记忆 + 分组 + 变迁 + 授权。"""
    allowed = resolve_read_visibility(principal)
    async with database.connection() as conn:
        entity_rows = await conn.fetch(
            """
            SELECT id, entity_type, canonical_name, aliases, attributes, visibility,
                   verification, partition, confidence, source_type, source_ref,
                   recorded_at, updated_at
            FROM entities
            WHERE id = $1 AND deleted_at IS NULL AND visibility = ANY($2::text[])
            """,
            entity_id, allowed,
        )
        if not entity_rows:
            return {"entity": None}
        fact_rows = await conn.fetch(
            """
            SELECT id, predicate, object_value, domain, verification, confidence,
                   source_ref, recorded_at
            FROM facts
            WHERE subject_id = $1 AND deleted_at IS NULL
              AND visibility = ANY($2::text[])
            ORDER BY recorded_at DESC
            LIMIT 60
            """,
            entity_id, allowed,
        )
        edge_rows = await conn.fetch(
            """
            SELECT r.id, r.from_entity_id, r.to_entity_id, r.relation_type,
                   r.directionality, r.status, r.visibility, r.verification,
                   r.weight, r.interaction_count, r.last_interacted_at, r.recorded_at,
                   o.canonical_name AS other_name, o.entity_type AS other_type
            FROM relationships r
            JOIN entities o
              ON o.id = CASE WHEN r.from_entity_id = $1 THEN r.to_entity_id ELSE r.from_entity_id END
             AND o.deleted_at IS NULL
            WHERE (r.from_entity_id = $1 OR r.to_entity_id = $1)
              AND r.visibility = ANY($2::text[])
              AND r.verification NOT IN ('REJECTED','SUPERSEDED')
            ORDER BY r.weight DESC NULLS LAST, r.recorded_at DESC
            LIMIT 200
            """,
            entity_id, allowed,
        )
        record_rows = await conn.fetch(
            """
            SELECT rr.id, rr.from_entity_id, rr.to_entity_id, rr.kind, rr.interpretation,
                   rr.state, rr.revision, rr.observed_at, rr.recorded_at,
                   o.canonical_name AS other_name
            FROM relation_records rr
            JOIN entities o
              ON o.id = CASE WHEN rr.from_entity_id = $1 THEN rr.to_entity_id ELSE rr.from_entity_id END
            WHERE (rr.from_entity_id = $1 OR rr.to_entity_id = $1)
              AND rr.deleted_at IS NULL
              AND rr.visibility = ANY($2::text[])
            ORDER BY rr.recorded_at DESC
            LIMIT 60
            """,
            entity_id, allowed,
        )
        interaction_rows = await conn.fetch(
            """
            SELECT i.id, i.from_entity_id, i.to_entity_id, i.channel, i.group_key,
                   i.excerpt, i.weight_delta, i.recorded_at,
                   o.canonical_name AS other_name
            FROM relation_interactions i
            JOIN entities o
              ON o.id = CASE WHEN i.from_entity_id = $1 THEN i.to_entity_id ELSE i.from_entity_id END
            WHERE (i.from_entity_id = $1 OR i.to_entity_id = $1)
              AND i.visibility = ANY($2::text[])
            ORDER BY i.recorded_at DESC
            LIMIT 30
            """,
            entity_id, allowed,
        )
        memory_rows = await conn.fetch(
            """
            SELECT id, memory_type, domain, title, summary, importance, verification,
                   recorded_at
            FROM memory_items
            WHERE deleted_at IS NULL
              AND visibility = ANY($2::text[])
              AND (owner_entity_id = $1 OR $1 = ANY(participants))
            ORDER BY recorded_at DESC
            LIMIT 20
            """,
            entity_id, allowed,
        )
        group_rows = await conn.fetch(
            """
            SELECT g.id, g.canonical_name, g.entity_type
            FROM relationships r
            JOIN entities g
              ON g.id = CASE WHEN r.from_entity_id = $1 THEN r.to_entity_id ELSE r.from_entity_id END
             AND g.deleted_at IS NULL
             AND g.entity_type = ANY($2::text[])
            WHERE (r.from_entity_id = $1 OR r.to_entity_id = $1)
              AND r.verification NOT IN ('REJECTED','SUPERSEDED')
            ORDER BY g.canonical_name
            LIMIT 20
            """,
            entity_id, list(GROUP_ENTITY_TYPES),
        )
        transition_rows = await conn.fetch(
            """
            SELECT t.target_type, t.target_id, t.from_state, t.to_state, t.action,
                   t.actor, t.reason, t.occurred_at
            FROM relation_transitions t
            WHERE (t.target_type = 'RECORD' AND t.target_id IN (
                       SELECT id FROM relation_records
                       WHERE from_entity_id = $1 OR to_entity_id = $1))
               OR (t.target_type = 'RELATIONSHIP' AND t.target_id IN (
                       SELECT id FROM relationships
                       WHERE from_entity_id = $1 OR to_entity_id = $1))
            ORDER BY t.occurred_at DESC
            LIMIT 30
            """,
            entity_id,
        )
        grant_rows = await conn.fetch(
            """
            SELECT id, grant_level, scopes, is_default, reason, recorded_at, revoked_at
            FROM relation_grants
            WHERE grantee_entity_id = $1
            ORDER BY revoked_at NULLS FIRST, recorded_at DESC
            LIMIT 5
            """,
            entity_id,
        )
    edges = _rows(edge_rows)
    for edge in edges:
        edge["direction"] = "out" if str(edge["from_entity_id"]) == str(entity_id) else "in"
    records = _rows(record_rows)
    for record in records:
        record["direction"] = "out" if str(record["from_entity_id"]) == str(entity_id) else "in"
    return {
        "entity": _rows(entity_rows)[0],
        "facts": _rows(fact_rows),
        "relationships": edges,
        "records": records,
        "interactions": _rows(interaction_rows),
        "memories": [
            {**row, "state": STATE_BY_VERIFICATION.get(row.get("verification"), "pending")}
            for row in _rows(memory_rows)
        ],
        "groups": _rows(group_rows),
        "transitions": _rows(transition_rows),
        "grants": _rows(grant_rows),
    }


@router.get("/groups")
async def relations_groups(
    principal: Annotated[Principal, Depends(require_scope(READ_SCOPE))],
    limit: int = Query(default=60, ge=1, le=200),
) -> dict:
    """分组视图：群/组织实体 + 成员（边上的 relation_type 当角色）+ 可见性矩阵。"""
    allowed = resolve_read_visibility(principal)
    async with database.connection() as conn:
        group_rows = await conn.fetch(
            """
            SELECT id, entity_type, canonical_name, aliases, visibility, recorded_at
            FROM entities
            WHERE deleted_at IS NULL
              AND visibility = ANY($1::text[])
              AND entity_type = ANY($2::text[])
            ORDER BY recorded_at DESC
            LIMIT $3
            """,
            allowed, list(GROUP_ENTITY_TYPES), limit,
        )
        member_rows = await conn.fetch(
            """
            SELECT r.id AS edge_id, g.id AS group_id, m.id AS member_id,
                   m.canonical_name AS member_name, m.entity_type AS member_type,
                   r.relation_type, r.status, r.weight, r.recorded_at
            FROM relationships r
            JOIN entities g ON g.id = r.from_entity_id AND g.entity_type = ANY($2::text[])
            JOIN entities m ON m.id = r.to_entity_id AND m.deleted_at IS NULL
            WHERE g.visibility = ANY($1::text[])
              AND r.verification NOT IN ('REJECTED','SUPERSEDED')
            ORDER BY g.canonical_name, r.weight DESC NULLS LAST
            LIMIT 2000
            """,
            allowed, list(GROUP_ENTITY_TYPES),
        )
        matrix = {}
        # relationships 表没有 deleted_at（001 初始结构），其余表有；分开处理。
        for table, deleted_filter in (
            ("entities", "deleted_at IS NULL"),
            ("relationships", "true"),
            ("memory_items", "deleted_at IS NULL"),
        ):
            rows = await conn.fetch(
                f"""
                SELECT visibility, count(*) AS n
                FROM {table}
                WHERE {deleted_filter}
                GROUP BY visibility
                """
            )
            matrix[table] = {row["visibility"]: int(row["n"]) for row in rows}
    groups: dict[str, dict] = {}
    for row in _rows(group_rows):
        groups[row["id"]] = {**row, "members": []}
    for row in _rows(member_rows):
        group = groups.get(row["group_id"])
        if group is not None and len(group["members"]) < 120:
            group["members"].append({
                "id": row["member_id"], "name": row["member_name"],
                "entity_type": row["member_type"], "relation_type": row["relation_type"],
                "status": row["status"], "weight": row["weight"],
            })
    return {
        "groups": list(groups.values()),
        "matrix": matrix,
        "group_entity_types": list(GROUP_ENTITY_TYPES),
    }


@router.get("/group-memory")
async def relations_group_memory(
    principal: Annotated[Principal, Depends(require_scope(READ_SCOPE))],
    state: str | None = None,
    group_key: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
) -> dict:
    """群记忆：group_memory_items 主档 + 记忆库 GROUP 可见性条目（source 区分）。"""
    allowed = resolve_read_visibility(principal)
    async with database.connection() as conn:
        store_rows = await conn.fetch(
            """
            SELECT g.id, g.group_key, g.author_entity_id, g.statement, g.state,
                   g.safety_flag, g.safety_note, g.sources, g.importance,
                   g.observed_at, g.recorded_at, g.updated_at,
                   a.canonical_name AS author_name
            FROM group_memory_items g
            LEFT JOIN entities a ON a.id = g.author_entity_id
            WHERE g.deleted_at IS NULL
              AND g.visibility = ANY($1::text[])
              AND ($2::text IS NULL OR g.group_key = $2)
            ORDER BY g.recorded_at DESC
            LIMIT 300
            """,
            allowed, (group_key or "").strip() or None,
        )
        author_rows = await conn.fetch(
            """
            SELECT g.id AS item_id, array_agg(e.canonical_name ORDER BY e.canonical_name) AS names
            FROM group_memory_items g
            JOIN entities e ON e.id = g.author_entity_id
            WHERE g.deleted_at IS NULL AND g.visibility = ANY($1::text[])
            GROUP BY g.id
            """ ,
            allowed,
        )
        library_rows = await conn.fetch(
            """
            SELECT m.id, m.memory_type, m.domain, m.title, m.summary,
                   left(m.content, 500) AS content, m.importance, m.verification,
                   m.recorded_at, o.canonical_name AS owner_name
            FROM memory_items m
            LEFT JOIN entities o ON o.id = m.owner_entity_id
            WHERE m.deleted_at IS NULL
              AND m.visibility = 'GROUP'
              AND m.visibility = ANY($1::text[])
            ORDER BY m.recorded_at DESC
            LIMIT 100
            """,
            allowed,
        )
    items = []
    for row in _rows(store_rows):
        items.append({**row, "source": "store"})
    library = []
    for row in _rows(library_rows):
        library.append({
            **row,
            "source": "memory_library",
            "state": STATE_BY_VERIFICATION.get(row.get("verification"), "pending"),
            "statement": row.get("title") or row.get("summary") or row.get("content") or "",
        })
    combined = items + library
    if state and state.strip():
        wanted = {s.strip() for s in state.split(",") if s.strip()}
        combined = [item for item in combined if item.get("state") in wanted]
    return {"items": combined[:limit], "total": len(combined)}


@router.get("/transitions")
async def relations_transitions(
    principal: Annotated[Principal, Depends(require_scope(READ_SCOPE))],
    target_type: str | None = None,
    target_id: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
) -> dict:
    """关系变迁 feed：记录/边/授权/群记忆的状态变迁与审阅回执（只追加）。"""
    conditions: list[str] = []
    args: list[object] = []
    if target_type and target_type.strip():
        args.append(target_type.strip()[:40])
        conditions.append(f"target_type = ${len(args)}")
    if target_id and target_id.strip():
        args.append(target_id.strip()[:64])
        conditions.append(f"target_id = ${len(args)}::uuid")
    where = ("WHERE " + " AND ".join(conditions)) if conditions else ""
    args.append(limit)
    async with database.connection() as conn:
        rows = await conn.fetch(
            f"""
            SELECT id, target_type, target_id, from_state, to_state, action,
                   actor, reason, source_ref, metadata, occurred_at
            FROM relation_transitions
            {where}
            ORDER BY occurred_at DESC
            LIMIT ${len(args)}
            """,
            *args,
        )
    return {"items": _rows(rows)}


@router.get("/grants")
async def relations_grants(
    principal: Annotated[Principal, Depends(require_scope(READ_SCOPE))],
    limit: int = Query(default=100, ge=1, le=200),
) -> dict:
    """关系权限清单：活跃授权 + 默认（新用户）授权 + 最近撤回。"""
    async with database.connection() as conn:
        rows = await conn.fetch(
            """
            SELECT g.id, g.grantee_entity_id, g.grant_level, g.scopes, g.is_default,
                   g.reason, g.recorded_at, g.updated_at, g.revoked_at,
                   e.canonical_name AS grantee_name, e.entity_type AS grantee_type
            FROM relation_grants g
            JOIN entities e ON e.id = g.grantee_entity_id
            ORDER BY g.revoked_at NULLS FIRST, g.recorded_at DESC
            LIMIT $1
            """,
            limit,
        )
    return {"items": _rows(rows)}


# ──────────────────────────────── 写入面 ────────────────────────────────


class RecordCreateRequest(BaseModel):
    from_entity_id: UUID
    to_entity_id: UUID
    interpretation: str = Field(min_length=1, max_length=16384)
    kind: Literal["CONTEXT", "EMOTION_EPISODE"] = "CONTEXT"
    emotion_subject: Literal["ROLE", "HUMAN"] | None = None
    sources: list[dict] = Field(default_factory=list)
    domain: str = "relationship"
    visibility: str = "PRIVATE"
    observed_at: str | None = None


class RecordCommandRequest(BaseModel):
    action: Literal["review", "adopt", "revise", "retract"]
    expected_revision: int | None = None
    interpretation: str | None = Field(default=None, max_length=16384)
    reason: str | None = None
    source_ref: str | None = None


class InteractionRequest(BaseModel):
    from_entity_id: UUID
    to_entity_id: UUID
    channel: Literal["PRIVATE", "GROUP", "SYSTEM"] = "PRIVATE"
    group_key: str | None = None
    excerpt: str | None = Field(default=None, max_length=2000)
    weight_delta: float = 0.1
    source_event_id: str | None = None


class GrantRequest(BaseModel):
    grantee_entity_id: UUID
    grant_level: Literal[
        "DEFAULT", "INNER", "FAMILY", "FRIEND", "ACQUAINTANCE", "STRANGER", "CUSTOM"
    ] = "CUSTOM"
    scopes: list[str] = Field(default_factory=list)
    is_default: bool = False
    reason: str | None = None


class GroupMemoryCreateRequest(BaseModel):
    group_key: str = Field(min_length=1, max_length=200)
    author_entity_id: UUID | None = None
    statement: str = Field(min_length=1, max_length=16384)
    sources: list[dict] = Field(default_factory=list)
    importance: int = Field(default=50, ge=0, le=100)


class GroupMemoryCommandRequest(BaseModel):
    action: Literal["review", "dismiss", "retract", "flag_safety", "clear_safety"]
    reason: str | None = None
    safety_note: str | None = None


@router.post("/records")
async def create_relation_record(
    request: RecordCreateRequest,
    principal: Annotated[Principal, Depends(require_scope(WRITE_SCOPE))],
) -> dict:
    """提出关系理解记录（repo propose：revision=1、state=PROPOSED、必须有来源）。"""
    if request.kind == "EMOTION_EPISODE" and not request.emotion_subject:
        raise HTTPException(status_code=422, detail="emotion_subject_required")
    if request.visibility not in ("PRIVATE", "RELATIONSHIP", "GROUP", "PUBLIC"):
        raise HTTPException(status_code=422, detail="unsupported_visibility")
    record_id = uuid4()
    async with database.connection() as conn:
        async with conn.transaction():
            await _ensure_entities_exist(conn, [request.from_entity_id, request.to_entity_id])
            row = await conn.fetchrow(
                """
                INSERT INTO relation_records (
                    id, from_entity_id, to_entity_id, kind, emotion_subject,
                    interpretation, state, revision, sources, domain, visibility,
                    observed_at, created_by
                ) VALUES ($1,$2,$3,$4,$5,$6,'PROPOSED',1,$7::jsonb,$8,$9,
                          coalesce($10::timestamptz, now()),$11)
                RETURNING id, recorded_at
                """,
                record_id, request.from_entity_id, request.to_entity_id,
                request.kind, request.emotion_subject, request.interpretation,
                json.dumps(request.sources, ensure_ascii=False), request.domain,
                request.visibility, request.observed_at, principal.id,
            )
            await _transition(
                conn, target_type="RECORD", target_id=record_id,
                from_state=None, to_state="PROPOSED", action="propose",
                principal=principal, source_ref=(request.sources[0].get("source_ref")
                                                 if request.sources else None),
                metadata={"revision": 1, "kind": request.kind},
            )
            await _audit(
                conn, principal=principal, action="CREATE",
                resource_type="RELATION_RECORD", resource_id=record_id,
                metadata={"kind": request.kind, "state": "PROPOSED"},
            )
    return {"id": str(record_id), "state": "PROPOSED", "revision": 1,
            "recorded_at": _jsonable(row["recorded_at"])}


@router.post("/records/{record_id}/command")
async def command_relation_record(
    record_id: UUID,
    request: RecordCommandRequest,
    principal: Annotated[Principal, Depends(require_scope(WRITE_SCOPE))],
) -> dict:
    """记录命令：review/adopt/retract 走状态机；revise 追加对照组并回到 PROPOSED。

    CAS：expected_revision 与当前 revision 不符 → 409（repo relationship_memory_conflict）。
    """
    async with database.connection() as conn:
        async with conn.transaction():
            current = await conn.fetchrow(
                """
                SELECT id, state, revision, interpretation, kind
                FROM relation_records
                WHERE id = $1 AND deleted_at IS NULL
                FOR UPDATE
                """,
                record_id,
            )
            if current is None:
                raise HTTPException(status_code=404, detail="relation_record_not_found")
            from_state = current["state"]
            revision = int(current["revision"])
            if request.expected_revision is not None and revision != request.expected_revision:
                raise HTTPException(status_code=409, detail="relation_record_conflict")

            if request.action == "revise":
                if not (request.interpretation or "").strip():
                    raise HTTPException(status_code=422, detail="interpretation_required")
                if from_state == "RETRACTED":
                    raise HTTPException(status_code=409, detail="retracted_record_not_revivable")
                new_revision = revision + 1
                await conn.execute(
                    """
                    INSERT INTO relation_record_revisions (
                        record_id, revision, kind, interpretation,
                        reason, source_ref, revised_by
                    ) VALUES ($1,$2,$3,$4,$5,$6,$7)
                    """,
                    record_id, revision, current["kind"], current["interpretation"],
                    request.reason, request.source_ref, principal.id,
                )
                await conn.execute(
                    """
                    UPDATE relation_records
                    SET interpretation = $2, kind = $3, state = 'PROPOSED',
                        revision = $4, updated_at = now()
                    WHERE id = $1
                    """,
                    record_id, request.interpretation.strip(), current["kind"], new_revision,
                )
                to_state = "PROPOSED"
                action = "revise"
                metadata = {"from_revision": revision, "to_revision": new_revision}
            else:
                allowed_from, to_state = RECORD_COMMANDS[request.action]
                if from_state not in allowed_from:
                    raise HTTPException(
                        status_code=409,
                        detail=f"invalid_transition:{from_state}->{to_state}",
                    )
                await conn.execute(
                    """
                    UPDATE relation_records
                    SET state = $2, updated_at = now()
                    WHERE id = $1
                    """,
                    record_id, to_state,
                )
                action = request.action
                metadata = {"revision": revision}

            await _transition(
                conn, target_type="RECORD", target_id=record_id,
                from_state=from_state, to_state=to_state, action=action,
                principal=principal, reason=request.reason,
                source_ref=request.source_ref, metadata=metadata,
            )
            await _audit(
                conn, principal=principal, action=action.upper(),
                resource_type="RELATION_RECORD", resource_id=record_id,
                metadata={"from": from_state, "to": to_state, **metadata},
            )
    return {"id": str(record_id), "from_state": from_state, "to_state": to_state,
            "revision": revision + 1 if request.action == "revise" else revision}


@router.post("/interactions")
async def record_interaction(
    request: InteractionRequest,
    principal: Annotated[Principal, Depends(require_scope(WRITE_SCOPE))],
) -> dict:
    """互动入账（只追加，source_event_id 幂等）+ 命中边权重更新。

    权重模型（repo group_network 的衰减思路）：新互动加 weight_delta；
    IMMUTABLE/APPEND_ONLY 边不更新权重（保护触发器约束），互动本身仍入账。
    """
    interaction_id = uuid4()
    delta = max(-1.0, min(10.0, float(request.weight_delta)))
    async with database.connection() as conn:
        async with conn.transaction():
            await _ensure_entities_exist(conn, [request.from_entity_id, request.to_entity_id])
            if request.source_event_id:
                existing = await conn.fetchrow(
                    """
                    SELECT id FROM relation_interactions WHERE source_event_id = $1
                    """,
                    request.source_event_id,
                )
                if existing is not None:
                    return {"id": str(existing["id"]), "duplicate": True, "weight_updated": False}
            row = await conn.fetchrow(
                """
                INSERT INTO relation_interactions (
                    id, from_entity_id, to_entity_id, channel, group_key,
                    excerpt, weight_delta, source_event_id, visibility
                ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9)
                RETURNING id, recorded_at
                """,
                interaction_id, request.from_entity_id, request.to_entity_id,
                request.channel, (request.group_key or "").strip() or None,
                request.excerpt, delta,
                (request.source_event_id or "").strip() or None,
                "GROUP" if request.channel == "GROUP" else "PRIVATE",
            )
            edge = await conn.fetchrow(
                """
                SELECT id, weight, mutability FROM relationships
                WHERE ((from_entity_id = $1 AND to_entity_id = $2)
                    OR (from_entity_id = $2 AND to_entity_id = $1))
                  AND status = 'ACTIVE'
                ORDER BY recorded_at DESC
                LIMIT 1
                FOR UPDATE
                """,
                request.from_entity_id, request.to_entity_id,
            )
            weight_updated = False
            if edge is not None and edge["mutability"] not in ("IMMUTABLE", "APPEND_ONLY"):
                new_weight = max(0.0, min(999.0, float(edge["weight"] or 0) + delta))
                await conn.execute(
                    """
                    UPDATE relationships
                    SET weight = $2, interaction_count = interaction_count + 1,
                        last_interacted_at = now()
                    WHERE id = $1
                    """,
                    edge["id"], new_weight,
                )
                weight_updated = True
            await _audit(
                conn, principal=principal, action="INTERACT",
                resource_type="RELATIONSHIP_EDGE",
                resource_id=edge["id"] if edge else interaction_id,
                metadata={"channel": request.channel, "delta": delta,
                          "weight_updated": weight_updated},
            )
    return {"id": str(interaction_id), "duplicate": False,
            "weight_updated": weight_updated,
            "recorded_at": _jsonable(row["recorded_at"])}


@router.post("/grants")
async def upsert_relation_grant(
    request: GrantRequest,
    principal: Annotated[Principal, Depends(require_scope(WRITE_SCOPE))],
) -> dict:
    """授权 upsert：先撤回该人现有活跃授权，再插入新授权（一人一条 = 唯一事实源）。"""
    grant_id = uuid4()
    async with database.connection() as conn:
        async with conn.transaction():
            await _ensure_entities_exist(conn, [request.grantee_entity_id])
            revoked = await conn.fetch(
                """
                UPDATE relation_grants
                SET revoked_at = now(), updated_at = now()
                WHERE grantee_entity_id = $1 AND revoked_at IS NULL
                RETURNING id
                """,
                request.grantee_entity_id,
            )
            row = await conn.fetchrow(
                """
                INSERT INTO relation_grants (
                    id, grantee_entity_id, grant_level, scopes, is_default,
                    reason, created_by
                ) VALUES ($1,$2,$3,$4::text[],$5,$6,$7)
                RETURNING id, recorded_at
                """,
                grant_id, request.grantee_entity_id, request.grant_level,
                request.scopes, request.is_default, request.reason, principal.id,
            )
            for old in revoked:
                await _transition(
                    conn, target_type="GRANT", target_id=old["id"],
                    from_state="ACTIVE", to_state="REVOKED", action="revoke",
                    principal=principal, reason=request.reason,
                    metadata={"superseded_by": str(grant_id)},
                )
            await _transition(
                conn, target_type="GRANT", target_id=grant_id,
                from_state=None, to_state="ACTIVE", action="grant",
                principal=principal, reason=request.reason,
                metadata={"grant_level": request.grant_level, "scopes": request.scopes,
                          "is_default": request.is_default},
            )
            await _audit(
                conn, principal=principal, action="GRANT",
                resource_type="RELATION_GRANT", resource_id=grant_id,
                metadata={"grant_level": request.grant_level, "scopes": request.scopes},
            )
    return {"id": str(grant_id), "revoked_previous": len(revoked),
            "recorded_at": _jsonable(row["recorded_at"])}


@router.post("/grants/{grant_id}/revoke")
async def revoke_relation_grant(
    grant_id: UUID,
    principal: Annotated[Principal, Depends(require_scope(WRITE_SCOPE))],
    reason: str | None = None,
) -> dict:
    """撤回授权（revoked_at 落时间；活跃唯一索引随之释放）。"""
    async with database.connection() as conn:
        async with conn.transaction():
            row = await conn.fetchrow(
                """
                UPDATE relation_grants
                SET revoked_at = now(), updated_at = now()
                WHERE id = $1 AND revoked_at IS NULL
                RETURNING id, grantee_entity_id
                """,
                grant_id,
            )
            if row is None:
                raise HTTPException(status_code=404, detail="grant_not_active")
            await _transition(
                conn, target_type="GRANT", target_id=grant_id,
                from_state="ACTIVE", to_state="REVOKED", action="revoke",
                principal=principal, reason=reason,
            )
            await _audit(
                conn, principal=principal, action="REVOKE",
                resource_type="RELATION_GRANT", resource_id=grant_id,
                metadata={"reason": reason},
            )
    return {"id": str(grant_id), "revoked": True}


@router.post("/group-memory")
async def create_group_memory(
    request: GroupMemoryCreateRequest,
    principal: Annotated[Principal, Depends(require_scope(GROUP_WRITE_SCOPE))],
) -> dict:
    """群公共陈述入账（PENDING，待审阅；repo 群记忆页的新增语义）。"""
    item_id = uuid4()
    async with database.connection() as conn:
        async with conn.transaction():
            if request.author_entity_id is not None:
                await _ensure_entities_exist(conn, [request.author_entity_id])
            row = await conn.fetchrow(
                """
                INSERT INTO group_memory_items (
                    id, group_key, author_entity_id, statement, state,
                    sources, importance, created_by
                ) VALUES ($1,$2,$3,$4,'PENDING',$5::jsonb,$6,$7)
                RETURNING id, recorded_at
                """,
                item_id, request.group_key.strip(), request.author_entity_id,
                request.statement, json.dumps(request.sources, ensure_ascii=False),
                request.importance, principal.id,
            )
            await _transition(
                conn, target_type="GROUP_MEMORY", target_id=item_id,
                from_state=None, to_state="PENDING", action="create",
                principal=principal,
                metadata={"group_key": request.group_key.strip()},
            )
            await _audit(
                conn, principal=principal, action="CREATE",
                resource_type="GROUP_MEMORY", resource_id=item_id,
                metadata={"group_key": request.group_key.strip()},
            )
    return {"id": str(item_id), "state": "PENDING",
            "recorded_at": _jsonable(row["recorded_at"])}


@router.post("/group-memory/{item_id}/command")
async def command_group_memory(
    item_id: UUID,
    request: GroupMemoryCommandRequest,
    principal: Annotated[Principal, Depends(require_scope(GROUP_WRITE_SCOPE))],
) -> dict:
    """群记忆命令：review/dismiss/retract 走状态机；flag_safety/clear_safety 改安全标记。"""
    async with database.connection() as conn:
        async with conn.transaction():
            current = await conn.fetchrow(
                """
                SELECT id, state, safety_flag FROM group_memory_items
                WHERE id = $1 AND deleted_at IS NULL
                FOR UPDATE
                """,
                item_id,
            )
            if current is None:
                raise HTTPException(status_code=404, detail="group_memory_not_found")
            from_state = current["state"]
            if request.action in GROUP_MEMORY_COMMANDS:
                allowed_from, to_state = GROUP_MEMORY_COMMANDS[request.action]
                if from_state not in allowed_from:
                    raise HTTPException(
                        status_code=409,
                        detail=f"invalid_transition:{from_state}->{to_state}",
                    )
                await conn.execute(
                    """
                    UPDATE group_memory_items
                    SET state = $2, updated_at = now() WHERE id = $1
                    """,
                    item_id, to_state,
                )
                action = request.action
                metadata: dict[str, Any] = {"from": from_state, "to": to_state}
            elif request.action == "flag_safety":
                await conn.execute(
                    """
                    UPDATE group_memory_items
                    SET safety_flag = true, safety_note = coalesce($2, safety_note),
                        updated_at = now()
                    WHERE id = $1
                    """,
                    item_id, request.reason,
                )
                action = "flag_safety"
                metadata = {"safety_note": request.reason}
            else:  # clear_safety
                await conn.execute(
                    """
                    UPDATE group_memory_items
                    SET safety_flag = false, safety_note = NULL, updated_at = now()
                    WHERE id = $1
                    """,
                    item_id,
                )
                action = "clear_safety"
                metadata = {}
            await _transition(
                conn, target_type="GROUP_MEMORY", target_id=item_id,
                from_state=from_state,
                to_state=to_state if request.action in GROUP_MEMORY_COMMANDS else from_state,
                action=action, principal=principal, reason=request.reason,
                metadata=metadata,
            )
            await _audit(
                conn, principal=principal, action=action.upper(),
                resource_type="GROUP_MEMORY", resource_id=item_id, metadata=metadata,
            )
    return {"id": str(item_id), "action": action, "from_state": from_state}