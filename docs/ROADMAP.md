# Implementation roadmap

Status is evidence-based: a checkbox is completed only after executable verification, not merely because a file exists.

## P0 — Contract and safety baseline
- [x] Confirm repository ownership, privacy and default branch.
- [x] Define five-plugin / LLM / data-platform responsibility boundary.
- [x] Define provenance, verification, temporal and protection principles.
- [ ] Freeze API contract and generate SQL/API enum constraints from one canonical source.
- [ ] Complete threat model and permission matrix.

## P1 — Durable database core
- [x] Initial PostgreSQL schema for principals, entities, facts, relationships, timeline, schedules, jobs, assets, audit and retrieval projection.
- [x] Versioned SQL migration runner with checksums and transaction boundaries.
- [x] Foundation/growth partition metadata and database-level foundation guards.
- [x] Per-record mutability policies for core knowledge records.
- [x] Initial memory, personality, style-example and conflict tables.
- [x] Append-only verification events for user confirmation, admin confirmation, disputes and rejection.
- [x] PostgreSQL full-text retrieval projection and entity/time filters.
- [ ] Add full provenance/revision semantics to every record family.
- [x] Add memory revision lineage columns and an audited, idempotent memory-create API (migration 011; duplicate-key payload mismatch is rejected).
- [x] Run migrations against PostgreSQL 16 and add migration integration tests (001–051 apply from zero on `pgvector/pgvector:pg16`; the second run is a no-op and the ledger reports `checksum_mismatch=0 orphaned_ledger=0`; validated 2026-12-05).
- [ ] Add backup/restore automation and restore verification.
- [ ] Add conflict-safe concurrent writes and retention/compaction policy.

## P2 — API and shared SDK
- [x] Database-backed bearer authentication and per-principal scopes.
- [x] Separate migration-owner and least-privilege runtime database credentials in Compose.
- [x] Initial bounded context retrieval endpoint with visibility and proposal scopes.
- [x] Add initial authorized create APIs for entities, facts, relationships, memories and timeline events.
- [ ] Add update, correction, confirmation and supersession workflows.
- [ ] Add schema discovery, batch retrieval and API version contract tests.
- [x] Build the lightweight shared async Python SDK and plugin-owned worker loop for all five plugins.
- [x] Add explicit confirmation/review endpoint with actor, source reference and append-only verification history.
- [ ] Integrate all five plugins without importing Terminal internals.

## P3 — Async task and dynamic scheduler
- [x] Durable schema for jobs, leases, attempts, schedules, schedule executions and outbox events.
- [x] Implement atomic job claiming, unique per-claim lease tokens, heartbeat, retry/backoff and dead-letter transitions.
- [x] Implement database-driven recurrence, IANA timezone, exceptions and SKIP/CATCH_UP misfire policies.
- [ ] Add image/voice generation and delivery adapters.
- [x] Add idempotent job enqueue, completion/failure outbox events and PostgreSQL lease-reclaim tests.
- [ ] Add plugin-side callback/outbox delivery integration tests.

## P4 — Cognitive knowledge
- [x] Initial generic entity/fact/relationship/timeline model.
- [x] Initial personality trait, memory and style-example storage tables.
- [ ] Complete structured family/education/social relationship workflows.
- [ ] Add profile/personality retrieval and context assembly contracts.
- [ ] Add year/term/month/day precision validation and timeline conflict detection.
- [ ] Add food, cooking, preferences, habits and skills workflows.
- [x] Add append-only user confirmation/rejection/dispute history.
- [ ] Add candidate learning and anti-repetition retrieval.

## P5 — Operations and integration
- [x] Initial container build and isolated PostgreSQL/API Compose topology.
- [x] Liveness and database readiness endpoints.
- [x] Run Python compile, pytest and PostgreSQL 16 migrations/integration tests in CI (historical checkpoint: 48 tests on feature/shen-xinmo-life-history commit adee794, 2026-12-05; superseded by the validated 001–051 mainline, current baseline 481).
- [ ] Add Ruff and Docker image build checks in CI.
- [ ] Add metrics, structured logs and tracing.
- [ ] Configure the real AstrBot/Amo container network without changing existing services.
- [ ] Add secret rotation, encryption, least-privilege deployment and operational runbooks.
- [ ] Run load, concurrency, failure and recovery tests.

