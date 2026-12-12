# Amo Cognitive Data Platform
# Amo Cognitive Data Platform

> **Operational status notice — 2026-12-12**
>
> This notice supersedes older deployment statements later in this README. The latest mainline commit records that the former PostgreSQL deployment directory and `amo_data_pg` volume were no longer present on the host. The older statement that production was at migration 058 on 2026-12-06 is historical, not a verified current deployment status.
>
> The Git-tracked `db-snapshots/20261212/` directory currently contains only `README.md` and `schema.sql`. It does **not** contain `data_v4.db`, `memory.db`, `relationship.db`, or `amo_forever.db`; therefore it is not a restorable data backup. The snapshot manifest has been corrected on the WebUI recovery branch.
>
> The schema directory contains migration 066 (`066_knowledge_cross_reference_graph.sql`), but a migration number does not prove that any live database has applied it. Before recovery or deployment, verify the actual host, containers, volumes, database files, and checksums independently. Do not run migrations or restore procedures against an unverified target.


Amo 五个插件共同使用的独立认知数据底座（Private）。

**这里不是第六个插件，也不是 Terminal 的子模块。**

## Responsibility boundary

- Terminal / Finance / Relationship / Medical / Market：操作者、执行者、工具与业务流程。
- LLM：理解、推理、决策辅助和自然语言生成。
- 本仓库：统一、持久、可检索的数据源；负责事实、人物、关系、人生时间线、人格资料、知识、日程、异步任务状态、来源与审计。
- Amo orchestration：把用户消息、必要检索证据和工具结果组织给 LLM；校验 LLM 的动作请求；执行后处理和发送。

## Message flow

User event → Amo orchestration → scoped retrieval from this platform → LLM → Amo validation/tool execution/post-processing → user.

照片、语音等耗时操作通过持久化任务队列交给相应插件的后台执行器，不阻塞主对话。日程以数据库记录为准，由独立调度进程计算和触发，不把某个人的日常安排写死在代码里。

## Repository layout

- docs/: architecture, data model, plugin integration and release gates.
- migrations/: versioned PostgreSQL schema changes.
- src/amo_data/: independently deployed API, scheduler and data services.
- sdk/python/: lightweight shared async HTTP SDK for all five plugins.
- seed/: explicitly approved initial data only.
- tests/: unit tests and PostgreSQL integration tests.
- deploy/: database role initialization and deployment assets.

## Data safety

- Live database files, WAL, backups, logs, media and caches are not source artifacts and must not be committed.
- No real API tokens, passwords or private keys in Git.
- Fictional or generated details must be marked PROPOSED/UNCONFIRMED until confirmed.
- Foundation protection covers content, metadata, provenance, relations, status and verification history.
- Runtime plugins write only to GROWTH; foundation loading uses the controlled bootstrap credential.
- Each plugin receives a separate token with least-privilege domain and task scopes.
- Binary media belongs in object storage; PostgreSQL stores references and metadata.

## Current verified baseline

Latest verified mainline checkpoint: branch `mainline/db-2026-12-05`, merged into `main` via PR #6 (merge commit `b501f11`). On a disposable `pgvector/pgvector:pg16` PostgreSQL 16 database the migrations 001–051 apply from zero (`discovered=51 applied=51 pending=0 checksum_mismatch=0 orphaned_ledger=0`), a second run reports `applied_this_run=0`, and the life-history bootstrap is idempotent (the second run returns zero for every collection). Note: that checkpoint predates the active-memory series (054–058); the current mainline baseline is **058** — see the production deployment note below. The complete pytest suite — including the PostgreSQL integration tests — reports **481 passed, 0 failed, 0 skipped** (the pre-audit code commit reported 477; the four additional tests cover migration-directory fail-loud, least-privilege grants and the synthetic-family inventory split). The exact CI runs (PR #6 `pull_request` run 47535881434 and post-merge `main` push run 47536433853 for the pre-audit commit, plus the hardening follow-up) are recorded in `seed/life_history/shen_xinmo_memory_workplan.json`, which is the single evidence ledger for migration, test and deployment state.

