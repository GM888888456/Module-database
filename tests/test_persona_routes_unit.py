"""persona_routes 单测（纯逻辑 + FakeDB，不连真实数据库）。

覆盖：GET persona/state 与 emotion/state 的中性默认与持久化形态、
apply-experience 校验（event_ref 必填、valence 范围）与转移落库、
persona/drift 的 FOUNDATION→GROWTH 追加 + 审计、表未迁移时的降级。
"""

import json
import uuid
from contextlib import asynccontextmanager
from typing import Any

import asyncpg
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from amo_data import persona_routes
from amo_data.auth import Principal, current_principal
from amo_data.persona_state import EMOTION_TONES

SUBJECT = "沈心沫"


# ---------------------------------------------------------------------------
# Fake 连接 / 数据库（仿 asyncpg 接口：fetch / fetchrow / execute）
# ---------------------------------------------------------------------------
class FakeConn:
    def __init__(
        self,
        *,
        traits_rows: list[dict[str, Any]] | None = None,
        emotion_row: dict[str, Any] | None = None,
        transition_rows: list[dict[str, Any]] | None = None,
        physical_row: dict[str, Any] | None = None,
        expression_row: dict[str, Any] | None = None,
        fail_with: BaseException | None = None,
    ) -> None:
        self.traits_rows = traits_rows or []
        self.emotion_row = emotion_row
        self.transition_rows = transition_rows or []
        self.physical_row = physical_row
        self.expression_row = expression_row
        self.fail_with = fail_with
        self.executed: list[tuple[str, tuple[Any, ...]]] = []

    async def fetch(self, sql: str, *args: Any) -> list[dict[str, Any]]:
        if self.fail_with is not None:
            raise self.fail_with
        self.executed.append((sql, args))
        if "FROM persona_traits" in sql:
            return list(self.traits_rows)
        if "FROM emotion_transitions" in sql:
            return list(self.transition_rows)
        return []

    async def fetchrow(self, sql: str, *args: Any) -> dict[str, Any] | None:
        if self.fail_with is not None:
            raise self.fail_with
        self.executed.append((sql, args))
        if "FROM emotion_states" in sql:
            return self.emotion_row
        if "FROM physical_states" in sql:
            return self.physical_row
        if "FROM expression_styles" in sql:
            return self.expression_row
        return None

    async def execute(self, sql: str, *args: Any) -> str:
        if self.fail_with is not None:
            raise self.fail_with
        self.executed.append((sql, args))
        return "INSERT 0 1"

    def executed_containing(self, fragment: str, arg_fragment: str = "") -> list[tuple[str, tuple[Any, ...]]]:
        return [
            (sql, args)
            for sql, args in self.executed
            if fragment in sql and arg_fragment in " ".join(str(a) for a in args)
        ]


class FakeDatabase:
    def __init__(self, conn: FakeConn) -> None:
        self.conn = conn

    @asynccontextmanager
    async def connection(self):
        yield self.conn


def _trait_row(
    key: str = "core_temperament",
    domain: str = "TEMPERAMENT",
    partition: str = "FOUNDATION",
    mutability: str = "IMMUTABLE",
    version: int = 1,
    value: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "id": f"trait-{key}-v{version}",
        "subject_id": SUBJECT,
        "trait_domain": domain,
        "trait_key": key,
        "version": version,
        "trait_partition": partition,
        "mutability": mutability,
        "value": json.dumps(value if value is not None else {"traits": ["傲娇嘴硬"]}, ensure_ascii=False),
        "expression_rules": "{}",
        "contexts": "[]",
        "revision": 0,
        "source_ref": "seed/life_history/shen_xinmo_personality.json",
        "verification": "CONFIRMED_BY_USER",
        "supersedes": None,
        "created_at": None,
        "updated_at": None,
    }


@pytest.fixture()
def api(monkeypatch):
    """构造 TestClient + FakeConn，并覆盖鉴权依赖（不打真实 principals 表）。"""
    conn = FakeConn()
    monkeypatch.setattr(persona_routes, "database", FakeDatabase(conn))
    app = FastAPI()
    app.include_router(persona_routes.router)
    app.dependency_overrides[current_principal] = lambda: Principal(
        id=uuid.uuid4(),
        code="test",
        principal_type="TEST",
        scopes=frozenset({"data:read", "data:write:memory"}),
    )
    return TestClient(app), conn


