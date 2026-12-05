import httpx
import pytest

from amo_data_client import AmoDataClient


@pytest.mark.asyncio
async def test_sdk_routes_world_and_knowledge_operations_to_shared_api():
    seen = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path))
        if request.url.path == "/v1/knowledge/acquisition-routes":
            assert request.url.params["domain"] == "world"
            return httpx.Response(200, json={"items": [], "count": 0})
        if request.url.path == "/v1/knowledge/search":
            assert request.url.params["q"] == "karst"
            return httpx.Response(200, json={"items": [], "count": 0})
        if request.url.path == "/v1/world/profiles":
            return httpx.Response(200, json={"id": "profile-1"})
        if request.url.path == "/v1/knowledge/sources":
            return httpx.Response(200, json={"id": "source-1"})
        if request.url.path == "/v1/knowledge/concepts":
            return httpx.Response(200, json={"id": "concept-1"})
        if request.url.path == "/v1/knowledge/claims":
            return httpx.Response(200, json={"id": "claim-1"})
        if request.url.path == "/v1/knowledge/interpretations":
            return httpx.Response(200, json={"id": "interpretation-1"})
        if request.url.path == "/v1/knowledge/learning-logs":
            return httpx.Response(200, json={"id": "learning-1"})
        raise AssertionError(f"unexpected path {request.url.path}")

    async with AmoDataClient(
        "https://data.example.test",
        "test-token",
        transport=httpx.MockTransport(handler),
    ) as client:
        await client.list_knowledge_acquisition_routes("world")
        await client.search_knowledge("karst", "world")
        await client.create_world_profile(entity_id="entity-1", entity_kind="CITY")
        await client.register_knowledge_source(title="source")
        await client.create_knowledge_concept(title="concept")
        await client.create_knowledge_claim(claim_text="claim")
        await client.save_knowledge_interpretation(interpretation="my synthesis")
        await client.save_knowledge_learning_log(query_text="what is karst?")

    assert len(seen) == 8
