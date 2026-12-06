"""Unit tests for amo_data.episodic_routes — pure logic + fake-conn handlers.

Covers the V4-3 integration layer:

1. 请求 → Episode 映射（8 aspect + 9 阶段 + 证据指针 + epistemic_status）；
2. record/retrieve 响应形态与 SQL 契约（source_type='EPISODE_RECORD'、
   ILIKE 关键词、LIMIT 参数化）；
3. handler 薄壳：经 FakeConn 验证落库 INSERT 与召回行解析；非法输入 422。

fastapi/pydantic/pydantic_settings/asyncpg 缺失时装最小替身（与
test_memory_lifecycle_unit 一样不依赖真实数据库；CI 有真实包时自动用真的）。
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
from amo_data.episodic_memory import EPISODE_SOURCE_TYPE, PROCESS_STAGES

OWNER = "22222222-2222-2222-2222-222222222222"
POINTER = {"source_table": "memory_items", "source_id": "11111111-1111-1111-1111-111111111111"}
PRINCIPAL = Principal(
    id=UUID(int=1), code="tester", principal_type="USER",
    scopes=frozenset({"data:write:memory", "data:read"}),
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
    def __init__(self, fetchrow_result=None, fetch_rows=()):
        self.fetchrow_result = fetchrow_result
        self.fetch_rows = list(fetch_rows)
        self.calls: list[tuple[str, str, tuple]] = []

    async def fetchrow(self, sql, *params):
        self.calls.append(("fetchrow", sql, params))
        return self.fetchrow_result

    async def fetch(self, sql, *params):
        self.calls.append(("fetch", sql, params))
        return [FakeRecord(row) for row in self.fetch_rows]


class FakeDatabase:
    def __init__(self, conn):
        self.conn = conn

    @asynccontextmanager
    async def connection(self):
        yield self.conn


def full_payload():
    """完整的咖啡店经历请求（8 aspect + 9 阶段 + 证据指针）。"""
    return {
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

    def test_invalid_inputs_raise_value_error(self):
        with self.assertRaises(ValueError):
            routes.build_episode_from_payload({"title": "  "})
        with self.assertRaises(ValueError):
            routes.build_episode_from_payload(
                {"title": "t", "stages": [{"stage": "sleep"}]}
            )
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
        self.assertIsNone(payload["details"])  # 缺失字段 -> None


# ---------------------------------------------------------------------------
# 2. 响应形态 / SQL 契约
# ---------------------------------------------------------------------------


class ResponseShapeTests(unittest.TestCase):
    def test_record_response_shape(self):
        episode = routes.build_episode_from_payload(full_payload())
        response = routes.episode_record_response(episode, "row-uuid-1")
        self.assertEqual(response["memory_item_id"], "row-uuid-1")
        self.assertEqual(response["episode_id"], episode.episode_id)
        self.assertEqual(response["verification"], episode.verification)
        self.assertEqual(response["epistemic_status"], episode.weakest_epistemic)
        self.assertTrue(response["is_firsthand"])
        self.assertEqual(response["stages_recorded"], 9)
        self.assertEqual(response["stages_missing"], [])
        self.assertIn(POINTER["source_id"], response["text"])

    def test_retrieve_sql_contract(self):
        self.assertIn("source_type = $1", routes._RETRIEVE_SQL)
        self.assertIn("ILIKE", routes._RETRIEVE_SQL)
        self.assertIn("LIMIT $6", routes._RETRIEVE_SQL)
        self.assertIn("deleted_at IS NULL", routes._RETRIEVE_SQL)
        self.assertEqual(EPISODE_SOURCE_TYPE, "EPISODE_RECORD")

    def test_row_to_retrieve_result_parses_source_ref(self):
        episode = routes.build_episode_from_payload(full_payload())
        row = {
            "id": UUID(int=7),
            "title": episode.title,
            "summary": episode.title,
            "content": "渲染文本",
            "event_start": datetime(2026, 12, 5, 8, tzinfo=timezone.utc),
            "event_end": None,
            "verification": episode.verification,
            "epistemic_status": episode.weakest_epistemic,
            "conflict_group": None,
            "source_ref": json.dumps(episode.to_dict(), ensure_ascii=False),
            "recorded_at": "2026-12-05T10:00:00+00:00",
        }
        result = routes.row_to_retrieve_result(row)
        self.assertEqual(result["id"], str(UUID(int=7)))
        self.assertEqual(result["event_start"], "2026-12-05T08:00:00+00:00")
        self.assertIn("episode", result)  # 摘要可回溯原文
        self.assertEqual(result["episode"]["episode_id"], episode.episode_id)
        self.assertEqual(len(result["episode"]["stages"]), 9)

    def test_row_to_retrieve_result_bad_source_ref_tolerated(self):
        result = routes.row_to_retrieve_result({"id": None, "source_ref": "{broken"})
        self.assertIsNone(result["id"])
        self.assertNotIn("episode", result)

    def test_parse_subject_id(self):
        self.assertIsNone(routes._parse_subject_id(None))
        self.assertIsNone(routes._parse_subject_id(""))
        self.assertEqual(routes._parse_subject_id(OWNER), UUID(OWNER))
        with self.assertRaises(routes.HTTPException) as ctx:
            routes._parse_subject_id("not-a-uuid")
        self.assertEqual(ctx.exception.status_code, 422)


# ---------------------------------------------------------------------------
# 3. handler 薄壳（FakeConn，无真实数据库）
# ---------------------------------------------------------------------------


class HandlerTests(unittest.TestCase):
    def _run(self, coro, conn):
        original = routes.database
        routes.database = FakeDatabase(conn)
        try:
            return asyncio.run(coro)
        finally:
            routes.database = original

    def test_record_handler_persists_episode(self):
        conn = FakeConn(fetchrow_result=FakeRecord({"id": UUID(int=42)}))
        request = routes.EpisodeRecordRequest(
            title="周末去咖啡店",
            owner_entity_id=OWNER,
            why="想找个安静地方看书",
            feeling={"value": "比预期安静", "epistemic_status": "USER_STATED"},
            stages=[{"stage": "act", "started_at": "2026-12-05T08:40:00+00:00",
                     "ended_at": "2026-12-05T09:40:00+00:00",
                     "epistemic_status": "USER_STATED"}],
            source_pointers=[dict(POINTER)],
        )
        response = self._run(routes.record_episodic(request, PRINCIPAL), conn)
        self.assertEqual(response["memory_item_id"], str(UUID(int=42)))
        self.assertTrue(response["is_firsthand"])
        self.assertEqual(len(conn.calls), 1)
        kind, sql, params = conn.calls[0]
        self.assertEqual(kind, "fetchrow")
        self.assertIn("INSERT INTO memory_items", sql)
        # source_type='EPISODE_RECORD' 以参数写入（第 17 个参数，0 基 16）
        self.assertEqual(params[16], EPISODE_SOURCE_TYPE)
        # epistemic_status（054 列）随行走
        self.assertIn(params[18], {"USER_STATED", "SOURCE_VERIFIED", "DERIVED",
                                   "INFERRED", "UNKNOWN"})

    def test_record_handler_missing_owner_422(self):
        # memory_items.owner_entity_id NOT NULL：无属主 -> 422，不触库
        conn = FakeConn()
        request = routes.EpisodeRecordRequest(title="t", why="w")
        with self.assertRaises(routes.HTTPException) as ctx:
            self._run(routes.record_episodic(request, PRINCIPAL), conn)
        self.assertEqual(ctx.exception.status_code, 422)
        self.assertEqual(conn.calls, [])

    def test_record_handler_invalid_owner_422(self):
        # owner 非法 uuid -> persist_episode ValueError -> HTTPException 422
        conn = FakeConn()
        request = routes.EpisodeRecordRequest(title="t", why="w", owner_entity_id="bad-uuid")
        with self.assertRaises(routes.HTTPException) as ctx:
            self._run(routes.record_episodic(request, PRINCIPAL), conn)
        self.assertEqual(ctx.exception.status_code, 422)
        self.assertEqual(conn.calls, [])  # 未触库

    def test_retrieve_handler_returns_items(self):
        episode = routes.build_episode_from_payload(full_payload())
        rows = [{
            "id": UUID(int=7),
            "title": episode.title,
            "summary": episode.title,
            "content": "渲染文本",
            "event_start": None,
            "event_end": None,
            "verification": "OBSERVED",
            "epistemic_status": "USER_STATED",
            "conflict_group": None,
            "source_ref": json.dumps(episode.to_dict(), ensure_ascii=False),
            "recorded_at": None,
        }]
        conn = FakeConn(fetch_rows=rows)
        result = self._run(
            routes.retrieve_episodic("咖啡店", subject_id=OWNER, limit=5,
                                     principal=PRINCIPAL),
            conn,
        )
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["subject_id"], OWNER)
        self.assertEqual(result["items"][0]["title"], episode.title)
        self.assertIn("episode", result["items"][0])
        kind, sql, params = conn.calls[0]
        self.assertEqual(kind, "fetch")
        self.assertEqual(params[0], EPISODE_SOURCE_TYPE)
        self.assertEqual(params[1], UUID(OWNER))
        self.assertEqual(params[2], "%咖啡店%")
        self.assertEqual(params[5], 5)


if __name__ == "__main__":  # pragma: no cover
    unittest.main()