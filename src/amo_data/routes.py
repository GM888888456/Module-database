import json
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException

from amo_data.auth import Principal, require_scope
from amo_data.config import get_settings
from amo_data.db import database
from amo_data.permissions import (
    check_write_labels, domain_scope_covers, require_domain_scope, resolve_read_visibility,
    resolve_retrieval_entity_ids,
)
from amo_data.schemas import (
    ContextRetrieveRequest,
    ContextRetrieveResponse,
    CreatedRecordResponse,
    EvidenceItem,
    FactCreateRequest,
)

router = APIRouter(prefix="/v1", tags=["cognitive-data"])

_zh_jieba = None

# High-frequency function words that dilute OR recall/ranking. Dropping them lets
# distinctive content tokens (医院/爷爷/学校/读不舍手) drive ts_rank. Content
# nouns/verbs and place/person names are NOT here, so distinctiveness is kept.
_ZH_STOPWORDS = frozenset(
    """的 了 着 过 吗 呢 吧 啊 呀 哦 嗯 啦 呗 嘛 哈 哟 咯 喽 是 在 有 和 就 都 也 还 又
    很 太 最 更 把 被 给 向 对 跟 们 个 之 其 此 该 让 使 为 上 下 前 后 里 外 中 之间
    我 你 他 她 它 我们 你们 他们 她们 咱 咱们 俺 您 谁 啥
    什么 哪里 哪 哪儿 怎么 怎样 怎么样 多少 几 哪个 哪些 何时 几时
    今天 明天 昨天 现在 最近 时候 时间 天 年 月 日 号 点 钟 早上 上午 中午 下午 晚上
    去 来 做 吃 看 说 想 知道 要 会 能 可以 这个 那个 这些 那些 这样 那样 这么 那么 一个 一些""".split()
)


def _zh_tokens(text: str) -> str:
    """Jieba-segment text into space-separated tokens so Chinese FTS matches.

    The default ``simple`` tsvector tokenizer keeps a contiguous CJK run as one
    token, so a multi-word Chinese query (AND of tokens) misses. Segmenting both
    the stored documents (``search_vector_zh``) and the query with Jieba makes
    natural Chinese retrieval work. Function-word stopwords are dropped so
    distinctive tokens drive recall/ranking. Lazy import + cache avoids startup.
    """
    global _zh_jieba
    if _zh_jieba is None:
        import jieba

        try:
            jieba.setLogLevel(60)
        except Exception:  # pragma: no cover - jieba logging backend variance
            pass
        _zh_jieba = jieba
    tokens = _zh_jieba.cut(text or "")
    meaningful = [
        t for t in tokens
        if t.strip() and any("\u4e00" <= ch <= "\u9fff" or ch.isalnum() for ch in t)
    ]
    distinctive = [t for t in meaningful if t not in _ZH_STOPWORDS]
    # Never return empty when there were meaningful tokens: fall back to the
    # unfiltered list so an all-stopword query still searches for something.
    return " ".join(distinctive or meaningful)


