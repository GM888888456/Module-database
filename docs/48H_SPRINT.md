# AKC 48-hour unification sprint

Branch: `akc/48h-unification`

## Goal

Deliver a deployable first release candidate of the independent Amo Knowledge Center (AKC), with one canonical data model and one authenticated HTTP interface for all five Amo plugins.

The 48-hour target is an integration-ready MVP, not a claim that every fictional company, hospital, bank, employee, patient, account, memory or life event has already been populated or clinically/financially validated.

## Verified starting point

The main-branch starting point documented PostgreSQL 16 and migrations 001–010, authenticated create/retrieve APIs, foundation/growth protection, dynamic schedules, durable async jobs and a shared async Python SDK. This sprint branch now adds migrations 011–012 for domain-labelled relationships and provenance-aware knowledge sources/chunks.

The original integration defect was that sibling plugin shims loaded Terminal's shared knowledge implementation by filesystem path. Draft PRs now replace that path with a shared HTTP SDK adapter; the changes are not merged or deployed.

The repository's own ROADMAP and PLUGIN_INTEGRATION documents explicitly mark full profile/context assembly, complete update/supersession workflows, and five-plugin integration as incomplete. Existing CI claims must be re-run before release.

## Current status (2026-12-04)

- AKC branch: migrations 001–015; PostgreSQL 16 fresh-migration CI passed.
- Data-platform CI: 75 tests passed on commit `7d3264f5`; this includes migrations 001–015, graph-wide reality-mode validation, persona profile PostgreSQL integration, seed-manifest validation and capacity-policy protection.
- Canonical domain/entity/relationship/memory taxonomy is registered in Python and tested against the domain catalogue.
- Medical and financial domains require additional read/write capabilities, including when callers have broad ordinary-domain grants.
- Relationship edges now carry a domain label.
- Core entities, facts, relationships, timeline events, memories, personality traits, style examples and schedules now carry explicit `reality_mode`.
- Source-backed knowledge has source/chunk tables, freshness/reality provenance, product-key filtering and an idempotent FAQ importer.
- The uploaded `读不舍手` FAQ is preserved byte-for-byte in the seed directory; the transactional importer and source/chunk model are ready, but it has not yet been imported into a live database.
- A protected canon seed and deterministic importer now cover the five confirmed core entities and five relationships; hospital/bank entities remain uncreated until names and affiliations are approved.
- Migration 014 stores the 300 MB FOUNDATION / 700 MB GROWTH logical budget and exposes usage views; migration 015 prevents runtime plugins from changing those budgets. Hard data-capacity rejection remains disabled.
- A bounded profile API now retrieves identity/personality/style; growth personality traits and style examples have audited write endpoints.
- Five plugin HTTP-shim PRs are open as drafts. Finance and Market CI passed. Terminal, Relationship and Medical have pre-existing pytest collection failures caused by the missing `astrbot` test dependency; compile steps passed.
- **Additional Terminal blocker:** `MemoryOpsMixin._knowledge_observe()` still calls `amo_core.knowledge_bridge`, which initializes local `KnowledgeManager`/SQLite. The shim PR does not remove this path. Its private-user/group scope semantics must be carried into the HTTP API before it can be safely replaced.
- No branch has been merged and no live AstrBot container or production database has been changed.

## Work plan

### Day 1 — freeze contracts and complete the data foundation

1. Inspect every migration, route, schema, SDK file and existing test before changing contracts.
2. Freeze canonical identifiers and domain taxonomy for:
   - identity/personality/style;
   - life timeline and episodic/semantic memory;
   - people, households and relationship graph;
   - organizations, departments, positions and corporate events;
   - hospitals, facilities, departments, clinicians, clinical workflows and research;
   - banks, branches, products, business relationships and financial records;
   - products, versions, FAQs and support knowledge;
   - schedules, jobs, assets, provenance, verification and audit.
3. Preserve one entity identity across all domains. Relationship edges connect entities; timeline events describe changes over time; facts describe assertions; memories describe owned recollections/episodes; knowledge documents describe reference material.
4. Freeze provenance, temporal precision, verification, visibility, mutability and foundation/growth rules.
5. Add schema/API contract tests and migration tests before adapting plugin clients.

### Day 2 — service integration and release gates

1. Complete bounded context retrieval: intent/task, domain, entity, time range, visibility and token scopes.
2. Complete the minimal persona/profile retrieval contract. Do not inject the whole knowledge base into prompts.
3. Ensure SDK is independent of Terminal imports and configure the same SDK contract for Terminal, Finance, Relationship, Medical and Market.
4. Add per-plugin principal/scope matrix; least privilege by default. Medical and Finance data remain isolated unless a named workflow grants a narrow cross-domain path.
5. Add idempotent write, correction/supersession and audit behavior needed for safe memory updates.
6. Run fresh PostgreSQL migration, unit, API, authorization, SDK and five-plugin compatibility tests.
7. Produce deployment/env/credential/rollback instructions. Do not change live AstrBot containers or production traffic without a separate deployment approval.

## Release gates

- [ ] Fresh PostgreSQL 16 database migrates from zero to head.
- [ ] Foundation cannot be modified by any runtime plugin token, including metadata, provenance, relations, status, revisions, export and deletion.
- [ ] Every read and write is scoped and audited.
- [ ] No plugin imports Terminal knowledge modules or opens the database directly. Terminal's active `amo_core.knowledge_bridge` local SQLite path is still outstanding; sibling shim changes alone do not satisfy this gate.
- [ ] Five plugins use the same HTTP contract and independently provisioned credentials.
- [ ] Retrieval returns provenance, verification, confidence, validity and visibility labels.
- [ ] Unknown or unavailable knowledge returns an explicit miss; no fabricated fallback facts.
- [ ] Duplicate writes/jobs are idempotent; retries and restart recovery are tested.
- [ ] Backup and restore procedure is documented and restore is verified before production cutover.
- [ ] Existing chat path remains available if AKC is unavailable (fail closed for protected reads/writes, fail open for ordinary chat with no invented facts).

## Data migration policy

- Preserve source text and original source date.
- Never promote proposed/generated content to confirmed facts automatically.
- The 2023-12-26 `读不舍手` FAQ is imported as source-backed historical material. Prices, release status, platform compatibility and development plans remain `NEEDS_VERIFICATION` until rechecked.
- Fictional corporate, hospital and bank details are tagged `FICTIONAL_PROPOSAL` until explicitly approved. No real patient records, real bank credentials or real account secrets belong in the fictional world model.
- Migrate existing AKC data by export/transform/validate/import with counts and checksums. Keep the old SQLite data read-only until reconciliation is signed off; never delete it during the 48-hour sprint.

## Naming

- Platform: Amo Knowledge Center (AKC).
- AI product/brand: AiopAmo.
- Group: 智慧幻方科技集团.
- Product knowledge, corporate knowledge, healthcare knowledge and financial knowledge are domains in AKC, not separate plugins or databases.
