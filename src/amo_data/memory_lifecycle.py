"""Memory lifecycle: consolidation, maintenance, layering and conflict governance.

Implements ACTIVE_MEMORY_ARCHITECTURE.md sections:

- §2.3 consolidation: background grouping of fragmented episodic records into
  long-term memories (user long-term memory, project state snapshot, decision
  log, timeline, topic document, experience manual). Summaries always keep
  source pointers (source_document_id chain) and never delete the originals;
  "trace summary back to source" is a first-class operation.
- §2.4 maintenance: patrol checks for duplicates/near-duplicates, fact
  conflicts, version staleness, broken links, unsourced assertions, low
  confidence, index/embedding gaps, stale projects and system health. The
  worker only produces a report plus recommendations; anything involving
  deletion, overwrite, sensitive diffusion or external-fetch permission
  changes is flagged for human approval and never auto-executed.
- §4 memory layering: L0-L5 mapping of the existing tables, each layer
  carrying scope/owner/acl/provenance.
- §5/§6 conflict governance: conflicting facts coexist inside a
  ``conflict_group`` (no silent overwrite), expiry is annotated via
  ``valid_until`` and resolution goes through an explicit human confirmation
  interface backed by ``knowledge_conflicts``.

Design notes:

- Pure-logic helpers (grouping, summary building, conflict detection, finding
  classification, report assembly) are DB-free and unit-testable, mirroring
  the pure ``next_schedule_time`` / async wrapper split in ``scheduler.py``.
- Async helpers take an ``asyncpg`` connection (from ``database.connection()``)
  exactly like ``jobs.py`` / ``scheduler.py``; the module itself imports only
  the standard library so it can be exercised without database configuration.
- Consolidation summaries are stored in ``memory_items`` with
  ``source_type = 'CONSOLIDATION'`` and the pointer chain serialized as JSON in
  ``source_ref``; original rows are only ever read, never updated or deleted
  (§6: agents may not delete raw evidence by themselves).
- Known gaps are documented at the ``GAPS`` list near the bottom of the file.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

__all__ = [
    "CONSOLIDATION_TARGETS",
    "FINDING_CATEGORIES",
    "HUMAN_APPROVAL_ACTIONS",
    "MEMORY_LAYERS",
    "MemoryLayer",
    "MaintenanceFinding",
    "MaintenanceReport",
    "FragmentEvent",
    "SourcePointer",
    "ConsolidatedSummary",
    "ConsolidationPlan",
    "ConflictGroup",
    "ExpiryAnnotation",
    "TraceChainResult",
    "normalize_fragment",
    "target_hint_for",
    "plan_consolidation",
    "build_summary",
    "trace_source_chain",
    "lowest_verification",
    "conflict_group_id",
    "group_conflicting_facts",
    "annotate_expiry",
    "check_duplicate_documents",
    "check_near_duplicate_documents",
    "check_version_staleness",
    "check_broken_links",
    "check_unsourced_assertions",
    "check_low_confidence",
    "check_index_lag",
    "check_embedding_failures",
    "check_memory_embedding_health",
    "check_stale_projects",
    "check_system_health",
    "build_maintenance_report",
    "finding_requires_human_approval",
    "layer_for_table",
    "describe_layers",
    "consolidate",
    "trace_summary",
    "maintain",
    "register_conflict",
    "resolve_conflict",
    "request_human_approval",
    "GAPS",
]


# ---------------------------------------------------------------------------
# §2.3 consolidation targets
# ---------------------------------------------------------------------------

CONSOLIDATION_TARGETS: tuple[str, ...] = (
    "USER_LONG_TERM_MEMORY",
    "PROJECT_STATE_SNAPSHOT",
    "DECISION_LOG",
    "TIMELINE",
    "TOPIC_DOCUMENT",
    "EXPERIENCE_MANUAL",
)

# memory_items.event_precision has no UNKNOWN value; a derived summary spans
# the covered fragments, so RANGE is the least misleading legal value.
_SUMMARY_EVENT_PRECISION = "RANGE"
_SUMMARY_SOURCE_TYPE = "CONSOLIDATION"

# Verification labels ordered by trust. A summary may never rank above its
# weakest fragment; confirmed labels are only ever reproduced when *every*
# fragment is confirmed (no automatic promotion of inferred content).
_VERIFICATION_RANK: dict[str, int] = {
    "REJECTED": 0,
    "SUPERSEDED": 0,
    "UNCONFIRMED": 1,
    "INFERRED": 2,
    "PROPOSED": 3,
    "OBSERVED": 4,
    "CONFIRMED_BY_USER": 5,
    "CONFIRMED_BY_ADMIN": 5,
}
_RANK_LABEL: dict[int, str] = {
    0: "UNCONFIRMED",
    1: "UNCONFIRMED",
    2: "INFERRED",
    3: "PROPOSED",
    4: "OBSERVED",
    5: "CONFIRMED_BY_USER",
}

# Tables whose rows may be referenced by a summary source pointer. The allow
# list doubles as an injection guard when tracing back to originals.
TRACEABLE_SOURCE_TABLES: frozenset[str] = frozenset({"memory_items", "timeline_events"})


def lowest_verification(labels: Iterable[str]) -> str:
    """Conservative verification label for a derived summary.

    DISPUTED fragments taint the whole summary (the content is contested);
    otherwise the summary takes the weakest fragment's trust level.
    """
    labels = [str(label) for label in labels]
    if not labels:
        return "UNCONFIRMED"
    if any(label == "DISPUTED" for label in labels):
        return "DISPUTED"
    ranks = [_VERIFICATION_RANK.get(label, 0) for label in labels]
    weakest = min(ranks)
    if weakest == 5:
        return (
            "CONFIRMED_BY_USER"
            if "CONFIRMED_BY_USER" in labels
            else "CONFIRMED_BY_ADMIN"
        )
    return _RANK_LABEL[weakest]


# ---------------------------------------------------------------------------
# Data model: fragments, source pointers, consolidated summaries (§5)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FragmentEvent:
    """One normalized episodic fragment eligible for consolidation.

    ``source_table``/``source_id`` form the source pointer that a summary must
    keep; the fragment itself is never mutated or removed by consolidation.
    """

    source_table: str
    source_id: str
    owner_entity_id: str | None
    domain: str | None
    title: str
    body: str
    recorded_at: str | None
    confidence: float | None
    verification: str
    visibility: str
    partition: str
    source_type: str | None
    source_ref: str | None
    target_hint: str | None = None


@dataclass(frozen=True)
class SourcePointer:
    """Back-pointer from a summary to one original record (§2.3)."""

    source_table: str
    source_id: str
    recorded_at: str | None = None
    label: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_table": self.source_table,
            "source_id": self.source_id,
            "recorded_at": self.recorded_at,
            "label": self.label,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "SourcePointer":
        return cls(
            source_table=str(data.get("source_table") or ""),
            source_id=str(data.get("source_id") or ""),
            recorded_at=data.get("recorded_at"),
            label=data.get("label"),
        )


@dataclass(frozen=True)
class ConsolidatedSummary:
    """A long-term memory derived from fragments; originals stay untouched."""

    target: str
    title: str
    body: str
    fragments: tuple[FragmentEvent, ...]
    owner_entity_id: str | None
    domain: str | None
    visibility: str
    partition: str
    verification: str
    confidence: float | None
    generated_at: str
    event_start: str | None = None
    event_end: str | None = None
    conflict_group: str | None = None
    supersedes: tuple[str, ...] = ()

    @property
    def source_pointers(self) -> tuple[SourcePointer, ...]:
        return tuple(
            SourcePointer(
                source_table=fragment.source_table,
                source_id=fragment.source_id,
                recorded_at=fragment.recorded_at,
                label=fragment.title,
            )
            for fragment in self.fragments
        )

    @property
    def source_document_ids(self) -> tuple[str, ...]:
        """The source_document_id chain preserved for back-tracing."""
        return tuple(pointer.source_id for pointer in self.source_pointers)

    @property
    def fingerprint(self) -> str:
        """Deterministic idempotency fingerprint for (target, fragment set)."""
        material = "|".join(sorted(self.source_document_ids))
        digest = hashlib.sha1(f"{self.target}|{material}".encode("utf-8")).hexdigest()
        return f"consol-{digest[:16]}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "target": self.target,
            "title": self.title,
            "body": self.body,
            "generated_at": self.generated_at,
            "owner_entity_id": self.owner_entity_id,
            "domain": self.domain,
            "visibility": self.visibility,
            "partition": self.partition,
            "verification": self.verification,
            "confidence": self.confidence,
            "event_start": self.event_start,
            "event_end": self.event_end,
            "conflict_group": self.conflict_group,
            "supersedes": list(self.supersedes),
            "source_pointers": [pointer.to_dict() for pointer in self.source_pointers],
            "source_document_ids": list(self.source_document_ids),
        }


@dataclass(frozen=True)
class ConsolidationPlan:
    groups: dict[str, list[FragmentEvent]]
    singletons: tuple[FragmentEvent, ...]


@dataclass(frozen=True)
class TraceChainResult:
    """Result of tracing a summary back to its original records."""

    summary_target: str
    originals: list[dict[str, Any]]
    missing: list[SourcePointer]
    broken_links: bool

    @property
    def complete(self) -> bool:
        return not self.missing


def _as_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _as_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value)
    return text if text.strip() else None


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).isoformat()
    return str(value)


def normalize_fragment(row: Mapping[str, Any], *, source_table: str) -> FragmentEvent:
    """Normalize a ``memory_items`` or ``timeline_events`` row into a fragment.

    Accepts asyncpg records (via ``keys()``/``__getitem__``) or plain dicts.
    Unknown/missing columns degrade to None rather than raising, because the
    patrol must never crash on schema drift.
    """

    def get(column: str, default: Any = None) -> Any:
        try:
            value = row[column]
        except (KeyError, IndexError, TypeError):
            return default
        return default if value is None else value

    if source_table not in TRACEABLE_SOURCE_TABLES:
        raise ValueError(f"unsupported fragment source table: {source_table}")

    body = get("content") or get("narrative") or get("body") or ""
    title = get("title") or ""
    return FragmentEvent(
        source_table=source_table,
        source_id=str(get("id")),
        owner_entity_id=_as_str(get("owner_entity_id")),
        domain=_as_str(get("domain")),
        title=str(title),
        body=str(body),
        recorded_at=_iso(get("recorded_at")),
        confidence=_as_float(get("confidence")),
        verification=str(get("verification") or "UNCONFIRMED"),
        visibility=str(get("visibility") or "PRIVATE"),
        partition=str(get("partition") or "GROWTH"),
        source_type=_as_str(get("source_type")),
        source_ref=_as_str(get("source_ref")),
        target_hint=_as_str(get("target_hint")) or _as_str(get("memory_type")),
    )


_TARGET_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("DECISION_LOG", ("decision", "决策", "决定")),
    ("TIMELINE", ("timeline", "event", "时间线", "事件")),
    ("PROJECT_STATE_SNAPSHOT", ("project", "company", "项目", "milestone")),
    ("EXPERIENCE_MANUAL", ("experience", "troubleshoot", "incident", "经验", "故障", "教训")),
    ("TOPIC_DOCUMENT", ("topic", "knowledge", "reference", "主题", "知识", "文档")),
)


def target_hint_for(fragment: FragmentEvent) -> str:
    """Pick a consolidation target for one fragment from hints and keywords."""
    if fragment.target_hint and fragment.target_hint in CONSOLIDATION_TARGETS:
        return fragment.target_hint
    if fragment.source_table == "timeline_events":
        return "TIMELINE"
    haystack = f"{fragment.target_hint or ''} {fragment.title} {fragment.domain or ''}".lower()
    for target, keywords in _TARGET_KEYWORDS:
        if any(keyword in haystack for keyword in keywords):
            return target
    return "USER_LONG_TERM_MEMORY"


def plan_consolidation(
    fragments: Iterable[FragmentEvent],
    *,
    min_fragments: int = 2,
) -> ConsolidationPlan:
    """Group fragments into consolidation targets; singletons stay raw.

    Groups smaller than ``min_fragments`` are *not* summarized: a one-off
    fragment should remain an episodic record until corroborated (§2.2:
    low-confidence content goes to the pending-confirmation area, it is not
    promoted into long-term memory by aggregation alone).
    """
    buckets: dict[str, list[FragmentEvent]] = {target: [] for target in CONSOLIDATION_TARGETS}
    for fragment in fragments:
        buckets[target_hint_for(fragment)].append(fragment)

    groups: dict[str, list[FragmentEvent]] = {}
    singletons: list[FragmentEvent] = []
    for target, members in buckets.items():
        if len(members) >= max(1, min_fragments):
            groups[target] = sorted(members, key=lambda f: (f.recorded_at or "", f.source_id))
        else:
            singletons.extend(members)
    return ConsolidationPlan(groups=groups, singletons=tuple(singletons))


_FRAGMENT_BODY_LIMIT = 500


def build_summary(
    target: str,
    fragments: Sequence[FragmentEvent],
    *,
    generated_at: datetime | None = None,
) -> ConsolidatedSummary:
    """Build one consolidated summary while preserving every source pointer.

    Invariants (§2.3/§6):

    - ``source_pointers``/``source_document_ids`` reference *all* contributing
      fragments in recorded order; the summary is a derived view, so callers
      must never delete or overwrite the fragments it points at.
    - Verification never rises above the weakest fragment; confidence is the
      minimum across fragments (None fragments make the summary confidence
      unknown/None, which retrieval must treat as lowest trust).
    - The body is deterministic (no model call in this layer); enrichment by
      a model belongs to the scheduler-driven job, and even then the pointers
      are copied verbatim.
    """
    if target not in CONSOLIDATION_TARGETS:
        raise ValueError(f"unknown consolidation target: {target}")
    if not fragments:
        raise ValueError("cannot build a summary from zero fragments")

    generated = generated_at or datetime.now(timezone.utc)
    ordered = sorted(fragments, key=lambda f: (f.recorded_at or "", f.source_id))
    pointers = [
        SourcePointer(
            source_table=f.source_table,
            source_id=f.source_id,
            recorded_at=f.recorded_at,
            label=f.title,
        )
        for f in ordered
    ]

    lines = [
        f"[consolidation target={target} fragments={len(ordered)} "
        f"generated_at={_iso(generated)}]"
    ]
    for pointer, fragment in zip(pointers, ordered):
        stamp = pointer.recorded_at or "unknown-time"
        body = fragment.body if len(fragment.body) <= _FRAGMENT_BODY_LIMIT else (
            fragment.body[:_FRAGMENT_BODY_LIMIT] + "…"
        )
        lines.append(
            f"- ({stamp}) [{pointer.source_table}:{pointer.source_id}] "
            f"{fragment.title}: {body}"
        )

    confidences = [f.confidence for f in ordered]
    confidence = (
        None if any(c is None for c in confidences) else min(confidences)  # type: ignore[arg-type]
    )
    stamps = sorted(f.recorded_at for f in ordered if f.recorded_at)
    owner = next((f.owner_entity_id for f in ordered if f.owner_entity_id), None)
    domains = sorted({f.domain for f in ordered if f.domain})

    return ConsolidatedSummary(
        target=target,
        title=f"{target} 摘要（{len(ordered)} 条来源）",
        body="\n".join(lines),
        fragments=tuple(ordered),
        owner_entity_id=owner,
        domain=domains[0] if len(domains) == 1 else (",".join(domains) if domains else None),
        visibility=max((f.visibility for f in ordered), key=lambda v: _VISIBILITY_ORDER.get(v, 0)),
        partition=ordered[0].partition,
        verification=lowest_verification(f.verification for f in ordered),
        confidence=confidence,
        generated_at=_iso(generated),
        event_start=stamps[0] if stamps else None,
        event_end=stamps[-1] if stamps else None,
    )


_VISIBILITY_ORDER = {"PRIVATE": 0, "RELATIONSHIP": 1, "GROUP": 2, "PUBLIC": 3}


def trace_source_chain(
    summary: ConsolidatedSummary,
    resolver: Callable[[SourcePointer], Mapping[str, Any] | None] | None = None,
) -> TraceChainResult:
    """Trace a summary back to its original records (§2.3 back-tracing).

    ``resolver`` maps a pointer to the original row (or None when the original
    is gone). Without a resolver the pointers themselves are returned, which
    is still enough to prove the chain is intact. Missing originals set
    ``broken_links`` so maintenance can raise a finding — originals are
    append-only evidence and their absence is an incident, not a nuisance.
    """
    originals: list[dict[str, Any]] = []
    missing: list[SourcePointer] = []
    for pointer in summary.source_pointers:
        if resolver is None:
            originals.append(pointer.to_dict())
            continue
        row = resolver(pointer)
        if row is None:
            missing.append(pointer)
        else:
            originals.append(dict(row))
    return TraceChainResult(
        summary_target=summary.target,
        originals=originals,
        missing=missing,
        broken_links=bool(missing),
    )


# ---------------------------------------------------------------------------
# §4 memory layering (L0-L5)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MemoryLayer:
    level: str
    name: str
    purpose: str
    tables: tuple[str, ...]
    scope: str
    owner: str
    acl: str
    provenance: str
    notes: str = ""


MEMORY_LAYERS: tuple[MemoryLayer, ...] = (
    MemoryLayer(
        level="L0",
        name="Working Memory",
        purpose="当前会话/当前任务的临时上下文",
        tables=(),
        scope="session/request",
        owner="调用方会话主体（principal）",
        acl="不持久化、不跨请求可见",
        provenance="无；临时上下文不得作为回答依据，必须可回溯到 L1 及以上",
        notes="仓库中无持久表；如需留存必须先提升为 L1 事件并绑定来源。",
    ),
    MemoryLayer(
        level="L1",
        name="Episodic Memory",
        purpose="原始事件、对话轮次、任务过程（规格中的 memory_events）",
        tables=(
            "memory_events",
            "memory_items",
            "timeline_events",
            "timeline_event_participants",
        ),
        scope="owner_entity_id",
        owner="owner_entity_id（实体）",
        acl="visibility 列（PRIVATE/RELATIONSHIP/GROUP/PUBLIC）",
        provenance="source_type + source_ref + recorded_at；原始行只增不改不删（§6）",
        notes=(
            "memory_events（054 迁移）是持久事件队列/摄入侧；规范化情景记录在 "
            "memory_items/timeline_events；巩固摘要也存于 memory_items，"
            "以 source_type='CONSOLIDATION' 区分。"
        ),
    ),
    MemoryLayer(
        level="L2",
        name="Semantic Memory",
        purpose="稳定事实、偏好、概念、实体关系",
        tables=("facts", "entities", "relationships", "personality_traits"),
        scope="domain + partition（FOUNDATION/GROWTH）",
        owner="subject_id（事实主体实体）",
        acl="visibility + mutability（IMMUTABLE/ADMIN_ONLY/APPEND_ONLY/MUTABLE）",
        provenance=(
            "source_type/source_ref；valid_from/valid_to（valid time）与 "
            "recorded_at（recorded time）分离；revision + supersedes_id"
        ),
    ),
    MemoryLayer(
        level="L3",
        name="Project Memory",
        purpose="项目状态、决策、架构、缺陷、路线图",
        tables=("company_records", "company_units"),
        scope="owner_entity_id / unit_id + domain",
        owner="项目/公司属主实体（owner_entity_id）",
        acl="visibility + verification + mutability（company_records 默认 APPEND_ONLY）",
        provenance=(
            "source_type/source_ref + recorded_on/created_at；"
            "决策日志巩固产物见 L1 摘要（DECISION_LOG/PROJECT_STATE_SNAPSHOT）"
        ),
        notes="项目状态快照与决策日志由 consolidate() 派生，原始记录仍在本层。",
    ),
    MemoryLayer(
        level="L4",
        name="Reference Memory",
        purpose="官方文档、规范、手册、领域资料",
        tables=(
            "knowledge_documents",
            "knowledge_document_chunks",
            "knowledge_source_registry",
            "knowledge_source_routes",
            "knowledge_claims",
            "knowledge_concepts",
            "knowledge_interpretations",
            "knowledge_local_terms",
            "knowledge_chunk_embeddings",
            "retrieval_documents",
        ),
        scope="domain（+ jurisdiction/edition）",
        owner="knowledge_source_registry 注册来源 / imported_by",
        acl="visibility + partition",
        provenance="content_sha256 + source_ref + 来源注册表；chunks/embeddings 只增不改（append-only 触发器）",
    ),
    MemoryLayer(
        level="L5",
        name="Self Memory",
        purpose="Amo 自身能力、工具、限制、版本和运行知识",
        tables=(),
        scope="system",
        owner="SYSTEM principal",
        acl="内部可见",
        provenance="版本/发布记录（缺口：仓库尚无专用表）",
        notes="缺口：async_jobs/audit_events/outbox_events 是运行观测而非自我知识；需要独立 L5 表与写入门禁。",
    ),
)

_OPERATIONAL_TABLES = frozenset(
    {
        "api_credentials", "async_job_attempts", "async_jobs", "audit_events",
        "knowledge_partition_usage", "knowledge_storage_events", "outbox_events",
        "principals", "record_verification_events", "schedule_executions",
        "schedules", "schema_migrations",
    }
)


def layer_for_table(table_name: str) -> MemoryLayer | None:
    """Map a physical table to its memory layer; None for operational tables."""
    for layer in MEMORY_LAYERS:
        if table_name in layer.tables:
            return layer
    return None


def describe_layers() -> list[dict[str, Any]]:
    """Serializable L0-L5 mapping, each entry carrying scope/owner/acl/provenance."""
    return [
        {
            "level": layer.level,
            "name": layer.name,
            "purpose": layer.purpose,
            "tables": list(layer.tables),
            "scope": layer.scope,
            "owner": layer.owner,
            "acl": layer.acl,
            "provenance": layer.provenance,
            "notes": layer.notes,
        }
        for layer in MEMORY_LAYERS
    ]


# ---------------------------------------------------------------------------
# §2.4 maintenance: findings, checks, report
# ---------------------------------------------------------------------------

FINDING_CATEGORIES: tuple[str, ...] = (
    "DUPLICATE_DOCUMENT",
    "NEAR_DUPLICATE",
    "FACT_CONFLICT",
    "VERSION_STALE",
    "BROKEN_LINK",
    "UNSOURCED_ASSERTION",
    "LOW_CONFIDENCE",
    "UNINDEXED",
    "INDEX_LAG",
    "EMBEDDING_FAILURE",
    "STALE_PROJECT",
    "STORAGE",
    "QUEUE",
    "TASK_FAILURE",
    "BACKUP",
)

SEVERITIES: tuple[str, ...] = ("INFO", "WARN", "CRITICAL")

# Actions that must never be auto-executed by the maintenance worker (§2.4).
HUMAN_APPROVAL_ACTIONS: tuple[str, ...] = (
    "DELETE",
    "OVERWRITE",
    "SENSITIVE_EXPANSION",
    "EXTERNAL_FETCH_PERMISSION_CHANGE",
)

# Categories whose remediation commonly involves one of the above actions.
_APPROVAL_BOUNDARY: dict[str, str] = {
    "DUPLICATE_DOCUMENT": "合并/删除重复文档属于 OVERWRITE/DELETE，需人工批准",
    "NEAR_DUPLICATE": "合并近重复段落涉及覆盖原文，需人工批准",
    "FACT_CONFLICT": "用新事实覆盖旧事实属于 OVERWRITE，需人工批准；并存标注可自动",
    "VERSION_STALE": "直接删除过期事实需 DELETE 批准；仅标注 valid_until/新 revision 可自动",
    "BROKEN_LINK": "清理失效引用需 DELETE 批准；重新抓取需 EXTERNAL_FETCH 批准",
    "UNSOURCED_ASSERTION": "删除无来源断言需 DELETE 批准；隔离到待确认区可自动",
    "LOW_CONFIDENCE": "删除低置信内容需 DELETE 批准；降级/送人工确认可自动",
    "STALE_PROJECT": "自动归档/关闭项目涉及状态覆盖，需人工批准；仅提醒可自动",
    "STORAGE": "清理存储需 DELETE 批准；扩容/告警可自动",
}


@dataclass(frozen=True)
class MaintenanceFinding:
    category: str
    severity: str
    subject_table: str
    subject_id: str | None
    detail: str
    recommendation: str
    requires_human_approval: bool = False
    approval_reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "category": self.category,
            "severity": self.severity,
            "subject_table": self.subject_table,
            "subject_id": self.subject_id,
            "detail": self.detail,
            "recommendation": self.recommendation,
            "requires_human_approval": self.requires_human_approval,
            "approval_reason": self.approval_reason,
        }


@dataclass(frozen=True)
class MaintenanceReport:
    generated_at: str
    findings: tuple[MaintenanceFinding, ...]
    checks_run: tuple[str, ...] = ()
    persistence_error: str | None = None

    def by_category(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for finding in self.findings:
            counts[finding.category] = counts.get(finding.category, 0) + 1
        return counts

    def counts_by_severity(self) -> dict[str, int]:
        counts: dict[str, int] = {severity: 0 for severity in SEVERITIES}
        for finding in self.findings:
            counts[finding.severity] = counts.get(finding.severity, 0) + 1
        return counts

    @property
    def requires_human_approval(self) -> bool:
        return any(finding.requires_human_approval for finding in self.findings)

    def to_dict(self) -> dict[str, Any]:
        return {
            "generated_at": self.generated_at,
            "checks_run": list(self.checks_run),
            "counts_by_category": self.by_category(),
            "counts_by_severity": self.counts_by_severity(),
            "requires_human_approval": self.requires_human_approval,
            "persistence_error": self.persistence_error,
            "findings": [finding.to_dict() for finding in self.findings],
        }


def finding_requires_human_approval(category: str, action: str | None = None) -> bool:
    """True when the remediation action crosses the §2.4 approval boundary.

    An explicit action is judged by itself (an annotation-only remediation of
    a conflict group stays automatic); without an action, the category's
    default remediation decides.
    """
    if action is not None:
        return action.upper() in HUMAN_APPROVAL_ACTIONS
    return category in _APPROVAL_BOUNDARY


def _finding(
    category: str,
    severity: str,
    subject_table: str,
    subject_id: str | None,
    detail: str,
    recommendation: str,
) -> MaintenanceFinding:
    if category not in FINDING_CATEGORIES:
        raise ValueError(f"unknown maintenance finding category: {category}")
    if severity not in SEVERITIES:
        raise ValueError(f"unknown severity: {severity}")
    return MaintenanceFinding(
        category=category,
        severity=severity,
        subject_table=subject_table,
        subject_id=subject_id,
        detail=detail,
        recommendation=recommendation,
        requires_human_approval=category in _APPROVAL_BOUNDARY,
        approval_reason=_APPROVAL_BOUNDARY.get(category),
    )


_TOKEN_RE = re.compile(r"[0-9a-z]+|[\u4e00-\u9fff]", re.IGNORECASE)


def _token_set(text: str) -> frozenset[str]:
    return frozenset(_TOKEN_RE.findall(text.lower()))


def _jaccard(a: frozenset[str], b: frozenset[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def check_duplicate_documents(documents: Iterable[Mapping[str, Any]]) -> list[MaintenanceFinding]:
    """Exact duplicates by content hash (grouped by hash, any domain)."""
    buckets: dict[str, list[str]] = {}
    for doc in documents:
        digest = _as_str(doc.get("content_hash")) or _as_str(doc.get("content_sha256"))
        if not digest:
            continue
        doc_id = str(doc.get("id"))
        buckets.setdefault(digest, []).append(doc_id)
    findings: list[MaintenanceFinding] = []
    for digest, ids in sorted(buckets.items()):
        if len(ids) < 2:
            continue
        findings.append(
            _finding(
                "DUPLICATE_DOCUMENT",
                "WARN",
                "knowledge_documents",
                ids[0],
                f"内容哈希 {digest[:12]}… 重复 {len(ids)} 份: {', '.join(ids)}",
                "保留最早一份，其余标记重复并合并引用；合并/删除需人工批准",
            )
        )
    return findings


def check_near_duplicate_documents(
    documents: Iterable[Mapping[str, Any]],
    *,
    threshold: float = 0.8,
) -> list[MaintenanceFinding]:
    """Near-duplicate detection by token-set Jaccard similarity.

    Production scale should push this into SQL (pg_trgm); the pure form keeps
    the similarity semantics unit-testable and bounded by the caller's sample.
    """
    prepared = [
        (
            str(doc.get("id")),
            _token_set(str(doc.get("title") or "") + " " + str(doc.get("body") or "")),
        )
        for doc in documents
    ]
    prepared = [(doc_id, tokens) for doc_id, tokens in prepared if tokens]
    findings: list[MaintenanceFinding] = []
    for i, (id_a, tokens_a) in enumerate(prepared):
        for id_b, tokens_b in prepared[i + 1:]:
            score = _jaccard(tokens_a, tokens_b)
            if score >= threshold:
                findings.append(
                    _finding(
                        "NEAR_DUPLICATE",
                        "INFO",
                        "knowledge_documents",
                        id_a,
                        f"文档 {id_a} 与 {id_b} 相似度 {score:.2f} ≥ {threshold:.2f}",
                        "人工比对后决定合并方向；自动覆盖原文需人工批准",
                    )
                )
    return findings


def check_version_staleness(
    facts: Iterable[Mapping[str, Any]],
    *,
    now: datetime | None = None,
) -> list[MaintenanceFinding]:
    """Facts whose valid_until has passed: annotate, never delete."""
    moment = (now or datetime.now(timezone.utc))
    findings: list[MaintenanceFinding] = []
    for fact in facts:
        valid_until = (
            fact.get("valid_to") if fact.get("valid_to") is not None else fact.get("valid_until")
        )
        if valid_until is None:
            continue
        if not isinstance(valid_until, datetime):
            try:
                valid_until = datetime.fromisoformat(str(valid_until).replace("Z", "+00:00"))
            except ValueError:
                continue
        if valid_until.tzinfo is None:
            valid_until = valid_until.replace(tzinfo=timezone.utc)
        if valid_until < moment:
            findings.append(
                _finding(
                    "VERSION_STALE",
                    "INFO",
                    "facts",
                    str(fact.get("id")),
                    f"事实 valid_until={valid_until.isoformat()} 已过期",
                    "检索层按 valid_until 过滤；如被取代则新建 revision 并设 supersedes_id，不删除原行",
                )
            )
    return findings


def check_broken_links(
    pointers: Iterable[Mapping[str, Any] | SourcePointer],
    *,
    existing_ids: frozenset[str] | set[str],
) -> list[MaintenanceFinding]:
    """Source pointers whose original record no longer exists (§6 incident)."""
    existing = {str(item) for item in existing_ids}
    findings: list[MaintenanceFinding] = []
    for pointer in pointers:
        if isinstance(pointer, SourcePointer):
            source_id, table = pointer.source_id, pointer.source_table
        else:
            source_id = str(pointer.get("source_id") or "")
            table = str(pointer.get("source_table") or "unknown")
        if source_id and source_id not in existing:
            findings.append(
                _finding(
                    "BROKEN_LINK",
                    "CRITICAL",
                    table,
                    source_id,
                    f"来源指针指向不存在的原始记录（{table}:{source_id}）",
                    "原始证据不得由 Agent 删除；核查是否被违规清除并恢复，重建指针需人工批准",
                )
            )
    return findings


def check_unsourced_assertions(records: Iterable[Mapping[str, Any]]) -> list[MaintenanceFinding]:
    """Assertions without any source binding (violates §5 provenance)."""
    findings: list[MaintenanceFinding] = []
    for record in records:
        source_ref = _as_str(record.get("source_ref"))
        source_type = _as_str(record.get("source_type"))
        if source_ref or (source_type and source_type not in {"UNKNOWN", "NONE"}):
            continue
        table = str(record.get("__table__") or "facts")
        findings.append(
            _finding(
                "UNSOURCED_ASSERTION",
                "WARN",
                table,
                _as_str(record.get("id")),
                f"记录 {record.get('id')} 缺少来源绑定（source_ref/source_type）",
                "移入待确认区并请求补来源；删除需人工批准",
            )
        )
    return findings


def check_low_confidence(
    records: Iterable[Mapping[str, Any]],
    *,
    threshold: float = 0.5,
) -> list[MaintenanceFinding]:
    findings: list[MaintenanceFinding] = []
    for record in records:
        confidence = _as_float(record.get("confidence"))
        if confidence is None or confidence >= threshold:
            continue
        table = str(record.get("__table__") or "facts")
        findings.append(
            _finding(
                "LOW_CONFIDENCE",
                "INFO",
                table,
                _as_str(record.get("id")),
                f"记录 {record.get('id')} 置信度 {confidence:.2f} < {threshold:.2f}",
                "送入人工确认队列；确认前不得覆盖已确认事实，删除需人工批准",
            )
        )
    return findings


def check_index_lag(
    documents: Iterable[Mapping[str, Any]],
    *,
    now: datetime | None = None,
    max_lag_seconds: float = 120.0,
) -> list[MaintenanceFinding]:
    """Unindexed docs and stale indexes (freshness P95 ≤ 2 min, §7)."""
    moment = now or datetime.now(timezone.utc)
    findings: list[MaintenanceFinding] = []
    for doc in documents:
        doc_id = str(doc.get("id"))
        indexed_at = doc.get("indexed_at") or doc.get("updated_at")
        if indexed_at is None:
            findings.append(
                _finding(
                    "UNINDEXED",
                    "WARN",
                    str(doc.get("__table__") or "knowledge_documents"),
                    doc_id,
                    f"文档 {doc_id} 未索引（无 indexed_at/未建 chunk）",
                    "触发索引任务；重建索引不删除原文",
                )
            )
            continue
        if not isinstance(indexed_at, datetime):
            try:
                indexed_at = datetime.fromisoformat(str(indexed_at).replace("Z", "+00:00"))
            except ValueError:
                continue
        if indexed_at.tzinfo is None:
            indexed_at = indexed_at.replace(tzinfo=timezone.utc)
        lag = (moment - indexed_at).total_seconds()
        if lag > max_lag_seconds:
            findings.append(
                _finding(
                    "INDEX_LAG",
                    "WARN",
                    str(doc.get("__table__") or "knowledge_documents"),
                    doc_id,
                    f"文档 {doc_id} 索引落后 {lag:.0f}s（阈值 {max_lag_seconds:.0f}s）",
                    "优先重建该文档索引；检查 embedding 队列是否积压",
                )
            )
    return findings


def check_memory_embedding_health(
    records: Iterable[Mapping[str, Any]],
    *,
    now: datetime | None = None,
    pending_after_seconds: float = 3600.0,
    processing_after_seconds: float = 600.0,
    max_index_lag_seconds: float = 120.0,
) -> list[MaintenanceFinding]:
    """Inspect embedding lifecycle for canonical memory and retrieval projections.

    PENDING is informational only after one hour (FTS remains available);
    PROCESSING older than ten minutes, FAILED, or a completed-but-unindexed
    record is actionable. A completed vector is stale only when it trails the
    source row's updated_at, not merely because the source itself is old.
    """
    moment = now or datetime.now(timezone.utc)
    findings: list[MaintenanceFinding] = []
    for record in records:
        status = str(record.get("embedding_status") or "").upper()
        table = str(record.get("__table__") or "memory_items")
        record_id = _as_str(record.get("id"))
        updated_at = record.get("updated_at")
        indexed_at = record.get("indexed_at")

        def _aware(value: Any) -> datetime | None:
            if value is None:
                return None
            if not isinstance(value, datetime):
                try:
                    value = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
                except (TypeError, ValueError):
                    return None
            return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value

        updated = _aware(updated_at)
        indexed = _aware(indexed_at)
        age = (moment - updated).total_seconds() if updated else 0.0

        if status == "FAILED":
            findings.append(_finding(
                "EMBEDDING_FAILURE", "WARN", table, record_id,
                f"{table} 记录 {record_id} 的 embedding 失败",
                "按指数退避重试；连续失败进入死信并告警，不静默丢弃",
            ))
        elif status == "COMPLETED" and indexed is None:
            findings.append(_finding(
                "UNINDEXED", "WARN", table, record_id,
                f"{table} 记录 {record_id} 标记为 COMPLETED，但 indexed_at 为空",
                "修复索引回写并重新核对向量覆盖；FTS 召回仍可用",
            ))
        elif status == "COMPLETED" and updated and indexed and (updated - indexed).total_seconds() > max_index_lag_seconds:
            lag = (updated - indexed).total_seconds()
            findings.append(_finding(
                "INDEX_LAG", "WARN", table, record_id,
                f"{table} 记录 {record_id} 的向量索引落后源记录 {lag:.0f}s",
                "仅重建该记录的向量索引；保留原始记忆与来源链",
            ))
        elif status == "PROCESSING" and age > processing_after_seconds:
            findings.append(_finding(
                "INDEX_LAG", "WARN", table, record_id,
                f"{table} 记录 {record_id} embedding 已处理 {age:.0f}s 仍未完成",
                "检查 worker 心跳与任务租约；超时任务进入可重试队列",
            ))
        elif status == "PENDING" and age > pending_after_seconds:
            findings.append(_finding(
                "INDEX_LAG", "INFO", table, record_id,
                f"{table} 记录 {record_id} embedding 等待 {age:.0f}s（FTS 仍可用）",
                "检查可选向量索引队列；不阻断全文检索",
            ))
    return findings


def check_embedding_failures(records: Iterable[Mapping[str, Any]]) -> list[MaintenanceFinding]:
    """Rows whose embedding_status is FAILED (requires the column to exist)."""
    findings: list[MaintenanceFinding] = []
    for record in records:
        status = str(record.get("embedding_status") or "").upper()
        if status != "FAILED":
            continue
        findings.append(
            _finding(
                "EMBEDDING_FAILURE",
                "WARN",
                str(record.get("__table__") or "knowledge_chunk_embeddings"),
                _as_str(record.get("id")),
                f"embedding 失败: {record.get('last_error') or '未提供错误信息'}",
                "按指数退避重试；连续失败进入死信并告警，不静默丢弃",
            )
        )
    return findings


def check_stale_projects(
    projects: Iterable[Mapping[str, Any]],
    *,
    now: datetime | None = None,
    stale_days: float = 30.0,
) -> list[MaintenanceFinding]:
    """Important projects without recent activity (company_records/unit)."""
    moment = now or datetime.now(timezone.utc)
    cutoff = moment - timedelta(days=stale_days)
    findings: list[MaintenanceFinding] = []
    for project in projects:
        last = (
            project.get("last_activity_at")
            or project.get("updated_at")
            or project.get("recorded_on")
        )
        if last is None:
            continue
        if not isinstance(last, datetime):
            try:
                last = datetime.fromisoformat(str(last).replace("Z", "+00:00"))
            except ValueError:
                continue
        if last.tzinfo is None:
            last = last.replace(tzinfo=timezone.utc)
        if last < cutoff and str(project.get("status") or "ACTIVE").upper() == "ACTIVE":
            findings.append(
                _finding(
                    "STALE_PROJECT",
                    "WARN",
                    str(project.get("__table__") or "company_units"),
                    _as_str(project.get("id")),
                    f"项目/单元 {project.get('id')} 已 {stale_days:.0f} 天无更新"
                    f"（最后活动 {last.date().isoformat()}）",
                    "安排状态回顾并提醒负责人；自动归档/关闭需人工批准",
                )
            )
    return findings


def check_system_health(health: Mapping[str, Any]) -> list[MaintenanceFinding]:
    """Storage/queue/task-failure/backup patrol from an aggregated health dict.

    Expected keys (all optional; missing keys are skipped, backup=None yields
    an explicit INFO gap finding because backup state has no in-repo source):

    - ``storage``: iterable of {partition, used_bytes, limit_bytes}
    - ``queue``: {queued: int, stuck_queued: int}
    - ``jobs``: {failed_24h: int, dead_letter_24h: int}
    - ``backup``: {ok: bool, last_backup_at: str|None} or None
    """
    findings: list[MaintenanceFinding] = []

    for entry in health.get("storage") or ():
        limit = float(entry.get("limit_bytes") or 0)
        used = float(entry.get("used_bytes") or 0)
        if limit <= 0:
            continue
        ratio = used / limit
        partition = entry.get("partition", "?")
        if ratio >= 0.95:
            findings.append(
                _finding("STORAGE", "CRITICAL", "knowledge_partition_usage", str(partition),
                          f"分区 {partition} 存储使用率 {ratio:.0%} ≥ 95%",
                          "立即扩容或归档；清理数据需人工批准")
            )
        elif ratio >= 0.85:
            findings.append(
                _finding("STORAGE", "WARN", "knowledge_partition_usage", str(partition),
                          f"分区 {partition} 存储使用率 {ratio:.0%} ≥ 85%",
                          "规划扩容；清理数据需人工批准")
            )

    queue = health.get("queue") or {}
    stuck = int(queue.get("stuck_queued") or 0)
    queued = int(queue.get("queued") or 0)
    if stuck > 0:
        findings.append(
            _finding("QUEUE", "WARN", "async_jobs", None,
                      f"{stuck} 个任务超过 available_at 仍未执行（队列总数 {queued}）",
                      "检查 worker 心跳与调度器；必要时重放，不自动删除任务")
        )

    jobs = health.get("jobs") or {}
    dead = int(jobs.get("dead_letter_24h") or 0)
    failed = int(jobs.get("failed_24h") or 0)
    if dead > 0:
        findings.append(
            _finding("TASK_FAILURE", "CRITICAL", "async_jobs", None,
                      f"24h 内 {dead} 个任务进入死信队列",
                      "人工分析死信payload后重放；丢弃死信需人工批准")
        )
    elif failed > 0:
        findings.append(
            _finding("TASK_FAILURE", "WARN", "async_jobs", None,
                      f"24h 内 {failed} 个任务失败",
                      "查看 last_error；确认指数退避是否耗尽")
        )

    backup = health.get("backup")
    if backup is None:
        findings.append(
            _finding("BACKUP", "INFO", "system", None,
                      "仓库内无备份状态数据源，无法巡检备份",
                      "接入外部备份监控（缺口 G3）；恢复演练需人工组织")
        )
    elif not backup.get("ok", False):
        findings.append(
            _finding("BACKUP", "CRITICAL", "system", None,
                      f"备份异常（最近备份: {backup.get('last_backup_at') or '无'}）",
                      "立即人工核查备份链路；在备份恢复前暂停破坏性维护动作")
        )
    return findings


def build_maintenance_report(
    findings: Sequence[MaintenanceFinding],
    *,
    generated_at: datetime | None = None,
    checks_run: Sequence[str] = (),
    persistence_error: str | None = None,
) -> MaintenanceReport:
    return MaintenanceReport(
        generated_at=_iso(generated_at or datetime.now(timezone.utc)) or "",
        findings=tuple(findings),
        checks_run=tuple(checks_run),
        persistence_error=persistence_error,
    )


# ---------------------------------------------------------------------------
# Conflict governance (§2.2/§2.4/§5): coexist, annotate, human confirmation
# ---------------------------------------------------------------------------

CONFLICT_STATUSES: tuple[str, ...] = (
    "OPEN", "UNDER_REVIEW", "RESOLVED", "ACCEPTED_AMBIGUITY", "DISMISSED",
)


@dataclass(frozen=True)
class ConflictGroup:
    """Conflicting facts that coexist; no member is silently overwritten."""

    group_id: str
    subject_id: str
    predicate: str
    domain: str | None
    member_ids: tuple[str, ...]
    status: str = "OPEN"
    coexist: bool = True
    resolution_hint: str = (
        "并存展示并标注 conflict_group；由人工确认后走 resolve_conflict，"
        "取代旧值必须新建 revision/supersedes_id，不覆盖原行"
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "group_id": self.group_id,
            "subject_id": self.subject_id,
            "predicate": self.predicate,
            "domain": self.domain,
            "member_ids": list(self.member_ids),
            "status": self.status,
            "coexist": self.coexist,
            "resolution_hint": self.resolution_hint,
        }


@dataclass(frozen=True)
class ExpiryAnnotation:
    fact_id: str
    expired: bool
    valid_until: str | None
    recommended_action: str


def conflict_group_id(subject_id: str, predicate: str, member_values: Sequence[str]) -> str:
    material = "|".join(sorted([subject_id, predicate, *member_values]))
    return "cg-" + hashlib.sha1(material.encode("utf-8")).hexdigest()[:12]


def _normalized_value(value: Any) -> str:
    if isinstance(value, (dict, list)):
        return json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)
    return str(value)


def group_conflicting_facts(facts: Iterable[Mapping[str, Any]]) -> list[ConflictGroup]:
    """Group facts that assert different objects for the same subject+predicate.

    Members of a group coexist (§2.4: conflicts are reported, not resolved
    silently). Redundant duplicates (same normalized value) are *not*
    conflicts; they belong to the duplicate checks.
    """
    buckets: dict[tuple[str, str, str | None], list[Mapping[str, Any]]] = {}
    for fact in facts:
        subject = str(fact.get("subject_id") or fact.get("subject") or "")
        predicate = str(fact.get("predicate") or "")
        if not subject or not predicate:
            continue
        domain = _as_str(fact.get("domain"))
        buckets.setdefault((subject, predicate, domain), []).append(fact)

    groups: list[ConflictGroup] = []
    for (subject, predicate, domain), members in sorted(buckets.items()):
        values: dict[str, list[str]] = {}
        for fact in members:
            key = _normalized_value(fact.get("object_value"))
            values.setdefault(key, []).append(str(fact.get("id")))
        if len(values) < 2:
            continue
        member_ids = tuple(fact_id for ids in values.values() for fact_id in sorted(ids))
        groups.append(
            ConflictGroup(
                group_id=conflict_group_id(subject, predicate, list(values.keys())),
                subject_id=subject,
                predicate=predicate,
                domain=domain,
                member_ids=member_ids,
            )
        )
    return groups


def annotate_expiry(fact: Mapping[str, Any], *, now: datetime | None = None) -> ExpiryAnnotation:
    """Pure expiry judgement: annotate, keep the row, never delete (§2.4)."""
    moment = now or datetime.now(timezone.utc)
    valid_until = (
        fact.get("valid_to") if fact.get("valid_to") is not None else fact.get("valid_until")
    )
    expired = False
    iso: str | None = None
    if valid_until is not None:
        if isinstance(valid_until, datetime):
            stamp = valid_until
        else:
            try:
                stamp = datetime.fromisoformat(str(valid_until).replace("Z", "+00:00"))
            except ValueError:
                stamp = None
        if stamp is not None:
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=timezone.utc)
            iso = stamp.isoformat()
            expired = stamp < moment
    return ExpiryAnnotation(
        fact_id=str(fact.get("id")),
        expired=expired,
        valid_until=iso,
        recommended_action=(
            "标注过期：检索按 valid_until 过滤；如被新事实取代，新建 revision 并写 supersedes_id，原行保留"
            if expired
            else "事实仍在有效期，无需处理"
        ),
    )


# ---------------------------------------------------------------------------
# Async DB layer (asyncpg connections; mirrors jobs.py / scheduler.py style)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ConsolidationRunResult:
    summaries_created: tuple[ConsolidatedSummary, ...]
    fragments_seen: int
    skipped_already_consolidated: int
    singleton_fragments: int
    errors: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "summaries_created": len(self.summaries_created),
            "fragments_seen": self.fragments_seen,
            "skipped_already_consolidated": self.skipped_already_consolidated,
            "singleton_fragments": self.singleton_fragments,
            "errors": list(self.errors),
            "targets": [summary.target for summary in self.summaries_created],
        }


@dataclass(frozen=True)
class SummaryTrace:
    summary_id: str
    target: str
    found: list[dict[str, Any]]
    missing: list[SourcePointer]

    @property
    def complete(self) -> bool:
        return not self.missing


def _json_default(value: Any) -> str:
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


async def _already_consolidated_keys(conn) -> set[frozenset[str]]:
    """Pointer-id sets already covered by existing consolidation summaries."""
    rows = await conn.fetch(
        """
        SELECT source_ref
        FROM memory_items
        WHERE source_type = $1 AND deleted_at IS NULL
        """,
        _SUMMARY_SOURCE_TYPE,
    )
    covered: set[frozenset[str]] = set()
    for row in rows:
        raw = row["source_ref"]
        try:
            data = json.loads(raw) if isinstance(raw, str) else (raw or {})
        except (TypeError, ValueError):
            continue
        pointers = data.get("source_pointers") or []
        ids = {str(p.get("source_id")) for p in pointers if isinstance(p, Mapping)}
        if ids:
            covered.add(frozenset(ids))
    return covered


async def consolidate(
    conn,
    *,
    owner_entity_id: str | None = None,
    min_fragments: int = 2,
    batch_size: int = 500,
    now: datetime | None = None,
) -> ConsolidationRunResult:
    """Consolidate fragmented episodic records into long-term memories (§2.3).

    Reads unconsolidated rows from ``memory_items``/``timeline_events``,
    groups them per consolidation target and inserts derived summaries into
    ``memory_items`` (``source_type='CONSOLIDATION'``, pointer chain as JSON
    in ``source_ref``). Originals are only read — this function issues no
    UPDATE/DELETE against them, satisfying "new summaries never delete the
    original events". Re-running is idempotent: a fragment set already covered
    by an existing summary is skipped via pointer-set comparison.
    """
    moment = now or datetime.now(timezone.utc)
    errors: list[str] = []

    fragment_query = """
        SELECT * FROM (
            SELECT 'memory_items' AS source_table, id, owner_entity_id, domain,
                   title, content AS body, recorded_at, confidence, verification,
                   visibility, partition, source_type, source_ref, memory_type
            FROM memory_items
            WHERE deleted_at IS NULL
              AND source_type <> $1
              AND verification NOT IN ('SUPERSEDED', 'REJECTED')
              AND ($2::uuid IS NULL OR owner_entity_id = $2::uuid)
            UNION ALL
            SELECT 'timeline_events' AS source_table, id, owner_entity_id, domain,
                   title, narrative AS body, recorded_at, confidence, verification,
                   visibility, partition, source_type, source_ref, NULL::text AS memory_type
            FROM timeline_events
            WHERE ($2::uuid IS NULL OR owner_entity_id = $2::uuid)
        ) fragments
        ORDER BY recorded_at ASC
        LIMIT $3
        """
    try:
        rows = await conn.fetch(fragment_query, _SUMMARY_SOURCE_TYPE, owner_entity_id, batch_size)
    except Exception as error:  # schema drift must not take down the scheduler
        errors.append(f"fragment query failed: {error}")
        return ConsolidationRunResult((), 0, 0, 0, tuple(errors))

    fragments: list[FragmentEvent] = []
    for row in rows:
        data = {key: row[key] for key in row.keys()}
        fragments.append(normalize_fragment(data, source_table=str(row["source_table"])))
    fragments_fetched = len(fragments)

    try:
        covered = await _already_consolidated_keys(conn)
    except Exception as error:
        covered = set()
        errors.append(f"consolidation marker query failed: {error}")

    # head-of-line blocking guard: fragments already covered by an existing
    # summary must not occupy the whole LIMIT window, or newer fragments
    # would be silently starved of consolidation forever.
    covered_ids = {source_id for group in covered for source_id in group}
    if covered_ids:
        fragments = [f for f in fragments if f.source_id not in covered_ids]

    plan = plan_consolidation(fragments, min_fragments=min_fragments)
    created: list[ConsolidatedSummary] = []
    skipped = 0

    insert_sql = """
        INSERT INTO memory_items (
            owner_entity_id, memory_type, domain, title, summary, content,
            event_precision, event_start, event_end, clarity, importance,
            emotional_context, partition, visibility, verification, confidence,
            source_type, source_ref, recorded_at
        ) VALUES (
            $1, $2, $3, $4, $5, $6,
            $7, $8::timestamptz, $9::timestamptz, 'UNKNOWN', 50,
            $10::jsonb, $11, $12, $13, $14,
            $15, $16, now()
        )
        """
    for target, members in plan.groups.items():
        pointer_keys = frozenset(f.source_id for f in members)
        if pointer_keys and pointer_keys in covered:
            skipped += 1
            continue
        try:
            summary = build_summary(target, members, generated_at=moment)
        except ValueError as error:
            errors.append(f"summary build failed for {target}: {error}")
            continue
        pointer_payload = {
            "source_type": _SUMMARY_SOURCE_TYPE,
            "target": target,
            "generated_at": summary.generated_at,
            "fingerprint": summary.fingerprint,
            "fragment_count": len(summary.fragments),
            "source_pointers": [pointer.to_dict() for pointer in summary.source_pointers],
        }
        emotional = {
            "consolidation": {
                "fingerprint": summary.fingerprint,
                "target": target,
                "generated_at": summary.generated_at,
            }
        }
        try:
            await conn.execute(
                insert_sql,
                _parse_uuid(summary.owner_entity_id),
                target,
                summary.domain,
                summary.title,
                summary.body[:300],
                summary.body,
                _SUMMARY_EVENT_PRECISION,
                _to_datetime(summary.event_start),
                _to_datetime(summary.event_end),
                json.dumps(emotional, ensure_ascii=False),
                summary.partition,
                summary.visibility,
                summary.verification,
                summary.confidence,
                _SUMMARY_SOURCE_TYPE,
                json.dumps(pointer_payload, ensure_ascii=False),
            )
        except Exception as error:
            errors.append(f"summary insert failed for {target}: {error}")
            continue
        created.append(summary)
        covered.add(pointer_keys)

    return ConsolidationRunResult(
        summaries_created=tuple(created),
        fragments_seen=fragments_fetched,
        skipped_already_consolidated=skipped,
        singleton_fragments=len(plan.singletons),
        errors=tuple(errors),
    )


def _parse_uuid(value: str | None):
    from uuid import UUID

    if value is None:
        return None
    try:
        return UUID(value)
    except (TypeError, ValueError):
        return None


def _to_datetime(value: str | datetime | None) -> datetime | None:
    """asyncpg timestamptz 参数要求 datetime 实例；ISO 字符串需先解析。"""
    if value is None or isinstance(value, datetime):
        return value
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


async def trace_summary(conn, summary_id: str) -> SummaryTrace | None:
    """Trace a consolidation summary back to its original records (§2.3).

    Returns None when the summary itself does not exist. ``missing`` lists
    pointers whose original row is gone — maintenance should treat those as
    BROKEN_LINK incidents because originals are append-only evidence.
    """
    row = await conn.fetchrow(
        """
        SELECT id, memory_type, source_ref
        FROM memory_items
        WHERE id = $1 AND source_type = $2 AND deleted_at IS NULL
        """,
        _parse_uuid(summary_id),
        _SUMMARY_SOURCE_TYPE,
    )
    if row is None:
        return None
    try:
        payload = json.loads(row["source_ref"]) if isinstance(row["source_ref"], str) else {}
    except (TypeError, ValueError):
        payload = {}
    pointers = [SourcePointer.from_dict(p) for p in payload.get("source_pointers") or []]

    found: list[dict[str, Any]] = []
    missing: list[SourcePointer] = []
    for pointer in pointers:
        if pointer.source_table not in TRACEABLE_SOURCE_TABLES:
            missing.append(pointer)
            continue
        # Table name is allow-listed above; interpolation is safe.
        original = await conn.fetchrow(
            # noqa: S608 — table name comes from TRACEABLE_SOURCE_TABLES allow-list
            f"SELECT id, title, recorded_at FROM {pointer.source_table} WHERE id = $1",
            _parse_uuid(pointer.source_id),
        )
        if original is None:
            missing.append(pointer)
        else:
            found.append({key: original[key] for key in original.keys()})
    return SummaryTrace(
        summary_id=str(row["id"]),
        target=str(row["memory_type"]),
        found=found,
        missing=missing,
    )


async def maintain(
    conn,
    *,
    now: datetime | None = None,
    sample_size: int = 5000,
    low_confidence_threshold: float = 0.5,
    stale_project_days: float = 30.0,
    persist: bool = True,
) -> MaintenanceReport:
    """Run the §2.4 patrol and produce a report plus recommendations.

    Every check is isolated: a crashing check becomes a TASK_FAILURE finding
    instead of aborting the report. The report is persisted to ``audit_events``
    (and approval-boundary findings additionally get an explicit
    ``MEMORY_MAINTENANCE_APPROVAL_REQUIRED`` audit row with outcome DENY so
    the "not auto-executed" boundary is auditable). No destructive
    recommendation is ever executed here.
    """
    moment = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    findings: list[MaintenanceFinding] = []
    checks_run: list[str] = []

    async def run(check_name: str, coro_factory) -> None:
        checks_run.append(check_name)
        try:
            findings.extend(await coro_factory())
        except Exception as error:
            findings.append(
                _finding(
                    "TASK_FAILURE",
                    "CRITICAL",
                    "memory_maintenance",
                    check_name,
                    f"巡检项 {check_name} 执行失败: {error}",
                    "修复巡检逻辑后重跑；失败不得静默吞掉",
                )
            )

    # 1. duplicate / near-duplicate documents.
    async def _duplicates():
        rows = await conn.fetch(
            """
            SELECT content_sha256, count(*) AS n, array_agg(id::text) AS ids
            FROM knowledge_documents
            GROUP BY content_sha256
            HAVING count(*) > 1
            LIMIT 50
            """
        )
        return [
            _finding(
                "DUPLICATE_DOCUMENT",
                "WARN",
                "knowledge_documents",
                str(ids[0]) if ids else None,
                f"内容哈希 {digest[:12]}… 重复 {count} 份",
                "保留最早一份，其余标记重复；合并/删除需人工批准",
            )
            for digest, count, ids in (
                (row["content_sha256"], row["n"], row["ids"] or []) for row in rows
            )
        ]

    async def _near_duplicates():
        rows = await conn.fetch(
            """
            SELECT a.id::text AS id_a, b.id::text AS id_b,
                   similarity(a.title, b.title) AS sim
            FROM knowledge_documents a
            JOIN knowledge_documents b
              ON a.id < b.id AND a.domain = b.domain
            WHERE similarity(a.title, b.title) > 0.45
            LIMIT 50
            """
        )
        return [
            _finding(
                "NEAR_DUPLICATE",
                "INFO",
                "knowledge_documents",
                row["id_a"],
                f"文档 {row['id_a']} 与 {row['id_b']} 标题相似度 {float(row['sim']):.2f}",
                "人工比对合并方向；覆盖原文需人工批准",
            )
            for row in rows
        ]

    # 2. fact conflicts (coexistence) and open-conflict backlog.
    async def _conflicts():
        rows = await conn.fetch(
            """
            SELECT id::text, subject_id::text, predicate, domain, object_value
            FROM facts
            WHERE deleted_at IS NULL
            ORDER BY subject_id, predicate
            LIMIT $1
            """,
            sample_size,
        )
        facts = [{key: row[key] for key in row.keys()} for row in rows]
        out: list[MaintenanceFinding] = []
        for group in group_conflicting_facts(facts):
            out.append(
                _finding(
                    "FACT_CONFLICT",
                    "WARN",
                    "facts",
                    group.group_id,
                    f"冲突组 {group.group_id}: 主体 {group.subject_id} 谓词 {group.predicate} "
                    f"存在 {len(group.member_ids)} 个互斥取值，成员 {', '.join(group.member_ids)}",
                    "并存展示并登记 knowledge_conflicts（OPEN）；由人工确认解决，取代须新建 revision",
                )
            )
        open_count = await conn.fetchval(
            "SELECT count(*) FROM knowledge_conflicts WHERE status IN ('OPEN', 'UNDER_REVIEW')"
        )
        if open_count:
            out.append(
                _finding(
                    "FACT_CONFLICT",
                    "INFO",
                    "knowledge_conflicts",
                    None,
                    f"存在 {open_count} 个未解决冲突",
                    "安排人工复核队列；不得由后台静默裁决",
                )
            )
        return out

    # 3. version staleness.
    async def _stale_versions():
        rows = await conn.fetch(
            """
            SELECT id::text, valid_to
            FROM facts
            WHERE deleted_at IS NULL AND valid_to IS NOT NULL AND valid_to < now()
            LIMIT $1
            """,
            sample_size,
        )
        return check_version_staleness(
            [{"id": row["id"], "valid_to": row["valid_to"]} for row in rows], now=moment
        )

    # 4. broken source links on consolidation summaries.
    async def _broken_links():
        rows = await conn.fetch(
            """
            SELECT id::text, source_ref
            FROM memory_items
            WHERE source_type = $1 AND deleted_at IS NULL
            LIMIT $2
            """,
            _SUMMARY_SOURCE_TYPE,
            sample_size,
        )
        all_ids: set[str] = set()
        wanted: list[str] = []
        for row in rows:
            try:
                payload = (
                    json.loads(row["source_ref"]) if isinstance(row["source_ref"], str) else {}
                )
            except (TypeError, ValueError):
                continue
            for pointer in payload.get("source_pointers") or []:
                if isinstance(pointer, Mapping) and pointer.get("source_id"):
                    wanted.append(str(pointer["source_id"]))
        if not wanted:
            return []
        unique = sorted(set(wanted))
        for chunk_start in range(0, len(unique), 500):
            chunk = unique[chunk_start:chunk_start + 500]
            existing = await conn.fetch(
                """
                SELECT id::text FROM memory_items WHERE id = ANY($1::uuid[])
                UNION
                SELECT id::text FROM timeline_events WHERE id = ANY($1::uuid[])
                """,
                chunk,
            )
            all_ids.update(row["id"] for row in existing)
        return check_broken_links(
            [
                {"source_id": source_id, "source_table": "memory_items/timeline_events"}
                for source_id in unique
            ],
            existing_ids=frozenset(all_ids),
        )

    # 5. unsourced assertions and low-confidence content.
    async def _provenance():
        rows = await conn.fetch(
            """
            SELECT 'facts' AS __table__, id::text, source_type, source_ref, confidence
            FROM facts
            WHERE deleted_at IS NULL
              AND coalesce(btrim(source_ref), '') = ''
              AND coalesce(btrim(source_type), '') IN ('', 'UNKNOWN', 'NONE')
            LIMIT $1
            """,
            sample_size,
        )
        out = check_unsourced_assertions([{key: row[key] for key in row.keys()} for row in rows])
        low_rows = await conn.fetch(
            """
            SELECT 'facts' AS __table__, id::text, confidence
            FROM facts
            WHERE deleted_at IS NULL AND confidence IS NOT NULL AND confidence < $1
            LIMIT $2
            """,
            low_confidence_threshold,
            sample_size,
        )
        out.extend(
            check_low_confidence(
                [{key: row[key] for key in row.keys()} for row in low_rows],
                threshold=low_confidence_threshold,
            )
        )
        return out

    # 6. index / embedding coverage (embedding_status column does not exist
    #    yet — see GAPS; coverage of optional vectors is reported as INFO).
    async def _indexing():
        rows = await conn.fetch(
            """
            SELECT d.id::text, d.title
            FROM knowledge_documents d
            WHERE NOT EXISTS (
                SELECT 1 FROM knowledge_document_chunks c WHERE c.document_id = d.id
            )
            LIMIT 50
            """
        )
        out = [
            _finding(
                "UNINDEXED",
                "WARN",
                "knowledge_documents",
                row["id"],
                f"文档 {row['id']}（{row['title']}）没有任何 chunk/索引",
                "触发索引任务；重建索引不删除原文",
            )
            for row in rows
        ]
        coverage = await conn.fetch(
            """
            SELECT c.document_id::text AS doc_id,
                   count(*) AS chunks,
                   count(e.id) AS embedded
            FROM knowledge_document_chunks c
            LEFT JOIN knowledge_chunk_embeddings e ON e.chunk_id = c.id
            GROUP BY c.document_id
            HAVING count(e.id) < count(*)
            LIMIT 20
            """
        )
        out.extend(
            _finding(
                "INDEX_LAG",
                "INFO",
                "knowledge_document_chunks",
                row["doc_id"],
                f"文档 {row['doc_id']} 语义向量覆盖 {row['embedded']}/{row['chunks']}（embedding 为可选索引）",
                "如需向量召回则补齐 embedding；缺失向量不阻塞 FTS 召回",
            )
            for row in coverage
        )

        # 迁移 054 已给 memory_items / retrieval_documents 增加
        # embedding_status + indexed_at；现在把这两条核心记忆索引链纳入巡检。
        memory_index_rows = await conn.fetch(
            """
            SELECT 'memory_items' AS __table__, id::text AS id,
                   embedding_status, indexed_at, updated_at
            FROM memory_items
            WHERE deleted_at IS NULL AND (
                embedding_status = 'FAILED'
                OR (embedding_status = 'PROCESSING' AND updated_at < now() - interval '10 minutes')
                OR (embedding_status = 'PENDING' AND updated_at < now() - interval '1 hour')
                OR (embedding_status = 'COMPLETED' AND
                    (indexed_at IS NULL OR indexed_at < updated_at - interval '2 minutes'))
            )
            UNION ALL
            SELECT 'retrieval_documents' AS __table__, id::text AS id,
                   embedding_status, indexed_at, updated_at
            FROM retrieval_documents
            WHERE
                embedding_status = 'FAILED'
                OR (embedding_status = 'PROCESSING' AND updated_at < now() - interval '10 minutes')
                OR (embedding_status = 'PENDING' AND updated_at < now() - interval '1 hour')
                OR (embedding_status = 'COMPLETED' AND
                    (indexed_at IS NULL OR indexed_at < updated_at - interval '2 minutes'))
            LIMIT $1
            """,
            sample_size,
        )
        out.extend(check_memory_embedding_health(
            [dict(row) for row in memory_index_rows], now=moment
        ))
        return out

    # 7. stale projects (company units without recent records).
    async def _stale_projects():
        rows = await conn.fetch(
            """
            SELECT u.id::text, u.unit_name, u.status,
                   max(r.recorded_on) AS last_activity
            FROM company_units u
            LEFT JOIN company_records r ON r.unit_id = u.id
            WHERE u.status = 'ACTIVE'
            GROUP BY u.id, u.unit_name, u.status
            LIMIT $1
            """,
            sample_size,
        )
        return check_stale_projects(
            [
                {
                    "__table__": "company_units",
                    "id": row["id"],
                    "status": row["status"],
                    "last_activity_at": row["last_activity"],
                }
                for row in rows
            ],
            now=moment,
            stale_days=stale_project_days,
        )

    # 8. system health: storage, queue, task failures, backup.
    async def _health():
        storage = await conn.fetch(
            "SELECT partition, limit_bytes, used_bytes FROM knowledge_partition_usage"
        )
        jobs = await conn.fetchrow(
            """
            SELECT
                count(*) FILTER (WHERE status IN ('QUEUED', 'RETRY_WAIT')) AS queued,
                count(*) FILTER (
                    WHERE status IN ('QUEUED', 'RETRY_WAIT')
                      AND available_at < now() - interval '5 minutes'
                ) AS stuck_queued,
                count(*) FILTER (
                    WHERE status = 'FAILED' AND updated_at > now() - interval '24 hours'
                ) AS failed_24h,
                count(*) FILTER (
                    WHERE status = 'DEAD_LETTER' AND updated_at > now() - interval '24 hours'
                ) AS dead_letter_24h
            FROM async_jobs
            """
        )
        health = {
            "storage": [{key: row[key] for key in row.keys()} for row in storage],
            "queue": (
                {"queued": jobs["queued"], "stuck_queued": jobs["stuck_queued"]} if jobs else {}
            ),
            "jobs": {
                "failed_24h": jobs["failed_24h"] if jobs else 0,
                "dead_letter_24h": jobs["dead_letter_24h"] if jobs else 0,
            },
            "backup": None,  # no in-repo backup source; GAPS G3
        }
        return check_system_health(health)

    await run("duplicate_documents", _duplicates)
    await run("near_duplicate_documents", _near_duplicates)
    await run("fact_conflicts", _conflicts)
    await run("version_staleness", _stale_versions)
    await run("broken_links", _broken_links)
    await run("provenance_quality", _provenance)
    await run("indexing", _indexing)
    await run("stale_projects", _stale_projects)
    await run("system_health", _health)

    report = build_maintenance_report(findings, generated_at=moment, checks_run=checks_run)

    persistence_error: str | None = None
    if persist:
        try:
            await _persist_report(conn, report)
        except Exception as error:
            persistence_error = f"report persistence failed: {error}"
            report = build_maintenance_report(
                findings, generated_at=moment, checks_run=checks_run,
                persistence_error=persistence_error,
            )
    return report


async def _persist_report(conn, report: MaintenanceReport) -> None:
    """Audit the report; approval-boundary findings get an explicit DENY row."""
    await conn.execute(
        """
        INSERT INTO audit_events (action, resource_type, resource_id, outcome, metadata)
        VALUES ($1, 'MAINTENANCE_REPORT', $2, 'ALLOW', $3::jsonb)
        """,
        "MEMORY_MAINTENANCE",
        report.generated_at,
        json.dumps(report.to_dict(), ensure_ascii=False, default=_json_default),
    )
    for finding in report.findings:
        if not finding.requires_human_approval:
            continue
        await conn.execute(
            """
            INSERT INTO audit_events
                (action, resource_type, resource_id, outcome, reason_code, metadata)
            VALUES ($1, 'MAINTENANCE_FINDING', $2, 'DENY', $3, $4::jsonb)
            """,
            "MEMORY_MAINTENANCE_APPROVAL_REQUIRED",
            finding.subject_id or finding.category,
            f"approval_required:{finding.category}",
            json.dumps(finding.to_dict(), ensure_ascii=False, default=_json_default),
        )


async def register_conflict(
    conn,
    *,
    subject_entity_id: str | None,
    domain: str,
    predicate: str,
    record_refs: Sequence[Mapping[str, Any]],
    status: str = "OPEN",
) -> str:
    """Register a conflict group in ``knowledge_conflicts`` (coexist, OPEN)."""
    if status not in CONFLICT_STATUSES:
        raise ValueError(f"invalid conflict status: {status}")
    row = await conn.fetchrow(
        """
        INSERT INTO knowledge_conflicts (subject_entity_id, domain, predicate, record_refs, status)
        VALUES ($1, $2, $3, $4::jsonb, $5)
        RETURNING id::text
        """,
        _parse_uuid(subject_entity_id),
        domain,
        predicate,
        json.dumps(list(record_refs), ensure_ascii=False, default=_json_default),
        status,
    )
    return str(row["id"])


async def resolve_conflict(
    conn,
    conflict_id: str,
    *,
    resolution: str,
    resolved_by: str,
    status: str = "RESOLVED",
) -> bool:
    """Human confirmation flow interface — never called by background workers.

    Callers must pass the human/admin principal that confirmed the resolution
    (``resolved_by``); RESOLVED without a resolver is rejected. The old facts
    themselves are not overwritten here: superseding goes through new fact
    revisions with ``supersedes_id`` elsewhere in the write path.
    """
    if status not in CONFLICT_STATUSES:
        raise ValueError(f"invalid conflict status: {status}")
    if status == "RESOLVED" and not str(resolved_by or "").strip():
        raise ValueError("RESOLVED requires resolved_by (human confirmation)")
    resolver_uuid = _parse_uuid(resolved_by)
    if resolver_uuid is None:
        # knowledge_conflicts.resolved_by is a uuid referencing principals(id).
        raise ValueError("resolved_by must be a principal uuid (human/admin confirmation)")
    result = await conn.execute(
        """
        UPDATE knowledge_conflicts
        SET status = $2, resolution = $3, resolved_by = $4,
            resolved_at = CASE WHEN $2 = 'RESOLVED' THEN now() ELSE resolved_at END,
            updated_at = now()
        WHERE id = $1
        """,
        _parse_uuid(conflict_id),
        status,
        resolution,
        resolver_uuid,
    )
    return result.endswith("1")


async def request_human_approval(conn, finding: MaintenanceFinding) -> str:
    """Record an approval request in the audit trail; execution stays blocked.

    The audit row uses outcome DENY with reason ``approval_required:<category>``
    so downstream tooling can query pending approvals and a human can later
    approve via the normal write/resolve APIs.
    """
    row = await conn.fetchrow(
        """
        INSERT INTO audit_events
            (action, resource_type, resource_id, outcome, reason_code, metadata)
        VALUES ($1, 'MAINTENANCE_FINDING', $2, 'DENY', $3, $4::jsonb)
        RETURNING id
        """,
        "MEMORY_MAINTENANCE_APPROVAL_REQUIRED",
        finding.subject_id or finding.category,
        f"approval_required:{finding.category}",
        json.dumps(finding.to_dict(), ensure_ascii=False, default=_json_default),
    )
    return str(row["id"]) if row else ""


# ---------------------------------------------------------------------------
# Known gaps (reported to the mobilization lead; not fixed in this file)
# ---------------------------------------------------------------------------

GAPS: tuple[str, ...] = (
    "G1（2026-12-06 已解决）专用巩固摘要表已落地：memory_consolidated_summaries"
    "（迁移 055_memory_lifecycle_tables）＋指纹去重；摘要不再暂存 "
    "memory_items(source_type='CONSOLIDATION')。",
    "G2 memory_events（054 迁移）经 MEMORY_EVENT_DRAIN 消费写入 memory_items"
    "(source_type='MEMORY_EVENT')，consolidate() 经 memory_items/timeline_events "
    "的规范化情景记录间接承接事件来源；提取管线若把情景记录写入其他表，"
    "需同步更新 TRACEABLE_SOURCE_TABLES 与分层映射。",
    "G3 无备份状态数据源：check_system_health 的 backup 只能报 INFO 缺口。",
    "G4（2026-12-17 已解决）迁移 054 已为 memory_items / retrieval_documents 增加"
    "embedding_status/indexed_at；maintain()._indexing 已巡检 FAILED、长期 PENDING/"
    "PROCESSING 与 COMPLETED 但索引滞后的记录；FTS 不因可选向量缺失而停用。",
    "G5（2026-12-17 已解决）迁移 055 已提供 self_knowledge_entries，"
    "memory_lifecycle_jobs.list_active_self_knowledge() 提供有效自我知识读取。",
    "G6（2026-12-06 已解决）调度已接入：memory_lifecycle_jobs.py 注册 "
    "MEMORY_EVENT_DRAIN / MEMORY_CONSOLIDATION / MEMORY_MAINTENANCE handler；"
    "生产三条 schedule 启用、async_jobs 均 SUCCEEDED（含 per-minute drain）。",
    "G7 近重复检测在 DB 层用 pg_trgm 标题相似度，纯函数层用 token Jaccard；"
    "正文级近重复需 chunk 级 trgm 巡检。",
)