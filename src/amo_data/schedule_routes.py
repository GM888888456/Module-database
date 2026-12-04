import json
from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException

from amo_data.auth import Principal, require_scope
from amo_data.db import database
from amo_data.permissions import check_write_labels, require_domain_scope
from amo_data.scheduler import next_schedule_time
from amo_data.schemas import CreatedRecordResponse, ScheduleCreateRequest, ScheduleUpdateRequest

router = APIRouter(prefix="/v1/schedules", tags=["dynamic-schedules"])


@router.post("", response_model=CreatedRecordResponse)
async def create_schedule(
    request: ScheduleCreateRequest,
    principal: Annotated[Principal, Depends(require_scope("data:write:schedule"))],
) -> CreatedRecordResponse:
    check_write_labels(principal, request.visibility, request.verification)
    require_domain_scope(principal, "write", "schedule")
    anchor = datetime.now(timezone.utc)
    if request.effective_from and request.effective_from > anchor:
        anchor = request.effective_from
    try:
        next_run = next_schedule_time(
            request.recurrence,
            request.timezone,
            now=anchor,
            exceptions=request.exceptions,
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    if next_run is None:
        raise HTTPException(status_code=422, detail="recurrence_has_no_future_occurrence")
    if request.effective_from and next_run < request.effective_from:
        raise HTTPException(status_code=422, detail="one_time_occurrence_before_effective_start")
    if request.effective_to and next_run > request.effective_to:
        raise HTTPException(status_code=422, detail="next_occurrence_after_effective_end")

    schedule_id = uuid4()
    async with database.connection() as conn:
        async with conn.transaction():
            if request.owner_entity_id is not None:
                exists = await conn.fetchval(
                    "SELECT EXISTS(SELECT 1 FROM entities WHERE id = $1 AND deleted_at IS NULL)",
                    request.owner_entity_id,
                )
                if not exists:
                    raise HTTPException(status_code=404, detail="owner_entity_not_found")

            row = await conn.fetchrow(
                """
                INSERT INTO schedules (
                    id, owner_entity_id, name, description, timezone, recurrence,
                    effective_from, effective_to, next_run_at, enabled, priority,
                    exceptions, payload, created_by, partition, visibility,
                    verification, mutability, source_type, source_ref
                ) VALUES (
                    $1,$2,$3,$4,$5,$6::jsonb,$7,$8,$9,true,$10,$11::jsonb,
                    $12::jsonb,$13,'GROWTH',$14,$15,'MUTABLE','PLUGIN_EVENT',$16
                )
                RETURNING updated_at
                """,
                schedule_id, request.owner_entity_id, request.name, request.description,
                request.timezone, json.dumps(request.recurrence), request.effective_from,
                request.effective_to, next_run, request.priority,
                json.dumps(request.exceptions), json.dumps(request.payload), principal.id,
                request.visibility, request.verification, request.source_ref,
            )
            await conn.execute(
                """
                INSERT INTO audit_events
                    (principal_id, action, resource_type, resource_id, outcome, metadata)
                VALUES ($1,'CREATE','SCHEDULE',$2,'ALLOW',$3::jsonb)
                """,
                principal.id, str(schedule_id),
                json.dumps({"name": request.name, "timezone": request.timezone}),
            )

    return CreatedRecordResponse(
        id=schedule_id, verification=request.verification, partition="GROWTH",
        created_at=row["updated_at"],
    )


@router.patch("/{schedule_id}", response_model=CreatedRecordResponse)
async def update_schedule(
    schedule_id: UUID,
    request: ScheduleUpdateRequest,
    principal: Annotated[Principal, Depends(require_scope("data:write:schedule"))],
) -> CreatedRecordResponse:
    require_domain_scope(principal, "write", "schedule")
    async with database.connection() as conn:
        async with conn.transaction():
            current = await conn.fetchrow(
                """
                SELECT created_by, recurrence, timezone, exceptions, enabled,
                       priority, payload, verification, mutability, effective_from, effective_to
                FROM schedules WHERE id = $1
                FOR UPDATE
                """,
                schedule_id,
            )
            if current is None:
                raise HTTPException(status_code=404, detail="schedule_not_found")
            if current["created_by"] != principal.id and "data:write:schedule:manage" not in principal.scopes and "admin:*" not in principal.scopes:
                raise HTTPException(status_code=403, detail="schedule_owner_required")
            if current["mutability"] in {"IMMUTABLE", "APPEND_ONLY"}:
                raise HTTPException(status_code=409, detail="schedule_is_not_mutable")

            recurrence = request.recurrence or current["recurrence"]
            if isinstance(recurrence, str):
                recurrence = json.loads(recurrence)
            exceptions = request.exceptions if request.exceptions is not None else current["exceptions"]
            if isinstance(exceptions, str):
                exceptions = json.loads(exceptions)
            enabled = request.enabled if request.enabled is not None else current["enabled"]
            priority = request.priority if request.priority is not None else current["priority"]
            payload = request.payload if request.payload is not None else current["payload"]
            if isinstance(payload, str):
                payload = json.loads(payload)

            next_run = None
            if enabled:
                anchor = datetime.now(timezone.utc)
                if current["effective_from"] and current["effective_from"] > anchor:
                    anchor = current["effective_from"]
                try:
                    next_run = next_schedule_time(
                        recurrence,
                        current["timezone"],
                        now=anchor,
                        exceptions=exceptions,
                    )
                except ValueError as error:
                    raise HTTPException(status_code=422, detail=str(error)) from error
                if next_run is None:
                    raise HTTPException(status_code=422, detail="recurrence_has_no_future_occurrence")
                if current["effective_to"] and next_run > current["effective_to"]:
                    raise HTTPException(status_code=422, detail="next_occurrence_after_effective_end")

            row = await conn.fetchrow(
                """
                UPDATE schedules
                SET recurrence = $2::jsonb,
                    exceptions = $3::jsonb,
                    enabled = $4,
                    priority = $5,
                    payload = $6::jsonb,
                    next_run_at = $7,
                    updated_at = now()
                WHERE id = $1
                RETURNING verification, partition, updated_at
                """,
                schedule_id, json.dumps(recurrence), json.dumps(exceptions),
                enabled, priority, json.dumps(payload), next_run,
            )
            await conn.execute(
                """
                INSERT INTO audit_events
                    (principal_id, action, resource_type, resource_id, outcome, metadata)
                VALUES ($1,'UPDATE','SCHEDULE',$2,'ALLOW',$3::jsonb)
                """,
                principal.id, str(schedule_id),
                json.dumps({"enabled": enabled, "priority": priority}),
            )

    return CreatedRecordResponse(
        id=schedule_id, verification=row["verification"], partition=row["partition"],
        created_at=row["updated_at"],
    )
