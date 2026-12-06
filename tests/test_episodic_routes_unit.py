"""Unit tests for amo_data.episodic_routes — pure logic + fake-conn handlers.

Covers the V4-3 integration layer (深化版)：

1. 请求 → Episode 映射（8+3 aspect + 9 阶段 + 证据指针 + epistemic_status）；
2. 幂等：dedup_key -> idempotency_key/request_hash（同键同载荷 created=false，
   同键异载荷 409，新键落库带幂等列，确定性 episode_id）；
3. 检索镜像：retrieval_documents EPISODE 行（zh_tokens 尽力而为），镜像失败
   fail-open 不阻断落库；
4. retrieve：FTS（simple+zh ts_rank）＋向量（可降级）经 rrf_fuse 融合，
   皆空回退 ILIKE；visibility/属主锚定参数化；
5. 响应形态（aspects/stages/time_anomalies/created）与 SQL 契约。

fastapi/pydantic/pydantic_settings/asyncpg 缺失时装最小替身（不依赖真实
数据库；CI 有真实包时自动用真的）。向量路的查询编码在测试中显式打桩，
保证两种环境下行为一致。
"""

import asyncio
import importlib.util
import json
import sys
import types
import unittest
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from uuid import UUID


def _install_minimal_stubs() -> None:
    """缺 fastapi/pydantic 等依赖时装最小替身，保证本文件可被收集运行。"""
    if importlib.util.find_spec("fastapi") is None:
        fastapi = types.ModuleType("fastapi")

        class _Router:
            def __init__(self, **kwargs):
                self.kwargs = kwargs

            def _route(self, method, path, **kw):
                def deco(fn):
                    fn.__route_method__ = method
                    fn.__route_path__ = path
                    return fn

                return deco

            def post(self, path, **kw):
                return self._route("POST", path, **kw)

            def get(self, path, **kw):
                return self._route("GET", path, **kw)

        class HTTPException(Exception):
            def __init__(self, status_code, detail=""):
                super().__init__(detail)
                self.status_code = status_code
                self.detail = detail

        security = types.ModuleType("fastapi.security")

        class HTTPBearer:
            def __init__(self, **kwargs):
                self.kwargs = kwargs

        class HTTPAuthorizationCredentials:
            def __init__(self, scheme="", credentials=""):
                self.scheme = scheme
                self.credentials = credentials

        security.HTTPBearer = HTTPBearer
        security.HTTPAuthorizationCredentials = HTTPAuthorizationCredentials

        status = types.ModuleType("fastapi.status")
        status.HTTP_401_UNAUTHORIZED = 401
        status.HTTP_403_FORBIDDEN = 403
        status.HTTP_422_UNPROCESSABLE_ENTITY = 422

        fastapi.APIRouter = _Router
        fastapi.Depends = lambda dependency=None: ("depends", dependency)
        fastapi.Query = lambda default=None, **kw: default
        fastapi.HTTPException = HTTPException
        fastapi.security = security
        fastapi.status = status
        sys.modules["fastapi"] = fastapi
        sys.modules["fastapi.security"] = security
        sys.modules["fastapi.status"] = status

    if importlib.util.find_spec("pydantic") is None:
        pydantic = types.ModuleType("pydantic")

        class BaseModel:
            def __init__(self, **data):
                for key, value in data.items():
                    setattr(self, key, value)

        pydantic.BaseModel = BaseModel
        pydantic.Field = lambda default=None, **kw: default
        sys.modules["pydantic"] = pydantic

    if importlib.util.find_spec("pydantic_settings") is None:
        settings_mod = types.ModuleType("pydantic_settings")
        settings_mod.BaseSettings = type("BaseSettings", (), {})
        settings_mod.SettingsConfigDict = lambda **kw: kw
        sys.modules["pydantic_settings"] = settings_mod

    if importlib.util.find_spec("asyncpg") is None:
        asyncpg_mod = types.ModuleType("asyncpg")
        asyncpg_mod.Connection = object
        sys.modules["asyncpg"] = asyncpg_mod


_install_minimal_stubs()

