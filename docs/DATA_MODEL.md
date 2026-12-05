# Canonical data model

## Record lifecycle

Every durable assertion is represented with provenance and lifecycle metadata. Canonical verification states:

- CONFIRMED_BY_USER: explicitly confirmed by the user.
- CONFIRMED_BY_ADMIN: explicitly approved by an authorized administrator.
- OBSERVED: directly observed from a trusted event or tool result.
- PROPOSED: generated as a candidate and awaiting confirmation.
- UNCONFIRMED: stored but not verified.
- INFERRED: derived from other records; must retain derivation links.
- DISPUTED: conflicting evidence exists.
- SUPERSEDED: replaced by a newer revision.
- REJECTED: explicitly rejected; retained for audit, excluded from ordinary retrieval.

Never turn generated names, relatives, classmates, memories or life events into confirmed facts without an authorized confirmation event.

## Temporal model

Keep both valid time (when the fact/event applies in the represented world) and transaction time (when the platform learned or recorded it).

Timeline precision is explicit: YEAR, TERM, MONTH, DAY, DATETIME, or RANGE. A date string alone must not imply more precision than the source supports. Childhood recollections can be year-level and low clarity; school history can be term-level; university history can be month-level; later daily records can be day-level. These are data-entry conventions, not schema restrictions.

## Domains

The model must support, without plugin ownership:
- identity and stable profile;
- personality traits, behavioral rules and voice/style examples;
- people, households, family and social relationships;
- schools, classes, teachers, classmates and friend groups;
- life events and parallel life tracks (education, work, social, interests);
- food preferences, recipes, cooking skills and daily-life knowledge;
- schedules, recurring rules, exceptions and calendar events;
- memories, semantic knowledge and conversation-derived notes;
- assets and media metadata;
- async jobs, delivery attempts and outcomes.

## Foundation and growth

Foundation and growth are policy partitions, not separate databases or plugin modules.

- Foundation records have immutable-by-default policy and require an offline bootstrap or elevated admin capability to change.
- Growth records can be appended by authorized runtime actors, subject to verification policy.
- Protection applies to payload, metadata, source, relations, status, revision, export and deletion.
- API callers cannot choose their own trust level or write into foundation by setting a JSON field.

## Relationship graph

People and organizations are entities. Relationships are directed typed edges with optional reciprocal edge validation, validity dates, status and provenance. Family relations are not limited to a nuclear family. The model must support three-generation ancestry, collateral relatives, village/community networks, friendship and work relationships. A person can have multiple concurrent relationship types.

## Retrieval and context

The retrieval layer returns evidence, not a prewritten persona prompt. Persona assembly is a consumer of retrieved records and selects only relevant stable traits, current relationship context and style examples. Do not inject every biography entry on every turn.

## Schedule semantics

Schedules are editable records with timezone, recurrence rule, effective interval, priority, enabled state, exceptions and next-run computation. The scheduler evaluates stored rules. Code may define supported recurrence semantics, but must not hard-code an individual's activities or fixed checking interval.

## Data quality

Required quality checks:
- foreign-key and relationship endpoint integrity;
- enum values generated from one canonical definition;
- source and verification status required for factual assertions;
- temporal precision consistency;
- no overlapping active singleton identity facts unless explicitly allowed;
- conflict detection for incompatible facts;
- idempotency for event/job writes;
- audit trail for all protected mutations;
- no cross-visibility leakage in retrieval.


## Life-history completeness (ages 0–25)

A timeline is not complete merely because the schema can store events or because a persona paragraph exists. Track coverage independently from the facts themselves. Use these age bands as a coverage checklist, not as assumptions about the person's life:

- 0–2: birth context, caregivers, home and early health/development context (only when supplied).
- 3–5: family/home environment, early interests, early education and significant transitions.
- 6–11: primary-school stages, classmates/friends, teachers, routines, interests and formative events.
- 12–14: middle-school stages, peer relationships, interests, changes in temperament and significant events.
- 15–17: secondary-school stages, exams/choices, friendships, family dynamics, interests and transitions.
- 18–22: higher education or alternative path, work, relationships, independent living, skills and major decisions.
- 23–25: work/life situation, relationships, living context, achievements, setbacks and current direction.

