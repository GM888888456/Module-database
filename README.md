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
- Runtime plugins write only to GROWTH; foundation loading uses the controlled bootstrap credential. The capacity-budget policy itself is bootstrap-only and cannot be changed by runtime plugins.
- Each plugin receives a separate token with least-privilege domain and task scopes.
- Binary media belongs in object storage; PostgreSQL stores references and metadata.

## Migration operations

Migration files are discovered dynamically from `migrations/[0-9][0-9][0-9]_*.sql`; the total is never hard-coded.

- Apply pending migrations: `python -m amo_data.migrate`
- Inspect migration state without writing: `python -m amo_data.migrate --status`

The read-only status command connects with `AMO_DATA_DATABASE_URL` and reports discovered, applied, pending, checksum-mismatched and orphaned ledger entries. It does not create `schema_migrations`, apply SQL, or alter production data. A non-zero exit code indicates pending migrations or ledger drift.

## Current verified baseline

- PostgreSQL 16 CI applies every migration discovered from the current branch from a fresh database; the read-only status command reports the exact discovered/applied/pending counts.
- PostgreSQL-backed tests exercise bearer-token authentication and sensitive-domain retrieval isolation.
- Runtime credentials cannot insert or mutate FOUNDATION records.
- APPEND_ONLY records reject runtime updates.
- Confirmation history is append-only and runtime cannot verify foundation records.
- Authenticated retrieval and create APIs exist for entities, facts, relationships, timeline events and memories.
- Dynamic schedule API and scheduler engine support IANA timezones, exceptions and SKIP/CATCH_UP policies.
- Async job API supports idempotent enqueue, scoped claim, unique lease tokens, heartbeat, completion, retry and dead-letter handling. The shared SDK includes a plugin-owned worker loop with lease heartbeats.
- Shared Python SDK is tested independently of the service database.

This is a verified development baseline, **not yet a production-ready cognitive platform**. Full update/supersession workflows, complete persona/context retrieval, plugin-side worker integration, image/voice provider adapters, outbox delivery, backup/restore, production network wiring and five-plugin integration tests remain outstanding.

See docs/ARCHITECTURE.md, docs/DATA_MODEL.md, docs/PLUGIN_INTEGRATION.md and docs/ROADMAP.md.