from amo_data import episodic_routes as routes
from amo_data.auth import Principal
from amo_data.episodic_memory import (
    EPISODE_SOURCE_TYPE,
    PROCESS_STAGES,
    episode_request_hash,
)

OWNER = "22222222-2222-2222-2222-222222222222"
POINTER = {"source_table": "memory_items", "source_id": "11111111-1111-1111-1111-111111111111"}
PRINCIPAL_PRIVATE = Principal(
    id=UUID(int=1), code="tester", principal_type="USER",
    scopes=frozenset({"data:write:memory", "data:read", "data:read:private"}),
)
PRINCIPAL_PUBLIC_ONLY = Principal(
    id=UUID(int=2), code="viewer", principal_type="USER",
    scopes=frozenset({"data:read"}),
)


# ---------------------------------------------------------------------------
# helpers / fakes
# ---------------------------------------------------------------------------


class FakeRecord:
    def __init__(self, data):
        self._data = dict(data)

    def keys(self):
        return self._data.keys()

    def __getitem__(self, key):
        return self._data[key]


class FakeConn:
    """按 SQL 内容分发的 asyncpg 替身；记录全部调用。"""

    def __init__(
        self,
        *,
        owner_exists=True,
        idempotent_sequence=None,
        insert_result=None,
        fts_rows=(),
        vector_rows=(),
        ilike_rows=(),
        episode_ref=None,
        embedding_column=False,
        fail_index=False,
    ):
        self.owner_exists = owner_exists
        self.idempotent_sequence = list(idempotent_sequence or [])
        self.insert_result = insert_result
        self.fts_rows = list(fts_rows)
        self.vector_rows = list(vector_rows)
        self.ilike_rows = list(ilike_rows)
        self.episode_ref = episode_ref
        self.embedding_column = embedding_column
        self.fail_index = fail_index
        self.calls: list[tuple[str, str, tuple]] = []

    def _next_idempotent(self):
        if self.idempotent_sequence:
            return self.idempotent_sequence.pop(0)
        return None

    @asynccontextmanager
    async def transaction(self):
        yield self

    async def fetchrow(self, sql, *params):
        self.calls.append(("fetchrow", sql, params))
        if "FROM entities" in sql:
            return FakeRecord({"ok": 1}) if self.owner_exists else None
        if "SELECT id, request_hash" in sql:
            value = self._next_idempotent()
            return FakeRecord(value) if value else None
        if "SELECT source_ref" in sql:
            return FakeRecord({"source_ref": self.episode_ref}) if self.episode_ref else None
        if "INSERT INTO memory_items" in sql:
            return FakeRecord({"id": self.insert_result}) if self.insert_result else None
        return None

    async def fetch(self, sql, *params):
        self.calls.append(("fetch", sql, params))
        if "search_vector" in sql or "ts_rank" in sql:
            return [FakeRecord(row) for row in self.fts_rows]
        if "embedding <=>" in sql:
            return [FakeRecord(row) for row in self.vector_rows]
        if "FROM memory_items" in sql:
            return [FakeRecord(row) for row in self.ilike_rows]
        return []

    async def fetchval(self, sql, *params):
        self.calls.append(("fetchval", sql, params))
        return self.embedding_column

    async def execute(self, sql, *params):
        self.calls.append(("execute", sql, params))
        if self.fail_index and "retrieval_documents" in sql:
            raise RuntimeError("index unavailable")
        return "INSERT 0 1"


class FakeDatabase:
    def __init__(self, conn):
        self.conn = conn

    @asynccontextmanager
    async def connection(self):
        yield self.conn