@router.post("/context/retrieve", response_model=ContextRetrieveResponse)
async def retrieve_context(
    request: ContextRetrieveRequest,
    principal: Annotated[Principal, Depends(require_scope("data:read"))],
) -> ContextRetrieveResponse:
    if request.include_proposed and "data:read:proposed" not in principal.scopes and "admin:*" not in principal.scopes:
        raise HTTPException(status_code=403, detail="proposed_records_scope_required")

    settings = get_settings()
    limit = min(request.limit, settings.retrieval_max_limit)
    retrieval_entity_ids = resolve_retrieval_entity_ids(
        request.scope_type, request.scope_entity_id, request.entity_ids
    )
    allowed_visibility = resolve_read_visibility(
        principal, request.visibility, scope_type=request.scope_type
    )

    segmented_query = _zh_tokens(request.query)
    # OR-joined tokens give Chinese recall (plainto ANDs, which misses terms that
    # span documents); relevance is recovered by ts_rank ordering below.
    seg_or_query = segmented_query.replace(" ", " | ") if segmented_query else request.query
    conditions = [
        "d.visibility = ANY($2::text[])",
        "coalesce(v.new_status, d.verification) NOT IN ('REJECTED','SUPERSEDED')",
        "(d.search_vector @@ plainto_tsquery('simple', $1)"
        " OR d.search_vector_zh @@ to_tsquery('simple', $3))",
    ]
    args: list[object] = [request.query, allowed_visibility, seg_or_query]
    next_arg = 4

    if not request.include_proposed:
        conditions.append("coalesce(v.new_status, d.verification) <> 'PROPOSED'")

    if "admin:*" not in principal.scopes and "data:read:all" not in principal.scopes:
        allowed_domains = {
            scope.removeprefix("data:read:domain:")
            for scope in principal.scopes
            if scope.startswith("data:read:domain:")
        }
        if not allowed_domains:
            raise HTTPException(status_code=403, detail="read_domain_scope_required")
        if request.domains and not all(
            any(domain_scope_covers(scope, requested) for scope in allowed_domains)
            for requested in request.domains
        ):
            raise HTTPException(status_code=403, detail="requested_domain_not_allowed")
        domains_to_query = request.domains or sorted(allowed_domains)
    else:
        domains_to_query = request.domains

    if domains_to_query:
        conditions.append(
            f"(d.domain = ANY(${next_arg}::text[]) OR EXISTS ("
            f"SELECT 1 FROM unnest(${next_arg}::text[]) AS granted(domain_scope) "
            f"WHERE left(d.domain, length(granted.domain_scope) + 1) = granted.domain_scope || '.'))"
        )
        args.append(domains_to_query)
        next_arg += 1
    if retrieval_entity_ids:
        conditions.append(f"d.entity_ids && ${next_arg}::uuid[]")
        args.append(list(retrieval_entity_ids))
        next_arg += 1
    if request.time_from:
        conditions.append(f"(d.valid_to IS NULL OR d.valid_to >= ${next_arg})")
        args.append(request.time_from)
        next_arg += 1
    if request.time_to:
        conditions.append(f"(d.valid_from IS NULL OR d.valid_from <= ${next_arg})")
        args.append(request.time_to)
        next_arg += 1
    if request.life_stages:
        conditions.append(f"d.life_stage = ANY(${next_arg}::text[])")
        args.append(request.life_stages)
        next_arg += 1
    if request.life_tracks:
        conditions.append(f"d.life_track = ANY(${next_arg}::text[])")
        args.append(request.life_tracks)
        next_arg += 1
    if request.event_categories:
        conditions.append(f"d.event_category = ANY(${next_arg}::text[])")
        args.append(request.event_categories)
        next_arg += 1
    if request.age_month_from is not None:
        conditions.append(f"d.age_end_month >= ${next_arg}")
        args.append(request.age_month_from)
        next_arg += 1
    if request.age_month_to is not None:
        conditions.append(f"d.age_start_month <= ${next_arg}")
        args.append(request.age_month_to)
        next_arg += 1

    args.append(limit)
    sql = f"""
        SELECT d.id, d.source_type, d.source_id, d.domain, d.title, d.body,
               d.partition, d.visibility,
               coalesce(v.new_status, d.verification) AS verification,
               d.mutability, d.source_ref, d.confidence,
               d.valid_from, d.valid_to, d.recorded_at, d.updated_at,
               d.life_stage, d.life_track, d.event_category,
               d.age_start_month, d.age_end_month
        FROM retrieval_documents d
        LEFT JOIN LATERAL (
            SELECT new_status
            FROM record_verification_events e
            WHERE e.source_type = d.source_type AND e.source_id = d.source_id
            ORDER BY e.occurred_at DESC
            LIMIT 1
        ) v ON true
        WHERE {' AND '.join(conditions)}
        ORDER BY GREATEST(
                     ts_rank(d.search_vector, plainto_tsquery('simple', $1)),
                     ts_rank(d.search_vector_zh, to_tsquery('simple', $3))
                 ) DESC,
                 d.updated_at DESC
        LIMIT ${next_arg}
    """

    request_id = str(uuid4())
    async with database.connection() as conn:
        async with conn.transaction():
            rows = await conn.fetch(sql, *args)
            await conn.execute(
                """
                INSERT INTO audit_events
                    (principal_id, action, resource_type, outcome, request_id, metadata)
                VALUES ($1, 'RETRIEVE', 'CONTEXT', 'ALLOW', $2, $3::jsonb)
                """,
                principal.id,
                request_id,
                json.dumps({"result_count": len(rows), "domains": request.domains}),
            )

    items = [
        EvidenceItem(
            id=str(row["id"]),
            source_type=row["source_type"],
            source_id=str(row["source_id"]),
            domain=row["domain"],
            title=row["title"],
            body=row["body"],
            partition=row["partition"],
            visibility=row["visibility"],
            verification=row["verification"],
            mutability=row["mutability"],
            source_ref=row["source_ref"],
            confidence=float(row["confidence"]) if row["confidence"] is not None else None,
            valid_from=row["valid_from"],
            valid_to=row["valid_to"],
            recorded_at=row["recorded_at"],
            updated_at=row["updated_at"],
            life_stage=row["life_stage"],
            life_track=row["life_track"],
            event_category=row["event_category"],
            age_start_month=row["age_start_month"],
            age_end_month=row["age_end_month"],
        )
        for row in rows
    ]
    return ContextRetrieveResponse(items=items, count=len(items), request_id=request_id)


