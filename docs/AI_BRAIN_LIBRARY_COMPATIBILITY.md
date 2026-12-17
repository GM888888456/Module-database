# AI Brain Library compatibility and adoption

Reference framework: https://github.com/YDNh22844/ai-brain-library

## Decision

Do not copy AI Brain Library into a second database or replace Module-database.
Module-database already contains the durable records, provenance, verification,
timeline, lifecycle, domain routing, hybrid retrieval, evidence packing and
audit machinery. Adopt the framework's organization rules at the existing
boundaries instead of duplicating storage.

The canonical flow is:

`Agent -> one memory gateway -> route -> authorized retrieval -> evidence pack -> context budget`

Terminal is the only automatic conversational injection point. Domain plugins
may call the scoped module client for a specific operation, but must not inject
the entire library independently.

## Mapping

| AI Brain Library concept | Existing Module-database implementation | Adoption |
|---|---|---|
| Library / memory cards | `memory_items`, `memory_consolidated_summaries`, `timeline_events`, `knowledge_documents` | Keep as canonical records; retain source pointers |
| W1 fact anchors | `claims`, `facts`, source registry, source lineage, recorded/valid timestamps | Preserve append-only source evidence |
| W2 records and revisions | `memory_items`, revision/supersedes links, verification events | Keep revision history; never silently overwrite |
| W3 narratives and relationships | `entities`, `relations`, `timeline_events`, relationship and project domains | Keep narratives as derived records with provenance |
| W4 individual / self memory | user profile, relationship-scoped records, `self_knowledge_entries` | Restrict writes and reads by owner/domain scopes |
| W5 fusion and consolidation | `memory_lifecycle_jobs`, consolidation summaries, conflict groups | Preserve originals and source chains |
| W6 governance | principals, scopes, domain scopes, visibility, audit events, human approval | Fail closed; require explicit authorization |
| 灵枢 routing | `parse_query()`, `route_domains()`, `routed_db_prefixes()` | User memory remains baseline; add episodic/project/reference/self routes by intent |
| 灵枢 indexing | `retrieval_documents`, FTS, vector, entity, time and timeline paths | Keep hybrid retrieval; apply owner and domain predicates on every path |
| Reading desk | `EvidencePack`, token budget, provenance, source URI, conflict links, query coverage and truncation | One evidence pack; budget is dynamic, not fixed Top 1–3 |
| Reading notes / review | `memory_lifecycle.maintain()`, consolidation and maintenance jobs | Keep originals; report findings; destructive actions require human approval |

## Lifecycle vocabulary

The framework's four labels are exposed as a derived state in each evidence
record. They are deliberately not stored as a second independent status field;
the canonical source remains verification plus temporal validity.

| Derived state | Canonical meaning | Retrieval behavior |
|---|---|---|
| `ACTIVE` | Not rejected, superseded, disputed, proposed or expired | Normal ranking |
| `STALE` | `valid_to` has passed | Retain for historical questions; freshness logic downranks it for current-state questions |
| `SEALED` | `REJECTED` or `SUPERSEDED` | Excluded from normal evidence ranking; source remains auditable |
| `QUARANTINED` | `DISPUTED` or explicitly included `PROPOSED` | Labeled in evidence; never silently promoted to fact; all-disputed results abstain |

This is a presentation and policy mapping, not a destructive migration.
The evidence pack now exports `lifecycle_state`, and Terminal/module adapters
preserve the label when rendering retrieved context.

## Single retrieval and context boundary

- `POST /v1/memory/retrieve` is the canonical long-term memory endpoint.
- Requests require an owner/group entity anchor.
- Principal domain scopes are enforced in FTS, vector, time and timeline paths.
- Entity discovery is skipped when a scoped caller cannot be safely constrained.
- `route_domains()` keeps user memory as a baseline and adds other domains by
  intent; routed prefixes improve ranking and audit without becoming a brittle
  hard filter that could hide a relevant memory.
- The evidence pack contains source URI, provenance, epistemic status,
  confidence, conflicts, route coverage and token-budget truncation metadata.
- Terminal performs the only automatic prompt injection. Other plugins use
  their own module-scoped tokens only when a concrete workflow needs direct
  recall or persistence.

## Maintenance and remaining gaps

- Embedding health for `memory_items` and `retrieval_documents` is now part
  of `maintain()._indexing`; pending optional vectors do not block FTS.
- L5 Self Memory is backed by `self_knowledge_entries` and its lifecycle job.
- Consolidation summaries retain pointers to their source records.
- Conflicts coexist and require human confirmation to resolve.
- Backup-state integration remains open (G3 in `memory_lifecycle.GAPS`).
- Body-level near-duplicate detection remains open (G7); current checks use
  title trigrams and token similarity.

## Operational rule

The external database is the long-term source of truth. Local AKC/SQLite data
may remain a low-latency cache or compatibility fallback, but it must not be
mistaken for the canonical memory library. All remote reads and writes must
carry owner, visibility and domain authorization; no plugin may use a shared
unscoped token by default.