def full_payload(**overrides):
    """完整的咖啡店经历请求（8 aspect + 9 阶段 + 证据指针）。"""
    payload = {
        "title": "周末去咖啡店",
        "owner_entity_id": OWNER,
        "domain": "daily_life",
        "why": "想找个安静地方看书",
        "pre_state": {"value": "在家休息，有点无聊", "epistemic_status": "USER_STATED"},
        "choice": "选了公司附近的 % Arabica",
        "duration": {"value": "大概坐了二十分钟", "uncertain": True},
        "actions": "点了手冲，看了半小时书",
        "feeling": {"value": "比预期安静，但座位有点硬", "epistemic_status": "USER_STATED"},
        "worth_revisiting": "值得再去，但不常去",
        "future_influence": "以后想看书优先选有软座的店",
        "stages": [
            {"stage": name, "started_at": f"2026-12-05T08:{i:02d}:00+00:00",
             "ended_at": f"2026-12-05T08:{i + 1:02d}:00+00:00",
             "epistemic_status": "USER_STATED"}
            for i, name in enumerate(PROCESS_STAGES)
        ],
        "source_pointers": [dict(POINTER, label="用户口述原文")],
        "recorded_at": "2026-12-05T10:00:00+00:00",
    }
    payload.update(overrides)
    return payload


def doc_row(**overrides):
    """retrieval_documents 镜像行（FTS/向量路返回形态）。"""
    row = {
        "id": UUID(int=77),
        "source_id": UUID(int=42),
        "source_type": "EPISODE",
        "domain": "daily_life",
        "title": "周末去咖啡店",
        "body": "[episode ep-x] 周末去咖啡店 …",
        "partition": "GROWTH",
        "visibility": "PRIVATE",
        "verification": "OBSERVED",
        "source_ref": None,
        "confidence": None,
        "valid_from": None,
        "valid_to": None,
        "recorded_at": datetime(2026, 12, 5, 10, tzinfo=timezone.utc),
        "updated_at": datetime(2026, 12, 5, 10, tzinfo=timezone.utc),
        "entity_ids": [UUID(OWNER)],
    }
    row.update(overrides)
    return row


def memory_row(**overrides):
    """memory_items 行（ILIKE 回退路返回形态）。"""
    row = {
        "id": UUID(int=42),
        "title": "周末去咖啡店",
        "summary": "周末去咖啡店",
        "content": "渲染文本",
        "event_start": None,
        "event_end": None,
        "verification": "OBSERVED",
        "epistemic_status": "USER_STATED",
        "conflict_group": None,
        "source_type": EPISODE_SOURCE_TYPE,
        "source_ref": None,
        "recorded_at": None,
    }
    row.update(overrides)
    return row


# ---------------------------------------------------------------------------
# 1. 请求 -> Episode 映射
# ---------------------------------------------------------------------------


class BuildEpisodeTests(unittest.TestCase):
    def test_full_payload_keeps_everything(self):
        episode = routes.build_episode_from_payload(full_payload())
        for aspect in routes.ASPECT_FIELDS:
            self.assertIsNotNone(episode.detail(aspect), aspect)
        self.assertEqual([s.stage for s in episode.ordered_stages], list(PROCESS_STAGES))
        self.assertEqual(len(episode.source_pointers), 1)
        self.assertTrue(episode.is_firsthand)
        self.assertEqual(episode.owner_entity_id, OWNER)
        self.assertEqual(episode.domain, "daily_life")

    def test_plain_string_aspect_defaults_user_stated(self):
        episode = routes.build_episode_from_payload({"title": "t", "why": "想喝咖啡"})
        self.assertEqual(episode.detail("why").epistemic_status, "USER_STATED")

    def test_dict_aspect_keeps_epistemic_and_uncertainty(self):
        episode = routes.build_episode_from_payload(full_payload())
        duration = episode.detail("duration")
        self.assertTrue(duration.uncertain)
        self.assertEqual(duration.value, "大概坐了二十分钟")

    def test_model_generated_detail_demoted(self):
        episode = routes.build_episode_from_payload({
            "title": "t",
            "details": [{"aspect": "feeling", "value": "模型想象", "model_generated": True,
                         "epistemic_status": "USER_STATED"}],
        })
        detail = episode.detail("feeling")
        self.assertEqual(detail.epistemic_status, "INFERRED")
        self.assertFalse(episode.is_firsthand)

    def test_model_synthesized_passthrough(self):
        episode = routes.build_episode_from_payload(
            {"title": "t", "why": "用户说过", "model_synthesized": True}
        )
        self.assertTrue(episode.model_synthesized)
        self.assertFalse(episode.is_firsthand)

    def test_extended_aspects_become_details(self):
        episode = routes.build_episode_from_payload({
            "title": "t",
            "location": "公司附近",
            "companions": {"value": "阿沫", "epistemic_status": "USER_STATED"},
            "cost": 38,
        })
        self.assertEqual(episode.detail("location").value, "公司附近")
        self.assertEqual(episode.detail("companions").value, "阿沫")
        self.assertEqual(episode.detail("cost").value, "38")

    def test_invalid_inputs_raise_value_error(self):
        with self.assertRaises(ValueError):
            routes.build_episode_from_payload({"title": "  "})
        with self.assertRaises(ValueError):
            routes.build_episode_from_payload({"title": "t", "stages": [{"stage": "sleep"}]})
        with self.assertRaises(TypeError):
            routes.build_episode_from_payload(["not", "a", "mapping"])

    def test_missing_optional_fields_tolerated(self):
        episode = routes.build_episode_from_payload({"title": "最小"})
        self.assertEqual(episode.stages, ())
        self.assertEqual(episode.details, ())
        self.assertEqual(episode.partition, "GROWTH")
        self.assertEqual(episode.visibility, "PRIVATE")


