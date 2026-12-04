from contextlib import asynccontextmanager
from datetime import datetime, timezone
from uuid import uuid4

import pytest
from fastapi import HTTPException

from amo_data.auth import Principal
from amo_data.profile_routes import retrieve_profile
from amo_data.schemas import ProfileRetrieveRequest


class FakeConnection:
    def __init__(self, entity_id):
        now = datetime.now(timezone.utc)
        self.entity_id = entity_id
        self.now = now
        self.audit = []

    async def fetchrow(self, query, *args):
        return {
            "id": self.entity_id,
            "entity_type": "PERSON",
            "canonical_name": "沈心沫",
            "aliases": ["小沫", "沫沫"],
            "attributes": {"role": "founder"},
            "partition": "FOUNDATION",
            "visibility": "PRIVATE",
            "verification": "CONFIRMED_BY_USER",
            "reality_mode": "FICTIONAL_CANON",
            "recorded_at": self.now,
        }

    async def fetch(self, query, *args):
        if "FROM personality_traits p" in query:
            return [{
                "id": uuid4(),
                "trait_domain": "temperament",
                "trait_key": "independent",
                "trait_value": {"level": "high"},
                "expression_rules": {},
                "context_conditions": {},
                "mutability": "IMMUTABLE",
                "partition": "FOUNDATION",
                "visibility": "PRIVATE",
                "verification": "CONFIRMED_BY_USER",
                "reality_mode": "FICTIONAL_CANON",
                "source_ref": "canon:persona",
                "revision": 1,
                "recorded_at": self.now,
            }]
        return [{
            "id": uuid4(),
            "situation": "casual_chat",
            "intent": "natural_short_reply",
            "emotional_state": "neutral",
            "example_text": "我晓得。",
            "style_tags": ["concise"],
            "avoid_patterns": ["repetitive_opening"],
            "quality_score": 0.95,
            "partition": "FOUNDATION",
            "visibility": "PRIVATE",
            "verification": "CONFIRMED_BY_USER",
            "reality_mode": "FICTIONAL_CANON",
            "source_ref": "canon:style",
            "recorded_at": self.now,
        }]

    async def execute(self, query, *args):
        self.audit.append((query, args))
        return "INSERT 0 1"


class FakeDatabase:
    def __init__(self, conn):
        self.conn = conn

    @asynccontextmanager
    async def connection(self):
        yield self.conn


@pytest.mark.asyncio
async def test_profile_retrieval_returns_identity_traits_and_style(monkeypatch):
    from amo_data import profile_routes

    entity_id = uuid4()
    conn = FakeConnection(entity_id)
    monkeypatch.setattr(profile_routes, "database", FakeDatabase(conn))
    principal = Principal(
        id=uuid4(),
        code="terminal",
        principal_type="PLUGIN",
        scopes=frozenset({
            "data:read",
            "data:read:domain:identity",
            "data:read:domain:personality",
            "data:read:private",
        }),
    )

    result = await retrieve_profile(ProfileRetrieveRequest(entity_id=entity_id), principal)

    assert result.identity.canonical_name == "沈心沫"
    assert result.identity.reality_mode == "FICTIONAL_CANON"
    assert result.traits[0].trait_key == "independent"
    assert result.style_examples[0].style_tags == ["concise"]
    assert conn.audit


@pytest.mark.asyncio
async def test_profile_retrieval_requires_personality_domain_scope():
    entity_id = uuid4()
    principal = Principal(
        id=uuid4(),
        code="market",
        principal_type="PLUGIN",
        scopes=frozenset({"data:read", "data:read:domain:identity"}),
    )
    request = ProfileRetrieveRequest(entity_id=entity_id)

    with pytest.raises(HTTPException) as error:
        await retrieve_profile(request, principal)

    assert error.value.status_code == 403
    assert error.value.detail == "domain_scope_required"
