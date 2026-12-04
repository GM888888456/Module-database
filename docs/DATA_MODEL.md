# Canonical data model

## Record lifecycle

Every durable assertion is represented with provenance and lifecycle metadata. Canonical verification states:

- CONFIRMED_BY_USER: explicitly confirmed by the user.
- CONFIRMED_BY_ADMIN: explicitly approved by an authorized administrator.
- OBSERVED: directly observed from a trusted event or tool result.
- PROPOSED: generated as a candidate and awaiting confirmation.
- UNCONFIRMED: stored but not verified.
- INFERRED: derived from other records; must retain derivation links.
- DISPUTED: conflicting evidence exists.
- SUPERSEDED: replaced by a newer revision.
- REJECTED: explicitly rejected; retained for audit, excluded from ordinary retrieval.

Never turn generated names, relatives, classmates, memories or life events into confirmed facts without an authorized confirmation event.

## Temporal model

Keep both valid time (when the fact/event applies in the represented world) and transaction time (when the platform learned or recorded it).

Timeline precision is explicit: YEAR, TERM, MONTH, DAY, DATETIME, or RANGE. A date string alone must not imply more precision than the source supports. Childhood recollections can be year-level and low clarity; school history can be term-level; university history can be month-level; later daily records can be day-level. These are data-entry conventions, not schema restrictions.

## Domains

The model must support, without plugin ownership:
- identity and stable profile;
- personality traits, behavioral rules and voice/style examples;
- people, households, family and social relationships;
- schools, classes, teachers, classmates and friend groups;
- life events and parallel life tracks (education, work, social, interests);
- food preferences, recipes, cooking skills and daily-life knowledge;
- schedules, recurring rules, exceptions and calendar events;
- memories, semantic knowledge and conversation-derived notes;
- assets and media metadata;
- async jobs, delivery attempts and outcomes.

## Foundation and growth

Foundation and growth are policy partitions, not separate databases or plugin modules.

- Foundation records have immutable-by-default policy and require an offline bootstrap or elevated admin capability to change.
- Growth records can be appended by authorized runtime actors, subject to verification policy.
- Protection applies to payload, metadata, source, relations, status, revision, export and deletion.
- API callers cannot choose their own trust level or write into foundation by setting a JSON field.

## Relationship graph

People and organizations are entities. Relationships are directed typed edges with optional reciprocal edge validation, validity dates, status and provenance. Each edge also carries a domain label (for example `relationship`, `corporate`, `healthcare` or `finance`) so retrieval and write authorization apply the same domain policy to graph edges as to facts and timeline records. Existing legacy edges default to `relationship`; sensitive edges must be explicitly reclassified before use. Family relations are not limited to a nuclear family. The model must support three-generation ancestry, collateral relatives, village/community networks, friendship and work relationships. A person can have multiple concurrent relationship types.

## Retrieval and context

The retrieval layer returns evidence, not a prewritten persona prompt. Persona assembly is a consumer of retrieved records and selects only relevant stable traits, current relationship context and style examples. Do not inject every biography entry on every turn.

## Schedule semantics

Schedules are editable records with timezone, recurrence rule, effective interval, priority, enabled state, exceptions and next-run computation. The scheduler evaluates stored rules. Code may define supported recurrence semantics, but must not hard-code an individual's activities or fixed checking interval.

## Data quality

Required quality checks:
- foreign-key and relationship endpoint integrity;
- enum values generated from one canonical definition;
- source and verification status required for factual assertions;
- temporal precision consistency;
- no overlapping active singleton identity facts unless explicitly allowed;
- conflict detection for incompatible facts;
- idempotency for event/job writes;
- audit trail for all protected mutations;
- no cross-visibility leakage in retrieval.