class RequestToPayloadTests(unittest.TestCase):
    def test_mapping_passthrough(self):
        payload = {"title": "t", "why": "w"}
        self.assertEqual(routes.request_to_payload(payload), payload)

    def test_model_dump_path(self):
        class WithDump:
            def model_dump(self):
                return {"title": "t"}

        self.assertEqual(routes.request_to_payload(WithDump()), {"title": "t"})

    def test_getattr_fallback_path(self):
        class Plain:
            title = "t"
            why = "w"

        payload = routes.request_to_payload(Plain())
        self.assertEqual(payload["title"], "t")
        self.assertEqual(payload["why"], "w")
        self.assertIsNone(payload["dedup_key"])  # 缺失字段 -> None


class PureHelperTests(unittest.TestCase):
    def test_episode_id_for_dedup_is_deterministic(self):
        a = routes.episode_id_for_dedup("turn:abc")
        b = routes.episode_id_for_dedup("turn:abc")
        self.assertEqual(a, b)
        self.assertTrue(a.startswith("ep-"))
        self.assertEqual(len(a), len("ep-") + 16)
        self.assertNotEqual(a, routes.episode_id_for_dedup("turn:xyz"))
        self.assertIsNone(routes.episode_id_for_dedup(None))
        self.assertIsNone(routes.episode_id_for_dedup(""))

    def test_episode_request_hash_ignores_dedup_key(self):
        payload_a = {"title": "t", "why": "w", "dedup_key": "k1"}
        payload_b = {"title": "t", "why": "w", "dedup_key": "k2"}
        self.assertEqual(episode_request_hash(payload_a), episode_request_hash(payload_b))
        payload_c = {"title": "t", "why": "完全不同的内容"}
        self.assertNotEqual(episode_request_hash(payload_a), episode_request_hash(payload_c))

    def test_episode_request_hash_handles_non_json_values(self):
        payload = {"title": "t", "when": datetime(2026, 12, 5, tzinfo=timezone.utc)}
        digest = episode_request_hash(payload)
        self.assertEqual(len(digest), 64)


# ---------------------------------------------------------------------------
# 2. 响应形态 / SQL 契约
# ---------------------------------------------------------------------------


