import json
from datetime import date
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException

from amo_data.auth import Principal, require_scope
from amo_data.db import database
from amo_data.permissions import require_domain_scope
from amo_data.schemas import (
    LifeHistoryCoverageInitializeRequest,
    LifeHistoryCoverageItem,
    LifeHistoryCoverageResponse,
    LifeHistoryCoverageUpsertRequest,
    LifeHistoryPeriodCoverageUpsertRequest,
)

router = APIRouter(prefix="/v1/life-history", tags=["life-history"])

AGE_BANDS = ["0_2", "3_5", "6_11", "12_14", "15_17", "18_22", "23_25"]
LIFE_TRACKS = [
    "FAMILY_HOME",
    "EDUCATION",
    "FRIENDS_SOCIAL",
    "INTERESTS_SKILLS",
    "WORK_INDEPENDENCE",
    "RELATIONSHIPS",
    "DAILY_LIFE",
    "HEALTH_DEVELOPMENT",
    "MAJOR_TURNING_POINTS",
]


def _require_private_read(principal: Principal) -> None:
    if "data:read:private" not in principal.scopes and "admin:*" not in principal.scopes:
        raise HTTPException(status_code=403, detail="private_read_scope_required")


@router.post("/coverage/initialize")
async def initialize_coverage(
    request: LifeHistoryCoverageInitializeRequest,
    principal: Annotated[Principal, Depends(require_scope("data:write:timeline"))],
) -> dict[str, int]:
    require_domain_scope(principal, "write", "life_history")
    async with database.connection() as conn:
        async with conn.transaction():
            exists = await conn.fetchval(
                "SELECT EXISTS(SELECT 1 FROM entities WHERE id = $1 AND deleted_at IS NULL)",
                request.owner_entity_id,
            )
            if not exists:
                raise HTTPException(status_code=404, detail="owner_entity_not_found")
            rows = await conn.fetch(
                """
                INSERT INTO life_history_coverage(owner_entity_id, age_band, life_track, updated_by)
                SELECT $1, bands.age_band, tracks.life_track, $4
                FROM unnest($2::text[]) AS bands(age_band)
                CROSS JOIN unnest($3::text[]) AS tracks(life_track)
                ON CONFLICT(owner_entity_id, age_band, life_track) DO NOTHING
                RETURNING id
                """,
                request.owner_entity_id,
                AGE_BANDS,
                LIFE_TRACKS,
                principal.id,
            )
            await conn.execute(
                """
                INSERT INTO audit_events
                    (principal_id, action, resource_type, resource_id, outcome, request_id, metadata)
                VALUES ($1,'INITIALIZE','LIFE_HISTORY_COVERAGE',$2,'ALLOW',$3,$4::jsonb)
                """,
                principal.id,
                str(request.owner_entity_id),
                str(uuid4()),
                json.dumps({"created_cells": len(rows), "total_cells": len(AGE_BANDS) * len(LIFE_TRACKS)}),
            )
    return {"created_cells": len(rows), "total_cells": len(AGE_BANDS) * len(LIFE_TRACKS)}


@router.get("/coverage/{owner_entity_id}", response_model=LifeHistoryCoverageResponse)
async def get_coverage(
    owner_entity_id: UUID,
    principal: Annotated[Principal, Depends(require_scope("data:read"))],
) -> LifeHistoryCoverageResponse:
    _require_private_read(principal)
    require_domain_scope(principal, "read", "life_history")
    async with database.connection() as conn:
        rows = await conn.fetch(
            """
            SELECT id, owner_entity_id, age_band, life_track, coverage_status,
                   evidence_refs, review_note, updated_at
            FROM life_history_coverage
            WHERE owner_entity_id = $1
            ORDER BY array_position($2::text[], age_band),
                     array_position($3::text[], life_track)
            """,
            owner_entity_id,
            AGE_BANDS,
            LIFE_TRACKS,
        )
    items = [
        LifeHistoryCoverageItem(
            id=row["id"],
            owner_entity_id=row["owner_entity_id"],
            age_band=row["age_band"],
            life_track=row["life_track"],
            coverage_status=row["coverage_status"],
            evidence_refs=row["evidence_refs"],
            review_note=row["review_note"],
            updated_at=row["updated_at"],
        )
        for row in rows
    ]
    return LifeHistoryCoverageResponse(items=items, count=len(items))