For every band, assess separate tracks: family/home, education, friendships/social life, interests/skills, work/independence, relationships, health/development (only where appropriate and explicitly supplied), and major turning points. Each track has a coverage state: UNKNOWN, NOT_APPLICABLE, PARTIAL, SOURCED, or USER_CONFIRMED. A blank or UNKNOWN track is an explicit gap, never permission to synthesize an event.

Each actual memory/event must retain:
- who/what it concerns and participants;
- age or date range with declared precision (never infer a birthday or exact date);
- concise event description and optional first-person recollection;
- source type/reference and when the system learned it;
- verification state, confidence and clarity;
- visibility and permitted retrieval scopes;
- links to related people, places, schools, groups and other events;
- revision/supersession lineage.

Generated reconstructions, plausible details and LLM-completed gaps stay PROPOSED or UNCONFIRMED. They must not enter Foundation as confirmed history. If the user corrects a memory, append a revision and preserve the prior value and audit trail. Contradictory versions become DISPUTED until resolved. Do not silently choose one.

Completeness reporting must show both coverage by age band/track and evidence quality. It must not report 100% because every age band has a placeholder. A band is complete only when all applicable tracks have sufficient sourced/confirmed coverage and unresolved conflicts are zero. The current project baseline has 23 source-backed experience/background records but no populated, complete 0–25 life-history corpus; it must be reported as INCOMPLETE until the remaining capture positions have sourced, confirmed evidence.

## Product knowledge and natural conversation

Product knowledge is durable company knowledge, not a customer-service script. Store the organization/product identity and their relationship separately from versioned product facts. Each product knowledge record should include product/domain, topic, answerable question patterns, authoritative source reference, source revision/effective date, platform/version applicability, verification state and supersession link.

Recommended topic domains include onboarding, navigation, library/bookshelf, discovery/search, book sources, reader controls, typography/themes, TTS/listening, import/export/backup/sync, membership/billing, platform availability, troubleshooting, privacy/terms, feedback and roadmap. Keep platform-specific and date-sensitive rules separate. When two documents disagree, prefer the explicitly newer effective source for its stated scope, retain the older statement as superseded history, and do not blend them into a false universal rule.

Retrieval returns evidence and applicability metadata. The LLM chooses what is relevant and expresses it in the character's own conversational voice. Do not store polished canned support replies as personality. Do not claim to have personally processed payments, submitted tickets, changed accounts or fixed a user's device unless a tool actually did so.



## Structured life-history records

Migration 012 adds explicit life stage, life track, event category and age-month coordinates to timeline and memory records. The `life_history_coverage` table tracks each age-band × life-track cell independently from actual events; coverage changes are copied to an append-only history table. The Python vocabulary is centralized in `amo_data.life_history`. User precision rules are PRE_PRIMARY=YEAR, PRIMARY/MIDDLE/HIGH=TERM, UNIVERSITY=MONTH and POST_25=DAY. Ages 23–25 remain unspecified until the user defines their precision; no precision is extrapolated.

The initial profile seed is `seed/life_history/shen_xinmo.json`; the separate 63-cell checklist is `seed/life_history/shen_xinmo_coverage.json`. Both are controlled bootstrap inputs, not automatic production writes: the bootstrap reads the checklist and persists all of its USER_CONFIRMED cells (currently 4), so the seed ledger and the fresh database agree. The profile seed records only confirmed facts and leaves unknown school years, classes, teachers, classmates, best friends, family members and official university major name empty. The coverage ledger's UNKNOWN cells are not memories.


## Append-only memory revisions

Growth memory corrections use a new `memory_items` row with `revision = previous.revision + 1` and `supersedes_id = previous.id`. The previous row is never rewritten. The new revision must start as `PROPOSED`, so ordinary retrieval continues using the last confirmed version while the correction is reviewed. Only after explicit confirmation does the verification workflow append `SUPERSEDED` events for the confirmed ancestors in the same transaction. Retrieval resolves the latest verification event, excludes superseded records and excludes proposed candidates by default.

Revision writes require:
- the same owner entity and domain as the source memory;
- a non-empty source reference and stable idempotency key;
- a Growth source record that is active (a rejected candidate may be revised again, while its active ancestor remains available);
- a single-successor constraint to prevent branching revision chains.

