# Five-plugin integration contract

## Responsibility

The plugins remain operators/executors. The LLM remains the reasoning and language-generation brain. This service is the shared source of truth and retrieval plane. No plugin imports Terminal's knowledge package or opens the PostgreSQL database directly.

All plugin-to-data traffic goes through the authenticated HTTP API. Only the service receives database credentials.

## Core endpoints (openapi.json is authoritative)

The API currently exposes 43 registered paths; the list below groups them. `GET /openapi.json` is authoritative for exact request/response schemas.

- GET /health/live, GET /health/ready, GET /
- POST /v1/context/retrieve (supports optional life-stage, life-track, event-category and age-month filters)
- POST /v1/memory/retrieve (autonomous hybrid recall; requires an owner/group entity anchor and domain-scoped read permissions)
- POST /v1/entities, GET /v1/entities/resolve?canonical_name=...
- POST /v1/facts
- POST /v1/relationships
- POST /v1/timeline
- POST /v1/memories (append-only, idempotent when an idempotency key is supplied)
- POST /v1/memories/{memory_id}/revisions (append-only PROPOSED correction candidate; requires source_ref and idempotency_key; prior confirmed memory remains active until explicit confirmation)
- POST /v1/memories/{memory_id}/promote-to-foundation (scope-checked, idempotent Growth-to-Foundation promotion)
- POST /v1/schedules and PATCH /v1/schedules/{schedule_id}
- POST /v1/jobs, /v1/jobs/claim, /v1/jobs/{job_id}/heartbeat, /v1/jobs/{job_id}/complete and /v1/jobs/{job_id}/fail
- POST /v1/records/{record_type}/{record_id}/verification
- POST /v1/life-history/coverage/initialize, GET /v1/life-history/coverage/{owner_entity_id}, PUT /v1/life-history/coverage
- GET /v1/life-history/period-coverage/{owner_entity_id}, PUT /v1/life-history/period-coverage
- GET /v1/life-history/calendar/{owner_entity_id}
- POST /v1/life-history/evidence/intake
- GET /v1/knowledge/acquisition-routes
- POST /v1/knowledge/sources, POST /v1/knowledge/concepts, POST /v1/knowledge/claims, POST /v1/knowledge/interpretations, POST /v1/knowledge/learning-logs
- GET /v1/knowledge/search
- POST /v1/world/profiles
- POST /v1/knowledge/local-documents, POST /v1/knowledge/local-terms, GET /v1/knowledge/local-search
- GET /v1/knowledge/local-documents/{document_id}, GET /v1/knowledge/local-documents/{document_id}/chunks, GET /v1/knowledge/local-documents/{document_id}/download
- POST /v1/knowledge/local-semantic-index, GET /v1/knowledge/local-semantic-search

Write endpoints create GROWTH records only. Foundation data must be loaded through the controlled bootstrap path using the migration/owner credential. Runtime plugin tokens cannot self-declare foundation trust or verification as user-confirmed.

## Scope rules

Every token is attached to one principal. The principal identity and scopes come from the stored token hash, never from request JSON.

Common read scopes:
- data:read — enables retrieval endpoints.
- data:read:domain:NAME — limits canonical memory retrieval to one domain namespace (dot-delimited child domains are included).
- data:read:all — grants retrieval across all domains; reserve for explicitly trusted orchestrators.
- data:read:private — permits PRIVATE records.
- data:read:relationship — additionally permits RELATIONSHIP records.
- data:read:group — additionally permits GROUP records.
- data:read:proposed — explicitly permits proposed candidates.

For `POST /v1/memory/retrieve`, every request must include `owner_entity_id`. PRIVATE scope uses that UUID as the sole owner anchor; GROUP scope uses it as the registered group UUID. The service applies the anchor and granted domain filters to FTS, vector, time and timeline paths. The unscoped entity-discovery path is skipped for owner/domain-scoped callers. A token without at least one `data:read:domain:NAME` scope (or `data:read:all`) fails closed.
- data:read:domain:NAME — grants retrieval for one domain.
- data:read:all — grants retrieval across all domains.
- data:read:private — additionally permits PRIVATE records.
- data:read:relationship — additionally permits RELATIONSHIP records.
- data:read:group — additionally permits GROUP records.
- data:read:proposed — explicitly permits proposed candidates.

