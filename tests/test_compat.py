from uuid import uuid4

from amo_data_client.compat import KnowledgeLink


def configured_link(monkeypatch):
    monkeypatch.setenv("AMO_DATA_API_URL", "http://akc.test")
    monkeypatch.setenv("AMO_DATA_API_TOKEN", "test-token")
    monkeypatch.setenv("AMO_DATA_OWNER_ENTITY_ID", str(uuid4()))
    monkeypatch.setenv("AMO_KNOWLEDGE", "1")
    return KnowledgeLink(module="finance")


def test_compat_remember_uses_akchttp_and_module_domain(monkeypatch):
    link = configured_link(monkeypatch)
    calls = []

    def fake_request(method, path, **kwargs):
        calls.append((method, path, kwargs))
        return {"id": str(uuid4()), "verification": "UNCONFIRMED"}

    monkeypatch.setattr(link, "_request", fake_request)
    result = link.remember(
        "A durable finance module result",
        kind="analysis",
        origin_id="run-42",
        category="portfolio",
        metadata={"source": "unit-test"},
    )

    assert result["ok"] is True
    method, path, kwargs = calls[0]
    assert method == "POST"
    assert path == "/v1/memories"
    assert kwargs["json"]["domain"] == "module_finance"
    assert kwargs["json"]["owner_entity_id"] == link.owner_entity_id
    assert kwargs["json"]["visibility"] == "PRIVATE"


def test_compat_search_includes_module_and_global_product_knowledge(monkeypatch):
    link = configured_link(monkeypatch)
    calls = []

    def fake_request(method, path, **kwargs):
        calls.append((method, path, kwargs))
        return {"items": [{"body": "matched note"}]}

    monkeypatch.setattr(link, "_request", fake_request)
    result = link.search("portfolio", product_key="reader_dushoubu", limit=3, budget_chars=20)

    assert result["ok"] is True
    assert result["text"] == "matched note"
    assert calls[0][2]["json"]["domains"] == ["module_finance", "public_product_knowledge"]
    assert calls[0][2]["json"]["product_key"] == "reader_dushoubu"


def test_compat_remember_refuses_without_owner_entity(monkeypatch):
    monkeypatch.setenv("AMO_DATA_API_URL", "http://akc.test")
    monkeypatch.setenv("AMO_DATA_API_TOKEN", "test-token")
    monkeypatch.delenv("AMO_DATA_OWNER_ENTITY_ID", raising=False)
    monkeypatch.setenv("AMO_KNOWLEDGE", "1")
    link = KnowledgeLink(module="terminal")

    result = link.remember("A sufficiently long memory candidate")

    assert result["ok"] is False
    assert "AMO_DATA_OWNER_ENTITY_ID" in result["reason"]


def test_compat_disabled_without_endpoint_or_token(monkeypatch):
    monkeypatch.delenv("AMO_DATA_API_URL", raising=False)
    monkeypatch.delenv("AMO_DATA_API_TOKEN", raising=False)
    link = KnowledgeLink(module="terminal")

    assert link.enabled() is False
    assert link.available() is False

def test_compat_prefers_per_module_token(monkeypatch):
    monkeypatch.setenv("AMO_DATA_API_URL", "http://akc.test")
    monkeypatch.setenv("AMO_DATA_API_TOKEN", "shared-dev-token")
    monkeypatch.setenv("AMO_DATA_API_TOKEN_FINANCE", "finance-scoped-token")
    link = KnowledgeLink(module="finance")
    assert link.token == "finance-scoped-token"
