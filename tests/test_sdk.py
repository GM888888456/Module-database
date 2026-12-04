import httpx
import pytest

from amo_data_client import AmoDataClient, AmoDataError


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