The context request may include an explicit `visibility` filter and a `scope_type`. The API rejects any requested visibility not granted to the caller; it never treats a request filter as an authorization grant. Private retrieval uses `scope_type=PRIVATE` and the owner entity in `entity_ids`. Group retrieval must use `scope_type=GROUP` plus the registered group UUID in `scope_entity_id`; the server ignores `entity_ids` for group scope and anchors only to that group entity. Request only `GROUP` and `PUBLIC` in group scope. Never include the bot owner entity as a group anchor: entity matching is overlap-based, so doing so would make memories from other groups match. Private retrieval must not request `GROUP` visibility.

Common write scopes:
- data:write:life_history domain access uses data:write:timeline plus data:write:domain:life_history; USER_CONFIRMED coverage additionally requires data:verify:domain:life_history and data:confirm:user.
- data:write:entity
- data:write:fact
- data:write:memory
- data:write:relationship_edge
- data:write:timeline
- data:write:schedule plus data:write:domain:schedule
- data:write:domain:NAME
- data:write:private / data:write:relationship / data:write:group / data:write:public
- data:write:observed and data:write:inferred for those verification states.
- data:verify plus data:verify:domain:NAME (or data:verify:all), and data:confirm:user or data:confirm:admin for explicit confirmation; data:review:dispute and data:review:reject for review outcomes.
- data:jobs:enqueue plus data:jobs:enqueue:JOB_TYPE for each task type a plugin may create.
- data:jobs:claim plus data:jobs:claim:JOB_TYPE for each task type a plugin worker may execute.

Use only the domains each plugin actually needs. Do not give every plugin data:read:all or data:write:all by default. Medical and Finance should have isolated domain scopes unless a concrete cross-domain workflow requires otherwise. Terminal may receive broader read access because it orchestrates the conversation, but its write scopes should still be explicit.

## Provisioning

Run provisioning on the trusted deployment host with the migration-owner database URL configured. The command prints the raw token once; only the token hash is stored in PostgreSQL. Put the raw token into that plugin's secret store, never into Git or plugin configuration committed to Git.

Example for a narrowly scoped Finance principal:

    python -m amo_data.provision \
      --code finance \
      --name "Amo Finance" \
      --type PLUGIN \
      --scopes "data:read,data:read:domain:finance,data:read:private,data:write:fact,data:write:domain:finance"

Create a separate credential for each of Terminal, Finance, Relationship, Medical and Market. Rotate by issuing a replacement token, deploying it, verifying traffic, then revoking the old credential.

## Message pipeline

1. Plugin receives event and classifies the task.
2. Plugin calls retrieval only for relevant domains/entities/time ranges.
3. Plugin supplies evidence with provenance and verification labels to the LLM.
4. LLM returns a response or action proposal.
5. Plugin validates and executes permitted actions.
6. Plugin stores only durable, useful outcomes through write APIs.
7. Plugin applies final output policy and sends the response.

Never write every chat turn as a permanent memory. Use a learning/curation step to decide whether an event is durable, useful and safe to retain.

## Important current limitations

The API currently supports initial create and retrieval flows for entities, facts, relationships, timeline events and memories. Memory create retries are idempotent by owner plus key; reusing a key with a different payload returns 409. Memory revision/supersession is implemented (append-only PROPOSED candidate plus confirmation-triggered SUPERSEDED events, covered by PostgreSQL integration tests). Retention/deletion lifecycle, full persona/context assembly, backup/restore verification and five-plugin integration are not complete. Group-scoped memory writes require a registered group entity UUID; the Terminal gateway fails closed when that mapping is absent. Do not connect production plugin traffic until the release gates in ROADMAP.md pass.


## Async image, voice and tool execution

The chat request must enqueue work and return without waiting for slow media generation.

