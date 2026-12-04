# Implementation findings — initial repository inspection

Inspection date: 2026-12-04
Target branch: `akc/48h-unification`

## Confirmed from source

1. The data repository has a FastAPI application assembled from separate route modules: context/read, writes, schedules, jobs and verification.
2. Authentication uses bearer tokens hashed with SHA-256 and resolves a stored principal plus scopes from PostgreSQL.
3. The current context request supports query, domains, entity IDs, time range, limit and include_proposed. The response returns evidence with source type/id, domain, title/body, partition, visibility, verification, mutability, source reference, confidence and validity/recording timestamps.
4. Initial write routes exist for entities, facts, relationships, timeline events and memories. Verification events are append-only in the verification route.
5. The generic data model already contains entity, relationship, timeline, memory and retrieval concepts. The domain catalogue can be expanded without creating a new plugin for each business area.
6. The existing Terminal `amo_shared/knowledge_link.py` imports `amo_core.knowledge`, initializes `KnowledgeManager` in-process and uses the local SQLite service. This is still a local/Terminal-owned knowledge path.
7. The sibling plugin `knowledge_link.py` shims locate the Terminal plugin directory and load that shared file by filesystem path. This directly contradicts the intended independent HTTP service boundary in the data repository's integration document.
8. The current Pydantic request schemas accept free-form strings for entity_type, relation_type and domain. There is not yet evidence in the inspected schema that a single canonical enum registry generates all API and SQL validation.
9. Current visibility literals observed in the API schemas are PUBLIC, GROUP, RELATIONSHIP and PRIVATE. Healthcare and financial restricted visibility must not be introduced as a documentation-only label; it needs a complete server-side policy and migration across all relevant record families.
10. The inspected context response does not yet expose an explicit task classification, matched entity resolution, retrieval explanation, freshness status or memory clarity. These are candidates for a versioned extension, not breaking changes to the existing endpoint.

## Contradictions and risks to resolve

- The sibling plugin shims now import the shared SDK over HTTP, but Terminal's active `MemoryOpsMixin -> amo_core.knowledge_bridge -> KnowledgeManager` path still opens local SQLite. The five-plugin migration is incomplete until that path is moved to a scope-safe HTTP contract.
- The existing retrieval path filters visibility, domain scopes, entity IDs and valid-time bounds, but its contract should be tested for every record family and every sensitive scope. Do not infer comprehensive medical/financial isolation from generic visibility filtering.
- Domain names and entity/relation types are free-form strings in inspected API schemas. This risks spelling drift and cross-plugin taxonomy fragmentation.
- The data repository README and roadmap contain CI pass claims. Re-run the current workflow against the branch before treating those claims as release evidence.
- The shared SDK source is `sdk/python/amo_data_client/` and is packaged by `sdk/python/pyproject.toml`. `compat.py` is the synchronous compatibility surface; async code should use `AmoDataClient`.
- The README currently states that backup/restore, production network wiring and five-plugin integration remain outstanding. These are release gates, not optional polish.

## Implementation order

1. Preserve existing API compatibility while introducing a versioned canonical taxonomy and schema contract tests.
2. Build a new HTTP-backed client with the existing public shim interface (`get_link`, `remember`, `search`, `stats`) so callers can migrate without mass refactoring.
3. Switch the shared implementation to HTTP only; remove filesystem discovery and `amo_core.knowledge` imports from the new path.
4. Add domain-specific scopes and tests for corporate, healthcare and finance. Patient data and account/transaction data require separate restricted scopes and audit.
5. Add unified context assembly hooks for identity/personality, relationships, timeline and corporate/product knowledge. Keep retrieval bounded and task-scoped.
6. Add import/export migration tooling and reconciliation reports before moving any legacy SQLite records. Keep the old database read-only until sign-off.

## Non-goals for the 48-hour release candidate

- Inventing the complete employee, family, hospital, bank or patient rosters.
- Claiming real hospital/bank affiliations or real-world assets for the fictional group.
- Moving real patient charts, bank credentials, account numbers or secrets into the fictional knowledge base.
- Deleting the legacy SQLite database or switching live traffic without verified backup/restore and explicit deployment approval.


