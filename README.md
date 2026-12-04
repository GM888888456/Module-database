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

照片、语音等耗时操作进入持久化异步任务队列，不阻塞主对话。日程以数据库记录为准，由调度器解释和触发，不把某个人的日常安排写死在代码里。

## Repository layout

- docs/: architecture, data model, integration contract and release gates.
- migrations/: versioned PostgreSQL schema changes.
- src/amo_data/: independently deployed API/service code.
- seed/: explicitly approved initial data only.
- tests/: unit tests and PostgreSQL integration tests.
- deploy/: database role initialization and deployment assets.

## Data safety

- Live database files, WAL, backups, logs, media and caches are not source artifacts and must not be committed.
- No real API tokens, passwords or private keys in Git.
- Fictional or generated details must be marked PROPOSED/UNCONFIRMED until confirmed.
- Foundation protection covers payload, metadata, provenance, relationships, status, revision and deletion.
- Runtime plugins write only to GROWTH; foundation loading uses the controlled bootstrap credential.
- Each plugin receives a separate token with domain-specific least-privilege scopes.

## Current verified baseline

- PostgreSQL 16 schema migrations 001–007 applied successfully in CI.
- 13 unit and database integration tests passed on commit 9df6f8b.
- Verified runtime credentials cannot insert or mutate FOUNDATION records.
- Verified APPEND_ONLY records reject runtime updates.
- Initial authenticated retrieval and create APIs exist for entities, facts, relationships, timeline events and memories.

This is a verified development baseline, **not yet a production-ready cognitive platform**. The shared SDK, full update/confirmation lifecycle, dynamic scheduler, async workers, complete retrieval/index synchronization, backups, five-plugin network integration and production recovery tests remain outstanding.

See docs/ARCHITECTURE.md, docs/DATA_MODEL.md, docs/PLUGIN_INTEGRATION.md and docs/ROADMAP.md.