# ---------------------------------------------------------------------------
# GET /v1/persona/state
# ---------------------------------------------------------------------------
def test_persona_state_returns_neutral_defaults_when_empty(api):
    client, conn = api
    resp = client.get("/v1/persona/state", params={"subject_id": SUBJECT})
    assert resp.status_code == 200
    body = resp.json()
    assert body["subject_id"] == SUBJECT
    assert body["persisted"] is False
    assert body["persona"]["trait_count"] == 0
    assert body["emotion"]["emotion"] == "calm"
    assert body["expression_hint"]["tone"] == EMOTION_TONES["calm"]
    assert body["expression_hint"]["register"]


def test_persona_state_returns_seeded_traits(api):
    client, conn = api
    conn.traits_rows = [_trait_row()]
    resp = client.get("/v1/persona/state", params={"subject_id": SUBJECT})
    assert resp.status_code == 200
    body = resp.json()
    assert body["persisted"] is True
    assert body["persona"]["trait_count"] == 1
    assert body["persona"]["foundation_count"] == 1
    traits = body["persona"]["traits"]
    assert traits[0]["key"] == "core_temperament"
    assert traits[0]["value"]["traits"] == ["傲娇嘴硬"]
    assert body["expression_hint"]["tone"] == EMOTION_TONES["calm"]


# ---------------------------------------------------------------------------
# GET /v1/emotion/state
# ---------------------------------------------------------------------------
def test_emotion_state_shape(api):
    client, conn = api
    resp = client.get("/v1/emotion/state", params={"subject_id": SUBJECT})
    assert resp.status_code == 200
    body = resp.json()
    for key in ("emotion", "physical", "expression_style", "recent_transitions"):
        assert key in body
    emotion = body["emotion"]
    for key in ("emotion", "intensity", "mood", "source_event_ref", "changed_because",
                "behavior_effect", "duration_minutes"):
        assert key in emotion
    assert emotion["emotion"] == "calm"
    assert body["physical"]["fatigue"] == 0.0


# ---------------------------------------------------------------------------
# POST /v1/emotion/apply-experience
# ---------------------------------------------------------------------------
def test_apply_experience_requires_event_ref_and_valid_ranges(api):
    client, _ = api
    resp = client.post("/v1/emotion/apply-experience", json={"subject_id": SUBJECT})
    assert resp.status_code == 422  # event_ref min_length=1
    resp = client.post(
        "/v1/emotion/apply-experience",
        json={"subject_id": SUBJECT, "event_ref": "memory_events:t1", "valence": 1.5},
    )
    assert resp.status_code == 422  # valence 超出 [-1, 1]
    resp = client.post(
        "/v1/emotion/apply-experience",
        json={"subject_id": SUBJECT, "event_ref": "memory_events:t1", "kind": "bogus"},
    )
    assert resp.status_code == 422  # kind 只允许 experience|physical