## Release gate

Do not call this production-ready until:
1. all migrations pass against a fresh PostgreSQL instance;
2. runtime credentials cannot create or mutate protected foundation records;
3. all reads/writes are audited with provenance;
4. API tests cover cross-plugin and cross-visibility access;
5. async jobs and dynamic schedules survive restart and duplicate delivery;
6. five-plugin integration tests pass;
7. backup restore has been demonstrated.


## P4.1 — Life-history and company product knowledge
- [x] Add migration 012 life-history stage/track/category metadata, age-band coverage ledger and append-only coverage audit (PostgreSQL 16 CI passed; applied in production as part of the 001–051 chain).
- [x] Add confirmed沈心沫 profile/education seed, Japanese proficiency and company role, plus a 63-cell coverage ledger (4 USER_CONFIRMED / 59 UNKNOWN) with automated contract tests.
- [x] Integrate structured life-history fields into API schemas, write routes and retrieval evidence; add stage/track/category/age-month retrieval filters.
- [x] Add scoped coverage initialize/read/update APIs, provenance gates, immutable history and no-delete protection (verified by contract tests; current baseline: 481 passed on the validated 001–051 chain).
- [x] Add idempotent, bootstrap-role-only seed loader for confirmed profile facts, relationship graph, retrieval projections and 63 age-band × life-track coverage cells (59 UNKNOWN; 4 USER_CONFIRMED cells: 0–2 and 3–5 FAMILY_HOME, plus age-25 RELATIONSHIPS and MAJOR_TURNING_POINTS); verify reruns in PostgreSQL CI.
- [ ] Add transactional chat-learning workflow for candidate extraction, conflict detection, confirmation and revision lineage.
- [x] Create a machine-readable age 0–25 coverage ledger with age-band × life-track states; empty slots remain UNKNOWN, not fabricated memories (seed/life_history/shen_xinmo_coverage.json, 63 cells; the bootstrap persists all 4 USER_CONFIRMED cells).
- [ ] Populate only sourced memories; record provenance, time precision, participants, visibility, confidence and verification for every event.
- [ ] Build structured family, school, friendship, education, work and relationship entity/edge workflows.
- [x] Add user-confirmed childhood-friends-to-spouses arc, shared-reading milestone, vocational/high-school split, Japan study and age-25 return/marriage as source-backed relationship seed.
- [x] Add separate interests/skills inventory and full Chinese wedding memory framework; unprovided hobbies and wedding specifics remain UNKNOWN/PROPOSED.
- [ ] Add completeness reporting that distinguishes coverage from confirmed evidence and surfaces unresolved conflicts.
- [ ] Register 智慧幻方科技集团 as the organization entity and 读不舍手 as its reading-software product entity; record the user-confirmed development/ownership relationship with provenance.
- [ ] Ingest the supplied 读不舍手 manual and FAQs as topic-sized, versioned product knowledge records with source references and platform applicability.
- [ ] Resolve conflicting product documents by effective date and platform scope; keep superseded statements auditable.
- [ ] Add natural-voice response tests: no generic assistant/customer-service framing, no canned support language, no invented product capability or unsupported personal action.
- [ ] Verify Terminal retrieval scopes and prompt assembly so product knowledge is available in private/group contexts only where authorized, without injecting the entire manual on every turn.

These items are not complete merely because this section exists. The 0–25 biography is currently an incomplete evidence-collection task: 23 source-backed experience/background records exist, but most capture positions remain empty. It is not a populated or complete life history.


