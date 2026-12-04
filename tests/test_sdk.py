import json

import httpx
import pytest

from amo_data_client import AmoDataClient, AmoDataError, AmoDataWorker, PermanentTaskError


@pytest.mark.asyncio
async def test_sdk_sends_bearer_token_and_returns_retrieval_payload():
    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer test-secret"
        assert request.url.path == "/v1/context/retrieve"
        return httpx.Response(200, json={"items": [], "count": 0, "request_id": "r1"})

    async with AmoDataClient(
        "https://data.example.test",
        "test-secret",
        transport=httpx.MockTransport(handler),
    ) as client:
        result = await client.retrieve_context(query="profile", limit=5)

    assert result["count"] == 0
    assert result["request_id"] == "r1"


@pytest.mark.asyncio
async def test_sdk_returns_none_when_no_async_job_is_available():
    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/jobs/claim"
        return httpx.Response(200, json=None)

    async with AmoDataClient(
        "https://data.example.test",
        "test-secret",
        transport=httpx.MockTransport(handler),
    ) as client:
        result = await client.claim_job()

    assert result is None


@pytest.mark.asyncio
async def test_sdk_surfaces_api_status_and_detail_without_hiding_it():
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"detail": "domain_scope_required"})

    async with AmoDataClient(
        "https://data.example.test",
        "test-secret",
        transport=httpx.MockTransport(handler),
    ) as client:
        with pytest.raises(AmoDataError) as error:
            await client.retrieve_context(query="medical")

    assert error.value.status_code == 403
    assert error.value.detail == {"detail": "domain_scope_required"}


@pytest.mark.asyncio
async def test_plugin_worker_claims_executes_and_completes_with_lease_token():
    requests = []

    async def transport_handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/v1/jobs/claim":
            return httpx.Response(
                200,
                json={
                    "id": "00000000-0000-0000-0000-000000000123",
                    "job_type": "IMAGE_GENERATE",
                    "payload": {"prompt": "a quiet landscape"},
                    "attempts": 1,
                    "max_attempts": 4,
                    "lease_owner": "relationship:lease-token",
                    "lease_seconds": 60,
                },
            )
        if request.url.path.endswith("/complete"):
            return httpx.Response(200, json={"status": "succeeded"})
        raise AssertionError(f"unexpected request {request.url.path}")

    async def image_handler(payload):
        assert payload["prompt"] == "a quiet landscape"
        return "object://images/result.webp"

    async with AmoDataClient(
        "https://data.example.test",
        "test-secret",
        transport=httpx.MockTransport(transport_handler),
    ) as client:
        worker = AmoDataWorker(client, {"IMAGE_GENERATE": image_handler})
        assert await worker.run_once() is True

    complete_request = requests[-1]
    assert complete_request.url.path.endswith("/complete")
    assert b"relationship:lease-token" in complete_request.content
    assert b"object://images/result.webp" in complete_request.content


@pytest.mark.asyncio
async def test_plugin_worker_marks_permanent_handler_errors():
    requests = []

    async def transport_handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/v1/jobs/claim":
            return httpx.Response(
                200,
                json={
                    "id": "00000000-0000-0000-0000-000000000124",
                    "job_type": "IMAGE_GENERATE",
                    "payload": {},
                    "attempts": 1,
                    "max_attempts": 4,
                    "lease_owner": "relationship:lease-token-2",
                    "lease_seconds": 60,
                },
            )
        if request.url.path.endswith("/fail"):
            return httpx.Response(200, json={"status": "dead_letter"})
        raise AssertionError(f"unexpected request {request.url.path}")

    async def bad_handler(payload):
        raise PermanentTaskError("unsupported input")

    async with AmoDataClient(
        "https://data.example.test",
        "test-secret",
        transport=httpx.MockTransport(transport_handler),
    ) as client:
        worker = AmoDataWorker(client, {"IMAGE_GENERATE": bad_handler})
        assert await worker.run_once() is True

    failure_request = requests[-1]
    assert failure_request.url.path.endswith("/fail")
    assert b'"permanent":true' in failure_request.content

@pytest.mark.asyncio
async def test_sdk_retrieves_bounded_persona_profile():
    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/profile/retrieve"
        payload = json.loads(request.content)
        assert payload["entity_id"] == "00000000-0000-0000-0000-000000000111"
        assert payload["include_identity"] is True
        assert payload["include_traits"] is True
        assert payload["include_style_examples"] is True
        assert payload["trait_limit"] == 64
        assert payload["style_limit"] == 12
        return httpx.Response(200, json={"entity_id": payload["entity_id"], "traits": [], "style_examples": []})

    async with AmoDataClient(
        "https://data.example.test",
        "test-secret",
        transport=httpx.MockTransport(handler),
    ) as client:
        result = await client.retrieve_profile("00000000-0000-0000-0000-000000000111")

    assert result["traits"] == []
    assert result["style_examples"] == []

@pytest.mark.asyncio
async def test_sdk_writes_personality_trait_and_style_example():
    seen = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.url.path, json.loads(request.content)))
        return httpx.Response(201, json={"id": "created", "verification": "UNCONFIRMED"})

    async with AmoDataClient(
        "https://data.example.test",
        "test-secret",
        transport=httpx.MockTransport(handler),
    ) as client:
        await client.create_personality_trait(
            owner_entity_id="00000000-0000-0000-0000-000000000111",
            trait_domain="temperament",
            trait_key="independent",
            trait_value={"level": "high"},
        )
        await client.create_style_example(
            owner_entity_id="00000000-0000-0000-0000-000000000111",
            situation="casual_chat",
            example_text="我晓得。",
        )

    assert seen[0][0] == "/v1/personality/traits"
    assert seen[1][0] == "/v1/personality/style-examples"
