"""Autonomous-state read interface.

The data platform already stores a persona state machine (``life_history_threads``,
``life_history_thread_updates``, ``life_history_daily_activity_stream``) and a
scheduler that can fire ``SCHEDULE_TRIGGER`` jobs without a user call. What was
missing is a single read primitive an orchestrator can call when it wakes the
persona: "what is currently open, blocked, paused, or in progress right now?"

``GET /v1/autonomy/state/{owner_entity_id}`` returns exactly that snapshot so a
scheduled or event-driven turn can decide what to say or do next. It is read-only
and visibility-scoped like the rest of the API.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query

from amo_data.auth import Principal, require_scope
from amo_data.db import database
from amo_data.permissions import resolve_read_visibility

router = APIRouter(prefix="/v1/autonomy", tags=["autonomy"])

OPEN_THREAD_STATUSES = ("NOT_STARTED", "ACTIVE", "BLOCKED", "PAUSED")


@router.get("/state/{owner_entity_id}")
async def read_autonomy_state(
    owner_entity_id: str,
    principal: Annotated[Principal, Depends(require_scope("data:read"))],
    visibility: Annotated[str | None, Query()] = None,
    recent_transitions: Annotated[int, Query(ge=1, le=50)] = 10,
) -> dict[str, Any]:
    """Snapshot of the persona state machine for an autonomous turn.

    Returns open/active/blocked/paused threads, today's activity-stream summary
    and the most recent thread transitions. Read-only.
    """
    try:
        from uuid import UUID

        owner = UUID(owner_entity_id)
    except ValueError as error:
        raise HTTPException(status_code=422, detail="invalid_owner_entity_id") from error

    allowed = resolve_read_visibility(principal, visibility, scope_type="PRIVATE")
    async with database.connection() as conn:
        owner_exists = await conn.fetchval(
            "SELECT EXISTS(SELECT 1 FROM entities WHERE id=$1 AND deleted_at IS NULL)",
            owner,
        )
        if not owner_exists:
            raise HTTPException(status_code=404, detail="owner_entity_not_found")

        threads = await conn.fetch(
            """
            SELECT thread_key, title, goal, status, started_at, ended_at,
                   next_action, blocking_reason, success_criteria
            FROM life_history_threads
            WHERE owner_entity_id = $1
              AND status = ANY($2::text[])
              AND visibility = ANY($3::text[])
            ORDER BY status, started_at NULLS LAST
            """,
            owner, list(OPEN_THREAD_STATUSES), allowed,
        )
        today = date.today()
        today_activity = await conn.fetchrow(
            """
            SELECT count(*) AS activity_count,
                   min(sequence_no) AS first_seq,
                   max(sequence_no) AS last_seq
            FROM life_history_daily_activity_stream
            WHERE owner_entity_id = $1 AND calendar_date = $2
              AND visibility = ANY($3::text[])
            """,
            owner, today, allowed,
        )
        transitions = await conn.fetch(
            """
            SELECT tu.thread_id, tu.calendar_date, tu.status_before, tu.status_after,
                   tu.progress, tu.blocker, tu.next_action, tu.transition_reason
            FROM life_history_thread_updates tu
            WHERE tu.owner_entity_id = $1
              AND tu.visibility = ANY($2::text[])
            ORDER BY tu.created_at DESC
            LIMIT $3
            """,
            owner, allowed, recent_transitions,
        )

    return {
        "owner_entity_id": str(owner),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "open_thread_count": len(threads),
        "open_threads": [
            {
                "thread_key": row["thread_key"],
                "title": row["title"],
                "goal": row["goal"],
                "status": row["status"],
                "started_at": row["started_at"].isoformat() if row["started_at"] else None,
                "ended_at": row["ended_at"].isoformat() if row["ended_at"] else None,
                "next_action": row["next_action"],
                "blocking_reason": row["blocking_reason"],
                "success_criteria": row["success_criteria"],
            }
            for row in threads
        ],
        "today": {
            "date": today.isoformat(),
            "activity_count": int(today_activity["activity_count"] or 0) if today_activity else 0,
        },
        "recent_transitions": [
            {
                "thread_id": str(row["thread_id"]),
                "calendar_date": row["calendar_date"].isoformat() if row["calendar_date"] else None,
                "status_before": row["status_before"],
                "status_after": row["status_after"],
                "progress": row["progress"],
                "blocker": row["blocker"],
                "next_action": row["next_action"],
                "transition_reason": row["transition_reason"],
            }
            for row in transitions
        ],
    }
