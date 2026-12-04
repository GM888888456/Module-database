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

Write endpoints create GROWTH records only. Foundation data must be loaded through the controlled bootstrap path using the migration/owner credential. Runtime plugin tokens cannot self-declare foundation trust or verification as user-confirmed.

## Scope rules

Every token is attached to one principal. The principal identity and scopes come from the stored token hash, never from request JSON.

Common read scopes:
- data:read — enables the retrieval endpoint.
- data:read:domain:NAME — grants retrieval for one domain.
- data:read:all — grants retrieval across all domains.
- data:read:private — additionally permits PRIVATE records.
- data:read:relationship — additionally permits RELATIONSHIP records.
- data:read:group — additionally permits GROUP records.
- data:read:proposed — explicitly permits proposed candidates.

Common write scopes:
- data:write:entity
- data:write:fact
- data:write:memory
- data:write:relationship_edge
- data:write:timeline
- data:write:domain:NAME
- data:write:private / data:write:relationship / data:write:group / data:write:public
- data:write:observed and data:write:inferred for those verification states.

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

The API currently supports initial create and retrieval flows for entities, facts, relationships, timeline events and memories. Update/confirmation workflows, full batch retrieval, shared SDK, domain-specific read tests and five-plugin integration are not complete. Do not connect production plugin traffic until the release gates in ROADMAP.md pass.