The 0–25 life-history work plan B00–B11 is structurally complete: 81 immutable age/school/university period slots, 729 Growth coverage cells across 9 life tracks, 307 monthly slots with 5,526 monthly retrieval prompts, 9,357 daily calendar positions from 2001-05-20 to 2026-12-31, 196 age-25 daily indices, 26 canonical facts and 23 source-linked experience records. B08 adds the three-generation family graph and village social-network capture model; B09 adds the four-state interest timeline and the habit repeat-observation contract; B10 adds the eight-viewpoint retrieval contract and the integrity report.

**B11 — user-authorized fictional biography (2026-12-06).** The user explicitly authorized generating the subject's complete life story as fictional canon. The dataset lives in `seed/life_history/authorized_biography/` and contains 146 people (three generations of the paternal 沈 family and maternal 田 family, plus the partner 墨 family and 许家湾 maternal clan), 110 fuzzy-located places, 611 events (plus 27 recurring holiday/farming routines), 490 first-person memories, 370 facts, 353 relationship edges and 21 narrative documents. A memory-decay model centres on 大顶组 (贾村村), with seven distance bands whose retention falls monotonically from 0.95 (home) to 0.15 (overseas), plus time decay and a flashbulb-memory exception; every personal location is stored only as a 1–5 km fuzzy area. Everything is marked `reality_mode=FICTIONAL_CANON` (generated) or `USER_ASSERTED` (given directly by the user); it is **not real-world evidence**. Loading is idempotent via `python -m amo_data.bootstrap_authorized_biography`; a fresh load produces 267 entities, 661 timeline events, 501 memories and 1,664 retrieval projections, and a second run reports zero for every collection.

**B12 — deepening (2026-12-06).** Per the user's request to make the record more complete and human-like, the authorized dataset now adds 179 parallel-day events across 47 days (35 trade-off days, 75 causal links showing "did B instead of A → consequence → gain"), 101 knowledge items tagged by source channel (textbook / video / friend / self-taught / hearsay / official), 55 life skills, 30 communication patterns with Dejiang-dialect example lines, 37 food preferences, 21 interests and 35 geography records for places she has been to. The daily calendar was extended to 2026-12-31 (9,357 days) to align recent events; the monthly retrieval grid keeps its own 2026-12-01 cutoff. The retrieval → LLM → polish → persist → send loop and the polished-answer persistence convention are specified in `docs/RETRIEVAL_AND_POLISHED_ANSWER.md` (project capacity framing: 1024 MB total, base library 100–300 MB). The full suite passes 493 tests.

**Domain operation modules and operable console (2026-12-06).** Migration 052 adds banking
(`financial_accounts`, append-only `financial_transactions`), hospital (`health_records`
append-only, `medical_appointments`, `medications`) and company (`company_units`,
append-only `company_records`) operation tables, exposed as `/v1/finance`, `/v1/health` and
`/v1/company` with least-privilege scopes. `/v1/autonomy/state/{owner}` reads the persona
state machine for autonomous turns, and `/v1/memories/{id}/correction-group` returns the
immutable original plus its appended corrections. A neutral `/ui` console indexes every
module and deep-links into the existing `/docs` Swagger (organized by domain tags, style and
colors unchanged). The polish step is gated by `polish_gate.py` (reject-and-regenerate rather
than send formulaic prose), and `label_hygiene.py` keeps labels clean (fiction is never
marked user-confirmed-real). The full suite passes 533 tests.

The database now includes the 300 MB FOUNDATION / 700 MB GROWTH logical allocation, immutable period scaffold, audited coverage cells, append-only memory revisions and a scoped Growth-to-Foundation promotion path. The promotion SQL function is executable only by `amo_data_runtime`; user confirmation and API scopes are checked before promotion. The Python/API path is exercised by PostgreSQL integration tests.

