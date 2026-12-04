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

Latest verified life-history checkpoint: commit `adee794b0aa8db89e5e03d9401b276a1461afbf8`. GitHub Actions run `47450551272` passed: PostgreSQL 16 applied migrations 001–013, Python compile passed, and **48 tests passed** (one non-failing warning). These are CI results only; migrations and seed data have not been applied to production.

The initial confirmed profile, relationship history and wedding memory framework are represented in versioned seed files. The 0–25 capture scaffold has 81 periods and 729 life-track cells. Of the 63 age-band × track coverage cells, two (age 25 relationships and major turning points) are user-confirmed; the remaining 61 are UNKNOWN. The bootstrap command can load the confirmed profile, relationship and wedding memories idempotently, but it has not been run against production.

This is a verified development baseline, **not yet a production-ready cognitive platform**. The detailed 0–25 life-history corpus remains incomplete. Food/cooking, habits, family network, classmates, teachers, close friends and specific school memories still need source-backed detail. Chat-to-memory extraction, conflict review, user confirmation/revision workflow, Terminal retrieval integration and five-plugin integration remain outstanding.

See docs/ARCHITECTURE.md, docs/DATA_MODEL.md, docs/PLUGIN_INTEGRATION.md and docs/ROADMAP.md.