@router.put("/coverage", response_model=LifeHistoryCoverageItem)
async def upsert_coverage(
    request: LifeHistoryCoverageUpsertRequest,
    principal: Annotated[Principal, Depends(require_scope("data:write:timeline"))],
) -> LifeHistoryCoverageItem:
    require_domain_scope(principal, "write", "life_history")
    if request.coverage_status == "USER_CONFIRMED":
        if not {
            "data:verify:domain:life_history",
            "data:confirm:user",
        }.issubset(principal.scopes) and "admin:*" not in principal.scopes:
            raise HTTPException(status_code=403, detail="life_history_confirmation_scope_required")

    async with database.connection() as conn:
        async with conn.transaction():
            exists = await conn.fetchval(
                "SELECT EXISTS(SELECT 1 FROM entities WHERE id = $1 AND deleted_at IS NULL)",
                request.owner_entity_id,
            )
            if not exists:
                raise HTTPException(status_code=404, detail="owner_entity_not_found")
            current = await conn.fetchrow(
                """
                SELECT coverage_status FROM life_history_coverage
                WHERE owner_entity_id = $1 AND age_band = $2 AND life_track = $3
                """,
                request.owner_entity_id,
                request.age_band,
                request.life_track,
            )
            if (
                current
                and current["coverage_status"] == "USER_CONFIRMED"
                and request.coverage_status != "USER_CONFIRMED"
                and "admin:*" not in principal.scopes
            ):
                raise HTTPException(status_code=409, detail="confirmed_coverage_requires_admin_revision")

            row = await conn.fetchrow(
                """
                INSERT INTO life_history_coverage(
                    owner_entity_id, age_band, life_track, coverage_status,
                    evidence_refs, review_note, updated_by
                ) VALUES ($1,$2,$3,$4,$5,$6,$7)
                ON CONFLICT(owner_entity_id, age_band, life_track)
                DO UPDATE SET
                    coverage_status = EXCLUDED.coverage_status,
                    evidence_refs = EXCLUDED.evidence_refs,
                    review_note = EXCLUDED.review_note,
                    updated_by = EXCLUDED.updated_by,
                    updated_at = now()
                RETURNING id, owner_entity_id, age_band, life_track,
                          coverage_status, evidence_refs, review_note, updated_at
                """,
                request.owner_entity_id,
                request.age_band,
                request.life_track,
                request.coverage_status,
                request.evidence_refs,
                request.review_note,
                principal.id,
            )
            await conn.execute(
                """
                INSERT INTO audit_events
                    (principal_id, action, resource_type, resource_id, outcome, request_id, metadata)
                VALUES ($1,'UPSERT','LIFE_HISTORY_COVERAGE',$2,'ALLOW',$3,$4::jsonb)
                """,
                principal.id,
                str(row["id"]),
                str(uuid4()),
                json.dumps({
                    "age_band": request.age_band,
                    "life_track": request.life_track,
                    "coverage_status": request.coverage_status,
                }),
            )
    return LifeHistoryCoverageItem(**dict(row))


@router.get("/period-coverage/{owner_entity_id}")
async def get_period_coverage(
    owner_entity_id: UUID,
    principal: Annotated[Principal, Depends(require_scope("data:read"))],
) -> dict[str, object]:
    """Return the ordered 81-period scaffold and its 729 track-coverage cells."""
    _require_private_read(principal)
    require_domain_scope(principal, "read", "life_history")
    async with database.connection() as conn:
        rows = await conn.fetch(
            """
            SELECT p.slot_id, p.period_order, p.life_stage, p.precision,
                   p.label, p.period_data, p.institution, p.capture_note,
                   c.id AS coverage_id, c.life_track, c.coverage_status,
                   c.evidence_refs, c.event_ids, c.review_note, c.updated_at
            FROM life_history_periods p
            LEFT JOIN life_history_period_coverage c ON c.period_id = p.id
            WHERE p.owner_entity_id = $1
            ORDER BY p.period_order,
                     array_position($2::text[], c.life_track)
            """,
            owner_entity_id,
            LIFE_TRACKS,
        )
    periods: dict[str, dict[str, object]] = {}
    for row in rows:
        slot = periods.setdefault(row["slot_id"], {
            "slot_id": row["slot_id"],
            "period_order": row["period_order"],
            "life_stage": row["life_stage"],
            "precision": row["precision"],
            "label": row["label"],
            "period": json.loads(row["period_data"]) if isinstance(row["period_data"], str) else row["period_data"],
            "institution": row["institution"],
            "capture_note": row["capture_note"],
            "tracks": [],
        })
        if row["coverage_id"] is not None:
            slot["tracks"].append({
                "coverage_id": str(row["coverage_id"]),
                "life_track": row["life_track"],
                "coverage_status": row["coverage_status"],
                "evidence_refs": row["evidence_refs"],
                "event_ids": [str(item) for item in row["event_ids"]],
                "review_note": row["review_note"],
                "updated_at": row["updated_at"].isoformat() if row["updated_at"] else None,
            })
    items = list(periods.values())
    return {
        "owner_entity_id": str(owner_entity_id),
        "period_count": len(items),
        "track_cell_count": sum(len(item["tracks"]) for item in items),
        "periods": items,
    }


