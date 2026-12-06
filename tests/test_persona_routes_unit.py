"""persona_routes 单测（纯逻辑 + FakeDB，不连真实数据库）。

覆盖：GET persona/state 与 emotion/state 的中性默认与持久化形态、
GET persona/traits 检索（key/value 行含 her_view、subject 过滤、未命中空、
最新版本、降级、scope）、apply-experience 校验（event_ref 必填、valence 范围）
与转移落库、persona/drift 的 FOUNDATION→GROWTH 追加 + 审计、表未迁移时的降级。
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
        subject_filter: bool = False,
    ) -> None:
        self.traits_rows = traits_rows or []
        self.emotion_row = emotion_row
        self.transition_rows = transition_rows or []
        self.physical_row = physical_row
        self.expression_row = expression_row
        self.fail_with = fail_with
        # True 时模拟真实 SQL 的 WHERE subject_id = $1（persona_traits 检索用）。
        self.subject_filter = subject_filter
        self.executed: list[tuple[str, tuple[Any, ...]]] = []

    async def fetch(self, sql: str, *args: Any) -> list[dict[str, Any]]:
        if self.fail_with is not None:
            raise self.fail_with
        self.executed.append((sql, args))
        if "FROM persona_traits" in sql:
            rows = list(self.traits_rows)
            if self.subject_filter and args:
                rows = [row for row in rows if row.get("subject_id") == args[0]]
            return rows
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
    # GROWTH 新版本与审计均落库（新版本 id 为确定性 uuid5，可直接写 uuid 列）。
    from amo_data.persona_state import canonical_trait_id

    growth_id = canonical_trait_id(SUBJECT, "core_temperament", 2)
    assert conn.executed_containing("INSERT INTO persona_traits", growth_id)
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


# ---------------------------------------------------------------------------
# GET /v1/persona/traits（插件侧 liberal_arts tier-1 检索：key/value 行、
# her_view/associations/feeling 在 value 里、subject 过滤、未命中空、降级）
# ---------------------------------------------------------------------------
LA_HISTORY_VALUE = {
    "subject_key": "history",
    "name": "历史",
    "level": "扎实",
    "grounded": ["课本＋剧＋爷爷讲古三路输入"],
    "her_view": "历史不是背年份，是看当时的人怎么做选择。",
    "associations": ["朝代更替 ↔ 家里辈分与家风的变迁"],
    "feeling": "讲历史时语气会放慢，带点感慨。",
}
LA_JAPANESE_VALUE = {
    "subject_key": "japanese",
    "name": "日语",
    "level": "懂",
    "her_view": "日语给她一种「换了个说法」的松弛感。",
    "associations": ["敬语 ↔ 距离的尺子"],
    "ability": {"recognize": True, "speak_occasionally": True, "understand": True},
    "phrases": [{"jp": "そだね", "meaning": "可不是嘛/是啊"}],
    "feeling": "用日语时带点小小得意。",
}


def _la_trait_row(
    key: str,
    value: dict[str, Any],
    *,
    subject: str = SUBJECT,
    version: int = 1,
    domain: str = "INTEREST",
) -> dict[str, Any]:
    row = _trait_row(
        key=key, domain=domain, partition="GROWTH", mutability="SLOW_DRIFT",
        version=version, value=value,
    )
    row["subject_id"] = subject
    row["contexts"] = json.dumps(["KNOWLEDGE_QA"], ensure_ascii=False)
    return row


def test_persona_traits_returns_seeded_liberal_arts(api):
    client, conn = api
    conn.traits_rows = [
        _la_trait_row("knowledge_history", LA_HISTORY_VALUE),
        _la_trait_row("knowledge_japanese", LA_JAPANESE_VALUE),
    ]
    resp = client.get("/v1/persona/traits", params={"subject_id": SUBJECT})
    assert resp.status_code == 200
    body = resp.json()
    assert body["subject_id"] == SUBJECT
    assert body["persisted"] is True
    assert body["count"] == 2
    by_key = {row["key"]: row for row in body["traits"]}
    assert set(by_key) == {"knowledge_history", "knowledge_japanese"}
    # 插件按 key/value 消费；value 携带她自己的理解（her_view/associations/feeling）。
    history = by_key["knowledge_history"]
    assert history["value"]["her_view"] == LA_HISTORY_VALUE["her_view"]
    assert history["value"]["associations"] == LA_HISTORY_VALUE["associations"]
    assert history["value"]["feeling"] == LA_HISTORY_VALUE["feeling"]
    assert history["contexts"] == ["KNOWLEDGE_QA"]
    japanese = by_key["knowledge_japanese"]
    assert japanese["value"]["ability"]["recognize"] is True
    assert japanese["value"]["phrases"][0]["jp"] == "そだね"
    # 查询带 subject_id 过滤（WHERE subject_id = $1）。
    assert conn.executed_containing("FROM persona_traits", SUBJECT)


def test_persona_traits_defaults_to_canonical_subject(api):
    client, conn = api
    conn.traits_rows = [_la_trait_row("knowledge_history", LA_HISTORY_VALUE)]
    resp = client.get("/v1/persona/traits")  # 缺省 subject_id → 沈心沫
    assert resp.status_code == 200
    body = resp.json()
    assert body["subject_id"] == SUBJECT
    assert body["count"] == 1


def test_persona_traits_key_prefix_and_domain_filters(api):
    client, conn = api
    conn.traits_rows = [
        _la_trait_row("knowledge_history", LA_HISTORY_VALUE),
        _trait_row(
            key="core_temperament", domain="TEMPERAMENT",
            partition="FOUNDATION", mutability="IMMUTABLE",
        ),
    ]
    resp = client.get(
        "/v1/persona/traits",
        params={"subject_id": SUBJECT, "key_prefix": "knowledge_"},
    )
    body = resp.json()
    assert body["count"] == 1
    assert body["traits"][0]["key"] == "knowledge_history"

    resp = client.get(
        "/v1/persona/traits", params={"subject_id": SUBJECT, "domain": "TEMPERAMENT"}
    )
    body = resp.json()
    assert body["count"] == 1
    assert body["traits"][0]["key"] == "core_temperament"


def test_persona_traits_subject_filter_and_empty_miss(api):
    client, conn = api
    conn.subject_filter = True  # 模拟真实 SQL 的 WHERE subject_id = $1
    conn.traits_rows = [_la_trait_row("knowledge_history", LA_HISTORY_VALUE)]
    # 命中：只返回她的行。
    resp = client.get("/v1/persona/traits", params={"subject_id": SUBJECT})
    assert resp.json()["count"] == 1
    # 未命中：空列表，不伪造、不回退默认 subject。
    resp = client.get("/v1/persona/traits", params={"subject_id": "陌生人"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["subject_id"] == "陌生人"
    assert body["persisted"] is False
    assert body["count"] == 0
    assert body["traits"] == []


def test_persona_traits_latest_version_wins(api):
    client, conn = api
    conn.traits_rows = [
        # 故意乱序：路由按 version 取最大，不依赖 SQL 排序。
        _la_trait_row("knowledge_history", {**LA_HISTORY_VALUE, "level": "很扎实"}, version=2),
        _la_trait_row("knowledge_history", LA_HISTORY_VALUE, version=1),
    ]
    resp = client.get("/v1/persona/traits", params={"subject_id": SUBJECT})
    body = resp.json()
    assert body["count"] == 1
    trait = body["traits"][0]
    assert trait["version"] == 2
    assert trait["value"]["level"] == "很扎实"


def test_persona_traits_degrades_when_tables_missing(api):
    client, conn = api
    conn.fail_with = asyncpg.exceptions.UndefinedTableError(
        'relation "persona_traits" does not exist'
    )
    resp = client.get("/v1/persona/traits", params={"subject_id": SUBJECT})
    assert resp.status_code == 200
    body = resp.json()
    assert body["persisted"] is False
    assert body["count"] == 0
    assert body["traits"] == []
    assert "未就绪" in body["note"]


def test_persona_traits_requires_data_read_scope():
    app = FastAPI()
    app.include_router(persona_routes.router)
    app.dependency_overrides[current_principal] = lambda: Principal(
        id=uuid.uuid4(),
        code="test",
        principal_type="TEST",
        scopes=frozenset({"data:write:memory"}),  # 无 data:read
    )
    client = TestClient(app)
    resp = client.get("/v1/persona/traits", params={"subject_id": SUBJECT})
    assert resp.status_code == 403
    assert resp.json()["detail"] == "insufficient_scope"