## Work completed on `akc/48h-unification`

- Added dedicated `data:read:sensitive:medical`, `data:write:sensitive:medical`, `data:read:sensitive:finance` and `data:write:sensitive:finance` capabilities. Broad read/write grants no longer silently include those domains.
- Added a relationship-edge `domain` field and migration `011_relationship_domains.sql`. The relationship retrieval projection now uses the edge's declared domain, so clinical and financial graph edges can be subject to their corresponding scopes.
- Added a synchronous compatibility bridge at `sdk/python/amo_data_client/compat.py`. It preserves the legacy hook interface while communicating only over AKC HTTP; async code should use `AmoDataClient`.
- Added compatibility tests and relationship-domain tests.
- Updated the five plugin shims and Terminal's generator on separate draft PR branches. The new shims import `amo_data_client.compat` directly and no longer discover or load the Terminal plugin directory. Terminal's old `amo_shared/knowledge_link.py` path is now a guarded HTTP alias rather than an in-process KnowledgeManager.
- Corrected the Terminal shim generator target list: it now names `DeepSeek_Harness_Amo_Relationship`, not the retired `DeepSeek_Harness_Amo_Image`.

## Validation status

- CI for data-platform commit `5b1efcb7`: PostgreSQL 16 migration from zero, compile step and **38 tests passed**.
- A subsequent compatibility text-rendering correction is at commit `cf6f0af2`; its CI run is currently pending.
- Plugin changes are in draft PRs and are not merged or deployed. The SDK must be installed in the shared AstrBot runtime, and service URL, per-plugin tokens and the canonical Amo owner entity ID must be configured before the hooks become active.
- No production database or live AstrBot container has been changed.


## Canonical taxonomy progress

- Extended the single Python enum registry with core knowledge domains, entity types, relationship types, memory types, reality modes, source authority and source freshness states.
- Added domain alias normalization and namespaced plugin-domain validation (`module_<name>` / `custom_<name>`).
- Added tests that compare the code taxonomy with the domain catalogue. This is currently a compatibility catalogue; strict API rejection of legacy/free-form values is intentionally deferred until existing plugin domain values have been inventoried and migrated.


## Knowledge-source ingestion progress

- Added migration `012_knowledge_sources.sql`: canonical `knowledge_sources` and `knowledge_chunks` tables, append-only/foundation guards, and retrieval projection fields for source date, freshness, reality mode, product key and tags.
- Extended context retrieval responses with those provenance fields and added a product-key filter.
- Added `amo_data.seed_import`: deterministic source/chunk IDs, heading-based splitting, full source preservation, SHA-256 validation, transactional inserts, retrieval projections and audit event. Re-importing unchanged bytes is a no-op; changed bytes under the same source key are rejected.
- Preserved the uploaded `question.md` exactly as `seed/sources/reader_app_faq_2023-12-26.md`; byte comparison against the uploaded file succeeded. The manifest keeps the exact eight source headings and marks prices, channels, platform support, development plans and other time-sensitive content for review.
- The FAQ is prepared in Git but has **not** been inserted into any live database. Import requires the trusted migration/bootstrap DSN after migration 012 is applied.

## Latest data-platform validation

- CI at commit `7d3264f5`: PostgreSQL 16 migrations 001–015 from zero, compilation and **75 tests passed**. The read-only migration status reported 15 discovered/applied, 0 pending, 0 checksum mismatches and 0 orphaned ledger entries.
- The current branch remains a draft pull request; no merge or production deployment has occurred.

## Five-plugin HTTP migration validation

- Five draft PRs replace filesystem discovery of the Terminal plugin with the shared `amo_data_client.compat` HTTP adapter. The Terminal generator now targets Relationship rather than the retired Image plugin.
- Finance and Market branch CI passed.
- Terminal, Relationship and Medical compile steps passed, but their existing pytest jobs fail during collection because the runners do not install the `astrbot` package. The same missing-dependency failures are present on their current `main` branches, so they are baseline CI/test-environment failures rather than evidence of a regression from the shim changes.
- Plugin PRs remain draft and must not be merged until the SDK is installed in the shared AstrBot runtime and per-plugin tokens/scopes plus the canonical Amo owner entity ID are provisioned.