@router.put("/period-coverage")
async def upsert_period_coverage(
    request: LifeHistoryPeriodCoverageUpsertRequest,
    principal: Annotated[Principal, Depends(require_scope("data:write:timeline"))],
) -> dict[str, object]:
    """Update one Growth coverage cell; the immutable period definition is never edited."""
    require_domain_scope(principal, "write", "life_history")
    if request.coverage_status == "USER_CONFIRMED":
        if not {
            "data:verify:domain:life_history",
            "data:confirm:user",
        }.issubset(principal.scopes) and "admin:*" not in principal.scopes:
            raise HTTPException(status_code=403, detail="life_history_confirmation_scope_required")

    async with database.connection() as conn:
        async with conn.transaction():
            period = await conn.fetchrow(
                """
                SELECT id FROM life_history_periods
                WHERE owner_entity_id = $1 AND slot_id = $2
                """,
                request.owner_entity_id, request.slot_id,
            )
            if period is None:
                raise HTTPException(status_code=404, detail="life_history_period_not_found")

            if request.event_ids:
                event_rows = await conn.fetch(
                    """
                    SELECT id FROM timeline_events
                    WHERE owner_entity_id = $1
                      AND id = ANY($2::uuid[])
                    UNION
                    SELECT id FROM memory_items
                    WHERE owner_entity_id = $1
                      AND id = ANY($2::uuid[])
                      AND deleted_at IS NULL
                    """,
                    request.owner_entity_id, request.event_ids,
                )
                if len(event_rows) != len(request.event_ids):
                    raise HTTPException(status_code=404, detail="period_event_not_found_or_wrong_owner")

            current = await conn.fetchrow(
                """
                SELECT coverage_status FROM life_history_period_coverage
                WHERE period_id = $1 AND life_track = $2
                FOR UPDATE
                """,
                period["id"], request.life_track,
            )
            if (
                current
                and current["coverage_status"] == "USER_CONFIRMED"
                and request.coverage_status != "USER_CONFIRMED"
                and "admin:*" not in principal.scopes
            ):
                raise HTTPException(status_code=409, detail="confirmed_period_coverage_requires_admin_revision")

            row = await conn.fetchrow(
                """
                INSERT INTO life_history_period_coverage(
                    period_id, life_track, coverage_status, evidence_refs,
                    event_ids, review_note, updated_by
                ) VALUES ($1,$2,$3,$4,$5,$6,$7)
                ON CONFLICT(period_id, life_track)
                DO UPDATE SET
                    coverage_status = EXCLUDED.coverage_status,
                    evidence_refs = EXCLUDED.evidence_refs,
                    event_ids = EXCLUDED.event_ids,
                    review_note = EXCLUDED.review_note,
                    updated_by = EXCLUDED.updated_by,
                    updated_at = now()
                RETURNING id, period_id, life_track, coverage_status,
                          evidence_refs, event_ids, review_note, updated_at
                """,
                period["id"], request.life_track, request.coverage_status,
                request.evidence_refs, request.event_ids, request.review_note,
                principal.id,
            )
            await conn.execute(
                """
                INSERT INTO audit_events(
                    principal_id, action, resource_type, resource_id,
                    outcome, request_id, metadata
                ) VALUES ($1,'UPSERT','LIFE_HISTORY_PERIOD_COVERAGE',$2,
                          'ALLOW',$3,$4::jsonb)
                """,
                principal.id, str(row["id"]), str(uuid4()),
                json.dumps({
                    "slot_id": request.slot_id,
                    "life_track": request.life_track,
                    "coverage_status": request.coverage_status,
                    "event_ids": [str(item) for item in request.event_ids],
                }),
            )
    return {
        "id": str(row["id"]),
        "period_id": str(row["period_id"]),
        "slot_id": request.slot_id,
        "life_track": row["life_track"],
        "coverage_status": row["coverage_status"],
        "evidence_refs": row["evidence_refs"],
        "event_ids": [str(item) for item in row["event_ids"]],
        "review_note": row["review_note"],
        "updated_at": row["updated_at"].isoformat(),
    }


