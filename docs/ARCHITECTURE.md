# Amo Cognitive Data Platform

## Mission

This repository contains the shared, independently deployed cognitive data platform used by all five Amo plugins. It is not a sixth plugin and it is not owned by Terminal.

- Amo plugins are operators and executors.
- The LLM is the reasoning and language-generation brain.
- This platform is the durable, queryable source of facts, relationships, memories, schedules, knowledge and asynchronous task state.
- The platform never decides what the LLM should think. It retrieves scoped evidence and records authorized changes.

## Canonical message flow

1. An adapter receives a user event and gives it to Amo orchestration.
2. Amo classifies intent, actor, conversation scope and required capabilities.
3. Amo calls the context retrieval API with a structured retrieval request.
4. The platform authenticates the calling plugin, applies server-side policy, retrieves relevant records and returns evidence with provenance, confidence, temporal validity and visibility.
5. Amo builds the bounded LLM request from the incoming message, policy instructions and retrieved evidence.
6. The LLM returns a candidate response or a structured tool/action request.
7. Amo validates requested actions and executes them through the appropriate plugin.
8. Amo may call the platform again to verify facts or retrieve fresh execution results.
9. Amo applies output policy, factual consistency checks and persona style, then sends the response.
10. Authorized durable facts, events and task outcomes are written back with provenance and audit history.

The platform is not placed in the critical path as a synchronous dependency for every possible operation. Retrieval is called when the task needs context. Timeouts and circuit breakers must fail safely: no invented facts are substituted when retrieval is unavailable.

## Deployment boundaries

- PostgreSQL: canonical durable store, relational graph, timeline, schedules, task state, audit and full-text search.
- Cognitive Data API: stateless authenticated HTTP interface used by all five plugins.
- Plugin-owned background executors: claim only their authorized job types through the API, execute work in the responsible Amo module and report completion; image/voice generation and delivery never block the chat request.
- Scheduler: creates due jobs from database-defined schedules; no persona routine or fixed daily schedule is compiled into code.
- Optional vector index: adapter behind the retrieval interface. It is additive; relational and full-text retrieval must work without embeddings.
- Object storage: binary images/audio/documents. Store object keys and metadata in PostgreSQL, not large binary payloads in Git.

Current subsystems built on these boundaries:
- World model / knowledge cognition: migrations 018–023, documented in WORLD_MODEL_AND_COGNITION.md and KNOWLEDGE_LEARNING_PROTOCOL.md.
- Local knowledge engine and optional local semantic retrieval: migrations 024–026, documented in LOCAL_KNOWLEDGE_ENGINE.md.
- Unified AKC domain integration: documented in AKC_ARCHITECTURE.md.
- Life-history provenance and evidence intake: migrations 027–051, documented in LIFE_HISTORY_SCHEMA.md.

## Core design rules

1. One canonical data model and one migration history.
2. No plugin-specific copy of canonical facts.
3. No hard-coded personal timeline, family tree, daily routine, classmate list or schedule.
4. Every fact has provenance, confidence, verification status, visibility, mutability and temporal metadata.
5. A proposed/generated detail is never silently promoted to user-confirmed fact.
6. Permission checks are server-side and cover content, metadata, provenance, relations, status, revisions, exports and deletion.
7. The client cannot self-assert actor identity, trust level or permission scope.
8. Foundation identity is protected by server policy, not by prompt wording.
9. Corrections create revisions; destructive changes are audited and normally tombstoned.
10. Retrieval is task-scoped, ranked and bounded. Never inject the entire database into an LLM prompt.
11. Schedules are data. Scheduler code interprets schedule definitions; it does not contain Amo's personal timetable.
12. Async jobs are durable, idempotent, retryable and observable.
13. All five plugins use the same API contract and authentication model.
14. API versioning and backward-compatible migrations are required.

## Storage model

PostgreSQL is the production source of truth. The first migration creates generic records and typed domain tables for entities, facts, relationships, timeline events, schedules, jobs, assets, audit events and retrieval documents. SQLite may be used for isolated unit tests only; it is not a production multi-plugin shared database.

The logical 1 GB planning budget is a content-allocation policy, not a target to fill with fabricated content:
- 300,000,000 bytes (30%) protected foundation allocation.
- 700,000,000 bytes (70%) growth allocation.
These are decimal content-budget units. PostgreSQL indexes, row overhead, WAL, backups and binary object storage are accounted for separately. The initial schema records the partition boundaries, but byte-accurate quota metering/enforcement is a later operations milestone. Unused capacity remains unused.

## Retrieval contract

A retrieval request carries task type and query, known entity IDs or names, time range and temporal precision, conversation and visibility scope, desired domains and maximum result/token budget. Caller identity is derived from the authenticated credential, never from request JSON.

A result includes typed payload, source/provenance, verification state, confidence, relevance, valid-time and recorded-time, visibility and allowed-use metadata, revision and citation/reference key.

Retrieval order: exact IDs and relational joins, structured filters, PostgreSQL full-text search, then optional vector similarity. Merge, deduplicate and rank results before applying the response budget.

## Asynchronous work

A job record includes type, payload reference, idempotency key, status, priority, availability time, lease, attempts, result reference and error summary. Plugin background executors claim jobs atomically through scoped API calls, renew unique per-attempt leases, retry transient failures with backoff and move exhausted jobs to a dead-letter state. User-facing chat must not wait for long image/voice operations; Amo can send a task acknowledgement and later deliver the result through the adapter.

## Security

- Separate service credentials for Terminal, Finance, Relationship, Medical and Market.
- Least-privilege scopes per credential.
- Secret rotation and revocation.
- No credentials in Git.
- TLS between services in production.
- Audit reads of protected domains and all writes.
- Redact secrets and sensitive payloads from logs.
- Backups encrypted and restore-tested.
- Private repository is for source/configuration and explicitly approved seed data; live databases, logs, media and backups remain excluded.

## Current implementation status

This document defines the target architecture. A checked-in design document is not proof that the runtime service, migrations, authorization or workers are already production-ready. Each implementation phase must include tests and an operational verification report.
