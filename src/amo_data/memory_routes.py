"""Active Memory System integration router (Agent 0 / integrator).

Wires the specialist modules into the HTTP surface:
  - memory_events       (Agent 3): ingest / extract / policy gate / state machine
  - memory_retrieval    (Agent 4): hybrid FTS+vector+RRF recall, evidence pack, abstain
  - memory_lifecycle    (Agent 5): consolidation + maintenance
  - memory_observability(Agent 7): metrics snapshot / health

Module imports are resolved lazily inside each handler so a partially-landed
build degrades per-endpoint instead of failing at import time.
"""

from __future__ import annotations

import dataclasses
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from amo_data.auth import Principal, require_scope
from amo_data.db import database

router = APIRouter(prefix="/v1/memory", tags=["active-memory"])


def _asdict(obj: Any) -> Any:
    """Recursively turn dataclasses (e.g. IngestResult/EvidencePack) into JSON."""
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return dataclasses.asdict(obj)
    if isinstance(obj, dict):
        return {k: _asdict(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_asdict(v) for v in obj]
    return obj


class EventIngestRequest(BaseModel):
    event_type: str = Field(min_length=1, max_length=40)
    source: str = ""
    dedup_key: str | None = None
    owner_entity_id: str | None = None
    entity_ids: list[str] = Field(default_factory=list)
    payload: dict[str, Any] = Field(default_factory=dict)


class RetrieveRequest(BaseModel):
    query: str = Field(min_length=1, max_length=4000)
    owner_entity_id: UUID | None = None
    scope_type: str = "PRIVATE"
    limit: int = Field(default=20, ge=1, le=50)


@router.post("/events")
async def ingest_event(
    request: EventIngestRequest,
    principal: Annotated[Principal, Depends(require_scope("data:write:memory"))],
) -> dict[str, Any]:
    """Loop 2.1/2.2: durable, idempotent event entry point."""
    import time

    from amo_data import memory_events
    from amo_data.memory_instrumentation import record_write_path

    started = time.perf_counter()
    outcome = "success"
    try:
        async with database.connection() as conn:
            result = await memory_events.ingest_event(
                request.event_type,
                request.source,
                request.payload,
                owner_entity_id=request.owner_entity_id,
                entity_ids=request.entity_ids,
                dedup_key=request.dedup_key,
                conn=conn,
            )
            candidates = memory_events.extract_candidates(request.payload)
            gated = [memory_events.policy_gate(c) for c in candidates]
    except Exception:
        outcome = "failure"
        raise
    finally:
        # Agent 7 写路径钩子：ingest 延迟 + 成功/失败结局。
        record_write_path(
            (time.perf_counter() - started) * 1000.0,
            outcome=outcome,
            source="events_ingest",
        )
    return {
        "event_id": str(result.event_id),
        "created": result.created,
        "task_state": result.task_state,
        "candidates": len(candidates),
        "gate": [_asdict(g) for g in gated],
    }


@router.post("/retrieve")
async def retrieve(
    request: RetrieveRequest,
    principal: Annotated[Principal, Depends(require_scope("data:read"))],
) -> dict[str, Any]:
    """Loop 2.5: pre-answer autonomous recall -> evidence pack (or abstain)."""
    import time

    from amo_data import memory_retrieval
    from amo_data.memory_instrumentation import record_recall_path

    started = time.perf_counter()
    outcome = "success"
    res = None
    scope_type = request.scope_type.upper()
    if scope_type not in {"PRIVATE", "GROUP"}:
        raise HTTPException(status_code=422, detail="unsupported_retrieval_scope")
    if not request.owner_entity_id:
        raise HTTPException(status_code=422, detail="owner_entity_id_required")
    try:
        async with database.connection() as conn:
            res = await memory_retrieval.autonomous_recall(
                request.query,
                principal,
                scope_type=scope_type,
                scope_entity_id=request.owner_entity_id if scope_type == "GROUP" else None,
                entity_ids=[request.owner_entity_id] if scope_type == "PRIVATE" else None,
                limit_per_path=request.limit,
                conn=conn,
            )
    except Exception:
        outcome = "failure"
        raise
    finally:
        # Agent 7 召回路径钩子：recall 延迟 + 结局 + abstain 计数。
        abstain_decision = getattr(getattr(res, "pack", None), "abstain", None)
        record_recall_path(
            (time.perf_counter() - started) * 1000.0,
            outcome=outcome,
            mode="route",
            abstained=bool(
                abstain_decision is not None and abstain_decision.abstain
            ),
        )
    return {
        "request_id": res.request_id,
        "fused_count": res.fused_count,
        "latency_ms": res.latency_ms,
        "evidence": _asdict(res.pack),
        "trace_written_to": res.trace_written_to,
    }


@router.post("/consolidate")
async def consolidate(
    principal: Annotated[Principal, Depends(require_scope("data:write:memory"))],
) -> dict[str, Any]:
    """Loop 2.3: consolidation (summaries keep source pointers; originals kept)."""
    from amo_data import memory_lifecycle

    async with database.connection() as conn:
        return _asdict(await memory_lifecycle.consolidate(conn))


@router.post("/maintain")
async def maintain(
    principal: Annotated[Principal, Depends(require_scope("data:write:memory"))],
) -> dict[str, Any]:
    """Loop 2.4: maintenance sweep; destructive actions flagged for approval."""
    from amo_data import memory_lifecycle

    async with database.connection() as conn:
        return _asdict(await memory_lifecycle.maintain(conn))


@router.get("/health")
async def health() -> dict[str, Any]:
    """Observability snapshot (loop §3 memory_observability)."""
    from amo_data import memory_observability

    return memory_observability.snapshot()