@router.post("/facts", response_model=CreatedRecordResponse)
async def create_fact(
    request: FactCreateRequest,
    principal: Annotated[Principal, Depends(require_scope("data:write:fact"))],
) -> CreatedRecordResponse:
    check_write_labels(principal, request.visibility, request.verification)
    require_domain_scope(principal, "write", request.domain)
    fact_id = uuid4()
    request_id = str(uuid4())
    object_json = json.dumps(request.object_value, ensure_ascii=False)
    body = f"{request.predicate}: {object_json}"

    async with database.connection() as conn:
        async with conn.transaction():
            row = await conn.fetchrow(
                """
                INSERT INTO facts (
                    id, subject_id, predicate, object_value, domain, partition,
                    visibility, mutability, verification, confidence, source_type,
                    source_ref, valid_from, valid_to, created_by
                ) VALUES ($1,$2,$3,$4::jsonb,$5,'GROWTH',$6,'APPEND_ONLY',$7,$8,
                          'PLUGIN_EVENT',$9,$10,$11,$12)
                RETURNING recorded_at
                """,
                fact_id, request.subject_id, request.predicate, object_json, request.domain,
                request.visibility, request.verification, request.confidence,
                request.source_ref, request.valid_from, request.valid_to, principal.id,
            )
            await conn.execute(
                """
                INSERT INTO retrieval_documents (
                    source_type, source_id, domain, title, body, partition, visibility,
                    verification, source_ref, entity_ids, valid_from, valid_to,
                    confidence, mutability
                ) VALUES ('FACT',$1,$2,$3,$4,'GROWTH',$5,$6,$7,ARRAY[$8]::uuid[],$9,$10,$11,'MUTABLE')
                """,
                fact_id, request.domain, request.predicate, body, request.visibility,
                request.verification, request.source_ref, request.subject_id,
                request.valid_from, request.valid_to, request.confidence,
            )
            await conn.execute(
                """
                INSERT INTO audit_events
                    (principal_id, action, resource_type, resource_id, outcome, request_id, metadata)
                VALUES ($1,'CREATE','FACT',$2,'ALLOW',$3,$4::jsonb)
                """,
                principal.id, str(fact_id), request_id,
                json.dumps({"domain": request.domain, "verification": request.verification}),
            )

    return CreatedRecordResponse(
        id=fact_id, verification=request.verification, partition="GROWTH",
        created_at=row["recorded_at"],
    )


@router.get("/entities/resolve")
async def resolve_entity(
    canonical_name: str,
    principal: Annotated[Principal, Depends(require_scope("data:read"))],
) -> dict[str, object]:
    """Resolve one exact canonical entity name without exposing the full entity directory."""
    name = str(canonical_name or "").strip()
    if not name or len(name) > 160:
        raise HTTPException(status_code=422, detail="invalid_canonical_name")
    if "admin:*" not in principal.scopes and "data:read:private" not in principal.scopes:
        raise HTTPException(status_code=403, detail="private_read_scope_required")
    require_domain_scope(principal, "read", "life_history")
    async with database.connection() as conn:
        rows = await conn.fetch(
            """
            SELECT id, entity_type, canonical_name, aliases
            FROM entities
            WHERE canonical_name = $1 AND visibility = 'PRIVATE'
              AND verification NOT IN ('REJECTED','SUPERSEDED')
            LIMIT 2
            """,
            name,
        )
        if not rows:
            raise HTTPException(status_code=404, detail="entity_not_found")
        if len(rows) > 1:
            raise HTTPException(status_code=409, detail="canonical_name_not_unique")
        row = rows[0]
        await conn.execute(
            """
            INSERT INTO audit_events(
                principal_id, action, resource_type, resource_id,
                outcome, request_id, metadata
            ) VALUES ($1,'RESOLVE','ENTITY',$2,'ALLOW',$3,$4::jsonb)
            """,
            principal.id, str(row["id"]), str(uuid4()),
            json.dumps({"canonical_name": name}),
        )
    return {
        "id": str(row["id"]),
        "entity_type": row["entity_type"],
        "canonical_name": row["canonical_name"],
        "aliases": row["aliases"],
    }
