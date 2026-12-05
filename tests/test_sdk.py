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
async def test_sdk_appends_memory_revision_with_stable_path_and_payload():
    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url.path == "/v1/memories/memory-123/revisions"
        payload = request.read()
        assert b'"idempotency_key":"revision-1"' in payload
        assert b'"source_ref":"conversation:correction"' in payload
        return httpx.Response(
            200,
            json={
                "id": "memory-456",
                "verification": "UNCONFIRMED",
                "partition": "GROWTH",
                "created_at": "2026-12-05T00:00:00Z",
            },
        )

    async with AmoDataClient(
        "https://data.example.test",
        "test-secret",
        transport=httpx.MockTransport(handler),
    ) as client:
        result = await client.revise_memory(
            "memory-123",
            owner_entity_id="owner-1",
            memory_type="LIFE_EVENT",
            domain="life_history.relationships",
            content="Corrected event details",
            event_precision="UNKNOWN",
            verification="PROPOSED",
            idempotency_key="revision-1",
            source_ref="conversation:correction",
        )

    assert result["id"] == "memory-456"


@pytest.mark.asyncio
async def test_sdk_reads_and_updates_period_level_life_history_coverage():
    requests = []

    async def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.method == "GET":
            assert request.url.path == "/v1/life-history/period-coverage/owner-25"
            return httpx.Response(200, json={"period_count": 81, "track_cell_count": 729, "periods": []})
        assert request.method == "PUT"
        assert request.url.path == "/v1/life-history/period-coverage"
        assert b'"slot_id":"EARLY-ADULT-25"' in request.read()
        return httpx.Response(200, json={"coverage_status": "USER_CONFIRMED"})

    async with AmoDataClient(
        "https://data.example.test",
        "test-secret",
        transport=httpx.MockTransport(handler),
    ) as client:
        overview = await client.get_period_coverage("owner-25")
        updated = await client.update_period_coverage(
            owner_entity_id="owner-25",
            slot_id="EARLY-ADULT-25",
            life_track="RELATIONSHIPS",
            coverage_status="USER_CONFIRMED",
            evidence_refs=["conversation:test"],
        )

    assert overview["track_cell_count"] == 729
    assert updated["coverage_status"] == "USER_CONFIRMED"
    assert len(requests) == 2


@pytest.mark.asyncio
async def test_sdk_resolves_exact_canonical_entity_name():
    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert request.url.path == "/v1/entities/resolve"
        assert request.url.params["canonical_name"] == "沈心沫"
        return httpx.Response(200, json={"id": "owner-25", "canonical_name": "沈心沫", "entity_type": "PERSON", "aliases": ["沫沫"]})

    async with AmoDataClient(
        "https://data.example.test",
        "test-secret",
        transport=httpx.MockTransport(handler),
    ) as client:
        entity = await client.resolve_entity("沈心沫")

    assert entity["id"] == "owner-25"


@pytest.mark.asyncio
async def test_sdk_promotes_verified_growth_memory_to_foundation():
    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url.path == "/v1/memories/growth-1/promote-to-foundation"
        payload = request.read()
        assert b'"slot_id":"PRE-0"' in payload
        return httpx.Response(200, json={"id": "foundation-1", "partition": "FOUNDATION", "verification": "CONFIRMED_BY_USER"})

    async with AmoDataClient(
        "https://data.example.test",
        "test-secret",
        transport=httpx.MockTransport(handler),
    ) as client:
        promoted = await client.promote_memory_to_foundation(
            "growth-1",
            owner_entity_id="owner-25",
            slot_id="PRE-0",
            life_track="FAMILY_HOME",
            source_ref="conversation:confirmed",
            idempotency_key="promote:one",
            review_note="User confirmed and anchored to the correct period.",
        )

    assert promoted["partition"] == "FOUNDATION"



@pytest.mark.asyncio
async def test_sdk_reads_local_document_chunks_and_creates_local_synonyms():
    requests = []

    async def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.method == "GET":
            assert request.url.path == "/v1/knowledge/local-documents/doc-7/chunks"
            assert request.url.params["offset"] == "10"
            assert request.url.params["limit"] == "20"
            return httpx.Response(200, json={"items": [{"page_start": 4}], "total": 30, "llm_calls": 0})
        assert request.method == "POST"
        assert request.url.path == "/v1/knowledge/local-terms"
        assert '"canonical_term":"长江"'.encode("utf-8") in request.content
        assert '"alias_term":"扬子江"'.encode("utf-8") in request.content
        return httpx.Response(201, json={"id": "term-1", "llm_calls": 0, "remote_fetches": 0})

    async with AmoDataClient(
        "http://127.0.0.1:8090",
        "local-secret",
        transport=httpx.MockTransport(handler),
    ) as client:
        chunks = await client.get_local_document_chunks("doc-7", offset=10, limit=20)
        term = await client.create_local_knowledge_term(
            domain="world.geography",
            canonical_term="长江",
            alias_term="扬子江",
            source_ref="local://verified-glossary/yangtze",
            visibility="PRIVATE",
        )

    assert chunks["items"][0]["page_start"] == 4
    assert term["llm_calls"] == 0
    assert len(requests) == 2



@pytest.mark.asyncio
async def test_sdk_downloads_original_local_document_bytes():
    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert request.url.path == "/v1/knowledge/local-documents/doc-9/download"
        return httpx.Response(200, content=b"original source bytes")

    async with AmoDataClient(
        "http://127.0.0.1:8090",
        "local-secret",
        transport=httpx.MockTransport(handler),
    ) as client:
        content = await client.download_local_document("doc-9")

    assert content == b"original source bytes"



@pytest.mark.asyncio
async def test_sdk_imports_and_searches_local_documents_without_remote_retrieval():
    requests = []

    async def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        assert request.headers["Authorization"] == "Bearer local-secret"
        if request.method == "POST":
            assert request.url.path == "/v1/knowledge/local-documents"
            assert request.url.params["domain"] == "world.geography"
            assert request.url.params["file_name"] == "chongqing.txt"
            assert request.headers["Content-Type"] == "text/plain"
            assert request.content == "重庆位于中国西南地区".encode("utf-8")
            return httpx.Response(201, json={
                "id": "doc-1", "chunk_count": 1, "llm_calls": 0, "remote_fetches": 0
            })
        assert request.method == "GET"
        assert request.url.path == "/v1/knowledge/local-search"
        assert request.url.params["q"] == "重庆"
        assert request.url.params["domain"] == "world.geography"
        return httpx.Response(200, json={
            "items": [{"document_id": "doc-1", "content": "重庆位于中国西南地区", "page_start": None}],
            "count": 1,
            "retrieval": "LOCAL_POSTGRES_FTS_TRIGRAM_JIEBA_LEXICON",
            "llm_calls": 0,
            "remote_fetches": 0,
        })

    async with AmoDataClient(
        "http://127.0.0.1:8090",
        "local-secret",
        transport=httpx.MockTransport(handler),
    ) as client:
        imported = await client.import_local_document(
            domain="world.geography",
            title="重庆地理资料",
            file_name="chongqing.txt",
            content="重庆位于中国西南地区".encode("utf-8"),
            content_type="text/plain",
        )
        found = await client.search_local_documents("重庆", "world.geography")

    assert imported["llm_calls"] == 0
    assert found["retrieval"] == "LOCAL_POSTGRES_FTS_TRIGRAM_JIEBA_LEXICON"
    assert found["remote_fetches"] == 0
    assert len(requests) == 2