Retries with the same idempotency key and identical payload return the original candidate. A candidate is not activated and does not retire its predecessor until it is explicitly confirmed. Reusing the key with a different payload or predecessor returns a conflict. A correction is not automatically confirmed: the new record retains its submitted verification state and must pass the explicit confirmation workflow when needed.


## Rich experience capture fields

The confirmed experience ledger keeps the factual event summary separate from subjective recollection. Each event has explicit slots for first-person recollection, scene, sensory details, emotional context, personal meaning, before/after changes, artifacts and related events. Empty slots are intentionally UNKNOWN/null; they are not prompts for the model to improvise. Life-history records default to PRIVATE visibility. Only a user's supplied recollection or an explicitly confirmed account may populate the first-person narrative.


## Knowledge capacity and protected partitions

The agreed logical knowledge budget is 1,000,000,000 bytes (decimal 1 GB), split into:
- FOUNDATION: 300,000,000 bytes (30%).
- GROWTH: 700,000,000 bytes (70%).

Migration 015 adds transactional accounting and write-time capacity enforcement for canonical PostgreSQL knowledge rows and their retrieval projections: entities, facts, relationships, timeline events, memories, personality traits, style examples and retrieval documents. Existing rows are baseline-counted during migration. Every insert/update/delete changes the usage ledger and appends an immutable storage event in the same transaction. Partition reassignment is rejected. The policy table is bootstrap-managed; runtime callers cannot increase their own quota.

The byte counter measures each tracked record as `pg_column_size(to_jsonb(row))`, so it includes the full logical field payload even when PostgreSQL stores large text/JSON values out-of-line. It is still a logical knowledge-payload budget, not a promise about total disk consumption: indexes, WAL, vacuum bloat, operational audit/history tables, backups and external object-store media are tracked separately. Keep reserve capacity for those overheads. FOUNDATION remains immutable-by-default and is populated only through controlled bootstrap; GROWTH is the appendable/revisable 70% area.


## Period-level life-history coverage

The coarse age-band coverage table is retained as a summary view. Migration 016 adds the exact 0–25 capture grid as 81 immutable Foundation period definitions and 729 Growth coverage cells (9 parallel life tracks per period). The period seed is loaded idempotently by the controlled bootstrap. Period definitions cannot be rewritten; progress cells can be updated with evidence and append-only audit history. The 81 slots remain capture positions, not assertions that an event occurred. Post-25 daily experiences are appended as Growth events at day precision rather than pre-generating empty future days.


## Fixed personality and voice foundation

The user-confirmed personality and chat-style rules are stored in seed/life_history/shen_xinmo_personality.json and bootstrapped into personality_traits as immutable FOUNDATION records. The 14 traits cover temperament, conflict repair, protectiveness (explicitly not blind defense), independence, private spouse interaction, public distance/courtesy, serious-work mode, concise QQ-style Mandarin, optional rhetorical/playful language, low-frequency Guizhou dialect, formatting prohibitions, group-chat privacy and truthfulness/uncertainty. These rules are context-sensitive tendencies, not mandatory behaviors on every turn.

The prompt must remain minimal: canonical identity, age (derived from the confirmed birth date) and a small set of retrieval hooks only. Gender is not stored or asserted until a user-confirmed value with a source reference exists. The full personality, biography, relationships and style rules are retrieved from the unified knowledge base by context. Private spouse context must not be injected into group chats. Growth may append later personality changes as new records; it cannot overwrite the fixed Foundation profile. No synthetic dialogue is stored as a real style example; actual style examples require user-provided or explicitly confirmed text.


Temporal partition rule: records explicitly anchored to the 0–25 life-history foundation are stored in immutable FOUNDATION. Confirmed facts whose age/time has not been established (for example, the exact timing of Japanese-language proficiency or company/product milestones) remain append-only GROWTH records until a source anchors them to a Foundation period. UNKNOWN is never silently treated as pre-25 or post-25. Once a date/period is confirmed, the system adds a linked, source-backed Foundation record through controlled review; it does not move or rewrite the original Growth record.


## Verified promotion of new childhood memories