class ResponseShapeTests(unittest.TestCase):
    def test_record_response_shape(self):
        episode = routes.build_episode_from_payload(full_payload())
        response = routes.episode_record_response(episode, "row-uuid-1")
        self.assertTrue(response["created"])
        self.assertEqual(response["memory_item_id"], "row-uuid-1")
        self.assertEqual(response["episode_id"], episode.episode_id)
        self.assertEqual(response["verification"], episode.verification)
        self.assertEqual(response["epistemic_status"], episode.weakest_epistemic)
        self.assertTrue(response["is_firsthand"])
        self.assertEqual(response["stages_recorded"], 9)
        self.assertEqual(response["stages_missing"], [])
        self.assertEqual(len(response["stages"]), 9)
        self.assertIn("why", response["aspects"])
        self.assertIn(POINTER["source_id"], response["text"])
        self.assertEqual(response["time_anomalies"], [])
        self.assertEqual(response["duration_conflict_stages"], [])

    def test_retrieve_sql_contracts(self):
        self.assertIn("ts_rank", routes._EPISODE_FTS_SQL)
        self.assertIn("search_vector_zh", routes._EPISODE_FTS_SQL)
        self.assertIn("d.source_type = $2", routes._EPISODE_FTS_SQL)
        self.assertIn("embedding <=> $3::vector", routes._EPISODE_VECTOR_SQL)
        self.assertIn("ON CONFLICT (source_type, source_id) DO NOTHING",
                      routes._INDEX_EPISODE_SQL)
        self.assertIn("visibility = ANY($2::text[])", routes._RETRIEVE_SQL)
        self.assertIn("ILIKE", routes._RETRIEVE_SQL)
        self.assertIn("LIMIT $7", routes._RETRIEVE_SQL)
        self.assertEqual(EPISODE_SOURCE_TYPE, "EPISODE_RECORD")
        self.assertEqual(routes.EPISODE_INDEX_SOURCE_TYPE, "EPISODE")

    def test_row_to_retrieve_result_parses_source_ref(self):
        episode = routes.build_episode_from_payload(full_payload())
        row = memory_row(source_ref=json.dumps(episode.to_dict(), ensure_ascii=False))
        result = routes.row_to_retrieve_result(row)
        self.assertEqual(result["id"], str(UUID(int=42)))
        self.assertEqual(result["memory_item_id"], str(UUID(int=42)))
        self.assertEqual(result["paths"], ["ilike_fallback"])
        self.assertIn("episode", result)  # 摘要可回溯原文
        self.assertEqual(result["episode"]["episode_id"], episode.episode_id)

    def test_row_to_retrieve_result_bad_source_ref_tolerated(self):
        result = routes.row_to_retrieve_result({"id": None, "source_ref": "{broken"})
        self.assertIsNone(result["id"])
        self.assertIsNone(result["episode"])  # 解析失败不附结构，但不抛错

    def test_candidate_to_item_shape(self):
        candidate = routes._row_to_candidate(doc_row(source_ref="{}"), "fts")
        item = routes._candidate_to_item(candidate, rrf_score=0.032787,
                                         ranks={"fts": 1})
        self.assertEqual(item["memory_item_id"], str(UUID(int=42)))
        self.assertEqual(item["rrf_score"], 0.032787)
        self.assertEqual(item["paths"], ["fts"])
        self.assertEqual(item["episode"], {})

    def test_parse_subject_id(self):
        self.assertIsNone(routes._parse_subject_id(None))
        self.assertIsNone(routes._parse_subject_id(""))
        self.assertEqual(routes._parse_subject_id(OWNER), UUID(OWNER))
        with self.assertRaises(routes.HTTPException) as ctx:
            routes._parse_subject_id("not-a-uuid")
        self.assertEqual(ctx.exception.status_code, 422)


# ---------------------------------------------------------------------------
# 3. record handler（幂等 + 镜像，FakeConn）
# ---------------------------------------------------------------------------


