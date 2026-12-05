import json

import httpx

from amo_data_client.compat import KnowledgeLink, _reset_for_tests, counters


def test_compat_writes_module_isolated_private_memory_and_searches_same_domain(monkeypatch):
    monkeypatch.setenv("AMO_DATA_API_URL", "https://data.example.test")
    monkeypatch.setenv("AMO_DATA_API_TOKEN", "secret")
    monkeypatch.setenv("AMO_DATA_OWNER_ENTITY_ID", "owner-1")
    monkeypatch.setenv("AMO_KNOWLEDGE_MODULES", "1")
    monkeypatch.delenv("AMO_KNOWLEDGE_DISABLE", raising=False)
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/v1/memories":
            payload = json.loads(request.read())
            assert payload["owner_entity_id"] == "owner-1"
            assert payload["domain"] == "module.finance"
            assert payload["visibility"] == "PRIVATE"
            assert payload["verification"] == "UNCONFIRMED"
            assert payload["event_precision"] == "UNKNOWN"
            assert payload["life_track"] == "WORK_INDEPENDENCE"
            return httpx.Response(200, json={"id": "memory-1", "partition": "GROWTH"})
        if request.url.path == "/v1/context/retrieve":
            payload = json.loads(request.read())
            assert payload["domains"] == ["module.finance"]
            assert payload["entity_ids"] == ["owner-1"]
            return httpx.Response(200, json={
                "count": 1,
                "items": [{"id": "memory-1", "title": "贷款利率", "body": "3.45% 起", "verification": "UNCONFIRMED", "source_ref": "conversation:rate-card"}],
            })
        raise AssertionError(request.url.path)

    _reset_for_tests()
    link = KnowledgeLink(module="finance", transport=httpx.MockTransport(handler))
    try:
        result = link.remember(
            "对公贷款利率按 LPR 上浮，供应链融资 3.45% 起",
            origin_id="rate-card-1",
            idempotency_key="finance-rate-1",
        )
        assert result["ok"] is True
        assert result["status"] == "added"

        found = link.search("贷款利率")
        assert found["ok"] is True
        assert found["items"][0]["id"] == "memory-1"
        assert "3.45% 起" in found["text"]
        assert "[待核验]" in found["text"]
        assert "conversation:rate-card" in found["text"]
        assert link.stats()["stats"]["domain"] == "module.finance"
        assert len(requests) == 2
    finally:
        link.close()
        _reset_for_tests()


def test_compat_fails_closed_without_shared_api_configuration(monkeypatch):
    for key in ("AMO_DATA_API_URL", "AMO_DATA_API_TOKEN", "AMO_DATA_OWNER_ENTITY_ID"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("AMO_KNOWLEDGE_MODULES", "1")
    monkeypatch.delenv("AMO_KNOWLEDGE_DISABLE", raising=False)
    link = KnowledgeLink(module="medical")
    assert link.available() is False
    result = link.remember("门诊挂号费和医保报销规则")
    assert result["ok"] is False
    assert result["status"] == "unavailable"
    link.close()


def test_knowledge_module_uses_shared_knowledge_domain(monkeypatch):
    monkeypatch.setenv("AMO_DATA_API_URL", "https://data.example.test")
    monkeypatch.setenv("AMO_DATA_API_TOKEN", "secret")
    monkeypatch.setenv("AMO_DATA_OWNER_ENTITY_ID", "owner-1")
    monkeypatch.setenv("AMO_KNOWLEDGE_MODULES", "1")
    monkeypatch.delenv("AMO_KNOWLEDGE_DISABLE", raising=False)
    link = KnowledgeLink(module="knowledge", transport=httpx.MockTransport(lambda request: httpx.Response(200, json={})))
    try:
        assert link.domain == "knowledge.general"
    finally:
        link.close()