## P4.1 — Confirmed 0–25 life-history foundation
- [x] Recover and seed the confirmed沈心沫 identity, education sequence, Japanese proficiency and founder/president role.
- [x] Add the 81-period / 729-track 0–25 capture scaffold with UNKNOWN empty cells.
- [x] Add the childhood-friends-to-spouses relationship arc, shared reading, post-middle-school education divergence, Japan study and age-25 return/marriage.
- [x] Add a complete Chinese wedding memory framework, clearly separated into confirmed style and PROPOSED ceremony details.
- [x] Add interest/skill inventory with explicit UNKNOWN categories; do not infer programming proficiency from degree direction.
- [x] Add migrations 012–013, unknown temporal precision, life-history retrieval filters and scoped coverage APIs.
- [x] Add an idempotent bootstrap loader; PostgreSQL integration tests verify 9 entities, 11 facts, 8 relationships, 11 memories and 63 coverage cells (4 USER_CONFIRMED / 59 UNKNOWN).
- [ ] Populate remaining childhood, family/village network, school classes/teachers/classmates/close friends, food, cooking, habits and interests from actual source memories.
- [ ] Build chat-to-memory extraction, duplicate/conflict detection, user confirmation, append-only revision and transactional coverage updates.
- [ ] Connect Terminal context assembly and the five plugins to life-history retrieval; do not inject the full biography into every prompt.


## P4.2 — Life texture and experience depth
- [x] Add a structured life-domain capture model spanning family/village, school, reading, language, computing, arts, sports, food, routines, aesthetics, social behavior, relationships, marriage, travel and entrepreneurship.
- [x] Separate confirmed identity/life anchors from unknown experience domains; preserve evidence status and source references.
- [x] Define experience-record requirements for time precision, participants, location, first-person recollection, source, confidence, visibility and revision lineage.
- [x] Define retrieval routing so questions about childhood, interests, education, relationships, daily life and company history retrieve only relevant domain evidence.
- [ ] Populate concrete hobbies, food preferences, cooking, daily habits, personality behaviors and lived experiences only from user-confirmed recollections.
- [ ] Add candidate extraction, confirmation UI/workflow and transactional writes from chat into canonical PostgreSQL.
- [ ] Add a completeness report separating confirmed event counts from domain coverage and unresolved unknowns.


## P4.3 — Family and school social graph capture
- [x] Add a three-generation family-network scaffold for parents, grandparents, collateral relatives, in-laws, village kin and neighbors.
- [x] Distinguish paternal/maternal branches, blood relations, in-laws, village kin and non-kin social ties.
- [x] Add school-network capture for the four confirmed institutions, with term precision through high school and month precision at university.
- [x] Add capture fields for class teachers, subject teachers, desk mates, classmates, close friends, clubs, coursework and campus experiences.
- [ ] Populate actual family names, kinship edges, village ties, class rosters, teachers, desk mates and close friends only from user-confirmed sources.


## P4.4 — Source-backed experience ledger
- [x] Consolidate the currently confirmed childhood, shared-reading, education, language, entrepreneurship, product and marriage experiences into a source-linked event ledger.
- [x] Preserve event-specific time precision, participants, source-seed pointers and unresolved details.
- [x] Add topic retrieval hints so relevant experiences can be retrieved without injecting the full biography.
- [x] Connect the ledger to the canonical PostgreSQL bootstrap/retrieval projection and verify idempotent loading (23 ledger events projected into `timeline_events`; rerun is a no-op).
- [ ] Add an incremental memory-write path that turns newly confirmed chat details into append-only events and coverage updates.