class RecordHandlerTests(unittest.TestCase):
    def _run(self, coro, conn):
        original = routes.database
        routes.database = FakeDatabase(conn)
        try:
            return asyncio.run(coro)
        finally:
            routes.database = original

    def _request(self, **overrides):
        fields = dict(title="周末去咖啡店", owner_entity_id=OWNER,
                      why="想找个安静地方看书",
                      feeling={"value": "比预期安静", "epistemic_status": "USER_STATED"},
                      stages=[{"stage": "act", "started_at": "2026-12-05T08:40:00+00:00",
                               "ended_at": "2026-12-05T09:40:00+00:00",
                               "epistemic_status": "USER_STATED"}],
                      source_pointers=[dict(POINTER)])
        fields.update(overrides)
        return routes.EpisodeRecordRequest(**fields)

    def _inserts(self, conn):
        return [c for c in conn.calls if "INSERT INTO memory_items" in c[1]]

    def test_new_key_inserts_with_idempotency_columns_and_index(self):
        conn = FakeConn(insert_result=UUID(int=42))
        request = self._request(dedup_key="turn:abc")
        expected_hash = episode_request_hash(routes.request_to_payload(request))
        response = self._run(routes.record_episodic(request, PRINCIPAL_PRIVATE), conn)
        self.assertTrue(response["created"])
        self.assertEqual(response["memory_item_id"], str(UUID(int=42)))
        # 确定性 episode_id（重放同一身份）
        self.assertEqual(response["episode_id"], routes.episode_id_for_dedup("turn:abc"))
        inserts = self._inserts(conn)
        self.assertEqual(len(inserts), 1)
        params = inserts[0][2]
        self.assertEqual(params[16], EPISODE_SOURCE_TYPE)   # source_type 参数位
        self.assertEqual(params[21], "turn:abc")            # idempotency_key
        self.assertEqual(params[22], expected_hash)         # request_hash
        # 检索镜像行（①FTS/向量数据源 + ④/v1/memory/retrieve 协同）
        index_calls = [c for c in conn.calls
                       if c[0] == "execute" and "INSERT INTO retrieval_documents" in c[1]]
        self.assertEqual(len(index_calls), 1)
        index_params = index_calls[0][2]
        self.assertEqual(index_params[0], "EPISODE")
        self.assertEqual(index_params[1], UUID(int=42))
        self.assertEqual(index_params[14], "APPEND_ONLY")
        # 时间参数绑定 datetime 对象（asyncpg ::timestamptz 回归保护）
        self.assertIsInstance(index_params[11], datetime)  # valid_from
        self.assertIsInstance(index_params[12], datetime)  # valid_to

    def test_idempotent_hit_returns_existing_without_insert(self):
        episode = routes.build_episode_from_payload(full_payload())
        request = routes.EpisodeRecordRequest(**{
            k: v for k, v in full_payload().items() if k in routes.REQUEST_FIELDS
        }, dedup_key="turn:hit")
        request_hash = episode_request_hash(routes.request_to_payload(request))
        conn = FakeConn(
            idempotent_sequence=[{
                "id": UUID(int=9),
                "request_hash": request_hash,
            }],
            episode_ref=json.dumps(episode.to_dict(), ensure_ascii=False),
        )
        response = self._run(routes.record_episodic(request, PRINCIPAL_PRIVATE), conn)
        self.assertFalse(response["created"])
        self.assertEqual(response["memory_item_id"], str(UUID(int=9)))
        self.assertEqual(response["episode_id"], episode.episode_id)  # 从 source_ref 重建
        self.assertEqual(self._inserts(conn), [])  # 未新增行
        self.assertEqual([c for c in conn.calls
                          if "INSERT INTO retrieval_documents" in c[1]], [])

    def test_same_key_different_payload_409(self):
        conn = FakeConn(idempotent_sequence=[{
            "id": UUID(int=9),
            "request_hash": "0" * 64,  # 与本次载荷哈希不符
        }])
        with self.assertRaises(routes.HTTPException) as ctx:
            self._run(
                routes.record_episodic(self._request(dedup_key="turn:abc"),
                                       PRINCIPAL_PRIVATE),
                conn,
            )
        self.assertEqual(ctx.exception.status_code, 409)
        self.assertEqual(ctx.exception.detail, "idempotency_key_payload_mismatch")
        self.assertEqual(self._inserts(conn), [])

    def test_conflict_race_reselects_existing(self):
        # 预查未命中 -> INSERT ON CONFLICT 落空 -> 再查命中（并发写入，同载荷）
        request = self._request(dedup_key="turn:abc")
        request_hash = episode_request_hash(routes.request_to_payload(request))
        conn = FakeConn(
            idempotent_sequence=[None, {"id": UUID(int=9), "request_hash": request_hash}],
            episode_ref=None,
        )
        response = self._run(routes.record_episodic(request, PRINCIPAL_PRIVATE), conn)
        self.assertFalse(response["created"])
        self.assertEqual(response["memory_item_id"], str(UUID(int=9)))

    def test_no_dedup_key_plain_insert_still_indexed(self):
        conn = FakeConn(insert_result=UUID(int=42))
        response = self._run(routes.record_episodic(self._request(), PRINCIPAL_PRIVATE), conn)
        self.assertTrue(response["created"])
        inserts = self._inserts(conn)
        self.assertEqual(len(inserts), 1)
        self.assertEqual(len(inserts[0][2]), 21)  # 无幂等列（基础 21 参数）
        self.assertTrue(any("INSERT INTO retrieval_documents" in c[1] for c in conn.calls))

    def test_index_failure_is_fail_open(self):
        conn = FakeConn(insert_result=UUID(int=42), fail_index=True)
        response = self._run(
            routes.record_episodic(self._request(dedup_key="k"), PRINCIPAL_PRIVATE), conn
        )
        self.assertTrue(response["created"])
        self.assertIn("index_warning", response)  # 经历仍落库，检索增强降级

    def test_unknown_owner_422(self):
        conn = FakeConn(owner_exists=False, insert_result=UUID(int=42))
        with self.assertRaises(routes.HTTPException) as ctx:
            self._run(routes.record_episodic(self._request(), PRINCIPAL_PRIVATE), conn)
        self.assertEqual(ctx.exception.status_code, 422)
        self.assertEqual(ctx.exception.detail, "unknown_owner_entity")
        self.assertEqual(self._inserts(conn), [])

    def test_missing_owner_422(self):
        conn = FakeConn(insert_result=UUID(int=42))
        request = routes.EpisodeRecordRequest(title="t", why="w")
        with self.assertRaises(routes.HTTPException) as ctx:
            self._run(routes.record_episodic(request, PRINCIPAL_PRIVATE), conn)
        self.assertEqual(ctx.exception.status_code, 422)

    def test_invalid_owner_uuid_422(self):
        conn = FakeConn(insert_result=UUID(int=42))
        request = routes.EpisodeRecordRequest(
            title="t", why="w", owner_entity_id="bad-uuid"
        )
        with self.assertRaises(routes.HTTPException) as ctx:
            self._run(routes.record_episodic(request, PRINCIPAL_PRIVATE), conn)
        self.assertEqual(ctx.exception.status_code, 422)
        self.assertEqual(conn.calls, [])  # 未触库


