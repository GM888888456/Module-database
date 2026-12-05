# Amo Cognitive Data Platform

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

Latest verified life-history expansion checkpoint: PR #4 draft, branch `feature/shen-xinmo-life-history-expansion`, commit `af57e2aaeb386d01c775538675e997aa49b9552d`. GitHub Actions run `47461658284` passed on PostgreSQL 16: migrations 001–017 applied, Python compile passed, and **96 tests passed** (one non-failing dependency warning). This is a CI result only; no migration or seed bootstrap has been applied to the production database.

The current scaffold contains 81 immutable age/school/university periods and 729 Growth coverage cells across 9 life tracks. The school sequence is 梅子小学 → 复兴中学 → 铜仁一中 → 御茶水女子大学 (information-science/computing direction); the capture precision is annual before primary school, term-based through high school and month-based at university. The 63-cell coarse age-band ledger remains as a summary layer. Confirmed anchors and source-linked experience records are separated from unknowns; blank capture slots are not autobiographical facts.

The database now includes the 300 MB FOUNDATION / 700 MB GROWTH logical allocation, immutable period scaffold, audited coverage cells, append-only memory revisions and a scoped Growth-to-Foundation promotion path. The promotion SQL function is executable only by `amo_data_runtime`; user confirmation and API scopes are checked before promotion. The Python/API path is exercised by PostgreSQL integration tests.

This remains a **development checkpoint, not a production deployment**. The biography is intentionally incomplete: specific relatives, classmates, teachers, close friends, first shared book, hobbies, food preferences, cooking, daily habits, exact school dates, university course/lab details, company milestones and wedding execution details still require source-backed recollection. The next major integration step is wiring Terminal's chat-to-memory curation and topic-routed retrieval to these APIs. Do not deploy or run migrations against production until the migration plan, database role setup, backups and rollout are explicitly reviewed.

See docs/ARCHITECTURE.md, docs/DATA_MODEL.md, docs/PLUGIN_INTEGRATION.md and docs/ROADMAP.md.


## World model and autonomous knowledge cognition

Development branch: `feature/shen-xinmo-world-model-cognition`, based on the life-history expansion branch. Migrations 018–023 add typed world profiles, acquisition routes, source registry, curriculum concepts, atomic claims, learner interpretations and learning logs. Initial acquisition routes cover geography, history, curriculum, core sciences, law, statistics, culture, computing, medicine fundamentals, engineering, philosophy, literature, climate and agriculture.

The API exposes scoped endpoints for acquisition routes, source registration, world profiles, concepts, claims, interpretation revisions, learning logs and local concept/claim search. The Python SDK exposes corresponding methods. Search enforces visibility and excludes proposed, rejected and superseded candidates. World and knowledge records are append-only; corrections use superseding records. Foundation writes are bootstrap-protected and all records are included in the existing 300 MB / 700 MB storage accounting.

The seed contains acquisition guidance only, not an invented world encyclopedia or autobiographical travel history. Acquired sources, claims and concepts are added incrementally with jurisdiction, time applicability and provenance. The LLM must synthesize evidence in its own voice, separate fact from inference and interpretation, preserve uncertainty, and never turn knowledge about a place into a claim of personal experience.

This branch is still a development draft. CI and PostgreSQL 16 migration validation are required before any production migration or Terminal runtime integration.


Runtime reading and own-voice synthesis are specified in `docs/KNOWLEDGE_LEARNING_PROTOCOL.md`. The Terminal orchestrator must follow this protocol when it searches, reads, extracts evidence, reconciles disagreement, performs teach-back and writes a learner interpretation.


## Local-first knowledge corpus

The default retrieval engine is self-hosted PostgreSQL. Documents are imported into `knowledge_documents`, split deterministically into source-located chunks, and indexed with PostgreSQL full-text search plus trigram matching. Original files, checksums, source metadata, visibility and page/section locators are retained locally. The API's `/v1/knowledge/local-search` endpoint performs database-only retrieval and reports `llm_calls=0` and `remote_fetches=0`. It does not call cloud search, hosted embeddings or an LLM. Scanned PDFs are rejected with an explicit local-OCR-required result; no cloud OCR fallback is allowed.

Supported import formats: TXT, Markdown, HTML, XML, CSV, JSON, DOCX, EPUB and text-based PDF. Current import limit: 25 MiB per file.


## Local knowledge engine

The local document corpus, zero-LLM lexical search, local synonym expansion and page/section chunk retrieval are described in [LOCAL_KNOWLEDGE_ENGINE.md](docs/LOCAL_KNOWLEDGE_ENGINE.md). The engine is self-hosted and does not fetch remote pages or call a model during import/search.