## P4.5 — Append-only memory correction lifecycle
- [x] Add a revision endpoint for Growth memories; preserve prior payloads and keep the prior confirmed memory active until the candidate is explicitly confirmed.
- [x] Enforce same-owner/same-domain revisions, source references, PROPOSED-only candidates, stable idempotency keys and one successor per revision.
- [x] Add Python SDK support, PostgreSQL-backed confirmation-flow tests and request-contract tests.
- [x] Extend migration ledger to 014 and document revision/retrieval behavior.
- [x] Confirm latest CI including PostgreSQL integration and revision endpoint tests (477 passed / 0 failed / 0 skipped on PR #6 `pull_request` run 47535881434 and post-merge `main` push run 47536433853 for the pre-audit commit; 481 passed after the audit hardening; revision integration tests in tests/test_postgres_integration.py).
- [ ] Integrate the revision flow into Terminal's memory curation pipeline; corrections must be explicitly distinguished from new unrelated memories.
- [x] Run migration 014 (and the full 001–051 chain) plus integration tests in a disposable PostgreSQL environment before any production rollout (validated 2026-12-05; production upgraded to 051).


## P4.6 — Fixed/growth capacity enforcement
- [x] Encode the agreed 1 GB decimal allocation as 300 MB FOUNDATION and 700 MB GROWTH.
- [x] Add baseline accounting for existing canonical records and retrieval projections.
- [x] Enforce per-partition capacity inside the write transaction and append immutable accounting events.
- [x] Prevent runtime quota changes and partition reassignment.
- [x] Validate migration 015 and capacity-trigger behavior in disposable PostgreSQL CI.
- [ ] Add an authenticated storage-usage reporting endpoint and operational alerts before production rollout.


## P4.7 — Persisted period-level timeline
- [x] Preserve the exact 81-period scaffold from birth through age 25.
- [x] Persist 9 parallel life tracks per period (729 auditable coverage cells).
- [x] Keep fixed period definitions in FOUNDATION and progress metadata in audited GROWTH.
- [x] Make bootstrap idempotent without resetting any already populated coverage cell.
- [x] Add authenticated read/update APIs for period-level coverage with owner validation, confirmation scopes and append-only audit history.
- [ ] Connect period-level coverage reads and updates to Terminal's memory curation pipeline.
- [x] Validate migration 016 and the 81/729 bootstrap in disposable PostgreSQL CI.


## P4.8 — Fixed personality and chat-voice foundation
- [x] Recover the user's previously confirmed 沈心沫 temperament, relationship mode, public/work modes, voice and privacy constraints.
- [x] Store 14 context-sensitive personality/voice traits as immutable FOUNDATION records with provenance.
- [x] Bootstrap traits idempotently into personality_traits and retrieval_documents.
- [x] Keep prompt payload minimal and route detailed personality through context retrieval.
- [ ] Add Terminal-side context selection for private spouse chat, group chat and serious work mode.
- [ ] Collect real, user-confirmed style examples; do not fabricate sample chat history.


## P4.9 — Verified Growth-to-Foundation promotion
- [x] Keep all ordinary chat-created memories in append-only GROWTH until explicitly verified.
- [x] Add a scope-checked, idempotent promotion endpoint targeting a specific 0–25 period and life track.
- [x] Promote by creating a new immutable Foundation revision; preserve and supersede the Growth source rather than mutating it.
- [x] Link the new record to period coverage and append audit history.
- [x] Validate migrations 001–017 and end-to-end confirmation/promotion in disposable PostgreSQL CI (historical checkpoint: 96 tests on commit af57e2aa; superseded by the validated 001–051 mainline, current baseline 481).
- [ ] Wire Terminal memory curation to call verification and promotion only after explicit user confirmation.


## P4.10 — World model and autonomous knowledge cognition

- [x] Define the graph-oriented world model, acquisition/verification workflow and own-voice expression contract.
- [x] Validate migration 018 world profiles, source registry, concept graph, atomic claims, learner interpretations and learning logs on PostgreSQL 16.
- [x] Validate migrations 019–021: Foundation protection, full-text indexes, visibility and storage accounting reconciliation.
- [x] Validate migrations 022–023: everyday-life source routes and subject-level textbook acquisition routes.
- [x] Execute static contract/schema tests for world profiles, source registration, concepts, claims, interpretations, learning logs and visibility-aware search (route registration + Pydantic validation + source-level visibility assertions; live HTTP + PostgreSQL integration tests for these endpoints remain to be added).
- [x] Execute SDK tests and full existing regression suite (481 tests pass with a disposable PostgreSQL 16 database).
- [ ] Review API permission behavior with actual least-privilege tokens and private/group boundary tests.
- [ ] Add claim confirmation, conflict-resolution and supersession workflows with append-only audit history.
- [ ] Add source fetch adapters, licensed document extraction, PDF/object-store references and checksum validation.
- [ ] Add curriculum concept-map ingestion by country, grade, subject and edition; do not bulk-copy complete textbooks.
- [ ] Populate real geography/history/world entities incrementally from authoritative sources with time-scoped facts.
- [ ] Integrate topic-routed world/knowledge retrieval into Terminal context assembly with a strict token budget.
- [ ] Add own-voice synthesis evaluations: evidence fidelity, source attribution, no verbatim copying, fact/inference separation, uncertainty calibration and no invented personal experience.
- [ ] Add source freshness checks and correction workflows for changing administrative divisions, laws, policies, statistics and current events.

These subsystems are merged into `mainline/db-2026-12-05` and `main`: migrations 018–051 apply from zero on PostgreSQL 16 (pgvector/pgvector:pg16) and the full suite passes (481 passed / 0 failed / 0 skipped after audit hardening). The remaining open checkboxes in this section are the items still unverified at runtime (least-privilege/private-group boundary review, Terminal integration, source-fetch adapters, and own-voice evaluations).


## P4.11 — Runtime knowledge reading and synthesis

- [x] Specify question classification across stable, jurisdiction-bound, time-sensitive, autobiographical and interpretive knowledge.
- [x] Specify source-route selection, source metadata, atomic claim extraction and conflict handling.
- [x] Specify teach-back checks: simple explanation, mechanism, novel example, boundary/counterexample and uncertainty.
- [x] Specify own-voice expression rules and prohibit invented personal experience or fabricated reading history.
- [x] Specify persistence boundaries for sources, concepts, claims, world profiles, interpretations and learning logs.
- [ ] Integrate the protocol into Terminal context assembly and tool orchestration.
- [ ] Add automated answer evaluations for evidence fidelity, independent synthesis, citation fidelity, jurisdiction/time correctness and natural conversational expression.
- [ ] Add real source-fetch adapters with access date, canonical URL, page/section locators and checksums.
- [x] Validate all new and existing tests on a disposable PostgreSQL 16 database before considering merge or production rollout.


## P4.12 — Local-first knowledge engine

- [x] Add original document storage with SHA-256 and parser provenance.
- [x] Add deterministic local parsers for TXT/Markdown/CSV/JSON/XML/HTML/PDF text layer/DOCX/EPUB.
- [x] Add deterministic chunks with page/section/character locators.
- [x] Add PostgreSQL FTS/trigram local search with explicit zero-LLM/zero-remote-fetch contract.
- [x] Add local, source-backed synonym lexicon and permission-scoped management.
- [x] Add document chunk retrieval for source verification.
- [x] Add permission-scoped download of original source bytes.
- [ ] Add bounded local OCR for scanned PDFs/images.
- [x] Add local Jieba Chinese tokenizer for import and query segmentation.
- [ ] Build a Chinese search-quality benchmark corpus and tune ranking.
- [ ] Evaluate optional self-hosted embedding model without outbound query traffic.
- [ ] Add Terminal UI for import, search, source preview and index health.
- [x] Run migrations and API tests on disposable PostgreSQL 16 before merge/deployment (001–051 + 481 passed).



## P4.13 — Local semantic retrieval
- [x] Add an optional CPU-only sentence-transformers encoder that loads from a pre-provisioned local directory with network downloads disabled.
- [x] Add a separate append-only pgvector table so semantic vectors never mutate source chunks.
- [x] Add scoped batch indexing and cosine-neighbour search endpoints with explicit zero-LLM/zero-remote-fetch contracts.
- [x] Keep semantic dependencies optional; lexical Jieba/FTS/trigram retrieval remains available independently.
- [ ] Provision the BGE-small-zh-v1.5 model directory on the target host and validate model loading in offline mode.
- [x] Apply migration 026 against PostgreSQL 16 with pgvector installed (part of the validated 001–051 chain; image pgvector/pgvector:pg16).
- [ ] Run semantic retrieval quality benchmarks against paraphrase and concept-level Chinese queries; tune hybrid lexical/vector ranking from measured results.
- [x] Run the full test suite and migration integration tests before merge/deployment.

Semantic retrieval code and migration 026 are merged and validated on PostgreSQL 16 with pgvector. The layer is not operational on a host until the BAAI/bge-small-zh-v1.5 model directory is provisioned locally via `AMO_DATA_LOCAL_EMBEDDING_MODEL_PATH`; the semantic endpoints fail closed with HTTP 503 otherwise.

## P4.14 — Mainline DB integration and deployment hardening (2026-12-05)

- [x] Merge the Akc-only migrations into the mainline numbering as 047–051 without creating duplicate tables, views or a second source of truth.
- [x] Keep the migration runner's session advisory lock, SHA-256 checksums, per-migration transaction and dynamic discovered/applied/pending/orphaned ledger.
- [x] Fix container migration discovery: after `pip install .` the package lives in site-packages and `parents[2]/migrations` resolves outside the image, so `python -m amo_data.migrate` silently applied 0 migrations. Discovery now falls back through `AMO_DATA_MIGRATIONS_DIR`, the source tree, `/app/migrations` and the working directory, and fails loudly when none exists.
- [x] Provision least-privilege runtime-role privileges after migrations (`python -m amo_data.grant_runtime`): grant business tables/views/sequences, keep `schema_migrations` read-only for the runtime role, and set default privileges for future objects.
- [x] Wire the privilege provisioning into `docker-compose.yml` and CI so deployment and CI exercise the same path.
- [x] Validate the whole chain on a disposable PostgreSQL 16 database: migrate from zero (twice), grant, bootstrap twice (second run all zero), 481 tests passing including PostgreSQL integration.
- [ ] Add automated backup/restore verification for the deployment host.
- [ ] Add Ruff and Docker image build checks in CI.

## Suggested follow-ups (not yet executed)

- CI `push` triggers currently cover `main` and `feature/shen-xinmo-world-model-cognition` only; pull requests are triggered for all branches. Consider adding `mainline/db-2026-12-05` (or `mainline/**`) so direct pushes to the integration line also run CI.
- Add live HTTP + PostgreSQL integration tests for the world/knowledge endpoints (the current tests are static contract/schema coverage).

## P4.15 — User-authorized fictional biography (2026-12-06)

The user (墨辞烟) explicitly authorized generating 沈心沫's complete life story as fictional canon. It is stored separately from the evidence-backed seeds and marked `FICTIONAL_CANON`/`USER_ASSERTED`; it must never be presented as real-world verification.

- [x] Add a declarative dataset schema (`seed/life_history/authorized_biography/SCHEMA.md`), manifest, and 29 shard files for people, kinship, places, events, memories, facts, routines and narrative documents.
- [x] Generate three generations of the paternal 沈 and maternal 田 families plus the partner 墨 family and 许家湾 maternal clan (146 people, 353 relationship edges).
- [x] Generate the hometown memory map centred on 贾村村大顶组: 110 places with fuzzy coordinates and 7 monotonic distance-decay bands (0.95 → 0.15), plus time decay and a flashbulb-memory exception (`memory_decay_model.json`).
- [x] Generate primary/middle/high school life with classes, teachers, classmates and close friends; university in Japan; the 智慧幻方 founding motivation, 读不舍手 product and AiopAmo model decision chain.
- [x] Generate the partner's intertwined life (grandmother's death, the 初二 hand injury, two-finger typing, eight cuisines, recent Jinhua work) from user-provided canon plus authorized server research.
- [x] Add `python -m amo_data.bootstrap_authorized_biography`: deterministic UUIDs, GROWTH/APPEND_ONLY writes, reality_mode, event participants/time bounds, day links, retrieval projections and one-way coverage updates; the second run returns zero for every collection.
- [x] Add contract tests and a transactional PostgreSQL integration test; the full suite passes 492 tests on a disposable PostgreSQL 16 database.
- [x] Load B11 into the production instance (deployed 2026-12-06, image `amo-cognitive-data:main-8cd0cab`; idempotent second run all-zero).