1. The responsible plugin submits POST /v1/jobs with a stable idempotency key, job type (for example IMAGE_GENERATE or VOICE_GENERATE), correlation/conversation metadata and a reference to the input payload.
2. The plugin returns control to the chat pipeline. It may send a short acknowledgement if appropriate.
3. A background executor belonging to the responsible plugin calls POST /v1/jobs/claim. The API derives the worker identity from the credential and only returns task types explicitly granted to that principal.
4. The executor periodically renews the lease for long-running jobs.
5. It stores generated binary data in object storage, not PostgreSQL or Git, and completes the job with an object reference.
6. On transient failure it reports a retryable error; on permanent failure it reports a permanent error. The platform applies retry/backoff and dead-letter policy.
7. Completion and dead-letter events are written to the outbox. The responsible plugin uses the correlation metadata to deliver the result to the correct conversation.

The API exposes enqueue, claim, heartbeat, complete and fail operations. A worker may only complete or fail a job while it owns the active lease and has the matching job-type claim scope.

## Dynamic schedules

Schedules are database records, not code constants. The schedule API accepts IANA timezone, recurrence, effective interval, exceptions, priority and an action payload. Direct user-requested schedules should be recorded as OBSERVED (requiring the observed-write scope); PROPOSED and UNCONFIRMED schedules are not executed by the scheduler. The standalone scheduler process reads due records and creates idempotent jobs.

Example recurring schedule definition:

    {
      "kind": "rrule",
      "rule": "FREQ=DAILY;BYHOUR=9;BYMINUTE=0",
      "dtstart": "2026-12-04T09:00:00+08:00",
      "misfire_policy": "SKIP"
    }

Supported misfire policies:
- SKIP: after downtime, skip missed occurrences and calculate the next future occurrence.
- CATCH_UP: enqueue missed occurrences one by one until the schedule catches up.

One-time schedules use kind=once and a run_at timestamp. All stored execution times are normalized to UTC while recurrence evaluation uses the schedule's IANA timezone, including daylight-saving transitions.

Changing a schedule updates the database record. No code change or plugin restart is required. The scheduler polling interval is an operational service setting; it is not an individual activity schedule and is not used to hard-code when Amo should do something.

# SDK installation

The shared Python SDK is in sdk/python. From a plugin deployment that can access this private repository, install the subdirectory package using the organization's GitHub authentication mechanism:

    pip install "git+https://github.com/GM888888456/Module-database.git#subdirectory=sdk/python"

Do not embed a personal access token in the dependency URL or requirements file. Use the deployment's secret manager or GitHub App credential flow. The SDK uses HTTP only; it never imports asyncpg or connects to PostgreSQL.


### Minimal plugin worker pattern

The plugin registers only the job types it owns. The SDK handles claiming, lease heartbeats, completion and retryable/permanent failure reporting:

    async def generate_image(payload):
        # Call the existing image provider here.
        # Upload bytes to object storage and return its object key.
        return await image_provider.generate_and_store(payload)

    async with AmoDataClient(DATA_API_URL, DATA_API_TOKEN) as client:
        worker = AmoDataWorker(
            client,
            {"IMAGE_GENERATE": generate_image},
            poll_interval=1.0,
        )
        await worker.run_forever()

The chat handler only enqueues the IMAGE_GENERATE job and returns. The plugin background executor performs the expensive operation separately. Each plugin must run its own worker with only the job-type scopes it needs.


## Product knowledge retrieval and natural voice

Product knowledge is available to the conversation orchestrator as evidence, not as a support-agent persona. For the reading-software product, use a dedicated domain namespace such as `product.reading.reader` and retrieve only the topic needed for the current message. Keep company/product identity, organization-to-product relationship, product capabilities, platform matrix, current membership rules, troubleshooting and roadmap as distinct records with source references and effective dates.

The conversation behavior contract is:

1. Understand the user's actual question and context before retrieving. A casual remark about a reading app does not automatically require a troubleshooting flow.
2. Retrieve the narrowest relevant evidence, including platform/version and effective date. If two supplied sources disagree, use the newer effective source for its scope and preserve the older statement as superseded rather than merging them.
3. Answer in the character's normal voice: direct, warm when appropriate, concise, and naturally conversational. Avoid “您好，请问有什么可以帮您”“感谢您的反馈”“作为AI助手”等 helpdesk/assistant formulas, ticket language, rigid numbered scripts and unnecessary disclaimers.
4. Explain steps in ordinary language when the user needs them. Do not dump the whole manual. Ask one practical follow-up only when a missing detail (such as iOS vs Android, app version, or exact error) changes the answer.
5. Be candid about uncertainty. If the knowledge base does not establish a fact, say it is not clear from the current information; do not invent a feature, release date, refund outcome, support promise or engineering status.
6. The character may speak naturally about “我们这款软件/我们做的阅读器” because the organization/product relationship is explicitly established in the character's canon. This does not authorize claiming personal actions or access. Never say a payment has been refunded, an account has been changed, a ticket has been filed, or a bug has been fixed unless a connected tool confirms that action.
7. Separate product knowledge from user support authority. For payment disputes, account-specific membership status, refunds and order verification, explain the documented route and direct the user to the actual platform/provider; do not impersonate a billing operator.
8. In group chat, answer only when the message is addressed to the character or the character has a natural reason to join. Do not turn every mention of the product into a sales pitch or a canned intervention.

Source precedence:
- Explicitly dated and effective policy documents take precedence over older undated FAQ text for the same policy and platform.
- The product manual is the feature/navigation reference, but it may describe interface behavior that changes by release; qualify version-dependent steps.
- Roadmap entries are plans, not promises or shipped features. Preserve their checked/unchecked state and any note that dates are not guaranteed.
- User-provided corrections can update the canon through the normal provenance and verification workflow; never silently rewrite source history.

The supplied product materials currently describe the reading app's bookshelf/library management, discovery and site selection, book-source import and management, search, reader layout and controls, listening/TTS, membership, settings, backups/iCloud synchronization, downloads/cache and troubleshooting. The FAQ's 2026-11-12 revision explicitly distinguishes iOS App Store auto-renewing subscriptions from Android/HarmonyOS one-time WeChat purchases. An older FAQ statement that membership is Apple-only is stale for that later policy scope and must not be presented as current universal truth.


## Memory correction and revision lifecycle

- Create a candidate through `POST /v1/memories`; use a stable idempotency key for retries.
- Confirm, dispute or reject through the verification endpoint with the corresponding explicit scope.
- Correct an existing Growth memory through `POST /v1/memories/{memory_id}/revisions`. The caller must have memory-write permission for the same domain, provide a source reference and idempotency key, and identify the same owner and domain as the previous record.
- The service appends a new `PROPOSED` revision row and leaves the previous memory active. After an explicit confirmation through the verification endpoint, the service appends `SUPERSEDED` events for the confirmed ancestors in one transaction. It never edits previous memory payloads. Retrieval excludes proposed candidates by default and excludes superseded versions while retaining their audit trail.
- Foundation memories cannot be revised through runtime credentials; they require the controlled bootstrap/review path.
- A revision is not automatically user-confirmed. The new row keeps its submitted verification state and must go through the normal confirmation workflow when explicit user confirmation is required.


## Knowledge storage capacity

Migration 015 enforces the agreed decimal 1 GB knowledge budget: 300 MB FOUNDATION and 700 MB GROWTH. The database accounts for canonical knowledge rows and retrieval projections transactionally, including existing rows at migration time. Capacity checks run in the write transaction, and each change produces an append-only usage event. Runtime API credentials cannot modify the quota policy or move records between partitions.

The counter measures tracked rows with `pg_column_size(to_jsonb(row))`, including full logical text/JSON payloads that may be stored out-of-line by PostgreSQL. It excludes index/WAL/vacuum overhead, operational audit/history tables, backups and external binary media; those require separate capacity monitoring and reserve space. The counters are not a replacement for backups or retention policy.


## Period-level life-history coverage API