## Reality provenance across the graph

- Migration `013_reality_provenance.sql` adds `reality_mode` to entities, facts, relationships, timeline events, memories, personality traits, style examples and schedules.
- New write schemas accept the shared `RealityMode` enum and write routes persist it to both source tables and retrieval projections.
- Existing rows default to `USER_ASSERTED`; no old data is silently relabelled as fictional canon or real-world fact.
- The distinction is essential for using real-world High-Flyer/幻方量化 material as organizational inspiration without confusing it with the fictional `智慧幻方科技集团`.


## Persona/profile API progress

- Added `POST /v1/profile/retrieve` and the async SDK hook `AmoDataClient.retrieve_profile`. It returns one entity's identity, latest verified personality trait revisions and the highest-quality style examples, with independent limits (64 traits / 12 style examples by default).
- Reads are gated separately by identity/personality domain scopes and visibility. Unconfirmed/proposed/inferred records are excluded by default; `include_proposed` requires an explicit capability.
- Added growth-only, audited writes for `POST /v1/personality/traits` and `POST /v1/personality/style-examples`. Trait revisions are serialized with an advisory lock and supersedes link; foundation remains bootstrap-only.
- Both personality/style records are projected into retrieval documents, allowing provenance verification events to be applied without mutating the source row.
- Added fake-DB route tests and PostgreSQL integration coverage for verification-event timestamps.


## Canonical company seed and capacity policy

- Added a protected canon graph manifest for the five confirmed core entities only: 沈心沫, 墨辞烟, 智慧幻方科技集团, AiopAmo and 读不舍手, with five confirmed relationships.
- Added a deterministic bootstrap importer for FOUNDATION/IMMUTABLE entity and relationship records. It refuses changed source bytes and conflicting canonical names/IDs. No hospitals, banks, subsidiaries, staff, patients, branches or financial assets are invented.
- Linked the 读不舍手 FAQ retrieval chunks to the canonical product entity ID; the FAQ importer now requires the product entity to exist before import.
- Migration 014 records the 300 MB FOUNDATION / 700 MB GROWTH logical budget and exposes usage/status views. Migration 015 makes the budget table bootstrap-only; PostgreSQL integration tests prove runtime cannot insert, update or delete policy rows. Hard data-capacity rejection remains disabled until real storage overhead is measured.
- The source files and importers are committed to the branch, but neither canon nor FAQ has been loaded into a live PostgreSQL database.


## Remaining Terminal-local AKC path — release blocker

The five shim PRs remove sibling plugins' filesystem discovery of the Terminal plugin, but they do **not** yet remove Terminal's own active local SQLite learning path:

- `amo_core/memory_ops.py` calls `_knowledge_observe()` after successful memory writes and calls `_knowledge_observe_text()` for incoming messages.
- `_knowledge_observe()` imports `amo_core.knowledge_bridge.observe_memory`.
- `amo_core/knowledge_bridge.py` still imports `KnowledgeManager`, `KnowledgeService`, `LearningEngine` and `LearningScheduler` from `amo_core.knowledge`; its `_runtime()` initializes the local SQLite manager.
- Therefore, changing `amo_shared/knowledge_link.py` to an HTTP alias is not sufficient to make Terminal's knowledge-learning path independent of Terminal-local storage.

Do not mark the five-plugin migration complete or merge the Terminal PR as the final migration until this path is addressed. The old bridge distinguishes private-user scope from group scope (`scope_type` / `scope_id`); the current HTTP compatibility `remember()` contract does not carry those fields. Replacing it blindly could mix private and group knowledge. The data API needs an explicit scope-aware write and retrieval contract before this bridge is ported.

The canon graph importer now validates that a manifest is user-sourced, `FICTIONAL_CANON`, `CONFIRMED_BY_USER`, `FOUNDATION` and `IMMUTABLE`, and rejects duplicate keys/names or dangling relationships before opening the database connection.
