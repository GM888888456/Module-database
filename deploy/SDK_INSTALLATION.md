# AKC SDK installation in the shared AstrBot runtime

This is a controlled deployment step. Do not run it against the live container until the AKC service, database migrations, credentials and rollback path have been verified.

## 1. Install the shared SDK

The five plugin shims import the same `amo_data_client.compat` package. Install it once into the Python environment used by AstrBot, not separately into five private plugin environments.

For a temporary validation on an existing container:

```bash
# Run on the Docker host. The source repository must already be cloned.
docker exec <astrbot-container> mkdir -p /opt/amo-data-client
docker cp /root/DeepSeek_Harness_Amo_data/sdk/python/. <astrbot-container>:/opt/amo-data-client/
docker exec <astrbot-container> python -m pip install --no-cache-dir /opt/amo-data-client
docker exec <astrbot-container> python -c "import amo_data_client; print('amo_data_client import OK')"
```

This temporary copy is lost when the container is recreated. For the permanent deployment, mount the SDK directory read-only and install it during image build/startup, or build a pinned wheel and include it in the AstrBot image. Confirm that `python` is the same interpreter AstrBot uses.

The SDK supports Python 3.10 and later. It depends on `httpx`.

## 2. Configure the shared service URL and per-plugin credentials

Set these in the AstrBot container environment or a protected Docker secret/env file:

```dotenv
AMO_DATA_API_URL=http://<akc-service-name>:8090
AMO_DATA_OWNER_ENTITY_ID=<canonical-amo-person-entity-uuid>
AMO_DATA_HTTP_TIMEOUT=3.0

AMO_DATA_API_TOKEN_TERMINAL=<terminal-scoped-token>
AMO_DATA_API_TOKEN_FINANCE=<finance-scoped-token>
AMO_DATA_API_TOKEN_RELATIONSHIP=<relationship-scoped-token>
AMO_DATA_API_TOKEN_MEDICAL=<medical-scoped-token>
AMO_DATA_API_TOKEN_MARKET=<market-scoped-token>
```

Never commit token values. Do not use the shared `AMO_DATA_API_TOKEN` fallback for production; it exists only for local single-plugin development. All five modules share the same service URL and Amo owner entity ID, but must use distinct tokens.

## 3. Minimum scope model

Every plugin that should answer public product FAQs needs:
- `data:read`
- `data:read:domain:public_product_knowledge`

A plugin's own private module memory additionally needs:
- `data:read:private`
- `data:read:domain:module_<plugin>`
- `data:write:memory`
- `data:write:domain:module_<plugin>`

Do not grant `data:read:all` or `data:write:all` by default. Medical and finance scopes are separate capabilities and must be explicitly approved:
- Healthcare: `data:read:domain:healthcare`, `data:read:sensitive:medical`, and corresponding write scopes only for the Medical workflow.
- Finance: `data:read:domain:finance`, `data:read:sensitive:finance`, and corresponding write scopes only for the Finance workflow.

## 4. Smoke test before enabling

1. Confirm `GET /health/ready` succeeds from inside the AstrBot container.
2. Confirm each plugin token can retrieve only its own module domain and the shared public product domain.
3. Confirm a Finance token without `data:read:sensitive:finance` cannot read finance records, even if it has a broad ordinary-domain read grant.
4. Confirm a Medical token without `data:read:sensitive:medical` cannot read healthcare records.
5. Confirm writes fail if `AMO_DATA_OWNER_ENTITY_ID` is absent or invalid.
6. Set `AMO_KNOWLEDGE_DISABLE=1` to immediately disable AKC reads/writes (fail closed); this does not restore local SQLite behavior. To roll back to the old local implementation after merging, revert all five plugin shim changes plus the Terminal generator and `amo_shared/knowledge_link.py` alias together.

The compatibility bridge is synchronous for legacy callers and may block the calling thread during network requests. New async code should use `AmoDataClient` directly.