## P4.16 — Authorized biography deepening, parallel days and polished-answer loop (2026-12-06, B12)

The user asked for a more complete, human-like life record and defined the runtime loop:
the plugin retrieves from the database, the LLM answers, the **polished** answer is saved
back to the database, and the same polished text is sent to the user. Project capacity
framing: **1024 MB total**, base/foundation library targeting 100–300 MB.

- [x] Add per-day parallel events with trade-offs and causal chains (`events_parallel.json`): 179 events across 47 parallel days, 35 trade-off days (74%), 75 causal links; "did B instead of A → concrete consequence → concrete gain", including cross-shard links into existing childhood/school/uni/career events.
- [x] Add knowledge source channels (`knowledge_school.json` now 101 items): TEXTBOOK 77 / VIDEO 8 / SELF 7 / FRIEND 4 / HEARSAY 3 / OFFICIAL 2 — knowledge from textbooks, videos, friends and self-learning, not just textbooks.
- [x] Add life skills (`life_skills.json`, 55), communication patterns (`communication.json`, 30, with Dejiang-dialect example lines), food preferences (`food.json`, 37, 酸菜鱼=LOVE/USER_ASSERTED) and interests (`interests_detail.json`, 21).
- [x] Add geography knowledge (`geography.json`, 35): region/terrain/climate/landmarks/distance for places she has been to, with fuzzy coordinates and knowledge channel, so the LLM can tell her the geography of a place.
- [x] Define the retrieval → LLM → polish → persist → send contract and the polished-answer persistence convention (`docs/RETRIEVAL_AND_POLISHED_ANSWER.md`): `memory_type='ASSISTANT_RESPONSE'`, GROWTH / UNCONFIRMED / `reality_mode='TOOL_OBSERVED'`, idempotency key, provenance to evidence; zero migration needed.
- [x] Extend the daily calendar to 2026-12-31 (9,357 days) so B12 events through 2026-12-06 align with the calendar; the monthly retrieval grid keeps its own 2026-12-01 cutoff.
- [x] Loader writes causal links to `life_history_event_causality` and same-day `CONCURRENT_WITH` relations to `life_history_event_relations`; second run returns zero for every collection.
- [ ] Load B12 into the production instance and verify retrieval of parallel-day, knowledge-channel and geography records (pending this change's deployment).
- [ ] Wire the Terminal/AstrBot plugin to the retrieval → LLM → polished-answer loop (separate explicit step; see E3 readiness report).

## P4.17 — Domain operation modules, operable web UI, polish gate, label hygiene (2026-12-06)

The user asked for complete operational interfaces for banking / hospital / company, an
operable web UI that keeps the existing docs styling, a strict anti-formulaic polish gate,
clean labels, and an immutable-records-plus-correction-group model.

- [x] Migration 052 domain operation modules: `financial_accounts` / `financial_transactions` (append-only ledger), `health_records` (append-only) / `medical_appointments` / `medications`, `company_units` / `company_records` (append-only), each with capacity, foundation and append-only triggers.
- [x] Domain operation APIs: `/v1/finance` (accounts, transactions, balance), `/v1/health` (records, appointments, medications), `/v1/company` (units, records) with least-privilege scopes and machine-readable errors.
- [x] `/v1/autonomy/state/{owner_entity_id}`: reads the persona state machine (open/blocked/paused threads, today's activity, recent transitions) for scheduled or event-driven autonomous turns.
- [x] `/v1/memories/{id}/correction-group`: immutable original plus appended corrections (the comparison group) with effective verification and an active marker.
- [x] `/ui` operable web console (neutral styling matching the FastAPI docs) and `/docs` Swagger organized by domain tags — existing style and colors unchanged.
- [x] `polish_gate.py`: fail-closed anti-八股文 gate — assistant/customer-service/retrieval framing hard-blocked, formulaic structure blocked over threshold; reject and regenerate rather than send formulaic prose.
- [x] `label_hygiene.py`: clean vocabulary + contradiction rules; `FICTIONAL_CANON` must not carry `CONFIRMED_BY_USER`/`OBSERVED`; idempotent `clean_database` (temporarily disables the mutability trigger); the biography loader cleans on load.
- [x] Full suite: 533 tests pass on a disposable PostgreSQL 16 (migrations 001–052).
- [ ] Deploy 052 + domain modules to production and run the one-time label cleaning (pending).