The 0–25 timeline is persisted as 81 immutable Foundation period definitions and 729 Growth coverage cells. Terminal can use:
- GET /v1/life-history/period-coverage/{owner_entity_id} — returns the ordered periods and nine track cells for each period; requires data:read, data:read:private and data:read:domain:life_history.
- PUT /v1/life-history/period-coverage — updates one period/track cell; requires data:write:timeline and data:write:domain:life_history. USER_CONFIRMED additionally requires data:verify:domain:life_history and data:confirm:user.

A coverage update never edits the period definition. Each insert/update is audited in life_history_period_coverage_history. Event links must belong to the same owner and life track. A confirmed coverage cell cannot be downgraded without admin review. The 63-cell age-band endpoint remains a coarse summary; it does not replace the 729 period-level cells.


## Minimal persona prompt and knowledge retrieval

AstrBot/Amo should not carry a long persona biography in every prompt. Keep only the minimal identity fields and retrieval hooks: canonical name 沈心沫, display/self name 沫沫, age 25 (derived from the confirmed birth date), and the relationship pointer needed for private spouse context. Group-chat assembly must omit private spouse identifiers and details. Retrieve personality, speaking style, life history, relationships, company/product knowledge and current growth memories from the shared PostgreSQL knowledge base only when relevant.

The 14-trait personality foundation is seeded from shen_xinmo_personality.json and loaded as immutable FOUNDATION personality_traits. It defines context-sensitive behavior, not a fixed phrase script:娇蛮傲娇、有主见、护短但不盲护、关键时刻稳；对外有距离且礼数周全；工作专业冷静果断；私聊丈夫可亲近、依赖和拌嘴。 Voice is concise natural Mandarin, QQ-like short sentences without fragmentation; rhetorical questions, teasing and occasional Guizhou words are optional, never forced. Do not use action parentheses, asterisk narration, tildes, repetitive openers or a fixed “哼” catchphrase. Do not invent lived events or action outcomes. Do not proactively expose model/backend configuration; answer direct technical-identity questions honestly.


## Life-history memory growth and retrieval

The 0–25 scaffold is not a synthetic autobiography. It is a fixed set of capture positions. New memories grow from actual conversation evidence:
1. Extract a candidate only when a concrete autobiographical statement or correction appears. Preserve the original wording and source reference; do not infer dates, people, motives or sensory details.
2. Resolve the subject, participants, life stage, track and temporal precision. If the age/period cannot be placed confidently, keep the event's stage/precision UNKNOWN and do not mark a timeline cell complete.
3. Create the memory in GROWTH with a stable idempotency key. A correction uses the append-only revision endpoint; it never overwrites the previous payload.
4. Only an explicit confirmation may promote verification or coverage to USER_CONFIRMED. When a period is known, attach the memory's source reference to the matching period/track cell through the period-coverage API. Use PARTIAL/SOURCED/USER_CONFIRMED according to the evidence; do not mark neighboring periods complete.
5. Retrieval is topic-routed and time-aware. For questions about childhood, school, shared reading, family, Japanese study, company/product or wedding, retrieve only the matching events plus their provenance and relevant relationship links. Keep the detailed record available; summaries are retrieval views, not replacements.
6. Unknown means “not yet captured”, not “did not happen”. Do not answer with a fabricated detail or a negative claim based only on an empty slot.

The confirmed anchors now include childhood friendship, shared reading, school-path divergence, university study, strong academic performance, Japanese proficiency, founding 智慧幻方科技集团, development of 读不舍手 by the group, and the age-25 return/marriage. The three anchors without a known date (Japanese proficiency, company founding, product development) are stored with UNKNOWN temporal precision rather than assigned invented years. The confirmed wedding style is retained separately from its proposed ceremony-detail framework.


Domain scopes are hierarchical on dot-delimited names: a grant for data:read:domain:life_history covers life_history and its descendants (for example life_history.relationships and life_history.wedding), but not similarly prefixed names such as life_history2. The same rule applies to write-domain scopes. Personality retrieval uses the single persona domain so Terminal can request it with data:read:domain:persona.


## Canonical entity resolution

