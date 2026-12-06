"""授权虚构人生经历 loader 的 PostgreSQL 集成测试。

用最小内联数据集验证：写入、二次幂等、reality_mode、自然日链接、覆盖账本更新。
整个测试在事务内执行并回滚，不污染共享测试库中其他 bootstrap 断言。
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import asyncpg
import pytest

from amo_data.bootstrap_authorized_biography import apply_bundle
from amo_data.bootstrap_life_history import ROOT, bootstrap_life_history


OWNER_DSN = os.getenv("AMO_DATA_TEST_OWNER_DSN")


def _minimal_bundle() -> dict:
    return {
        "manifest": {
            "record_kind": "AUTHORIZED_FICTIONAL_BIOGRAPHY_DATASET",
            "authorization": {"authorized_by": "墨辞烟", "scope": "用户授权自主生成"},
        },
        "decay_model": {},
        "people": [
            {
                "person_id": "BIO-PER-EXIST-001", "name": "沈心沫", "existing_canonical": True,
                "gender": "FEMALE", "birth_date": "2001-05-20", "role": "SUBJECT",
                "reality_mode": "USER_ASSERTED",
            },
            {
                "person_id": "BIO-PER-EXIST-002", "name": "墨辞烟", "existing_canonical": True,
                "gender": "MALE", "birth_date": "2000-11-05", "role": "PARTNER",
                "reality_mode": "USER_ASSERTED",
            },
            {
                "person_id": "BIO-PER-FAM-001", "name": "沈守田", "gender": "MALE",
                "birth_date": "1952-03-08", "role": "GRANDFATHER",
                "generation": "GRANDPARENT", "family_branch": "PATERNAL",
                "personality": "少言、手巧、护短",
                "appearance": "瘦高、旧蓝布衫、手上有老茧",
                "relationship_to_subject": "爷爷",
                "reality_mode": "FICTIONAL_CANON",
                "attributes": {"dialect": "德江话"},
            },
            {
                "person_id": "BIO-PER-FAM-002", "name": "田秀兰", "gender": "FEMALE",
                "birth_date": "1954-07-12", "role": "GRANDMOTHER",
                "generation": "GRANDPARENT", "family_branch": "PATERNAL",
                "personality": "嗓门大、心软、做饭好吃",
                "appearance": "圆脸、围裙、银耳环",
                "relationship_to_subject": "奶奶",
                "reality_mode": "FICTIONAL_CANON",
                "attributes": {},
            },
        ],
        "places": [
            {
                "place_id": "BIO-PLC-001", "name": "大顶组", "level": "VILLAGE_GROUP",
                "parent_id": None,
                "center": {"lat": 28.31, "lon": 108.21, "radius_km": 2.0},
                "precision": "FUZZY_AREA", "distance_band": "0-1KM",
                "memory_salience": 0.95, "sensory": "柴火味、鸡叫、雨后泥腥味",
                "notes": "家所在村组",
            }
        ],
        "edges": [
            {"from": "BIO-PER-FAM-001", "to": "BIO-PER-EXIST-001",
             "relation": "GRANDFATHER_OF", "dimension": "LINEAGE",
             "reality_mode": "FICTIONAL_CANON", "attributes": {}},
            {"from": "BIO-PER-FAM-002", "to": "BIO-PER-EXIST-001",
             "relation": "GRANDMOTHER_OF", "dimension": "CARE",
             "reality_mode": "FICTIONAL_CANON", "attributes": {}},
        ],
        "facts": [
            {"fact_id": "BIO-FACT-FAM-001", "subject_id": "BIO-PER-FAM-001",
             "predicate": "occupation", "object_value": "务农、会木工",
             "domain": "life_history.family", "confidence": 0.9,
             "reality_mode": "FICTIONAL_CANON"}
        ],
        "events": [
            {
                "event_id": "BIO-EVT-CH-0001",
                "title": "爷爷背她上山看日出",
                "domain": "INTERESTS_SKILLS",
                "life_stage": "PRIMARY",
                "time": {"precision": "DAY", "start": "2009-08-12", "end": None},
                "participants": ["BIO-PER-EXIST-001", "BIO-PER-FAM-001"],
                "place_id": "BIO-PLC-001",
                "summary": "爷爷天不亮背她上后山看日出。",
                "details": "雾还没散，爷爷用背带把她绑在背上，竹杖敲着石阶。山顶风冷，他把外衣裹在她身上。",
                "salience": 0.8, "importance": 70, "clarity": "PARTIAL",
                "emotional_context": {"emotions": ["好奇", "困"], "intensity": 0.6},
                "first_person": {"status": "PRESENT", "text": "我记得爷爷的后背很暖，山上有鸟叫。"},
                "reality_mode": "FICTIONAL_CANON",
            }
        ],
        "memories": [
            {
                "memory_id": "BIO-MEM-CH-0001",
                "event_id": "BIO-EVT-CH-0001",
                "memory_type": "EPISODIC",
                "domain": "life_history.skills",
                "title": "山顶的日出",
                "summary": "爷爷背她上山",
                "content": "天还没亮爷爷就把我背起来，我趴在他背上，听见他喘气。山顶上雾很大，后来太阳一下跳出来，整个山谷都亮了。",
                "precision": "DAY", "start": "2009-08-12", "end": None,
                "clarity": "PARTIAL", "importance": 75,
                "emotions": ["温暖", "害怕"],
                "participants": ["BIO-PER-FAM-001"],
                "life_stage": "PRIMARY", "life_track": "INTERESTS_SKILLS",
                "event_category": "SKILL",
                "reality_mode": "FICTIONAL_CANON",
            }
        ],
        "documents": [
            {"document_id": "BIO-DOC-FAM-001", "title": "沈家三代", "domain": "life_history.family",
             "body": "沈家在大顶组住了三代。" * 20, "reality_mode": "FICTIONAL_CANON"}
        ],
        "routines": [
            {"routine_id": "BIO-HOL-001", "name": "春节拜年", "period": "每年正月初一至十五",
             "place_id": "BIO-PLC-001", "participants": ["BIO-PER-FAM-001", "BIO-PER-FAM-002"],
             "ritual_steps": ["开门炮", "给爷爷奶奶磕头", "走亲戚"],
             "foods": ["腊肉", "糍粑"], "childhood_memory": "她记得磕头后奶奶塞了红包。",
             "reality_mode": "FICTIONAL_CANON"}
        ],
    }


BUNDLE = _minimal_bundle()


@pytest.mark.asyncio
@pytest.mark.skipif(not OWNER_DSN, reason="PostgreSQL owner DSN not configured")
async def test_authorized_biography_loader_is_idempotent_and_writes_canon_records():
    owner = await asyncpg.connect(OWNER_DSN)
    transaction = owner.transaction()
    await transaction.start()
    try:
        seed = json.loads((ROOT / "seed" / "life_history" / "shen_xinmo.json").read_text(encoding="utf-8"))
        await bootstrap_life_history(owner, seed)

        first = await apply_bundle(owner, BUNDLE)
        expected_first = {
            "people_entities": 2,
            "place_entities": 1,
            "facts": 1,
            "relationships": 2,
            "timeline_events": 2,  # 1 业务事件 + 1 节庆惯例事件
            "event_people": 5,
            "event_time_bounds": 1,
            "day_event_links": 1,
            "memories": 1,
            "retrieval_documents": 7,  # 2 新人物 + 1 地点 + 2 事件 + 1 记忆 + 1 文档
            "documents": 1,
            "routines": 1,
            "coverage_cells_updated": 1,
            "period_coverage_updated": 1,
            "missing_places": 0,
            "missing_calendar_days": 0,
            "unknown_participants": 0,
        }
        for key, value in expected_first.items():
            assert first[key] == value, f"{key}: expected {value}, got {first[key]}"

        second = await apply_bundle(owner, BUNDLE)
        assert all(value == 0 for value in second.values()), second

        # 写入内容与授权标记
        person = await owner.fetchrow(
            "SELECT id, reality_mode, source_type FROM entities WHERE canonical_name = '沈守田'"
        )
        assert person is not None and person["reality_mode"] == "FICTIONAL_CANON"
        event = await owner.fetchrow(
            "SELECT reality_mode, verification, precision, start_at, life_track "
            "FROM timeline_events WHERE title = '爷爷背她上山看日出'"
        )
        assert event["reality_mode"] == "FICTIONAL_CANON"
        # 标签卫生：FICTIONAL_CANON 不得携带 CONFIRMED_BY_USER（虚构≠用户确认为真），
        # loader 落库末尾的清洗将其置为 UNCONFIRMED；用户授权由 reality_mode 与审计承载。
        assert event["verification"] == "UNCONFIRMED"
        assert event["precision"] == "DAY"
        assert event["start_at"] is not None
        memory = await owner.fetchrow(
            "SELECT reality_mode, idempotency_key, content FROM memory_items WHERE title = '山顶的日出'"
        )
        assert memory["reality_mode"] == "FICTIONAL_CANON"
        assert memory["idempotency_key"] == "authorized-biography:BIO-MEM-CH-0001"

        day_link = await owner.fetchval(
            """
            SELECT count(*) FROM life_history_day_event_links
            WHERE timeline_event_id = (SELECT id FROM timeline_events WHERE title = '爷爷背她上山看日出')
            """
        )
        assert day_link == 1

        coverage = await owner.fetchrow(
            """
            SELECT coverage_status, review_note FROM life_history_coverage
            WHERE owner_entity_id = (SELECT id FROM entities WHERE canonical_name = '沈心沫')
              AND age_band = '6_11' AND life_track = 'INTERESTS_SKILLS'
            """
        )
        assert coverage["coverage_status"] in {"PARTIAL", "SOURCED"}
        assert "授权生成" in (coverage["review_note"] or "")
    finally:
        await transaction.rollback()
        await owner.close()