# ---------------------------------------------------------------------------
# 4. retrieve handler（FTS＋向量＋ILIKE 回退，FakeConn）
# ---------------------------------------------------------------------------


class RetrieveHandlerTests(unittest.TestCase):
    def setUp(self):
        self._original_encoder = routes._encode_query_vector
        self._original_probe = routes._retrieval_has_embedding_column
        self._original_database = routes.database

        async def fake_probe(conn):
            return bool(getattr(conn, "embedding_column", False))

        routes._retrieval_has_embedding_column = fake_probe  # 隔离模块级列缓存

    def tearDown(self):
        routes._encode_query_vector = self._original_encoder
        routes._retrieval_has_embedding_column = self._original_probe
        routes.database = self._original_database

    def _run(self, conn, **kwargs):
        params = dict(query="咖啡店", principal=PRINCIPAL_PRIVATE)
        params.update(kwargs)
        routes.database = FakeDatabase(conn)
        routes._encode_query_vector = lambda text: None  # 向量路确定性降级
        try:
            return asyncio.run(routes.retrieve_episodic(**params))
        finally:
            routes.database = self._original_database

    def test_fts_hits_fused_result(self):
        episode = routes.build_episode_from_payload(full_payload())
        conn = FakeConn(fts_rows=[doc_row(
            source_ref=json.dumps(episode.to_dict(), ensure_ascii=False))])
        result = self._run(conn)
        self.assertEqual(result["mode"], "fts")
        self.assertEqual(result["count"], 1)
        item = result["items"][0]
        self.assertEqual(item["memory_item_id"], str(UUID(int=42)))
        self.assertEqual(item["paths"], ["fts"])
        self.assertIn("rrf_score", item)
        self.assertEqual(item["episode"]["episode_id"], episode.episode_id)
        self.assertEqual(result["vector"]["status"], "skipped")
        self.assertEqual(result["also_searchable_via"], "/v1/memory/retrieve")

    def test_vector_only_hits_label_mode(self):
        conn = FakeConn(vector_rows=[doc_row()], embedding_column=True)
        routes._encode_query_vector = lambda text: [0.1] * 8
        routes.database = FakeDatabase(conn)
        try:
            result = asyncio.run(routes.retrieve_episodic(
                query="咖啡店", principal=PRINCIPAL_PRIVATE))
        finally:
            routes.database = self._original_database
        self.assertEqual(result["mode"], "vector")
        self.assertEqual(result["vector"]["status"], "ok")
        self.assertEqual(result["items"][0]["paths"], ["vector"])

    def test_fts_and_vector_fuse(self):
        conn = FakeConn(fts_rows=[doc_row(id=UUID(int=1))],
                        vector_rows=[doc_row(id=UUID(int=2))],
                        embedding_column=True)
        routes._encode_query_vector = lambda text: [0.1] * 8
        routes.database = FakeDatabase(conn)
        try:
            result = asyncio.run(routes.retrieve_episodic(
                query="咖啡店", principal=PRINCIPAL_PRIVATE))
        finally:
            routes.database = self._original_database
        self.assertEqual(result["mode"], "fts+vector")
        self.assertEqual(result["count"], 2)
        self.assertEqual(result["vector"]["status"], "ok")

    def test_ilike_fallback_when_no_index_hits(self):
        episode = routes.build_episode_from_payload(full_payload())
        conn = FakeConn(ilike_rows=[memory_row(
            source_ref=json.dumps(episode.to_dict(), ensure_ascii=False))])
        result = self._run(conn)
        self.assertEqual(result["mode"], "ilike_fallback")
        self.assertEqual(result["count"], 1)
        item = result["items"][0]
        self.assertEqual(item["memory_item_id"], str(UUID(int=42)))
        self.assertEqual(item["paths"], ["ilike_fallback"])
        self.assertEqual(item["episode"]["episode_id"], episode.episode_id)

    def test_empty_everywhere(self):
        result = self._run(FakeConn())
        self.assertEqual(result["mode"], "empty")
        self.assertEqual(result["count"], 0)
        self.assertEqual(result["items"], [])

    def test_visibility_follows_principal_scopes(self):
        conn = FakeConn(fts_rows=[doc_row()])
        self._run(conn, principal=PRINCIPAL_PRIVATE)
        fts_call = next(c for c in conn.calls if "search_vector" in c[1])
        self.assertIn("PRIVATE", fts_call[2][0])  # data:read:private -> 含 PRIVATE
        conn2 = FakeConn(fts_rows=[doc_row()])
        self._run(conn2, principal=PRINCIPAL_PUBLIC_ONLY)
        fts_call2 = next(c for c in conn2.calls if "search_vector" in c[1])
        self.assertEqual(fts_call2[2][0], ["PUBLIC"])  # 无 private scope -> 仅 PUBLIC

    def test_subject_id_anchors_and_validated(self):
        conn = FakeConn(fts_rows=[doc_row()])
        result = self._run(conn, subject_id=OWNER)
        fts_call = next(c for c in conn.calls if "search_vector" in c[1])
        self.assertIn("entity_ids && $6::uuid[]", fts_call[1])
        # $6 声明为 uuid[]：绑定必须是列表（asyncpg 编码回归保护）
        self.assertEqual(fts_call[2][5], [UUID(OWNER)])
        self.assertEqual(result["subject_id"], OWNER)

        with self.assertRaises(routes.HTTPException) as ctx:
            self._run(FakeConn(), subject_id="not-a-uuid")
        self.assertEqual(ctx.exception.status_code, 422)

    def test_limit_passed_to_sql(self):
        conn = FakeConn(fts_rows=[doc_row()])
        self._run(conn, limit=7)
        fts_call = next(c for c in conn.calls if "search_vector" in c[1])
        self.assertEqual(fts_call[2][4], 7)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()