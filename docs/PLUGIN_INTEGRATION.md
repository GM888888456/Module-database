# Five-plugin integration contract

## Responsibility

The plugins remain operators/executors. The LLM remains the reasoning and language-generation brain. This service is the shared source of truth and retrieval plane. No plugin imports Terminal's knowledge package or opens the PostgreSQL database directly.

All plugin-to-data traffic goes through the authenticated HTTP API. Only the service receives database credentials.

## Current endpoints

- GET /health/live
- GET /health/ready
- POST /v1/context/retrieve
- POST /v1/entities
- POST /v1/facts
- POST /v1/relationships
- POST /v1/timeline
- POST /v1/memories
- POST /v1/schedules and PATCH /v1/schedules/{schedule_id}
- POST /v1/jobs, /v1/jobs/claim, /v1/jobs/{job_id}/heartbeat, /v1/jobs/{job_id}/complete and /v1/jobs/{job_id}/fail
- POST /v1/records/{record_type}/{record_id}/verification

Write endpoints create GROWTH records only. Foundation data must be loaded through the controlled bootstrap path using the migration/owner credential. Runtime plugin tokens cannot self-declare foundation trust or verification as user-confirmed.

## Scope rules

Every token is attached to one principal. The principal identity and scopes come from the stored token hash, never from request JSON.

Common read scopes:
- data:read:sensitive:medical — additionally required for healthcare, medical, clinical and patient domains.
- data:read:sensitive:finance — additionally required for finance, financial, banking and bank domains.
- data:read — enables the retrieval endpoint.
- data:read:domain:NAME — grants retrieval for one domain.
- data:read:all — grants retrieval across all domains.
- data:read:private — additionally permits PRIVATE records.
- data:read:relationship — additionally permits RELATIONSHIP records.
- data:read:group — additionally permits GROUP records.
- data:read:proposed — explicitly permits proposed candidates.

Common write scopes:
- data:write:sensitive:medical — additionally required to write healthcare, medical, clinical and patient domain records.
- data:write:sensitive:finance — additionally required to write finance, financial, banking and bank domain records.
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
      --scopes "data:read,data:read:domain:finance,data:read:sensitive:finance,data:read:private,data:write:fact,data:write:domain:finance,data:write:sensitive:finance"

Create a separate credential for each of Terminal, Finance, Relationship, Medical and Market. Rotate by issuing a replacement token, deploying it, verifying traffic, then revoking the old credential.

Relationship edges carry a domain label. A patient/clinical edge uses a healthcare/medical domain; a bank/account edge uses finance/banking. The default `relationship` domain is only for non-sensitive generic social relationships. This prevents the graph projection from becoming a side door around medical/financial domain permissions. Existing edges migrate to `relationship` and must be reclassified before being used to represent sensitive records.

## Bounded profile retrieval

Use `POST /v1/profile/retrieve` (SDK: `await client.retrieve_profile(entity_id)`) for the small stable persona payload:
- identity fields for one entity;
- the latest verified personality trait revision per trait key (default maximum 64);
- the top 12 style examples ordered by quality by default.

The default response includes only `CONFIRMED_BY_USER`, `CONFIRMED_BY_ADMIN` and `OBSERVED` records. Proposed/unconfirmed/inferred material requires an explicit `include_proposed=true` request and `data:read:proposed` scope. Identity reads require the `identity` domain; traits/style require `personality`; visibility is still filtered independently. The endpoint does not return the whole knowledge base.

Use `POST /v1/context/retrieve` for task-specific relationships, timeline events, memories, product FAQs and other source-backed context. These two read hooks are the intended prompt integration surface. Growth personality data is written through `POST /v1/personality/traits` and `POST /v1/personality/style-examples`; both endpoints create audited GROWTH records only. Foundation identity/personality data remains bootstrap-only.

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

The API currently supports initial create and retrieval flows for entities, facts, relationships, timeline events and memories. Update/confirmation workflows, full batch retrieval, shared SDK, domain-specific read tests and five-plugin integration are not complete. Do not connect production plugin traffic until the release gates in ROADMAP.md pass.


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

## Legacy knowledge hook bridge

For the compatibility phase, the SDK exposes `amo_data_client.compat`, preserving the old synchronous `get_link / remember / search / available / stats` shape without importing Terminal modules.

Configure these secrets in the shared AstrBot runtime environment (never commit them):
- `AMO_DATA_API_URL`: AKC service base URL.
- `AMO_DATA_API_TOKEN_<PLUGIN>`: an individually provisioned bearer token, for example `AMO_DATA_API_TOKEN_TERMINAL`, `AMO_DATA_API_TOKEN_FINANCE`, `AMO_DATA_API_TOKEN_RELATIONSHIP`, `AMO_DATA_API_TOKEN_MEDICAL` or `AMO_DATA_API_TOKEN_MARKET`.
- `AMO_DATA_API_TOKEN`: optional single-token development fallback only; do not use it for production multi-plugin isolation.
- `AMO_DATA_OWNER_ENTITY_ID`: the canonical PERSON entity ID that owns Amo's module memories.
- `AMO_DATA_HTTP_TIMEOUT`: optional compatibility timeout; default 3 seconds.
- `AMO_KNOWLEDGE_DISABLE=1`: emergency local disable switch.

Each plugin's compatibility link writes to its own `module_<plugin>` domain. Its default search reads that module domain plus the shared `public_product_knowledge` domain. Provision the plugin's own read/write domain scopes, generic memory scopes, and `data:read:domain:public_product_knowledge` so all plugins can answer public product FAQs. Terminal may receive explicit read grants for other module domains if orchestration requires cross-module retrieval. Do not give every plugin blanket access.

The synchronous bridge is transitional and may block the calling thread during HTTP. New async handlers should use `AmoDataClient` directly and await retrieval/writes. A missing endpoint, token or owner entity ID causes an explicit unavailable result; it must not fall back to a local SQLite database.

# SDK installation

The shared Python SDK is in sdk/python. From a plugin deployment that can access this private repository, install the subdirectory package using the organization's GitHub authentication mechanism:

    pip install "git+https://github.com/GM888888456/DeepSeek_Harness_Amo_data.git#subdirectory=sdk/python"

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
