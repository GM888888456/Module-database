from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

import pytest

from amo_data.auth import Principal
from amo_data import memory_retrieval as retrieval


@pytest.mark.asyncio
async def test_hybrid_retrieval_propagates_private_owner_and_domain_scope(monkeypatch):
    owner_id = uuid4()
    principal = Principal(
        id=uuid4(),
        code="terminal",
        principal_type="PLUGIN",
        scopes=frozenset({
            "data:read",
            "data:read:private",
            "data:read:domain:module.terminal",
        }),
    )
    seen = {}

    async def fake_path(name):
        async def run(conn, parsed, **kwargs):
            seen[name] = kwargs
            return retrieval.RouteResult(name, "ok", None, [])
        return run

    monkeypatch.setattr(retrieval, "_fts_path", await fake_path("fts"))
    monkeypatch.setattr(retrieval, "_vector_path", await fake_path("vector"))
    monkeypatch.setattr(retrieval, "_entity_path", await fake_path("entity"))
    monkeypatch.setattr(retrieval, "_time_path", await fake_path("time"))
    monkeypatch.setattr(retrieval, "_timeline_path", await fake_path("timeline"))

    await retrieval.hybrid_retrieve(
        retrieval.parse_query("查询模块记忆", now=datetime.now(timezone.utc)),
        principal,
        scope_type="PRIVATE",
        entity_ids=[owner_id],
        conn=object(),
    )

    assert set(seen) == {"fts", "vector", "entity", "time", "timeline"}
    for kwargs in seen.values():
        assert kwargs["anchor_entity_ids"] == [owner_id]
        assert kwargs["domains_to_query"] == ["module.terminal"]


def test_private_anchor_is_passed_to_permission_resolver():
    owner_id = uuid4()
    assert retrieval._resolve_anchor_entity_ids("PRIVATE", None, [owner_id]) == [owner_id]


def test_group_anchor_is_not_replaced_by_private_owner():
    group_id = uuid4()
    assert retrieval._resolve_anchor_entity_ids("GROUP", group_id, None) == [group_id]


def test_retrieval_fails_closed_without_domain_scope():
    principal = Principal(
        id=uuid4(),
        code="under_scoped",
        principal_type="PLUGIN",
        scopes=frozenset({"data:read", "data:read:private"}),
    )
    with pytest.raises(retrieval.PermissionDenied, match="read_domain_scope_required"):
        retrieval._domains_for_principal(principal)


@pytest.mark.asyncio
async def test_entity_discovery_is_skipped_when_owner_or_domain_scoped():
    owner_id = uuid4()
    parsed = retrieval.parse_query("小明是谁", now=datetime.now(timezone.utc))
    result = await retrieval._entity_path(
        object(),
        parsed,
        allowed_visibility=["PRIVATE"],
        anchor_entity_ids=[owner_id],
        domains_to_query=["module.terminal"],
        limit=10,
        include_proposed=False,
    )
    assert result.status == "skipped"
    assert result.reason == "entity_path_requires_scoped_entity_resolution"


class _CaptureConn:
    def __init__(self):
        self.sql = ""
        self.args = ()

    async def fetch(self, sql, *args):
        self.sql = sql
        self.args = args
        return []


@pytest.mark.asyncio
async def test_vector_path_applies_domain_and_owner_predicates(monkeypatch):
    conn = _CaptureConn()
    monkeypatch.setattr(retrieval, "_retrieval_has_embedding_column", _async_true)
    monkeypatch.setattr(retrieval, "_encode_query_vector", lambda _text: [0.0] * 4)
    await retrieval._vector_path(
        conn,
        retrieval.parse_query("finance loan"),
        allowed_visibility=["PRIVATE"],
        domains_to_query=["module.finance"],
        anchor_entity_ids=[uuid4()],
        limit=5,
        include_proposed=False,
    )
    assert "d.domain = ANY($3::text[])" in conn.sql
    assert "d.entity_ids && $4::uuid[]" in conn.sql
    assert conn.args[2] == ["module.finance"]
    assert len(conn.args) == 5


async def _async_true(*_args, **_kwargs):
    return True


@pytest.mark.asyncio
async def test_time_path_applies_domain_and_owner_predicates():
    from datetime import timedelta

    now = datetime.now(timezone.utc)
    parsed = retrieval.ParsedQuery(
        raw_text="finance loan",
        tokens=["finance", "loan"],
        content_tokens=["finance", "loan"],
        time_from=now - timedelta(days=2),
        time_to=now,
    )
    conn = _CaptureConn()
    await retrieval._time_path(
        conn,
        parsed,
        allowed_visibility=["PRIVATE"],
        domains_to_query=["module.finance"],
        anchor_entity_ids=[uuid4()],
        limit=5,
        include_proposed=False,
    )
    assert "d.domain = ANY($4::text[])" in conn.sql
    assert "d.entity_ids && $5::uuid[]" in conn.sql
    assert len(conn.args) == 9


@pytest.mark.asyncio
async def test_timeline_path_applies_domain_and_owner_predicates():
    from datetime import timedelta

    now = datetime.now(timezone.utc)
    parsed = retrieval.ParsedQuery(
        raw_text="finance loan",
        tokens=["finance", "loan"],
        content_tokens=["finance", "loan"],
        time_from=now - timedelta(days=2),
        time_to=now,
    )
    conn = _CaptureConn()
    await retrieval._timeline_path(
        conn,
        parsed,
        allowed_visibility=["PRIVATE"],
        domains_to_query=["module.finance"],
        anchor_entity_ids=[uuid4()],
        limit=5,
        include_proposed=False,
    )
    assert "t.domain = ANY($4::text[])" in conn.sql
    assert "t.participants && $5::uuid[]" in conn.sql
    assert len(conn.args) == 9


@pytest.mark.asyncio
async def test_memory_route_rejects_private_recall_without_owner_entity():
    from fastapi import HTTPException
    from amo_data.memory_routes import RetrieveRequest, retrieve

    principal = Principal(
        id=uuid4(),
        code="terminal",
        principal_type="PLUGIN",
        scopes=frozenset({"data:read", "data:read:private", "data:read:domain:life_history"}),
    )
    with pytest.raises(HTTPException) as exc:
        await retrieve(RetrieveRequest(query="以前发生的事"), principal)
    assert exc.value.status_code == 422
    assert exc.value.detail == "owner_entity_id_required"
