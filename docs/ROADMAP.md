# Implementation roadmap

## P0 — Contract and safety baseline
- [x] Confirm repository ownership, privacy and default branch.
- [x] Define five-plugin / LLM / data-platform responsibility boundary.
- [x] Define provenance, verification, temporal and protection principles.
- [ ] Freeze API contract and enum source of truth.
- [ ] Threat model and permission matrix.

## P1 — Durable database core
- [ ] PostgreSQL schema and versioned migrations.
- [ ] Entity/fact/relationship/timeline/event model.
- [ ] Foundation/growth policy enforcement.
- [ ] Revision, provenance and audit records.
- [ ] Full-text retrieval and deterministic ranking.
- [ ] Backup/restore and migration tests.

Acceptance: migrations run from an empty database; constraints reject invalid states; all writes are audited; retrieval returns provenance; protected records cannot be changed by plugin credentials.

## P2 — API and shared SDK
- [ ] Authenticated API with per-plugin scopes.
- [ ] Context retrieval endpoint.
- [ ] Entity, fact, relationship and timeline CRUD with lifecycle controls.
- [ ] Batch retrieval and schema discovery.
- [ ] Shared Python SDK and contract tests.

Acceptance: all five plugins can use the same API without importing Terminal internals or sharing database credentials.

## P3 — Async task and dynamic scheduler
- [ ] Durable job queue, leases, retries, dead-letter handling.
- [ ] Worker process and task registry.
- [ ] Database-driven schedules, recurrence, timezone and exceptions.
- [ ] Image/voice generation and delivery adapters.
- [ ] Idempotent task completion and callback/event delivery.

Acceptance: slow media jobs do not block chat; restart does not lose queued jobs; schedule changes take effect without code changes.

## P4 — Cognitive knowledge
- [ ] Personality/profile retrieval.
- [ ] Three-generation and collateral relationship graph.
- [ ] Education and life timeline at variable precision.
- [ ] Food, cooking, preferences, habits and skills.
- [ ] Style-example retrieval and anti-repetition signals.
- [ ] Conflict detection, candidate learning and confirmation workflow.

Acceptance: proposed fictional details remain proposals until confirmed; timeline and relationship queries are traceable to sources.

## P5 — Operations and integration
- [ ] Metrics, structured logs and tracing.
- [ ] Health/readiness checks and graceful shutdown.
- [ ] Encryption, secret rotation and least-privilege deployment.
- [ ] Integration tests against all five plugin adapters.
- [ ] Load, concurrency, failure and recovery tests.

Do not mark a phase complete based only on files existing. Completion requires executable tests and a recorded verification result.