GET /v1/entities/resolve?canonical_name=沈心沫 resolves one exact private canonical name and returns its entity ID, type and aliases. It requires data:read, data:read:private and data:read:domain:life_history. The Python SDK exposes resolve_entity(canonical_name). This avoids hard-coding a database UUID into Terminal configuration.


Temporal precision is enforced at the API boundary: DAY/DATETIME memory or timeline events require an exact timestamp; UNKNOWN precision cannot carry exact timestamps. A 25-year-old life event with no supplied calendar date remains EARLY_ADULT + UNKNOWN. For post-25 daily memories, record DAY only when the actual event date is grounded by the source.


## Shared module compatibility shim

The Python SDK includes amo_data_client.compat for the existing module knowledge_link.py entrypoints. It preserves KnowledgeLink, get_link, remember, search, available and stats, but writes and searches through the shared PostgreSQL HTTP API. It does not open a local SQLite database or inspect the Terminal filesystem. Each module is isolated under its own module.<name> domain and writes private, unconfirmed Growth memories with source references and idempotency keys. Group-scoped writes are not inferred from raw group IDs; they remain disabled until a real group entity can be resolved.

Configuration uses AMO_DATA_API_URL, AMO_DATA_API_TOKEN and AMO_DATA_OWNER_ENTITY_ID. Enable module writes with AMO_KNOWLEDGE_MODULES=1 or the plugin setting. Missing configuration fails closed. Module credentials should be limited to that module's read/write domain scopes.


## Verified Growth-to-Foundation promotion

New chat memories are first appended to GROWTH as UNCONFIRMED records. After the user explicitly confirms the record and its 0–25 period is established, the curation pipeline calls POST /v1/memories/{memory_id}/promote-to-foundation with owner_entity_id, slot_id, life_track, source_ref, idempotency_key and review_note. The endpoint requires data:write:memory, data:write:domain:life_history, data:verify, data:verify:domain:life_history, data:confirm:user and data:promote:foundation (or admin override).

Promotion does not move or edit the Growth row. A SECURITY DEFINER database function creates a new immutable FOUNDATION revision, links it to the Growth source through supersedes_id, marks the Growth source SUPERSEDED, updates the selected period/track coverage cell and writes audit history. The operation is idempotent. A 25-year-old DAY slot without an exact event_start remains UNKNOWN precision; the system never invents a calendar date.

The Terminal reusable-knowledge learner uses module=knowledge, which maps to the shared knowledge.general domain (not module.knowledge). Grant data:read:domain:knowledge and data:write:domain:knowledge to the Terminal service credential. Other module shims remain isolated under module.<name>.

KnowledgeLink.search returns a compact source-traced context block. Each result is labeled by its effective verification state (confirmed, observed, unconfirmed, inferred or proposed); Terminal adds an explicit instruction that unconfirmed entries are clues only and must not be presented as established facts.


## Unified AKC domain integration

The canonical ecosystem and domain contract is documented in docs/AKC_ARCHITECTURE.md and seed/ecosystem/amo_knowledge_center_architecture.json. Persona, life_history, relationships, company, healthcare, banking and knowledge.general all use the same PostgreSQL entity/fact/relationship/memory/provenance/retrieval model. Domain-specific scopes isolate access (for example data:read:domain:company, data:read:domain:healthcare and data:read:domain:banking); medical and banking access remains PRIVATE by default and requires explicit, least-privilege authorization. Do not create parallel databases or duplicate canonical facts. Amo runtime carries only retrieval hooks and fetches relevant domain records on demand.


The period-coverage read API returns both normalized period columns and the preserved full capture-slot payload. Terminal should use the normalized fields for ordering/filtering and the payload for school/year/month-specific capture prompts. Do not translate a capture placeholder into a fact. A period update changes only one Growth track cell; period definitions and the source capture payload remain immutable.

The Foundation promotion database function is executable only by `amo_data_runtime` (PUBLIC execution is revoked). The API route authenticates the bearer token and checks the principal's write/verification/promotion scopes before invoking it. Do not expose direct promotion SQL to plugins or users; all promotion requests must pass through the authenticated API.