@router.get("/calendar/{owner_entity_id}")
async def get_daily_calendar(
    owner_entity_id: UUID,
    start_date: date,
    end_date: date,
    principal: Annotated[Principal, Depends(require_scope("data:read"))],
) -> dict:
    """Return daily calendar rows with source-backed observances and linked personal events."""
    _require_private_read(principal)
    require_domain_scope(principal, "read", "life_history")
    if end_date < start_date:
        raise HTTPException(status_code=422, detail="invalid_calendar_date_range")
    if (end_date - start_date).days > 365:
        raise HTTPException(status_code=422, detail="calendar_range_exceeds_366_days")

    async with database.connection() as conn:
        exists = await conn.fetchval(
            "SELECT EXISTS(SELECT 1 FROM entities WHERE id = $1 AND deleted_at IS NULL)",
            owner_entity_id,
        )
        if not exists:
            raise HTTPException(status_code=404, detail="owner_entity_not_found")
        rows = await conn.fetch(
            """
            SELECT d.calendar_date, d.day_order, d.age_year, d.age_month_index,
                   d.day_of_week, d.calendar_context,
                   CASE
                       WHEN EXISTS (
                           SELECT 1 FROM life_history_day_event_links l
                           JOIN timeline_events e ON e.id = l.timeline_event_id
                           WHERE l.calendar_day_id = d.id
                             AND e.verification = 'CONFIRMED_BY_USER'
                       ) THEN 'USER_CONFIRMED'
                       WHEN EXISTS (
                           SELECT 1 FROM life_history_day_event_links l
                           WHERE l.calendar_day_id = d.id
                       ) THEN 'HAS_CANDIDATE'
                       ELSE d.personal_memory_status
                   END AS personal_memory_status,
                   COALESCE((
                       SELECT jsonb_agg(jsonb_build_object(
                           'calendar_code', cp.calendar_code,
                           'region_code', cp.region_code,
                           'institution', cp.institution,
                           'period_kind', cp.period_kind,
                           'title', cp.title,
                           'start_date', cp.start_date,
                           'end_date', cp.end_date,
                           'official_status', cp.official_status,
                           'source_ref', cp.source_ref,
                           'source_url', cp.source_url,
                           'participation_status', dp.participation_status,
                           'evidence_refs', dp.evidence_refs
                       ) ORDER BY cp.start_date, cp.title)
                       FROM life_history_calendar_day_periods dp
                       JOIN life_history_calendar_periods cp ON cp.id = dp.calendar_period_id
                       WHERE dp.calendar_day_id = d.id
                   ), '[]'::jsonb) AS calendar_periods,
                   COALESCE((
                       SELECT jsonb_agg(jsonb_build_object(
                           'event_id', e.id,
                           'title', e.title,
                           'narrative', e.narrative,
                           'precision', e.precision,
                           'start_at', e.start_at,
                           'end_at', e.end_at,
                           'time_label', e.time_label,
                           'time_zone', e.time_zone,
                           'time_source', e.time_source,
                           'time_confidence', e.time_confidence,
                           'location_label', e.location_label,
                           'location_precision', e.location_precision,
                           'link_role', l.link_role,
                           'time_precision', l.time_precision,
                           'verification', e.verification,
                           'source_ref', e.source_ref,
                           'confirmed_anchor_ids', COALESCE(e.details->'confirmed_anchor_ids', '[]'::jsonb),
                           'event_kind', e.details->>'event_kind',
                           'component_event_ids', COALESCE(e.details->'component_event_ids', '[]'::jsonb),
                           'seed_relation_edges', COALESCE(e.details->'event_relation_edges', '[]'::jsonb),
                           'time_bounds', COALESCE((
                               SELECT jsonb_agg(jsonb_build_object(
                                   'bound_kind', tb.bound_kind,
                                   'earliest_at', tb.earliest_at,
                                   'latest_at', tb.latest_at,
                                   'precision', tb.precision,
                                   'expression', tb.expression,
                                   'verification', tb.verification,
                                   'source_refs', tb.source_refs
                               ) ORDER BY tb.bound_kind)
                               FROM life_history_event_time_bounds tb
                               WHERE tb.event_id = e.id
                           ), '[]'::jsonb),
                           'people', COALESCE((
                               SELECT jsonb_agg(jsonb_build_object(
                                   'person_id', p.id,
                                   'name', p.canonical_name,
                                   'role', ep.role,
                                   'role_label', ep.role_label,
                                   'involvement', ep.involvement,
                                   'is_primary', ep.is_primary,
                                   'verification', ep.verification
                               ) ORDER BY ep.is_primary DESC, p.canonical_name)
                               FROM life_history_event_people ep
                               JOIN entities p ON p.id = ep.person_entity_id
                               WHERE ep.event_id = e.id
                           ), '[]'::jsonb),
                           'memory_sources', COALESCE((
                               SELECT jsonb_agg(jsonb_build_object(
                                   'acquisition_id', ma.id,
                                   'channel', ma.acquisition_channel,
                                   'perspective', ma.perspective,
                                   'knowledge_holder', ma.knowledge_holder,
                                   'acquisition_context', ma.acquisition_context,
                                   'knowledge_holder_note', ma.knowledge_holder_note,
                                   'learned_at', ma.learned_at,
                                   'informant_id', ma.informant_entity_id,
                                   'informant_name', informant.canonical_name,
                                   'informant_role', ma.informant_role,
                                   'source_contributor_id', ks.source_entity_id,
                                   'source_contributor_name', source_author.canonical_name,
                                   'source_kind', ks.source_kind,
                                   'source_name', ks.display_name,
                                   'source_uri', ks.canonical_uri,
                                   'publisher', ks.publisher,
                                   'author_label', ks.author_label,
                                   'source_date', ks.source_date,
                                   'accessed_at', ks.accessed_at,
                                   'content_hash', ks.content_hash,
                                   'source_metadata', ks.source_metadata,
                                   'reliability_band', ks.reliability_band,
                                   'support_role', esl.support_role,
                                   'claim_scope', esl.claim_scope,
                                   'verification', ma.verification,
                                   'confidence', ma.confidence
                               ) ORDER BY ma.learned_at NULLS LAST, ks.display_name)
                               FROM life_history_event_source_links esl
                               JOIN life_history_memory_acquisitions ma ON ma.id = esl.acquisition_id
                               JOIN life_history_knowledge_sources ks ON ks.id = ma.source_id
                               LEFT JOIN entities informant ON informant.id = ma.informant_entity_id
                               LEFT JOIN entities source_author ON source_author.id = ks.source_entity_id
                               WHERE esl.event_id = e.id
                           ), '[]'::jsonb),
                           'causal_links', COALESCE((
                               SELECT jsonb_agg(jsonb_build_object(
                                   'related_event_id', related.id,
                                   'related_title', related.title,
                                   'relation_type', c.relation_type,
                                   'causal_strength', c.causal_strength,
                                   'explanation', c.explanation,
                                   'verification', c.verification
                               ) ORDER BY related.start_at NULLS LAST, related.title)
                               FROM life_history_event_causality c
                               JOIN timeline_events related
                                 ON related.id = CASE WHEN c.cause_event_id=e.id THEN c.effect_event_id ELSE c.cause_event_id END
                               WHERE c.cause_event_id=e.id OR c.effect_event_id=e.id
                           ), '[]'::jsonb)
                       ) ORDER BY e.start_at NULLS LAST, e.title)
                       FROM life_history_day_event_links l
                       JOIN timeline_events e ON e.id = l.timeline_event_id
                       WHERE l.calendar_day_id = d.id
                   ), '[]'::jsonb) AS events,
                   COALESCE((
                       SELECT jsonb_agg(jsonb_build_object(
                           'segment_id', a.id,
                           'thread_id', t.id,
                           'thread_key', t.thread_key,
                           'thread_title', t.title,
                           'thread_status', t.status,
                           'sequence_no', s.sequence_no,
                           'segment_kind', a.segment_kind,
                           'action', a.action,
                           'started_at', a.started_at,
                           'ended_at', a.ended_at,
                           'segment_status', a.segment_status,
                           'interruption_reason', a.interruption_reason,
                           'resumes_segment_id', a.resumes_segment_id,
                           'parallel_group_key', a.parallel_group_key,
                           'event_id', a.event_id,
                           'participants', a.participants,
                           'verification', a.verification,
                           'source_refs', a.source_refs,
                           'affected_threads', COALESCE((
                               SELECT jsonb_agg(jsonb_build_object(
                                   'thread_id', linked.id,
                                   'thread_key', linked.thread_key,
                                   'title', linked.title,
                                   'relation_role', bridge.relation_role,
                                   'contribution', bridge.contribution,
                                   'resulting_status', bridge.resulting_status
                               ) ORDER BY linked.thread_key)
                               FROM life_history_activity_segment_threads bridge
                               JOIN life_history_threads linked ON linked.id = bridge.thread_id
                               WHERE bridge.activity_segment_id = a.id
                           ), '[]'::jsonb)
                       ) ORDER BY s.sequence_no)
                       FROM life_history_daily_activity_stream s
                       JOIN life_history_activity_segments a ON a.id = s.activity_segment_id
                       JOIN life_history_threads t ON t.id = a.thread_id
                       WHERE s.owner_entity_id = d.owner_entity_id
                         AND s.calendar_date = d.calendar_date
                   ), '[]'::jsonb) AS activities,
                   COALESCE((
                       SELECT jsonb_agg(jsonb_build_object(
                           'thread_id', t.id,
                           'thread_key', t.thread_key,
                           'title', t.title,
                           'goal', t.goal,
                           'status', COALESCE(u.status_after, t.status),
                           'blocking_reason', t.blocking_reason,
                           'next_action', COALESCE(u.next_action, t.next_action),
                           'last_update_sequence', u.sequence_no,
                           'last_progress', u.progress
                       ) ORDER BY t.started_at NULLS LAST, t.thread_key)
                       FROM life_history_threads t
                       LEFT JOIN LATERAL (
                           SELECT x.status_after, x.next_action, x.sequence_no, x.progress
                           FROM life_history_thread_updates x
                           WHERE x.thread_id = t.id
                             AND x.calendar_date <= d.calendar_date
                           ORDER BY x.calendar_date DESC, x.sequence_no DESC
                           LIMIT 1
                       ) u ON TRUE
                       WHERE t.owner_entity_id = d.owner_entity_id
                         AND COALESCE(u.status_after, 'UNKNOWN') IN ('ACTIVE','BLOCKED','PAUSED','UNKNOWN')
                         AND (t.started_at IS NULL OR t.started_at <= d.calendar_date)
                   ), '[]'::jsonb) AS open_threads
            FROM life_history_calendar_days d
            WHERE d.owner_entity_id = $1
              AND d.calendar_date BETWEEN $2 AND $3
            ORDER BY d.calendar_date
            """,
            owner_entity_id, start_date, end_date,
        )

    def decode_json(value):
        return json.loads(value) if isinstance(value, str) else value

    return {
        "owner_entity_id": str(owner_entity_id),
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "days": [
            {
                "date": row["calendar_date"].isoformat(),
                "day_order": row["day_order"],
                "age_year": row["age_year"],
                "age_month_index": row["age_month_index"],
                "day_of_week": row["day_of_week"],
                "calendar_context": decode_json(row["calendar_context"]),
                "personal_memory_status": row["personal_memory_status"],
                "calendar_periods": decode_json(row["calendar_periods"]),
                "events": decode_json(row["events"]),
                "activities": decode_json(row["activities"]),
                "open_threads": decode_json(row["open_threads"]),
            }
            for row in rows
        ],
    }