The biography is intentionally incomplete: specific relatives, classmates, teachers, close friends, first shared book, hobbies, food preferences, cooking, daily habits, exact school dates, university course/lab details, company milestones and wedding execution details still require source-backed recollection. The next major integration step is wiring Terminal's chat-to-memory curation and topic-routed retrieval to these APIs. The code checkpoint is developed and validated on a disposable PostgreSQL 16 database; the separate production instance at `/data/amo-data-platform` is at migration **058** as of 2026-12-06 (active-memory series 054–058 applied on top of the 2026-12-05 migration-051 bootstrap baseline), and the B11 authorized-biography load is applied to production as part of the same reviewed procedure (image `amo-cognitive-data:main-f6004f0`, deployed commit `f6004f0`, `/health/ready` = `ready`, 43 OpenAPI paths; the 4 seed-confirmed coverage cells are persisted and the runtime role has no DELETE/TRUNCATE privilege); see deploy/README_DEPLOY.md and the deployment evidence recorded in the workplan. This README is not rollout approval: Terminal runtime integration and five-plugin rollout are still separate, explicit steps, and production changes must follow the reviewed deployment procedure.

See docs/ARCHITECTURE.md, docs/DATA_MODEL.md, docs/PLUGIN_INTEGRATION.md, docs/ROADMAP.md, docs/LIFE_HISTORY_SCHEMA.md, docs/LIFE_HISTORY_0_25_TEMPLATE.md, docs/KNOWLEDGE_LEARNING_PROTOCOL.md, docs/WORLD_MODEL_AND_COGNITION.md, docs/LOCAL_KNOWLEDGE_ENGINE.md, docs/RETRIEVAL_AND_POLISHED_ANSWER.md, docs/AKC_ARCHITECTURE.md, deploy/README_DEPLOY.md and the seed READMEs.


## World model and autonomous knowledge cognition

Historical development branch (now merged into `mainline/db-2026-12-05` and `main`): `feature/shen-xinmo-world-model-cognition`, based on the life-history expansion branch. Migrations 018–023 add typed world profiles, acquisition routes, source registry, curriculum concepts, atomic claims, learner interpretations and learning logs. Initial acquisition routes cover geography, history, curriculum, core sciences, law, statistics, culture, computing, medicine fundamentals, engineering, philosophy, literature, climate and agriculture.

The API exposes scoped endpoints for acquisition routes, source registration, world profiles, concepts, claims, interpretation revisions, learning logs and local concept/claim search. The Python SDK exposes corresponding methods. Search enforces visibility and excludes proposed, rejected and superseded candidates. World and knowledge records are append-only; corrections use superseding records. Foundation writes are bootstrap-protected and all records are included in the existing 300 MB / 700 MB storage accounting.

The seed contains acquisition guidance only, not an invented world encyclopedia or autobiographical travel history. Acquired sources, claims and concepts are added incrementally with jurisdiction, time applicability and provenance. The LLM must synthesize evidence in its own voice, separate fact from inference and interpretation, preserve uncertainty, and never turn knowledge about a place into a claim of personal experience.

This branch's world-model, knowledge and local-knowledge migrations (018–051) are now merged into the `mainline/db-2026-12-05` integration line and `main`, and validated from zero on PostgreSQL 16 with the pgvector extension package; the Docker Compose and CI database images use `pgvector/pgvector:pg16`. The production instance is at migration **058** as of 2026-12-06 (migration 051 was the 2026-12-05 bootstrap baseline; the active-memory series 054–058 has since been applied). Terminal runtime integration and five-plugin rollout remain separate, explicit steps.


Runtime reading and own-voice synthesis are specified in `docs/KNOWLEDGE_LEARNING_PROTOCOL.md`. The Terminal orchestrator must follow this protocol when it searches, reads, extracts evidence, reconciles disagreement, performs teach-back and writes a learner interpretation.


## Local knowledge engine

The local document corpus, zero-LLM lexical search, local synonym expansion and page/section chunk retrieval are described in [LOCAL_KNOWLEDGE_ENGINE.md](docs/LOCAL_KNOWLEDGE_ENGINE.md). The engine is self-hosted and does not fetch remote pages or call a model during import/search.
