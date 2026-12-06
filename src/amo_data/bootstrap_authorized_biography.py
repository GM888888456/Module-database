"""把用户授权的虚构人生经历数据集写入 PostgreSQL。

数据集位于 ``seed/life_history/authorized_biography/``（见同目录 SCHEMA.md / manifest.json）。
用户（墨辞烟）在 2026-12-06 明确授权「自主生成」这些内容，因此：

* 用户直接给出的事实写 ``reality_mode='USER_ASSERTED'``；
* 授权生成的内容写 ``reality_mode='FICTIONAL_CANON'``；
* 一律 ``source_type='USER_AUTHORIZED_GENERATION'``、``verification='CONFIRMED_BY_USER'``，
  表示「用户已授权该虚构设定」，不是现实取证。

设计要点
--------
- 幂等：所有写入使用 ``uuid5(NAMESPACE_URL, "amo:authorized-biography:<kind>:<stable_id>")``，
  重复执行只报告 0 新增；覆盖单元只从 UNKNOWN/PARTIAL 向 SOURCED/USER_CONFIRMED 单向更新。
- 单向保护：不降级已有 USER_CONFIRMED 覆盖格；不改动既有 seed 加载的 11 条记忆/23 条事件。
- 只写 GROWTH/PRIVATE 记录，不创建 FOUNDATION 记录（避免与不可变基础数据冲突）。
- 每类写入都返回新增计数，供 bootstrap 报告与契约测试比对。

用法::

    AMO_DATA_MIGRATION_DATABASE_URL=postgresql://amo_data:***@host:5432/amo_data \\
        python -m amo_data.bootstrap_authorized_biography
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

import asyncpg

from amo_data.config import get_settings


ROOT = Path(__file__).resolve().parents[2]
BUNDLE_DIR = ROOT / "seed" / "life_history" / "authorized_biography"
SOURCE_TYPE = "USER_AUTHORIZED_GENERATION"
VERIFICATION = "CONFIRMED_BY_USER"
PARTITION = "GROWTH"
VISIBILITY = "PRIVATE"
MUTABILITY = "APPEND_ONLY"
REALITY_MODES = {"USER_ASSERTED", "FICTIONAL_CANON"}

ALLOWED_LIFE_STAGES = {
    "PRE_PRIMARY", "PRIMARY", "MIDDLE", "HIGH", "UNIVERSITY",
    "EARLY_ADULT", "POST_25", "UNKNOWN",
}

ALLOWED_PRECISIONS = {"YEAR", "TERM", "MONTH", "DAY", "DATETIME", "RANGE", "UNKNOWN"}
ALLOWED_CLARITY = {"VAGUE", "PARTIAL", "CLEAR", "PRECISE", "UNKNOWN"}
CAUSAL_RELATION_TYPES = {
    "DIRECT_CAUSE", "CONTRIBUTING_CAUSE", "TRIGGERED", "ENABLES", "PREVENTS",
    "LEADS_TO", "RESULTS_IN", "CAUSES", "CONTRIBUTES_TO", "TRIGGERS",
    "MAINTAINS", "MEDIATES",
}
CAUSAL_STRENGTHS = {"NECESSARY", "SUFFICIENT", "CONTRIBUTORY", "POSSIBLE", "UNKNOWN"}

ALLOWED_EVENT_CATEGORIES = {
    "IDENTITY", "EDUCATION_TRANSITION", "ACADEMIC_EXPERIENCE", "FRIENDSHIP",
    "FAMILY", "INTEREST", "SKILL", "WORK", "RELATIONSHIP", "HEALTH",
    "MILESTONE", "DAILY_LIFE", "OTHER",
}

DOMAIN_TRACK_MAP = (
    ("IDENTITY", "FAMILY_HOME", "IDENTITY"),
    ("FAMILY", "FAMILY_HOME", "FAMILY"),
    ("KINSHIP", "DAILY_LIFE", "DAILY_LIFE"),
    ("NEW_YEAR", "DAILY_LIFE", "DAILY_LIFE"),
    ("HOLIDAY", "DAILY_LIFE", "DAILY_LIFE"),
    ("FESTIVAL", "DAILY_LIFE", "DAILY_LIFE"),
    ("SCHOOL", "EDUCATION", "ACADEMIC_EXPERIENCE"),
    ("EDUCATION", "EDUCATION", "ACADEMIC_EXPERIENCE"),
    ("TEACHER", "EDUCATION", "ACADEMIC_EXPERIENCE"),
    ("CLASS", "EDUCATION", "ACADEMIC_EXPERIENCE"),
    ("FRIEND", "FRIENDS_SOCIAL", "FRIENDSHIP"),
    ("SOCIAL", "FRIENDS_SOCIAL", "FRIENDSHIP"),
    ("READING", "INTERESTS_SKILLS", "SKILL"),
    ("INTEREST", "INTERESTS_SKILLS", "SKILL"),
    ("SKILL", "INTERESTS_SKILLS", "SKILL"),
    ("LANGUAGE", "INTERESTS_SKILLS", "SKILL"),
    ("ENTREPRENEUR", "WORK_INDEPENDENCE", "WORK"),
    ("COMPANY", "WORK_INDEPENDENCE", "WORK"),
    ("PRODUCT", "WORK_INDEPENDENCE", "WORK"),
    ("WORK", "WORK_INDEPENDENCE", "WORK"),
    ("CAREER", "WORK_INDEPENDENCE", "WORK"),
    ("RELATIONSHIP", "RELATIONSHIPS", "RELATIONSHIP"),
    ("MARRIAGE", "RELATIONSHIPS", "RELATIONSHIP"),
    ("TURNING", "MAJOR_TURNING_POINTS", "MILESTONE"),
    ("MILESTONE", "MAJOR_TURNING_POINTS", "MILESTONE"),
    ("HEALTH", "HEALTH_DEVELOPMENT", "HEALTH"),
    ("DAILY", "DAILY_LIFE", "DAILY_LIFE"),
    ("PLACE", "DAILY_LIFE", "OTHER"),
    ("TRAVEL", "DAILY_LIFE", "DAILY_LIFE"),
)

LIFE_STAGE_FROM_TRACK = {
    "FAMILY_HOME": "PRE_PRIMARY",
    "EDUCATION": "PRIMARY",
    "FRIENDS_SOCIAL": "PRIMARY",
    "INTERESTS_SKILLS": "PRIMARY",
    "WORK_INDEPENDENCE": "UNIVERSITY",
    "RELATIONSHIPS": "EARLY_ADULT",
    "DAILY_LIFE": "PRE_PRIMARY",
    "HEALTH_DEVELOPMENT": "PRE_PRIMARY",
    "MAJOR_TURNING_POINTS": "EARLY_ADULT",
}

AGE_BANDS = (
    (0, 2, "0_2"), (3, 5, "3_5"), (6, 11, "6_11"), (12, 14, "12_14"),
    (15, 17, "15_17"), (18, 22, "18_22"), (23, 25, "23_25"),
)

HOMETOWN_SCHOOL_STARTS = {
    # 依据 SCHEMA.md 的既定学校时间线；period 映射用
    "PRIMARY": (2007, 8),
    "MIDDLE": (2013, 8),
    "HIGH": (2016, 8),
    "UNIVERSITY": (2019, 10),
}


class BundleError(RuntimeError):
    """数据集结构/引用错误；fail loud，不写入半截数据。"""


def stable_id(kind: str, key: str) -> UUID:
    return uuid5(NAMESPACE_URL, f"amo:authorized-biography:{kind}:{key}")


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _list_files(directory: Path, pattern: str) -> list[Path]:
    return sorted(directory.glob(pattern))


def load_bundle(directory: Path = BUNDLE_DIR) -> dict[str, Any]:
    """读取并合并所有分片文件，返回按 kind 分组的列表。"""
    manifest_path = directory / "manifest.json"
    if not manifest_path.is_file():
        raise BundleError(f"missing manifest: {manifest_path}")
    manifest = _read_json(manifest_path)
    decay_model = _read_json(directory / "memory_decay_model.json")

    people: list[dict[str, Any]] = []
    for path in _list_files(directory, "people_*.json"):
        people.extend(_read_json(path).get("people", []))
    edges: list[dict[str, Any]] = []
    for path in _list_files(directory, "kinship_*.json"):
        edges.extend(_read_json(path).get("edges", []))
    facts: list[dict[str, Any]] = []
    for path in _list_files(directory, "facts_*.json"):
        facts.extend(_read_json(path).get("facts", []))
    events: list[dict[str, Any]] = []
    for path in _list_files(directory, "events_*.json"):
        events.extend(_read_json(path).get("events", []))
    memories: list[dict[str, Any]] = []
    for path in _list_files(directory, "memories_*.json"):
        memories.extend(_read_json(path).get("memories", []))
    documents: list[dict[str, Any]] = []
    for path in _list_files(directory, "documents_*.json"):
        documents.extend(_read_json(path).get("documents", []))
    routines: list[dict[str, Any]] = []
    routines.extend(_read_json(directory / "holidays.json").get("routines", []))
    places: list[dict[str, Any]] = _read_json(directory / "places.json").get("places", [])

    # 画像/质感分片：课本知识、生活常识、交流方式、饮食、兴趣、地理
    profiles: list[dict[str, Any]] = []
    for filename, key, profile_type in (
        ("knowledge_school.json", "knowledge", "SCHOOL_KNOWLEDGE"),
        ("life_skills.json", "skills", "LIFE_SKILL"),
        ("communication.json", "communication", "COMMUNICATION"),
        ("food.json", "foods", "FOOD"),
        ("interests_detail.json", "interests", "INTEREST"),
        ("geography.json", "geography", "GEOGRAPHY"),
    ):
        path = directory / filename
        if path.is_file():
            for item in _read_json(path).get(key, []):
                item = dict(item)
                item["profile_type"] = profile_type
                profiles.append(item)

    return {
        "manifest": manifest,
        "decay_model": decay_model,
        "people": people,
        "edges": edges,
        "facts": facts,
        "events": events,
        "memories": memories,
        "documents": documents,
        "routines": routines,
        "places": places,
        "profiles": profiles,
    }


def validate_bundle(bundle: dict[str, Any]) -> None:
    """结构、ID 唯一性、引用闭合与日期范围检查；任何问题 fail loud。"""
    manifest = bundle["manifest"]
    if manifest.get("record_kind") != "AUTHORIZED_FICTIONAL_BIOGRAPHY_DATASET":
        raise BundleError("manifest.record_kind mismatch")
    authorization = manifest.get("authorization") or {}
    if "授权" not in json.dumps(authorization, ensure_ascii=False):
        raise BundleError("manifest.authorization must record explicit user authorization")

    def unique(items: list[dict[str, Any]], key: str, label: str) -> dict[str, dict[str, Any]]:
        seen: dict[str, dict[str, Any]] = {}
        for item in items:
            value = item.get(key)
            if not value:
                raise BundleError(f"{label} missing {key}")
            if value in seen:
                raise BundleError(f"duplicate {label} {key}: {value}")
            seen[value] = item
        return seen

    people = unique(bundle["people"], "person_id", "person")
    places = unique(bundle["places"], "place_id", "place")
    events = unique(bundle["events"], "event_id", "event")
    memories = unique(bundle["memories"], "memory_id", "memory")
    documents = unique(bundle["documents"], "document_id", "document")

    person_names = {person["name"] for person in people.values()}
    place_names = {place["name"] for place in places.values()}

    canonical_refs = {
        "BIO-PER-EXIST-001": "沈心沫",
        "BIO-PER-EXIST-002": "墨辞烟",
    }

    def person_ref_ok(value: str) -> bool:
        return value in people or value in person_names or value in canonical_refs

    def place_ref_ok(value: str) -> bool:
        return value in places or value in place_names

    for memory in memories.values():
        if memory.get("event_id") and memory["event_id"] not in events:
            raise BundleError(f"memory {memory['memory_id']} references unknown event {memory['event_id']}")
        for person_ref in memory.get("participants", []):
            if not person_ref_ok(person_ref):
                raise BundleError(f"memory {memory['memory_id']} references unknown participant {person_ref}")
    for event in events.values():
        for person_ref in event.get("participants", []):
            if not person_ref_ok(person_ref):
                raise BundleError(f"event {event['event_id']} references unknown participant {person_ref}")
        place_ref = event.get("place_id")
        if place_ref and not place_ref_ok(place_ref):
            raise BundleError(f"event {event['event_id']} references unknown place {place_ref}")
        # 并行日：day_key 必须是合法日期且与 time.start 一致
        day_key = event.get("day_key")
        if day_key:
            try:
                date.fromisoformat(day_key)
            except ValueError as error:
                raise BundleError(f"event {event['event_id']} has invalid day_key {day_key!r}") from error
            start_value = (event.get("time", {}).get("start"))
            if start_value and str(start_value)[:10] != day_key:
                raise BundleError(
                    f"event {event['event_id']} day_key {day_key} != time.start {start_value}"
                )
    # 因果链引用的事件必须存在（含节庆惯例生成的 *-EVT 事件）
    known_event_ids = set(events) | {
        routine["routine_id"] + "-EVT" for routine in bundle.get("routines", [])
    }
    for event in bundle["events"]:
        for link in event.get("causal_links") or []:
            target = link.get("to_event_id")
            if target and target not in known_event_ids:
                raise BundleError(
                    f"event {event['event_id']} causal_links references unknown event {target}"
                )
    for place in places.values():
        parent = place.get("parent_id")
        if parent and parent not in places:
            raise BundleError(f"place {place['place_id']} references unknown parent {parent}")
    for edge in bundle["edges"]:
        for endpoint in (edge.get("from"), edge.get("to")):
            if not person_ref_ok(endpoint):
                raise BundleError(f"edge {edge.get('from')} -> {edge.get('to')} references unknown person {endpoint}")
    for fact in bundle["facts"]:
        subject = fact.get("subject_id")
        if (
            subject
            and not subject.startswith("CANON:")
            and not person_ref_ok(subject)
            and not place_ref_ok(subject)
        ):
            raise BundleError(f"fact {fact.get('fact_id')} references unknown subject {subject}")

    for collection, label in (
        (bundle["people"], "person"), (bundle["events"], "event"),
        (bundle["memories"], "memory"), (bundle["facts"], "fact"),
    ):
        for item in collection:
            mode = item.get("reality_mode")
            if mode not in REALITY_MODES:
                raise BundleError(f"{label} {item.get('person_id') or item.get('event_id') or item.get('memory_id') or item.get('fact_id')} has invalid reality_mode {mode!r}")
    for document in documents.values():
        if not document.get("body"):
            raise BundleError(f"document {document['document_id']} has empty body")


def _parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    if len(value) == 4 and value.isdigit():
        return datetime(int(value), 1, 1, tzinfo=timezone.utc)
    if len(value) == 7 and value[4] == "-":
        year, month = value.split("-")
        return datetime(int(year), int(month), 1, tzinfo=timezone.utc)
    try:
        if len(value) == 10:
            parsed = date.fromisoformat(value)
            return datetime(parsed.year, parsed.month, parsed.day, tzinfo=timezone.utc)
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed
    except ValueError as error:
        raise BundleError(f"invalid date {value!r}: {error}") from error


def age_months_for(when: datetime | None) -> int | None:
    if when is None:
        return None
    birth = datetime(2001, 5, 20, tzinfo=timezone.utc)
    months = (when.year - birth.year) * 12 + (when.month - birth.month)
    if when.day < 20:
        months -= 1
    if months < 0:
        return None
    return months


def age_band_for(months: int | None) -> str | None:
    if months is None:
        return None
    years = months // 12
    for low, high, band in AGE_BANDS:
        if low <= years <= high:
            return band
    return None


def normalize_precision(precision: str | None) -> str:
    value = (precision or "UNKNOWN").upper()
    if value in ALLOWED_PRECISIONS:
        return value
    if value in {"SEASON", "SEMESTER", "SCHOOL_TERM"}:
        return "TERM"
    return "UNKNOWN"


def normalize_clarity(clarity: str | None) -> str:
    value = (clarity or "UNKNOWN").upper()
    if value in ALLOWED_CLARITY:
        return value
    mapping = {"清晰": "CLEAR", "模糊": "VAGUE", "部分": "PARTIAL", "精确": "PRECISE", "FUZZY": "VAGUE"}
    return mapping.get(value, "UNKNOWN")


def normalize_stage(stage: str | None) -> str:
    value = (stage or "UNKNOWN").upper()
    if value in ALLOWED_LIFE_STAGES:
        return value
    if value.startswith(("AGE_23", "AGE_24", "AGE_25", "EARLY")):
        return "EARLY_ADULT"
    if value.startswith("POST"):
        return "POST_25"
    if value.startswith("PRE"):
        return "PRE_PRIMARY"
    if value.startswith(("UNI", "COLLEGE", "JAPAN")):
        return "UNIVERSITY"
    return "UNKNOWN"


def normalize_category(category: str) -> str:
    category = (category or "OTHER").upper()
    return category if category in ALLOWED_EVENT_CATEGORIES else "OTHER"


def map_domain(domain: str) -> tuple[str, str]:
    token = (domain or "").upper()
    for needle, track, category in DOMAIN_TRACK_MAP:
        if needle in token:
            return track, normalize_category(category)
    return "MAJOR_TURNING_POINTS", "OTHER"


def resolve_life_track(event: dict[str, Any]) -> tuple[str, str]:
    if event.get("life_track") and event.get("event_category"):
        return str(event["life_track"]), str(event["event_category"])
    track, category = map_domain(event.get("domain", ""))
    return track, category


def build_period_lookup(rows: list[asyncpg.Record]) -> dict[str, Any]:
    lookup: dict[str, Any] = {"PRE": {}, "PRIMARY": {}, "MIDDLE": {}, "HIGH": {}, "UNIVERSITY": {}, "EARLY": {}}
    for row in rows:
        slot_id = row["slot_id"]
        data = row["period_data"]
        if isinstance(data, str):
            data = json.loads(data)
        period = (data or {}).get("period", {})
        if slot_id.startswith("PRE-"):
            lookup["PRE"][period.get("age_year")] = row
        elif slot_id.startswith("PRI-"):
            lookup["PRIMARY"][(period.get("school_year"), period.get("term"))] = row
        elif slot_id.startswith("MID-"):
            lookup["MIDDLE"][(period.get("school_year"), period.get("term"))] = row
        elif slot_id.startswith("HIGH-"):
            lookup["HIGH"][(period.get("school_year"), period.get("term"))] = row
        elif slot_id.startswith("UNI-"):
            lookup["UNIVERSITY"][period.get("relative_month")] = row
        elif slot_id.startswith("EARLY-ADULT-"):
            lookup["EARLY"][period.get("age_year")] = row
    return lookup


def resolve_period(lookup: dict[str, Any], event: dict[str, Any], start: datetime | None) -> asyncpg.Record | None:
    stage = (event.get("life_stage") or "").upper()
    if start is None:
        return None
    year, month = start.year, start.month
    if stage == "PRE_PRIMARY":
        age_year = start.year - 2001 - (1 if (month, start.day) < (5, 20) else 0)
        return lookup["PRE"].get(age_year)
    if stage in {"PRIMARY", "MIDDLE", "HIGH"}:
        if stage == "PRIMARY":
            start_year, start_month = HOMETOWN_SCHOOL_STARTS["PRIMARY"]
            stage_lookup = lookup["PRIMARY"]
            max_grade = 6
        elif stage == "MIDDLE":
            start_year, start_month = HOMETOWN_SCHOOL_STARTS["MIDDLE"]
            stage_lookup = lookup["MIDDLE"]
            max_grade = 3
        else:
            start_year, start_month = HOMETOWN_SCHOOL_STARTS["HIGH"]
            stage_lookup = lookup["HIGH"]
            max_grade = 3
        months = (year - start_year) * 12 + (month - start_month)
        if months < 0 or months >= max_grade * 12:
            return None
        school_year = months // 12 + 1
        term = 1 if month in (9, 10, 11, 12, 1) else 2
        return stage_lookup.get((school_year, term))
    if stage == "UNIVERSITY":
        months = (year - 2019) * 12 + (month - 10) + 1
        if 1 <= months <= 48:
            return lookup["UNIVERSITY"].get(months)
        return None
    if stage in {"EARLY_ADULT", "POST_25"}:
        age_year = year - 2001 - (1 if (month, start.day) < (5, 20) else 0)
        return lookup["EARLY"].get(age_year)
    return None


def _canon_entity_type(name: str) -> str:
    if any(token in name for token in ("集团", "公司", "科技")):
        return "ORGANIZATION"
    if name == "AiopAmo":
        return "AI_MODEL_BRAND"
    if "数据库" in name or "系统" in name:
        return "SOFTWARE_PRODUCT"
    if any(token in name for token in ("读不舍手", "岁月史书", "Amo", "amo", "DeepSeek_Harness")):
        return "SOFTWARE_PRODUCT"
    return "ORGANIZATION"


async def _resolve_or_create_canon(conn: asyncpg.Connection, name: str) -> UUID:
    rows = await conn.fetch(
        "SELECT id FROM entities WHERE canonical_name = $1 AND deleted_at IS NULL ORDER BY recorded_at LIMIT 2",
        name,
    )
    if len(rows) > 1:
        raise BundleError(f"ambiguous CANON entity: {name}")
    if rows:
        return rows[0]["id"]
    entity_id, _ = await _insert_entity(
        conn,
        kind="canon",
        stable_key=name,
        entity_type=_canon_entity_type(name),
        name=name,
        aliases=[],
        attributes={"canon_ref": True, "mentioned_in": "authorized_biography"},
        source_ref=f"seed:authorized_biography:v1#canon:{name}",
    )
    return entity_id


async def _resolve_entity_by_name(conn: asyncpg.Connection, name: str) -> UUID:
    rows = await conn.fetch(
        "SELECT id FROM entities WHERE canonical_name = $1 AND deleted_at IS NULL ORDER BY recorded_at LIMIT 2",
        name,
    )
    if not rows:
        raise BundleError(f"CANON entity not found: {name}")
    if len(rows) > 1:
        raise BundleError(f"ambiguous CANON entity: {name}")
    return rows[0]["id"]


async def _insert_entity(
    conn: asyncpg.Connection,
    *,
    kind: str,
    stable_key: str,
    entity_type: str,
    name: str,
    aliases: list[str],
    attributes: dict[str, Any],
    source_ref: str,
) -> tuple[UUID, bool]:
    entity_id = stable_id(kind, stable_key)
    result = await conn.execute(
        """
        INSERT INTO entities(
            id, entity_type, canonical_name, aliases, attributes,
            partition, visibility, verification, source_type, source_ref,
            mutability, reality_mode
        ) VALUES ($1,$2,$3,$4,$5::jsonb,$6,$7,$8,$9,$10,$11,$12)
        ON CONFLICT (id) DO NOTHING
        """,
        entity_id, entity_type, name, aliases, json.dumps(attributes, ensure_ascii=False),
        PARTITION, VISIBILITY, VERIFICATION, SOURCE_TYPE, source_ref,
        MUTABILITY, "FICTIONAL_CANON",
    )
    return entity_id, result.endswith("1")


async def _insert_fact(conn: asyncpg.Connection, fact: dict[str, Any], subject_id: UUID) -> bool:
    fact_id = stable_id("fact", fact["fact_id"])
    result = await conn.execute(
        """
        INSERT INTO facts(
            id, subject_id, predicate, object_value, domain, partition, visibility,
            mutability, verification, confidence, source_type, source_ref,
            valid_from, valid_to, reality_mode
        ) VALUES ($1,$2,$3,$4::jsonb,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15)
        ON CONFLICT (id) DO NOTHING
        """,
        fact_id, subject_id, fact["predicate"],
        json.dumps(fact["object_value"], ensure_ascii=False),
        fact.get("domain", "life_history.identity"), PARTITION, VISIBILITY, MUTABILITY,
        VERIFICATION, fact.get("confidence", 0.9), SOURCE_TYPE,
        fact.get("source_ref", "seed:authorized_biography:v1"),
        _parse_datetime(fact.get("valid_from")), _parse_datetime(fact.get("valid_to")),
        fact.get("reality_mode", "FICTIONAL_CANON"),
    )
    return result.endswith("1")


async def _insert_relationship(
    conn: asyncpg.Connection,
    edge: dict[str, Any],
    entity_map: dict[str, UUID],
) -> bool:
    relation = edge["relation"].upper()
    edge_id = stable_id("relationship", f"{edge['from']}:{edge['to']}:{relation}")
    result = await conn.execute(
        """
        INSERT INTO relationships(
            id, from_entity_id, to_entity_id, relation_type, directionality, status,
            partition, visibility, verification, source_type, source_ref,
            attributes, reality_mode
        ) VALUES ($1,$2,$3,$4,'DIRECTED','ACTIVE',$5,$6,$7,$8,$9,$10::jsonb,$11)
        ON CONFLICT (id) DO NOTHING
        """,
        edge_id, entity_map[edge["from"]], entity_map[edge["to"]], relation,
        PARTITION, VISIBILITY, VERIFICATION, SOURCE_TYPE,
        "seed:authorized_biography:v1#kinship",
        json.dumps(edge.get("attributes", {}), ensure_ascii=False),
        edge.get("reality_mode", "FICTIONAL_CANON"),
    )
    return result.endswith("1")


async def _insert_event(
    conn: asyncpg.Connection,
    event: dict[str, Any],
    *,
    owner_id: UUID,
    entity_map: dict[str, UUID],
    place_map: dict[str, UUID],
    period_lookup: dict[str, Any],
    coverage_events: dict[tuple[str, str], list[UUID]],
    period_events: dict[UUID, dict[str, list[UUID]]],
    counters: dict[str, int],
) -> UUID:
    event_id = stable_id("event", event["event_id"])
    track, category = resolve_life_track(event)
    category = normalize_category(category)
    temporal = event.get("time", {})
    precision = normalize_precision(temporal.get("precision"))
    if (temporal.get("precision") or "").upper() == "AGE_RANGE":
        precision = "RANGE"
    start = _parse_datetime(temporal.get("start"))
    end = _parse_datetime(temporal.get("end"))
    months = age_months_for(start)
    participant_ids = list(dict.fromkeys(event.get("participants", [])))
    for pid in participant_ids:
        if pid not in entity_map:
            counters["unknown_participants"] += 1
    participants = [entity_map[pid] for pid in participant_ids if pid in entity_map]
    place_id = place_map.get(event.get("place_id") or "")
    if place_id is None and event.get("place_id"):
        counters["missing_places"] += 1
    location_label = event.get("place_label") or (event.get("place_name") if event.get("place_name") else None)

    result = await conn.execute(
        """
        INSERT INTO timeline_events(
            id, owner_entity_id, title, narrative, domain, precision, start_at, end_at,
            time_label, clarity, partition, visibility, verification, confidence,
            source_type, source_ref, participants, details,
            mutability, life_stage, life_track, event_category,
            age_start_month, age_end_month, location_label, location_precision,
            reality_mode
        ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18::jsonb,
                  $19,$20,$21,$22,$23,$24,$25,$26,$27)
        ON CONFLICT (id) DO NOTHING
        """,
        event_id, owner_id, event["title"],
        event.get("details") or event.get("summary", ""),
        event.get("domain", "life_history.experience"), precision, start, end,
        event.get("time_label"), normalize_clarity(event.get("clarity") or "PARTIAL"),
        PARTITION, VISIBILITY, VERIFICATION, event.get("confidence", 0.9),
        SOURCE_TYPE, f"seed:authorized_biography:v1#{event['event_id']}",
        participants,
        json.dumps({
            "summary": event.get("summary", ""),
            "salience": event.get("salience"),
            "sensory": event.get("sensory", {}),
            "emotional_context": event.get("emotional_context", {}),
            "knowledge_holder": event.get("knowledge_holder", "SUBJECT"),
            "first_person": event.get("first_person", {}),
            "generated_by": "user_authorized_generation",
            "reality_mode": event.get("reality_mode", "FICTIONAL_CANON"),
            "related_event_ids": event.get("related_event_ids", []),
            "day_key": event.get("day_key"),
            "sequence_in_day": event.get("sequence_in_day"),
            "parallel_group": event.get("parallel_group"),
            "tradeoff": event.get("tradeoff"),
            "consequence": event.get("consequence"),
        }, ensure_ascii=False),
        MUTABILITY,
        normalize_stage(event.get("life_stage")),
        track, category, months, months,
        location_label, "REGION" if place_id else "UNKNOWN",
        event.get("reality_mode", "FICTIONAL_CANON"),
    )
    if not result.endswith("1"):
        return event_id

    counters["timeline_events"] += 1

    for person_id in participant_ids:
        person_uuid = entity_map.get(person_id)
        if person_uuid is None:
            continue
        role = "SUBJECT" if person_id in {"BIO-PER-EXIST-001"} else "PARTICIPANT"
        inserted = await conn.execute(
            """
            INSERT INTO life_history_event_people(
                id, owner_entity_id, event_id, person_entity_id, role, role_label,
                involvement, is_primary, source_refs, verification, partition,
                visibility, mutability
            ) VALUES ($1,$2,$3,$4,$5,$6,'PRESENT',$7,$8,$9,$10,$11,$12)
            ON CONFLICT (id) DO NOTHING
            """,
            stable_id("event_person", f"{event['event_id']}:{person_id}"),
            owner_id, event_id, person_uuid, role,
            "本人" if role == "SUBJECT" else "参与者",
            role == "SUBJECT", [f"seed:authorized_biography:v1#{event['event_id']}"],
            VERIFICATION, PARTITION, VISIBILITY, MUTABILITY,
        )
        if inserted.endswith("1"):
            counters["event_people"] += 1

    if start is not None:
        bound_precision = precision if precision in {
            "YEAR", "TERM", "MONTH", "WEEK", "DAY", "DATETIME", "RANGE", "UNKNOWN"
        } else "UNKNOWN"
        inserted = await conn.execute(
            """
            INSERT INTO life_history_event_time_bounds(
                id, owner_entity_id, event_id, bound_kind, earliest_at, latest_at,
                precision, expression, source_refs, verification, partition,
                visibility, mutability
            ) VALUES ($1,$2,$3,'OCCURRED',$4,$5,$6,$7,$8,$9,$10,$11,$12)
            ON CONFLICT (id) DO NOTHING
            """,
            stable_id("event_time_bound", event["event_id"]),
            owner_id, event_id, start, end, bound_precision,
            event.get("time_label") or start.date().isoformat(), [f"seed:authorized_biography:v1#{event['event_id']}"],
            VERIFICATION, PARTITION, VISIBILITY, MUTABILITY,
        )
        if inserted.endswith("1"):
            counters["event_time_bounds"] += 1

    # 覆盖账本：按年龄带 × 生活轨迹累计事件
    band = age_band_for(months)
    if band:
        coverage_events.setdefault((band, track), []).append(event_id)
    period_row = resolve_period(period_lookup, event, start)
    if period_row is not None:
        period_events.setdefault(period_row["id"], {}).setdefault(track, []).append(event_id)

    # 精确到日的事件建立自然日链接
    if precision in {"DAY", "DATETIME"} and start is not None:
        day_id = await conn.fetchval(
            """
            SELECT id FROM life_history_calendar_days
            WHERE owner_entity_id = $1 AND calendar_date = $2
            """,
            owner_id, start.date(),
        )
        if day_id:
            inserted = await conn.execute(
                """
                INSERT INTO life_history_day_event_links(
                    id, owner_entity_id, calendar_day_id, timeline_event_id,
                    link_role, time_precision, source_ref, partition, visibility, mutability
                ) VALUES ($1,$2,$3,$4,'OCCURRED_ON','DAY',$5,$6,$7,$8)
                ON CONFLICT (id) DO NOTHING
                """,
                stable_id("day_event_link", f"{event['event_id']}:{start.date().isoformat()}"),
                owner_id, day_id, event_id,
                f"seed:authorized_biography:v1#{event['event_id']}",
                PARTITION, VISIBILITY, MUTABILITY,
            )
            if inserted.endswith("1"):
                counters["day_event_links"] += 1
        else:
            counters["missing_calendar_days"] += 1

    await _upsert_projection(
        conn,
        source_type="LIFE_HISTORY_EVENT",
        source_id=event_id,
        domain=f"life_history.{track.lower()}",
        title=event["title"],
        body=_event_body(event),
        entity_ids=[owner_id] + participants,
        source_ref=f"seed:authorized_biography:v1#{event['event_id']}",
        life_stage=normalize_stage(event.get("life_stage")),
        life_track=track,
        event_category=category,
        age_start_month=months,
        age_end_month=months,
        reality_mode=event.get("reality_mode", "FICTIONAL_CANON"),
        tags=["authorized_biography", track.lower()],
        counters=counters,
    )
    return event_id


def _event_body(event: dict[str, Any]) -> str:
    parts = [event.get("summary", ""), event.get("details", "")]
    first_person = (event.get("first_person") or {}).get("text")
    if first_person:
        parts.append(f"第一人称：{first_person}")
    sensory = event.get("sensory") or {}
    sensory_text = "；".join(f"{k}:{v}" for k, v in sensory.items() if v)
    if sensory_text:
        parts.append(f"感官：{sensory_text}")
    emotions = (event.get("emotional_context") or {}).get("emotions") or []
    if emotions:
        parts.append("情绪：" + "、".join(emotions))
    return "\n".join(part for part in parts if part)


async def _upsert_projection(
    conn: asyncpg.Connection,
    *,
    source_type: str,
    source_id: UUID,
    domain: str,
    title: str,
    body: str,
    entity_ids: list[UUID],
    source_ref: str,
    life_stage: str = "UNKNOWN",
    life_track: str = "MAJOR_TURNING_POINTS",
    event_category: str = "OTHER",
    age_start_month: int | None = None,
    age_end_month: int | None = None,
    reality_mode: str = "FICTIONAL_CANON",
    tags: list[str] | None = None,
    counters: dict[str, int] | None = None,
) -> bool:
    result = await conn.execute(
        """
        INSERT INTO retrieval_documents(
            id, source_type, source_id, domain, title, body, partition, visibility,
            verification, source_ref, entity_ids, mutability, life_stage, life_track,
            event_category, age_start_month, age_end_month, reality_mode, tags
        ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18,$19)
        ON CONFLICT (source_type, source_id) DO NOTHING
        """,
        stable_id("projection", f"{source_type}:{source_id}"),
        source_type, source_id, domain, title, body,
        PARTITION, VISIBILITY, VERIFICATION, source_ref, entity_ids, MUTABILITY,
        life_stage, life_track, event_category, age_start_month, age_end_month,
        reality_mode, tags or [],
    )
    inserted = result.endswith("1")
    if inserted and counters is not None:
        counters["retrieval_documents"] += 1
    return inserted


async def _insert_memory(
    conn: asyncpg.Connection,
    memory: dict[str, Any],
    *,
    owner_id: UUID,
    entity_map: dict[str, UUID],
    counters: dict[str, int],
) -> bool:
    memory_uuid = stable_id("memory", memory["memory_id"])
    start = _parse_datetime(memory.get("start"))
    end = _parse_datetime(memory.get("end"))
    months = age_months_for(start)
    track, category = resolve_life_track(memory)
    memory_participants = list(dict.fromkeys(memory.get("participants", [])))
    for pid in memory_participants:
        if pid not in entity_map:
            counters["unknown_participants"] += 1
    participants = [entity_map[pid] for pid in memory_participants if pid in entity_map]
    result = await conn.execute(
        """
        INSERT INTO memory_items(
            id, owner_entity_id, memory_type, domain, title, summary, content,
            event_precision, event_start, event_end, clarity, importance,
            emotional_context, participants, partition, visibility, verification,
            confidence, source_type, source_ref, mutability,
            idempotency_key, life_stage, life_track, event_category,
            age_start_month, age_end_month, reality_mode
        ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13::jsonb,$14,$15,$16,$17,
                  $18,$19,$20,$21,$22,$23,$24,$25,$26,$27,$28)
        ON CONFLICT (id) DO NOTHING
        """,
        memory_uuid, owner_id, memory.get("memory_type", "EPISODIC"),
        memory.get("domain", "life_history.experience"),
        memory.get("title", ""), memory.get("summary", ""), memory["content"],
        normalize_precision(memory.get("precision")), start, end,
        normalize_clarity(memory.get("clarity") or "PARTIAL"),
        int(memory.get("importance", 50)),
        json.dumps({"emotions": memory.get("emotions", [])}, ensure_ascii=False),
        participants, PARTITION, VISIBILITY, VERIFICATION,
        memory.get("confidence", 0.9), SOURCE_TYPE,
        f"seed:authorized_biography:v1#{memory['memory_id']}", MUTABILITY,
        f"authorized-biography:{memory['memory_id']}",
        normalize_stage(memory.get("life_stage")), track, category,
        months, months, memory.get("reality_mode", "FICTIONAL_CANON"),
    )
    if not result.endswith("1"):
        return False
    counters["memories"] += 1
    await _upsert_projection(
        conn,
        source_type="LIFE_HISTORY_MEMORY",
        source_id=memory_uuid,
        domain=f"life_history.{track.lower()}",
        title=memory.get("title") or "记忆",
        body=memory["content"],
        entity_ids=[owner_id] + participants,
        source_ref=f"seed:authorized_biography:v1#{memory['memory_id']}",
        life_stage=normalize_stage(memory.get("life_stage")),
        life_track=track,
        event_category=category,
        age_start_month=months,
        age_end_month=months,
        reality_mode=memory.get("reality_mode", "FICTIONAL_CANON"),
        tags=["authorized_biography", "memory"],
        counters=counters,
    )
    return True


async def _insert_document(
    conn: asyncpg.Connection,
    document: dict[str, Any],
    *,
    owner_id: UUID,
    counters: dict[str, int],
) -> bool:
    document_uuid = stable_id("document", document["document_id"])
    result = await conn.execute(
        """
        INSERT INTO retrieval_documents(
            id, source_type, source_id, domain, title, body, partition, visibility,
            verification, source_ref, entity_ids, mutability, life_stage, life_track,
            event_category, reality_mode, tags
        ) VALUES ($1,'BIOGRAPHY_DOCUMENT',$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,'UNKNOWN',
                  'MAJOR_TURNING_POINTS','OTHER',$12,$13)
        ON CONFLICT (source_type, source_id) DO NOTHING
        """,
        document_uuid, document_uuid, document.get("domain", "life_history.biography"),
        document["title"], document["body"],
        PARTITION, VISIBILITY, VERIFICATION,
        f"seed:authorized_biography:v1#{document['document_id']}",
        [owner_id], MUTABILITY, document.get("reality_mode", "FICTIONAL_CANON"),
        ["authorized_biography", "document"],
    )
    inserted = result.endswith("1")
    if inserted:
        counters["documents"] += 1
        counters["retrieval_documents"] += 1
    return inserted


async def _write_event_relations(
    conn: asyncpg.Connection,
    events: list[dict[str, Any]],
    event_map: dict[str, UUID],
    *,
    owner_id: UUID,
    counters: dict[str, int],
) -> None:
    """在所有事件落库后，写因果链与同日并行关系（引用可前向/后向）。"""
    parallel_groups: dict[str, list[str]] = {}
    for event in events:
        group = event.get("parallel_group")
        if group:
            parallel_groups.setdefault(group, []).append(event["event_id"])

    for event in events:
        event_id = event_map.get(event["event_id"])
        if event_id is None:
            continue
        for link in event.get("causal_links") or []:
            target_id = event_map.get(link.get("to_event_id") or "")
            if target_id is None:
                counters["dangling_causal_links"] += 1
                continue
            relation_type = (link.get("relation_type") or "LEADS_TO").upper()
            if relation_type not in CAUSAL_RELATION_TYPES:
                relation_type = "LEADS_TO"
            strength = (link.get("causal_strength") or "POSSIBLE").upper()
            if strength not in CAUSAL_STRENGTHS:
                strength = "POSSIBLE"
            inserted = await conn.execute(
                """
                INSERT INTO life_history_event_causality(
                    id, owner_entity_id, cause_event_id, effect_event_id, relation_type,
                    causal_strength, explanation, source_refs, verification, confidence,
                    partition, visibility, mutability
                ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13)
                ON CONFLICT (id) DO NOTHING
                """,
                stable_id("causality", f"{event['event_id']}->{link['to_event_id']}:{relation_type}"),
                owner_id, event_id, target_id, relation_type, strength,
                link.get("explanation"), [f"seed:authorized_biography:v1#{event['event_id']}"],
                VERIFICATION, link.get("confidence", 0.8), PARTITION, VISIBILITY, MUTABILITY,
            )
            if inserted.endswith("1"):
                counters["causal_links"] += 1

    seen_pairs: set[tuple[str, str]] = set()
    for group, members in parallel_groups.items():
        member_ids = [event_map[m] for m in members if m in event_map]
        for i, a in enumerate(member_ids):
            for b in member_ids[i + 1:]:
                pair = tuple(sorted([str(a), str(b)]))
                if pair in seen_pairs:
                    continue
                seen_pairs.add(pair)
                inserted = await conn.execute(
                    """
                    INSERT INTO life_history_event_relations(
                        id, owner_entity_id, from_event_id, to_event_id, relation_type,
                        directionality, source_refs, verification, confidence, partition,
                        visibility, mutability, explanation
                    ) VALUES ($1,$2,$3,$4,'CONCURRENT_WITH','UNDIRECTED',$5,$6,$7,$8,$9,$10,$11)
                    ON CONFLICT (id) DO NOTHING
                    """,
                    stable_id("event_relation", f"concurrent:{pair[0]}:{pair[1]}"),
                    owner_id, a, b,
                    [f"seed:authorized_biography:v1#parallel:{group}"],
                    VERIFICATION, 0.9, PARTITION, VISIBILITY, MUTABILITY, "同日并行事件",
                )
                if inserted.endswith("1"):
                    counters["concurrent_relations"] += 1


async def _insert_profile(
    conn: asyncpg.Connection,
    profile: dict[str, Any],
    *,
    owner_id: UUID,
    counters: dict[str, int],
) -> None:
    """把课本知识/生活常识/交流/饮食/兴趣写成事实 + 检索投影。"""
    profile_type = profile.get("profile_type", "PROFILE")
    profile_id = profile.get("knowledge_id") or profile.get("skill_id") or profile.get("comm_id") \
        or profile.get("food_id") or profile.get("interest_id") or profile.get("geo_id") \
        or profile.get("profile_id")
    if not profile_id:
        counters["skipped_profiles"] += 1
        return
    title = profile.get("place_name") or profile.get("topic") or profile.get("skill") \
        or profile.get("aspect") or profile.get("name") or profile_id
    body_parts = []
    for key in ("region", "terrain", "climate", "nearby_landmarks", "distance_from_home_km",
                "travel_notes", "what_she_knows", "knowledge_channel",
                "what_she_learned", "details", "pattern", "origin_memory", "progression",
                "evidence", "difficulty", "her_view", "associations", "feeling",
                "examples", "trigger", "current_level",
                "textbook", "source_channel", "who_cooks", "frequency", "formed_at",
                "learned_from", "learned_at_age", "proficiency", "mastery", "preference",
                "state", "outcome", "gain"):
        value = profile.get(key)
        if value:
            body_parts.append(f"{key}:{value if not isinstance(value, list) else '、'.join(map(str, value))}")
    body = f"{title} · {'；'.join(body_parts)}"
    projection_id = stable_id("profile_projection", profile_id)
    result = await conn.execute(
        """
        INSERT INTO retrieval_documents(
            id, source_type, source_id, domain, title, body, partition, visibility,
            verification, source_ref, entity_ids, mutability, life_stage, life_track,
            event_category, reality_mode, tags
        ) VALUES ($1,'BIOGRAPHY_PROFILE',$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,'UNKNOWN',
                  'MAJOR_TURNING_POINTS','OTHER',$12,$13)
        ON CONFLICT (source_type, source_id) DO NOTHING
        """,
        projection_id, projection_id, f"life_history.profile.{profile_type.lower()}",
        title, body, PARTITION, VISIBILITY, VERIFICATION,
        f"seed:authorized_biography:v1#profile:{profile_id}",
        [owner_id], MUTABILITY, profile.get("reality_mode", "FICTIONAL_CANON"),
        ["authorized_biography", "profile", profile_type.lower()],
    )
    if result.endswith("1"):
        counters["profile_documents"] += 1
        counters["retrieval_documents"] += 1
        # 同时写一条结构化事实，便于按 predicate 检索
        fact_result = await conn.execute(
            """
            INSERT INTO facts(
                id, subject_id, predicate, object_value, domain, partition, visibility,
                mutability, verification, confidence, source_type, source_ref, reality_mode
            ) VALUES ($1,$2,$3,$4::jsonb,$5,$6,$7,$8,$9,$10,$11,$12,$13)
            ON CONFLICT (id) DO NOTHING
            """,
            stable_id("profile_fact", profile_id), owner_id,
            f"bio_profile:{profile_type.lower()}",
            json.dumps(profile, ensure_ascii=False),
            f"life_history.profile.{profile_type.lower()}", PARTITION, VISIBILITY,
            MUTABILITY, VERIFICATION, 0.9, SOURCE_TYPE,
            f"seed:authorized_biography:v1#profile:{profile_id}",
            profile.get("reality_mode", "FICTIONAL_CANON"),
        )
        if fact_result.endswith("1"):
            counters["profile_facts"] += 1
            counters["facts"] += 1


async def apply_bundle(conn: asyncpg.Connection, bundle: dict[str, Any]) -> dict[str, int]:
    """在一个事务里应用整个数据集；返回新增计数。"""
    validate_bundle(bundle)
    counters = {
        "people_entities": 0, "place_entities": 0, "facts": 0, "relationships": 0,
        "timeline_events": 0, "event_people": 0, "event_time_bounds": 0,
        "day_event_links": 0, "memories": 0, "retrieval_documents": 0,
        "documents": 0, "coverage_cells_updated": 0, "period_coverage_updated": 0,
        "routines": 0, "missing_places": 0, "missing_calendar_days": 0,
        "unknown_participants": 0, "unknown_fact_subjects": 0,
        "causal_links": 0, "concurrent_relations": 0, "dangling_causal_links": 0,
        "profile_facts": 0, "profile_documents": 0, "skipped_profiles": 0,
        "labels_cleaned": 0,
    }
    entity_map: dict[str, UUID] = {}
    place_map: dict[str, UUID] = {}
    person_name_map: dict[str, str] = {}
    place_name_map: dict[str, str] = {}
    owner_id: UUID | None = None

    def resolve_person(ref: str) -> UUID | None:
        if ref in entity_map:
            return entity_map[ref]
        if ref in person_name_map:
            return entity_map.get(person_name_map[ref])
        return None

    def resolve_place(ref: str | None) -> UUID | None:
        if not ref:
            return None
        if ref in place_map:
            return place_map[ref]
        if ref in place_name_map:
            return place_map.get(place_name_map[ref])
        return None

    async with conn.transaction():
        # 0) 预注册两个既定 canon 人物（即使分片文件未包含也可被引用）
        for person_id, canonical_name in (
            ("BIO-PER-EXIST-001", "沈心沫"),
            ("BIO-PER-EXIST-002", "墨辞烟"),
        ):
            entity_id = await _resolve_entity_by_name(conn, canonical_name)
            entity_map[person_id] = entity_id
            person_name_map[canonical_name] = person_id
            if canonical_name == "沈心沫":
                owner_id = entity_id

        # 1) 既有 canon 人物（分片中的声明；已注册则跳过）
        for person in bundle["people"]:
            if not person.get("existing_canonical"):
                continue
            if person["person_id"] in entity_map:
                continue
            entity_id = await _resolve_entity_by_name(conn, person["name"])
            entity_map[person["person_id"]] = entity_id
            person_name_map[person["name"]] = person["person_id"]
        if owner_id is None:
            owner_id = await _resolve_entity_by_name(conn, "沈心沫")

        # 2) 家族/社交人物
        for person in bundle["people"]:
            if person.get("existing_canonical"):
                continue
            entity_id, inserted = await _insert_entity(
                conn,
                kind="person",
                stable_key=person["person_id"],
                entity_type="PERSON",
                name=person["name"],
                aliases=person.get("aliases", []),
                attributes={
                    "person_id": person["person_id"],
                    "gender": person.get("gender"),
                    "birth_date": person.get("birth_date"),
                    "role": person.get("role"),
                    "generation": person.get("generation"),
                    "family_branch": person.get("family_branch"),
                    "hometown": person.get("hometown"),
                    "occupation": person.get("occupation"),
                    "personality": person.get("personality"),
                    "appearance": person.get("appearance"),
                    "relationship_to_subject": person.get("relationship_to_subject"),
                    **person.get("attributes", {}),
                },
                source_ref=f"seed:authorized_biography:v1#people:{person['person_id']}",
            )
            entity_map[person["person_id"]] = entity_id
            person_name_map.setdefault(person["name"], person["person_id"])
            counters["people_entities"] += int(inserted)
            if inserted:
                await _upsert_projection(
                    conn,
                    source_type="ENTITY",
                    source_id=entity_id,
                    domain="life_history.profile",
                    title=person["name"],
                    body=" · ".join(
                        part for part in (
                            person.get("relationship_to_subject"),
                            person.get("gender"),
                            person.get("birth_date"),
                            person.get("personality"),
                            person.get("appearance"),
                            person.get("occupation"),
                        ) if part
                    ),
                    entity_ids=[owner_id, entity_id],
                    source_ref=f"seed:authorized_biography:v1#people:{person['person_id']}",
                    event_category="IDENTITY",
                    reality_mode=person.get("reality_mode", "FICTIONAL_CANON"),
                    tags=["person", person.get("family_branch") or person.get("role") or "FAMILY"],
                    counters=counters,
                )

        # 3) 地点
        for place in bundle["places"]:
            entity_id, inserted = await _insert_entity(
                conn,
                kind="place",
                stable_key=place["place_id"],
                entity_type="PLACE",
                name=place["name"],
                aliases=[],
                attributes={
                    "place_id": place["place_id"],
                    "level": place.get("level"),
                    "parent_id": place.get("parent_id"),
                    "center": place.get("center"),
                    "precision": place.get("precision"),
                    "distance_band": place.get("distance_band"),
                    "memory_salience": place.get("memory_salience"),
                    "sensory": place.get("sensory"),
                    "notes": place.get("notes"),
                },
                source_ref=f"seed:authorized_biography:v1#places:{place['place_id']}",
            )
            place_map[place["place_id"]] = entity_id
            place_name_map.setdefault(place["name"], place["place_id"])
            counters["place_entities"] += int(inserted)
            await _upsert_projection(
                conn,
                source_type="PLACE",
                source_id=entity_id,
                domain="life_history.place",
                title=place["name"],
                body=f"{place.get('level')} · {place.get('sensory') or ''} · {place.get('notes') or ''}",
                entity_ids=[owner_id, entity_id],
                source_ref=f"seed:authorized_biography:v1#places:{place['place_id']}",
                event_category="OTHER",
                reality_mode="FICTIONAL_CANON",
                tags=["place", place.get("distance_band", "UNKNOWN")],
                counters=counters,
            )

        # 地点层级边
        for place in bundle["places"]:
            parent_id = place.get("parent_id")
            if not parent_id:
                continue
            await conn.execute(
                """
                INSERT INTO relationships(
                    id, from_entity_id, to_entity_id, relation_type, directionality,
                    status, partition, visibility, verification, source_type, source_ref,
                    attributes, reality_mode
                ) VALUES ($1,$2,$3,'PART_OF','DIRECTED','ACTIVE',$4,$5,$6,$7,$8,'{}'::jsonb,'FICTIONAL_CANON')
                ON CONFLICT (id) DO NOTHING
                """,
                stable_id("place_part_of", place["place_id"]),
                place_map[place["place_id"]], place_map.get(parent_id, place_map[place["place_id"]]),
                PARTITION, VISIBILITY, VERIFICATION, SOURCE_TYPE,
                f"seed:authorized_biography:v1#places:{place['place_id']}",
            )

        # 4) 关系边（支持 ID 或姓名引用）
        for raw_edge in bundle["edges"]:
            edge = dict(raw_edge)
            edge["from"] = person_name_map.get(edge["from"], edge["from"])
            edge["to"] = person_name_map.get(edge["to"], edge["to"])
            if edge["from"] not in entity_map or edge["to"] not in entity_map:
                counters["unknown_participants"] += 1
                continue
            if await _insert_relationship(conn, edge, entity_map):
                counters["relationships"] += 1

        # 5) 事实
        canonical_cache: dict[str, UUID] = {}
        for raw_fact in bundle["facts"]:
            fact = dict(raw_fact)
            subject = fact["subject_id"]
            subject = person_name_map.get(subject, subject)
            if subject.startswith("CANON:"):
                name = subject.split(":", 1)[1]
                if name not in canonical_cache:
                    canonical_cache[name] = await _resolve_or_create_canon(conn, name)
                subject_id = canonical_cache[name]
            else:
                subject_id = entity_map.get(subject) or place_map.get(subject)
            if subject_id is None:
                counters["unknown_fact_subjects"] += 1
                continue
            if await _insert_fact(conn, fact, subject_id):
                counters["facts"] += 1

        # 6) 事件 + 覆盖累计
        periods = await conn.fetch(
            "SELECT id, slot_id, life_stage, period_data FROM life_history_periods WHERE owner_entity_id = $1 ORDER BY period_order",
            owner_id,
        )
        period_lookup = build_period_lookup(periods)
        coverage_events: dict[tuple[str, str], list[UUID]] = {}
        period_events: dict[UUID, dict[str, list[UUID]]] = {}
        event_map: dict[str, UUID] = {}
        for raw_event in bundle["events"]:
            event = dict(raw_event)
            event["participants"] = [
                person_name_map.get(ref, ref) for ref in raw_event.get("participants", [])
            ]
            if raw_event.get("place_id"):
                event["place_id"] = place_name_map.get(raw_event["place_id"], raw_event["place_id"])
            event_uuid = await _insert_event(
                conn, event, owner_id=owner_id, entity_map=entity_map,
                place_map=place_map, period_lookup=period_lookup,
                coverage_events=coverage_events, period_events=period_events,
                counters=counters,
            )
            event_map[event["event_id"]] = event_uuid

        # 7) 第一人称记忆
        for raw_memory in bundle["memories"]:
            memory = dict(raw_memory)
            memory["participants"] = [
                person_name_map.get(ref, ref) for ref in raw_memory.get("participants", [])
            ]
            await _insert_memory(conn, memory, owner_id=owner_id, entity_map=entity_map, counters=counters)

        # 8) 叙事文档
        for document in bundle["documents"]:
            await _insert_document(conn, document, owner_id=owner_id, counters=counters)

        # 9) 循环节庆惯例 → 事件 + 记忆
        for routine in bundle["routines"]:
            routine_participants = [
                person_name_map.get(ref, ref) for ref in routine.get("participants", [])
            ]
            event = {
                "event_id": routine["routine_id"] + "-EVT",
                "title": f"年度惯例：{routine['name']}",
                "domain": "DAILY_LIFE",
                "life_stage": "PRE_PRIMARY",
                "time": {"precision": "YEAR", "start": None, "end": None},
                "time_label": routine.get("period"),
                "participants": list(dict.fromkeys(
                    ["BIO-PER-EXIST-001"] + [
                        pid for pid in routine_participants if pid in entity_map
                    ]
                )),
                "place_id": routine.get("place_id"),
                "summary": f"{routine['name']}（{routine.get('period', '')}）",
                "details": "；".join(routine.get("ritual_steps", [])),
                "salience": 0.6, "importance": 60, "clarity": "PARTIAL",
                "emotional_context": {"emotions": ["熟悉", "安心"], "intensity": 0.5},
                "first_person": {"status": "PRESENT", "text": routine.get("childhood_memory", "")},
                "reality_mode": "FICTIONAL_CANON",
            }
            if event["event_id"] in {item["event_id"] for item in bundle["events"]}:
                continue
            before = counters["timeline_events"]
            routine_uuid = await _insert_event(
                conn, event, owner_id=owner_id, entity_map=entity_map,
                place_map=place_map, period_lookup=period_lookup,
                coverage_events=coverage_events, period_events=period_events,
                counters=counters,
            )
            if counters["timeline_events"] > before:
                counters["routines"] += 1
                event_map[event["event_id"]] = routine_uuid

        # 9b) 画像/质感：课本知识、生活常识、交流、饮食、兴趣 → 事实 + 检索投影
        for profile in bundle.get("profiles", []):
            await _insert_profile(conn, profile, owner_id=owner_id, counters=counters)

        # 9c) 因果链与同日并行关系（事件全部落库后写，引用可前向/后向）
        await _write_event_relations(
            conn, bundle["events"], event_map, owner_id=owner_id, counters=counters,
        )

        # 9d) 标签清洗：虚构记录不得携带「用户/管理员确认为真实」或 OBSERVED 标签。
        #     FICTIONAL_CANON/FICTIONAL_PROPOSAL 的 verification 统一为 UNCONFIRMED；
        #     用户授权由 reality_mode 与审计事件承载，不由 verification 承载。
        from amo_data.label_hygiene import clean_database

        cleaned = await clean_database(conn)
        counters["labels_cleaned"] = sum(cleaned.values())

        # 10) 覆盖账本（年龄带 × 轨迹）
        for (band, track), event_ids in sorted(coverage_events.items()):
            status = "SOURCED" if len(event_ids) >= 5 else "PARTIAL"
            result = await conn.execute(
                """
                UPDATE life_history_coverage
                SET coverage_status = $4,
                    evidence_refs = ARRAY(
                        SELECT DISTINCT unnest(COALESCE(evidence_refs, '{}'::text[]) || $5::text[])
                    ),
                    review_note = COALESCE(NULLIF(review_note, ''), $6),
                    updated_at = now()
                WHERE owner_entity_id = $1 AND age_band = $2 AND life_track = $3
                  AND coverage_status IN ('UNKNOWN', 'PARTIAL')
                  AND NOT (COALESCE(evidence_refs, '{}'::text[]) && $5::text[])
                """,
                owner_id, band, track, status,
                [f"seed:authorized_biography:v1#event:{event_id}" for event_id in event_ids[:20]],
                f"授权生成的人生经历：{len(event_ids)} 条事件（虚构设定，非现实取证）。",
            )
            counters["coverage_cells_updated"] += int(result.split()[-1])

        # 11) 期覆盖（period × track）
        for period_id, tracks in period_events.items():
            for track, event_ids in tracks.items():
                result = await conn.execute(
                    """
                    UPDATE life_history_period_coverage
                    SET coverage_status = $3,
                        event_ids = ARRAY(
                            SELECT DISTINCT unnest(COALESCE(event_ids, '{}'::uuid[]) || $4::uuid[])
                        ),
                        evidence_refs = ARRAY(
                            SELECT DISTINCT unnest(COALESCE(evidence_refs, '{}'::text[]) || $5::text[])
                        ),
                        updated_at = now()
                    WHERE period_id = $1 AND life_track = $2
                      AND coverage_status IN ('UNKNOWN', 'PARTIAL')
                      AND NOT (COALESCE(evidence_refs, '{}'::text[]) && $5::text[])
                    """,
                    period_id, track,
                    "SOURCED" if len(event_ids) >= 3 else "PARTIAL",
                    event_ids,
                    [f"seed:authorized_biography:v1#event:{event_id}" for event_id in event_ids[:20]],
                )
                counters["period_coverage_updated"] += int(result.split()[-1])

        # 12) 审计
        await conn.execute(
            """
            INSERT INTO audit_events(action, resource_type, resource_id, outcome, request_id, metadata)
            VALUES ('BOOTSTRAP','AUTHORIZED_BIOGRAPHY',$1,'ALLOW',$2,$3::jsonb)
            """,
            str(owner_id), str(stable_id("audit", "authorized-biography:v1")),
            json.dumps({"created": counters, "dataset": "authorized_biography", "reality_mode": "FICTIONAL_CANON"}, ensure_ascii=False),
        )
    return counters


async def bootstrap_authorized_biography(
    conn: asyncpg.Connection, bundle: dict[str, Any] | None = None
) -> dict[str, int]:
    allowed = await conn.fetchval(
        "SELECT pg_has_role(current_user, 'amo_data_bootstrap', 'member')"
    )
    if not allowed:
        raise PermissionError("bootstrap requires membership in amo_data_bootstrap")
    return await apply_bundle(conn, bundle or load_bundle())


async def main() -> None:
    settings = get_settings()
    dsn = settings.migration_database_url or settings.database_url
    conn = await asyncpg.connect(dsn)
    try:
        result = await bootstrap_authorized_biography(conn)
    finally:
        await conn.close()
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))


def cli() -> None:
    parser = argparse.ArgumentParser(description="Load the user-authorized fictional biography dataset")
    parser.add_argument("--validate-only", action="store_true", help="only validate the dataset, no database writes")
    args = parser.parse_args()
    if args.validate_only:
        bundle = load_bundle()
        validate_bundle(bundle)
        print(json.dumps({"validated": True, "counts": {key: len(value) if isinstance(value, list) else None for key, value in bundle.items()}}, ensure_ascii=False))
        return
    asyncio.run(main())


if __name__ == "__main__":
    cli()