def test_apply_experience_persists_transition_and_emotion(api):
    client, conn = api
    resp = client.post(
        "/v1/emotion/apply-experience",
        json={
            "subject_id": SUBJECT,
            "event_ref": "memory_events:t1",
            "description": "被夸了",
            "valence": 0.8,
            "arousal": 0.7,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["applied"] is True
    assert body["result"]["to_emotion"] == "joy"
    assert body["emotion"]["emotion"] == "joy"
    assert body["emotion"]["source_event_ref"] == "memory_events:t1"
    assert body["expression_hint"]["tone"] == EMOTION_TONES["joy"]
    # 转移与情绪状态均落库，且转移带经历来源。
    assert conn.executed_containing("INSERT INTO emotion_transitions", "memory_events:t1")
    assert conn.executed_containing("INSERT INTO emotion_states", "joy")


def test_apply_experience_physical_kind_does_not_touch_emotion(api):
    client, conn = api
    resp = client.post(
        "/v1/emotion/apply-experience",
        json={"subject_id": SUBJECT, "event_ref": "memory_events:p1", "kind": "physical", "magnitude": 0.8},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["applied"] is True
    assert body["result"]["emotion_changed"] is False
    assert body["physical"]["fatigue"] == 0.8
    assert body["emotion"]["emotion"] == "calm"  # 累 ≠ 不开心
    assert conn.executed_containing("INSERT INTO physical_states")
    assert not conn.executed_containing("INSERT INTO emotion_transitions")


# ---------------------------------------------------------------------------
# POST /v1/persona/drift
# ---------------------------------------------------------------------------
def test_persona_drift_appends_growth_version_for_foundation(api):
    client, conn = api
    conn.traits_rows = [_trait_row()]
    resp = client.post(
        "/v1/persona/drift",
        json={
            "subject_id": SUBJECT,
            "trait_key": "core_temperament",
            "new_value": {"traits": ["傲娇嘴硬", "更温柔一点"]},
            "trigger_event_ref": "memory_events:d1",
            "reason": "长期相处后的自然变化",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["applied"] is True
    assert body["audit"]["change_kind"] == "GROWTH_VERSION"
    assert body["audit"]["trigger_event_ref"] == "memory_events:d1"
    assert body["foundation_immutable_respected"] is True
    assert body["trait"]["version"] == 2
    assert body["trait"]["partition"] == "GROWTH"
    # GROWTH 新版本与审计均落库。
    assert conn.executed_containing("INSERT INTO persona_traits", "v2")
    assert conn.executed_containing("INSERT INTO persona_trait_audit", "memory_events:d1")


def test_persona_drift_requires_trigger_and_existing_trait(api):
    client, conn = api
    resp = client.post(
        "/v1/persona/drift",
        json={"subject_id": SUBJECT, "trait_key": "core_temperament", "new_value": {"x": 1}},
    )
    assert resp.status_code == 422  # trigger_event_ref 必填
    conn.traits_rows = []
    resp = client.post(
        "/v1/persona/drift",
        json={
            "subject_id": SUBJECT,
            "trait_key": "ghost_trait",
            "new_value": {"x": 1},
            "trigger_event_ref": "memory_events:d2",
        },
    )
    assert resp.status_code == 400  # 特征不存在（读取不重生）


# ---------------------------------------------------------------------------
# 表未迁移（迁移 055 未合入）时的降级：GET 中性默认、POST 503
# ---------------------------------------------------------------------------
def test_routes_degrade_when_persona_tables_missing(api):
    client, conn = api
    conn.fail_with = asyncpg.exceptions.UndefinedTableError('relation "persona_traits" does not exist')

    resp = client.get("/v1/persona/state", params={"subject_id": SUBJECT})
    assert resp.status_code == 200
    body = resp.json()
    assert body["persisted"] is False
    assert "未就绪" in body["note"]
    assert body["expression_hint"]["tone"] == EMOTION_TONES["calm"]

    resp = client.get("/v1/emotion/state", params={"subject_id": SUBJECT})
    assert resp.status_code == 200
    assert resp.json()["emotion"]["emotion"] == "calm"

    resp = client.post(
        "/v1/emotion/apply-experience",
        json={"subject_id": SUBJECT, "event_ref": "memory_events:t1", "valence": 0.5},
    )
    assert resp.status_code == 503

    resp = client.post(
        "/v1/persona/drift",
        json={
            "subject_id": SUBJECT,
            "trait_key": "k",
            "new_value": {"x": 1},
            "trigger_event_ref": "memory_events:d1",
        },
    )
    assert resp.status_code == 503

# ---------------------------------------------------------------------------
# V4-1 深化：经历驱动 trait 漂移（落库＋审计）与关系层级表达适配
# ---------------------------------------------------------------------------
def test_apply_experience_with_trait_drift_persists_update_and_audit(api):
    client, conn = api
    conn.traits_rows = [_trait_row(
        key="late_night_snack", domain="HABIT", partition="GROWTH", mutability="SLOW_DRIFT",
        value={"sweetness": 0.4},
    )]
    resp = client.post(
        "/v1/emotion/apply-experience",
        json={
            "subject_id": SUBJECT,
            "event_ref": "memory_events:d1",
            "valence": 0.6,
            "arousal": 0.5,
            "trait_key": "late_night_snack",
            "drift": {"sweetness": 1.0},
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    drift = body["result"]["drift"]
    assert drift["change_kind"] == "SLOW_DRIFT"
    assert drift["trigger_event_ref"] == "memory_events:d1"
    assert body["result"]["trait"]["value"]["sweetness"] == 0.58  # 0.4 + (1.0-0.4)*0.3
    # 漂移与审计均落库。
    assert conn.executed_containing("UPDATE persona_traits")
    assert conn.executed_containing("INSERT INTO persona_trait_audit", "memory_events:d1")


def test_persona_state_relationship_param_adapts_style(api):
    client, conn = api
    resp = client.get("/v1/persona/state", params={"subject_id": SUBJECT, "relationship": "public"})
    assert resp.status_code == 200
    hint = resp.json()["expression_hint"]
    assert hint["relationship"] == "public"
    assert "得体礼貌" in hint["style"]  # 公开层：保持距离、不撒娇
    resp = client.get("/v1/persona/state", params={"subject_id": SUBJECT})
    assert resp.json()["expression_hint"]["relationship"] == "intimate"