Migration 017 adds a narrowly scoped SECURITY DEFINER operation for Growth-to-Foundation promotion. A chat-created memory remains in append-only GROWTH until its effective verification status is CONFIRMED_BY_USER or CONFIRMED_BY_ADMIN. Promotion requires a specific Foundation period and life track, an evidence source, an idempotency key and an authorized principal. The database function checks active credential scopes, owner, source status, source visibility, temporal-stage compatibility and target cell. It creates a new immutable Foundation revision linked through supersedes_id, marks the Growth source SUPERSEDED, updates the period coverage cell and writes audit history. The original Growth row is never edited or moved.


The full source capture-slot JSON is retained in `life_history_periods.period_data`; normalized `label`, `institution`, `life_stage`, `precision` and ordering fields remain separately indexed for queries. The bootstrap rejects drift against an existing immutable period instead of silently rewriting the Foundation scaffold. University capture slots use the confirmed direction label `信息科学/计算机方向`; the official Japanese program/major name remains UNKNOWN.

## Knowledge and world-model tables (migrations 018–026)

| Migration | Tables | Purpose |
|---|---|---|
| 018 | `world_entity_profiles`, `knowledge_source_routes`, `knowledge_source_registry`, `knowledge_concepts`, `knowledge_claims`, `knowledge_interpretations`, `knowledge_learning_logs` | Typed world profiles, acquisition routes, source registry, concept graph, atomic claims, learner interpretations and learning logs. |
| 019–023 | (no new tables) | Foundation protection, full-text indexes, visibility and storage accounting (019); learning-log storage reconciliation (021); acquisition routes for everyday life (022) and curriculum subjects (023). |
| 024 | `knowledge_documents`, `knowledge_document_chunks` | Local document corpus: original bytes/checksum plus deterministic page/section chunks. |
| 025 | `knowledge_local_terms` | Local, source-backed synonym/alias lexicon. |
| 026 | `knowledge_chunk_embeddings` | Append-only pgvector table for optional local semantic retrieval; requires the `vector` extension. |

## Life-history and knowledge-provenance tables (migrations 027–051)

| Migration | Tables | Purpose |
|---|---|---|
| 027 | `life_history_monthly_periods`, `life_history_retrieval_points` | 307 relative-age monthly slots and 5,526 monthly retrieval prompts. |
| 028 | `life_history_calendar_days`, `life_history_day_event_links`, `life_history_calendar_sources`, `life_history_calendar_periods`, `life_history_calendar_day_periods` | Daily calendar positions, dated-event links and source-verified calendar periods without inventing participation. |
| 029 | `life_history_threads`, `life_history_thread_updates`, `life_history_activity_segments`, `life_history_daily_activity_stream`, `life_history_event_continuity` | Continuity model: persistent threads, activity segments and day-close progress. |
| 030 | (no new tables) | Continuity integrity constraints. |
| 031 | `life_history_progress_batches`, `life_history_activity_segment_threads`, `life_history_progress_batch_threads` | Multi-thread progress batches. |
| 032 | `life_history_event_time_bounds`, `life_history_event_people`, `life_history_event_causality`, `life_history_thread_dependencies` | Event time windows, participant roles, typed causality and thread dependencies. |
| 033 | `life_history_knowledge_sources`, `life_history_memory_acquisitions`, `life_history_event_source_links`, `life_history_fact_source_links` | Multi-perspective memory: who knew what, how it was learned and which sources support or contradict it. |
| 034–036 | (no new tables) | Causal-cycle trigger safety, knowledge-holder scope and participant-identity constraints. |
| 037 | `life_history_event_relations` | Temporal relations kept separate from causal relations. |
| 038–044 | (no new tables) | Source identity/knowledge scope constraints, event-graph cycle serialization, storage-accounting completion, schedule-verification partition routing, acquisition-channel alignment and witness/source-independence provenance. |
| 045 | `life_history_source_lineage_edges` | Source lineage graph distinguishing copies, quotations, retellings and repeated statements. |
| 046 | `life_history_canonical_fact_registry` | Stable canonical fact identities (23 event-linked facts plus 3 context facts) mapped to their records. |
| 047–049 | (no new tables; added columns/constraints) | Reality-mode provenance, relationship domains, and knowledge source/chunk provenance fields on the existing corpus tables. |
| 050–051 | (no new tables; altered `knowledge_partition_usage`) | Partition capacity budget and protection of the capacity policy for the 300 MB / 700 MB allocation. |
