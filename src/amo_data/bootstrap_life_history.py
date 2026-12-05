"""Idempotent, owner-credential bootstrap for the confirmed Shen Xinmo profile.

This command writes only confirmed foundation facts from the reviewed seed file.
It deliberately creates no dated timeline events for unknown school years or
unprovided childhood experiences.
"""
import asyncio
import hashlib
import json
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, uuid4, uuid5

import asyncpg

from amo_data.config import get_settings


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SEED = ROOT / "seed" / "life_history" / "shen_xinmo.json"
SOURCE_TYPE = "USER_CONFIRMED_SEED"
PARTITION = "FOUNDATION"
VISIBILITY = "PRIVATE"
VERIFICATION = "CONFIRMED_BY_USER"
MUTABILITY = "IMMUTABLE"


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _load_jsonb(value: Any) -> Any:
    if isinstance(value, str):
        return json.loads(value)
    return value


async def _get_or_create_entity(
    conn: asyncpg.Connection,
    *,
    entity_type: str,
    name: str,
    aliases: list[str],
    attributes: dict[str, Any],
    source_ref: str,
) -> tuple[Any, bool]:
    rows = await conn.fetch(
        """
        SELECT id, partition, verification, aliases, attributes
        FROM entities
        WHERE entity_type = $1 AND canonical_name = $2 AND deleted_at IS NULL
        """,
        entity_type,
        name,
    )
    if len(rows) > 1:
        raise RuntimeError(f"duplicate canonical entity: {entity_type}:{name}")
    if rows:
        row = rows[0]
        if row["partition"] != PARTITION or row["verification"] != VERIFICATION:
            raise RuntimeError(f"existing entity has incompatible trust state: {name}")
        if list(row["aliases"] or []) != aliases or _load_jsonb(row["attributes"]) != attributes:
            raise RuntimeError(f"seed drift requires a reviewed foundation revision: {name}")
        entity_id = row["id"]
        await _upsert_retrieval_document(
            conn,
            source_type="ENTITY",
            source_id=entity_id,
            domain={
                "PERSON": "life_history.profile",
                "EDUCATIONAL_INSTITUTION": "life_history.education",
                "ORGANIZATION": "life_history.company",
                "AI_MODEL_BRAND": "company.ai_model",
                "SOFTWARE_PRODUCT": "product.reading.reader",
            }.get(entity_type, "life_history.entities"),
            title=name,
            body=f"{name} · {entity_type} · {_dump(attributes)}",
            entity_ids=[entity_id],
            source_ref=source_ref,
        )
        return entity_id, False

    entity_id = uuid4()
    await conn.execute(
        """
        INSERT INTO entities(
            id, entity_type, canonical_name, aliases, attributes,
            partition, visibility, verification, source_type, source_ref,
            mutability
        ) VALUES ($1,$2,$3,$4,$5::jsonb,$6,$7,$8,$9,$10,$11)
        """,
        entity_id,
        entity_type,
        name,
        aliases,
        _dump(attributes),
        PARTITION,
        VISIBILITY,
        VERIFICATION,
        SOURCE_TYPE,
        source_ref,
        MUTABILITY,
    )
    await _upsert_retrieval_document(
        conn,
        source_type="ENTITY",
        source_id=entity_id,
        domain={
            "PERSON": "life_history.profile",
            "EDUCATIONAL_INSTITUTION": "life_history.education",
            "ORGANIZATION": "life_history.company",
            "AI_MODEL_BRAND": "company.ai_model",
            "SOFTWARE_PRODUCT": "product.reading.reader",
        }.get(entity_type, "life_history.entities"),
        title=name,
        body=f"{name} · {entity_type} · {_dump(attributes)}",
        entity_ids=[entity_id],
        source_ref=source_ref,
    )
    return entity_id, True


async def _get_or_create_fact(
    conn: asyncpg.Connection,
    *,
    subject_id,
    subject_name: str,
    predicate: str,
    value: Any,
    domain: str,
    source_ref: str,
) -> tuple[Any, bool]:
    rows = await conn.fetch(
        """
        SELECT id, object_value, partition, verification
        FROM facts
        WHERE subject_id = $1 AND predicate = $2 AND domain = $3
          AND partition = 'FOUNDATION' AND verification <> 'SUPERSEDED'
        """,
        subject_id,
        predicate,
        domain,
    )
    if len(rows) > 1:
        raise RuntimeError(f"multiple active foundation facts: {predicate}")
    if rows:
        row = rows[0]
        if (
            row["verification"] != VERIFICATION
            or _load_jsonb(row["object_value"]) != value
        ):
            raise RuntimeError(f"seed fact conflict requires reviewed revision: {predicate}")
        fact_id = row["id"]
        await _upsert_retrieval_document(
            conn,
            source_type="FACT",
            source_id=fact_id,
            domain=domain,
            title=predicate,
            body=f"{subject_name} · {predicate}: {_dump(value)}",
            entity_ids=[subject_id],
            source_ref=source_ref,
        )
        return fact_id, False

    fact_id = uuid4()
    body = f"{subject_name} · {predicate}: {_dump(value)}"
    await conn.execute(
        """
        INSERT INTO facts(
            id, subject_id, predicate, object_value, domain, partition,
            visibility, mutability, verification, source_type, source_ref
        ) VALUES ($1,$2,$3,$4::jsonb,$5,$6,$7,$8,$9,$10,$11)
        """,
        fact_id,
        subject_id,
        predicate,
        _dump(value),
        domain,
        PARTITION,
        VISIBILITY,
        MUTABILITY,
        VERIFICATION,
        SOURCE_TYPE,
        source_ref,
    )
    await _upsert_retrieval_document(
        conn,
        source_type="FACT",
        source_id=fact_id,
        domain=domain,
        title=predicate,
        body=body,
        entity_ids=[subject_id],
        source_ref=source_ref,
    )
    return fact_id, True


async def _get_or_create_relationship(
    conn: asyncpg.Connection,
    *,
    from_id,
    to_id,
    relation_type: str,
    attributes: dict[str, Any],
    source_ref: str,
) -> tuple[Any, bool]:
    rows = await conn.fetch(
        """
        SELECT id, attributes, partition, verification, status
        FROM relationships
        WHERE from_entity_id = $1 AND to_entity_id = $2
          AND relation_type = $3 AND partition = 'FOUNDATION'
          AND status <> 'ENDED'
        """,
        from_id,
        to_id,
        relation_type,
    )
    if len(rows) > 1:
        raise RuntimeError(f"duplicate foundation relationship: {relation_type}")
    if rows:
        row = rows[0]
        if (
            row["verification"] != VERIFICATION
            or row["status"] != "ACTIVE"
            or _load_jsonb(row["attributes"]) != attributes
        ):
            raise RuntimeError(f"seed relationship conflict: {relation_type}")
        relationship_id = row["id"]
        names = await conn.fetch(
            "SELECT id, canonical_name FROM entities WHERE id = ANY($1::uuid[])",
            [from_id, to_id],
        )
        name_by_id = {item["id"]: item["canonical_name"] for item in names}
        await _upsert_retrieval_document(
            conn,
            source_type="RELATIONSHIP",
            source_id=relationship_id,
            domain="life_history.relationships",
            title=relation_type,
            body=f"{name_by_id[from_id]} · {relation_type} · {name_by_id[to_id]}",
            entity_ids=[from_id, to_id],
            source_ref=source_ref,
        )
        return relationship_id, False

    relationship_id = uuid4()
    await conn.execute(
        """
        INSERT INTO relationships(
            id, from_entity_id, to_entity_id, relation_type, directionality,
            status, partition, visibility, verification, source_type, source_ref,
            attributes, mutability
        ) VALUES ($1,$2,$3,$4,'DIRECTED','ACTIVE',$5,$6,$7,$8,$9,$10::jsonb,$11)
        """,
        relationship_id,
        from_id,
        to_id,
        relation_type,
        PARTITION,
        VISIBILITY,
        VERIFICATION,
        SOURCE_TYPE,
        source_ref,
        _dump(attributes),
        MUTABILITY,
    )
    names = await conn.fetch(
        "SELECT id, canonical_name FROM entities WHERE id = ANY($1::uuid[])",
        [from_id, to_id],
    )
    name_by_id = {row["id"]: row["canonical_name"] for row in names}
    await _upsert_retrieval_document(
        conn,
        source_type="RELATIONSHIP",
        source_id=relationship_id,
        domain="life_history.relationships",
        title=relation_type,
        body=f"{name_by_id[from_id]} · {relation_type} · {name_by_id[to_id]}",
        entity_ids=[from_id, to_id],
        source_ref=source_ref,
    )
    return relationship_id, True


async def _upsert_retrieval_document(
    conn: asyncpg.Connection,
    *,
    source_type: str,
    source_id,
    domain: str,
    title: str,
    body: str,
    entity_ids: list,
    source_ref: str,
    life_stage: str = "UNKNOWN",
    life_track: str = "MAJOR_TURNING_POINTS",
    event_category: str = "OTHER",
    age_start_month: int | None = None,
    age_end_month: int | None = None,
    partition: str = PARTITION,
    visibility: str = VISIBILITY,
    verification: str = VERIFICATION,
    mutability: str = MUTABILITY,
) -> bool:
    existing = await conn.fetchrow(
        """
        SELECT domain, title, body, partition, visibility, verification,
               source_ref, entity_ids, mutability, life_stage, life_track,
               event_category, age_start_month, age_end_month
        FROM retrieval_documents
        WHERE source_type = $1 AND source_id = $2
        """,
        source_type,
        source_id,
    )
    if existing:
        expected = {
            "domain": domain,
            "title": title,
            "body": body,
            "partition": partition,
            "visibility": visibility,
            "verification": verification,
            "source_ref": source_ref,
            "entity_ids": entity_ids,
            "mutability": mutability,
            "life_stage": life_stage,
            "life_track": life_track,
            "event_category": event_category,
            "age_start_month": age_start_month,
            "age_end_month": age_end_month,
        }
        actual = dict(existing)
        if any(actual[key] != value for key, value in expected.items()):
            raise RuntimeError(
                f"retrieval projection drift requires reviewed foundation revision: {source_type}:{source_id}"
            )
        return False

    await conn.execute(
        """
        INSERT INTO retrieval_documents(
            source_type, source_id, domain, title, body, partition, visibility,
            verification, source_ref, entity_ids, mutability, life_stage,
            life_track, event_category, age_start_month, age_end_month
        ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16)
        """,
        source_type,
        source_id,
        domain,
        title,
        body,
        partition,
        visibility,
        verification,
        source_ref,
        entity_ids,
        mutability,
        life_stage,
        life_track,
        event_category,
        age_start_month,
        age_end_month,
    )
    return True


async def _get_or_create_memory(
    conn: asyncpg.Connection,
    *,
    owner_id,
    owner_name: str,
    memory_key: str,
    memory_type: str,
    domain: str,
    title: str,
    summary: str,
    content: str,
    event_precision: str,
    life_stage: str,
    life_track: str,
    event_category: str,
    age_start_month: int | None,
    age_end_month: int | None,
    participants: list,
    verification: str,
    source_ref: str,
    importance: int = 80,
    clarity: str = "CLEAR",
    partition: str = PARTITION,
    visibility: str = VISIBILITY,
    mutability: str | None = None,
) -> tuple[Any, bool]:
    if mutability is None:
        mutability = "IMMUTABLE" if partition == "FOUNDATION" else "APPEND_ONLY"
    payload = {
        "memory_type": memory_type, "domain": domain, "title": title,
        "summary": summary, "content": content, "event_precision": event_precision,
        "life_stage": life_stage, "life_track": life_track,
        "event_category": event_category, "age_start_month": age_start_month,
        "age_end_month": age_end_month, "participants": [str(x) for x in participants],
        "verification": verification, "source_ref": source_ref,
    }
    request_hash = hashlib.sha256(_dump(payload).encode("utf-8")).hexdigest()
    row = await conn.fetchrow(
        """
        SELECT id, request_hash, verification, partition, visibility, mutability FROM memory_items
        WHERE owner_entity_id = $1 AND idempotency_key = $2
        """,
        owner_id, memory_key,
    )
    if row:
        mismatches = []
        if row["request_hash"] != request_hash:
            mismatches.append(
                f"request_hash:{str(row['request_hash'])[:12]}!={request_hash[:12]}"
            )
        if row["verification"] != verification:
            mismatches.append(f"verification:{row['verification']}!={verification}")
        if row["partition"] != partition:
            mismatches.append(f"partition:{row['partition']}!={partition}")
        if row["visibility"] != visibility:
            mismatches.append(f"visibility:{row['visibility']}!={visibility}")
        if row["mutability"] != mutability:
            mismatches.append(f"mutability:{row['mutability']}!={mutability}")
        if mismatches:
            raise RuntimeError(
                f"memory seed drift requires reviewed revision: {memory_key} "
                f"({'; '.join(mismatches)})"
            )
        memory_id = row["id"]
        await _upsert_retrieval_document(
            conn, source_type="MEMORY", source_id=memory_id, domain=domain,
            title=title, body=f"{owner_name} · {summary} · {content}",
            entity_ids=[owner_id, *participants], source_ref=source_ref,
            life_stage=life_stage, life_track=life_track,
            event_category=event_category, age_start_month=age_start_month,
            age_end_month=age_end_month, partition=partition,
            visibility=visibility, verification=verification,
            mutability=mutability,
        )
        return memory_id, False

    memory_id = uuid4()
    source_type = "USER_CONFIRMED_SEED" if verification == VERIFICATION else "PROPOSED_SEED"
    await conn.execute(
        """
        INSERT INTO memory_items(
            id, owner_entity_id, memory_type, domain, title, summary, content,
            event_precision, clarity, importance, participants, partition,
            visibility, verification, source_type, source_ref, mutability,
            idempotency_key, request_hash, life_stage, life_track, event_category,
            age_start_month, age_end_month
        ) VALUES (
            $1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,
            $18,$19,$20,$21,$22,$23,$24
        )
        """,
        memory_id, owner_id, memory_type, domain, title, summary, content,
        event_precision, clarity, importance, participants, partition, visibility,
        verification, source_type, source_ref, mutability, memory_key, request_hash,
        life_stage, life_track, event_category, age_start_month, age_end_month,
    )
    await _upsert_retrieval_document(
        conn, source_type="MEMORY", source_id=memory_id, domain=domain,
        title=title, body=f"{owner_name} · {summary} · {content}",
        entity_ids=[owner_id, *participants], source_ref=source_ref,
        life_stage=life_stage, life_track=life_track,
        event_category=event_category, age_start_month=age_start_month,
        age_end_month=age_end_month, partition=partition,
        visibility=visibility, verification=verification,
        mutability=mutability,
    )
    return memory_id, True


async def _get_or_create_personality_trait(
    conn: asyncpg.Connection,
    *,
    owner_id,
    trait: dict[str, Any],
    source_ref: str,
) -> tuple[Any, bool]:
    trait_domain = trait["domain"]
    trait_key = trait["key"]
    trait_value = trait["value"]
    expression_rules = trait["rules"]
    context_conditions = {"contexts": trait["contexts"]}
    existing = await conn.fetchrow(
        """
        SELECT id, trait_value, expression_rules, context_conditions,
               partition, visibility, verification, mutability, source_ref
        FROM personality_traits
        WHERE owner_entity_id = $1 AND trait_domain = $2
          AND trait_key = $3 AND revision = 1
        """,
        owner_id, trait_domain, trait_key,
    )
    expected = {
        "trait_value": trait_value,
        "expression_rules": expression_rules,
        "context_conditions": context_conditions,
        "partition": "FOUNDATION",
        "visibility": "PRIVATE",
        "verification": VERIFICATION,
        "mutability": "IMMUTABLE",
        "source_ref": source_ref,
    }
    if existing:
        actual = dict(existing)
        for key in ("trait_value", "expression_rules", "context_conditions"):
            actual[key] = _load_jsonb(actual[key])
        if any(actual[key] != value for key, value in expected.items()):
            raise RuntimeError(
                f"personality seed drift requires reviewed foundation revision: {trait_domain}:{trait_key}"
            )
        trait_id = existing["id"]
        fresh = False
    else:
        trait_id = uuid4()
        await conn.execute(
            """
            INSERT INTO personality_traits(
                id, owner_entity_id, trait_domain, trait_key, trait_value,
                expression_rules, context_conditions, mutability, partition,
                visibility, verification, source_type, source_ref, revision
            ) VALUES ($1,$2,$3,$4,$5::jsonb,$6::jsonb,$7::jsonb,
                      'IMMUTABLE','FOUNDATION','PRIVATE','CONFIRMED_BY_USER',
                      'USER_CONFIRMED_SEED',$8,1)
            """,
            trait_id, owner_id, trait_domain, trait_key,
            _dump(trait_value), _dump(expression_rules),
            _dump(context_conditions), source_ref,
        )
        fresh = True

    body = _dump({
        "trait_value": trait_value,
        "expression_rules": expression_rules,
        "context_conditions": context_conditions,
    })
    await _upsert_retrieval_document(
        conn,
        source_type="PERSONALITY_TRAIT",
        source_id=trait_id,
        domain="persona",
        title=trait_key,
        body=body,
        entity_ids=[owner_id],
        source_ref=source_ref,
        partition="FOUNDATION",
        visibility="PRIVATE",
        verification=VERIFICATION,
        mutability="IMMUTABLE",
    )
    return trait_id, fresh


async def _bootstrap_period_grid(
    conn: asyncpg.Connection,
    *,
    owner_id,
    timeline_seed: dict[str, Any],
) -> tuple[int, int]:
    """Create the 81 immutable Foundation periods and 729 audited Growth coverage cells."""
    slots = timeline_seed["slots"]
    tracks = timeline_seed["life_tracks"]
    if timeline_seed.get("total_period_slots") != 81 or len(slots) != 81:
        raise RuntimeError("life-history timeline seed must contain exactly 81 periods")
    if len(tracks) != 9 or len(set(tracks)) != 9:
        raise RuntimeError("life-history timeline seed must define exactly 9 unique tracks")
    if any(len(slot.get("tracks", [])) != 9 for slot in slots):
        raise RuntimeError("every life-history period must contain exactly 9 track cells")

    created_periods = 0
    created_cells = 0
    source_ref = "seed:shen_xinmo_timeline_0_25:v1"

    for period_order, slot in enumerate(slots):
        period_data = slot
        expected = {
            "period_order": period_order,
            "life_stage": slot["life_stage"],
            "precision": slot["precision"],
            "label": period_data["period"]["label"],
            "period_data": period_data,
            "institution": slot.get("institution"),
            "capture_note": slot.get("note", ""),
            "partition": "FOUNDATION",
            "visibility": "PRIVATE",
            "mutability": "IMMUTABLE",
            "source_ref": source_ref,
        }
        existing = await conn.fetchrow(
            """
            SELECT period_order, life_stage, precision, label, period_data,
                   institution, capture_note, partition, visibility, mutability, source_ref
            FROM life_history_periods
            WHERE owner_entity_id = $1 AND slot_id = $2
            """,
            owner_id, slot["slot_id"],
        )
        if existing:
            actual = dict(existing)
            if isinstance(actual["period_data"], str):
                actual["period_data"] = json.loads(actual["period_data"])
            if any(actual[key] != value for key, value in expected.items()):
                raise RuntimeError(
                    f"life-history period scaffold drift requires reviewed migration: {slot['slot_id']}"
                )
            period_id = await conn.fetchval(
                "SELECT id FROM life_history_periods WHERE owner_entity_id = $1 AND slot_id = $2",
                owner_id, slot["slot_id"],
            )
        else:
            period_id = uuid4()
            await conn.execute(
                """
                INSERT INTO life_history_periods(
                    id, owner_entity_id, slot_id, period_order, life_stage, precision,
                    label, period_data, institution, capture_note, partition,
                    visibility, mutability, source_ref
                ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8::jsonb,$9,$10,
                          'FOUNDATION','PRIVATE','IMMUTABLE',$11)
                """,
                period_id, owner_id, slot["slot_id"], period_order,
                slot["life_stage"], slot["precision"], period_data["period"]["label"],
                _dump(period_data), slot.get("institution"), slot.get("note", ""),
                source_ref,
            )
            created_periods += 1

        for track in slot["tracks"]:
            if track["life_track"] not in tracks:
                raise RuntimeError(f"unknown life track in {slot['slot_id']}: {track['life_track']}")
            exists = await conn.fetchval(
                """
                SELECT EXISTS(
                    SELECT 1 FROM life_history_period_coverage
                    WHERE period_id = $1 AND life_track = $2
                )
                """,
                period_id, track["life_track"],
            )
            if exists:
                continue
            await conn.execute(
                """
                INSERT INTO life_history_period_coverage(
                    period_id, life_track, coverage_status, evidence_refs,
                    event_ids, review_note, partition, visibility, mutability
                ) VALUES ($1,$2,$3,$4,$5,$6,'GROWTH','PRIVATE','MUTABLE')
                """,
                period_id, track["life_track"], track["status"],
                track.get("evidence_refs", []), [],
                "Capture cell only; UNKNOWN does not imply the event or experience did not occur.",
            )
            created_cells += 1

    return created_periods, created_cells


async def _bootstrap_monthly_retrieval_grid(
    conn: asyncpg.Connection,
    *,
    owner_id,
    timeline_seed: dict[str, Any],
) -> tuple[int, int]:
    """Persist the seed's in-scope relative-age months and their deterministic retrieval prompts."""
    months = timeline_seed.get("monthly_slots", [])
    dimensions = timeline_seed.get("retrieval_dimensions", [])
    expected_months = timeline_seed.get("monthly_period_slots")
    expected_points = timeline_seed.get("total_retrieval_points")
    if expected_months != len(months) or len(dimensions) != 18:
        raise RuntimeError("monthly scaffold counts do not match the reviewed seed contract")
    if expected_points != len(months) * len(dimensions):
        raise RuntimeError("monthly retrieval point count does not match the reviewed seed contract")
    created_months = 0
    created_points = 0
    source_ref = "seed:shen_xinmo_timeline_0_25:v3"
    month_ids: dict[str, Any] = {}
    for month in months:
        month_id = await conn.fetchval(
            "SELECT id FROM life_history_monthly_periods WHERE owner_entity_id = $1 AND slot_id = $2",
            owner_id, month["slot_id"],
        )
        if month_id:
            row = await conn.fetchrow(
                "SELECT period_order, period_data, source_ref FROM life_history_monthly_periods WHERE id = $1",
                month_id,
            )
            actual = dict(row)
            if isinstance(actual["period_data"], str):
                actual["period_data"] = json.loads(actual["period_data"])
            if actual["period_order"] != month["period_order"] or actual["period_data"] != month or actual["source_ref"] != source_ref:
                raise RuntimeError(f"monthly scaffold drift requires reviewed migration: {month['slot_id']}")
        else:
            month_id = uuid4()
            await conn.execute(
                """
                INSERT INTO life_history_monthly_periods(
                    id, owner_entity_id, slot_id, period_order, age_year, month_in_age,
                    label, period_data, source_ref
                ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8::jsonb,$9)
                """,
                month_id, owner_id, month["slot_id"], month["period_order"],
                month["period"]["age_year"], month["period"]["month_in_age"],
                month["period"]["label"], _dump(month), source_ref,
            )
            created_months += 1
        month_ids[month["slot_id"]] = month_id

    for month in months:
        month_id = month_ids[month["slot_id"]]
        age = month["period"]["age_year"]
        month_number = month["period"]["month_in_age"]
        for dimension in dimensions:
            key = f"RP-{month['period_order'] + 1:03d}-{dimension['dimension']}"
            point_data = {
                "point_id": key, "period_slot_id": month["slot_id"],
                "period_order": month["period_order"], "dimension": dimension["dimension"],
                "label": dimension["label"],
                "query_keys": [dimension["dimension"].lower(), dimension["label"], f"{age}岁", f"{age}岁第{month_number}个月"],
                "prompt": dimension["prompt"], "status": "UNPOPULATED",
                "verification": "UNKNOWN", "evidence_refs": [],
                "applicability": "UNASSESSED", "visibility": "PRIVATE",
            }
            existing = await conn.fetchrow(
                "SELECT dimension, prompt_data, source_ref FROM life_history_retrieval_points WHERE point_id = $1 AND owner_entity_id = $2",
                key, owner_id,
            )
            if existing:
                actual = dict(existing)
                if isinstance(actual["prompt_data"], str):
                    actual["prompt_data"] = json.loads(actual["prompt_data"])
                if actual["dimension"] != dimension["dimension"] or actual["prompt_data"] != point_data or actual["source_ref"] != source_ref:
                    raise RuntimeError(f"retrieval point drift requires reviewed migration: {key}")
                continue
            await conn.execute(
                """
                INSERT INTO life_history_retrieval_points(
                    owner_entity_id, monthly_period_id, point_id, dimension,
                    prompt_data, status, verification, source_ref
                ) VALUES ($1,$2,$3,$4,$5::jsonb,'UNPOPULATED','UNKNOWN',$6)
                """,
                owner_id, month_id, key, dimension["dimension"], _dump(point_data), source_ref,
            )
            created_points += 1
    if len(months) * len(dimensions) != expected_points:
        raise RuntimeError("retrieval point count invariant failed")
    return created_months, created_points


async def _bootstrap_daily_calendar(
    conn: asyncpg.Connection,
    *,
    owner_id,
    timeline_seed: dict[str, Any],
) -> int:
    """Create one calendar row per date through the seed's explicit inclusive memory cutoff."""
    birth = next(
        (
            anchor.get("time", {}).get("date")
            for anchor in timeline_seed.get("confirmed_anchors", [])
            if anchor.get("anchor_id") == "BIO-001"
        ),
        None,
    )
    if not birth:
        raise RuntimeError("daily calendar requires the confirmed BIO-001 birth date")
    birth_date = date.fromisoformat(birth)
    calendar_config = timeline_seed.get("daily_calendar", {})
    configured_start = calendar_config.get("coverage_start")
    configured_end = calendar_config.get("coverage_end")
    if configured_start != birth:
        raise RuntimeError("daily calendar coverage_start must match the confirmed BIO-001 birth date")
    if not configured_end:
        raise RuntimeError("daily calendar requires an explicit memory cutoff in daily_calendar.coverage_end")
    end_date = date.fromisoformat(configured_end)
    if end_date < birth_date:
        raise RuntimeError("daily calendar memory cutoff cannot precede birth")
    expected_days = (end_date - birth_date).days + 1
    if calendar_config.get("day_slots") != expected_days:
        raise RuntimeError("daily calendar day_slots does not match its inclusive date range")
    source_ref = "seed:shen_xinmo_daily_calendar:v2"
    before_count = await conn.fetchval(
        "SELECT count(*) FROM life_history_calendar_days WHERE owner_entity_id = $1",
        owner_id,
    )
    rows = []
    current = birth_date
    day_order = 0
    while current <= end_date:
        age_year = current.year - birth_date.year
        if (current.month, current.day) < (birth_date.month, birth_date.day):
            age_year -= 1
        age_month_index = (current.year - birth_date.year) * 12 + current.month - birth_date.month
        if current.day < birth_date.day:
            age_month_index -= 1
        age_month_index = max(0, min(311, age_month_index))
        context = {
            "weekday_name": current.strftime("%A"),
            "birthday_anniversary": (current.month, current.day) == (birth_date.month, birth_date.day),
            "birthday_celebration_status": "UNKNOWN",
            "lunar_date_status": "UNKNOWN",
            "china_public_holiday_status": "UNKNOWN",
            "china_adjusted_workday_status": "UNKNOWN",
            "china_school_break_status": "UNKNOWN",
            "japan_university_calendar_status": "UNKNOWN",
            "personal_activity_status": "UNKNOWN",
            "calendar_note": "Calendar annotations require a dated source; this row does not imply personal participation.",
        }
        rows.append((
            uuid4(), owner_id, current, day_order, age_year, age_month_index,
            current.isoweekday(), _dump(context), source_ref,
        ))
        current += timedelta(days=1)
        day_order += 1

    await conn.executemany(
        """
        INSERT INTO life_history_calendar_days(
            id, owner_entity_id, calendar_date, day_order, age_year,
            age_month_index, day_of_week, calendar_context, source_ref
        ) VALUES($1,$2,$3,$4,$5,$6,$7,$8::jsonb,$9)
        ON CONFLICT(owner_entity_id, calendar_date) DO NOTHING
        """,
        rows,
    )
    persisted = await conn.fetchrow(
        """
        SELECT count(*)::integer AS total,
               min(calendar_date) AS first_date,
               max(calendar_date) AS last_date,
               count(DISTINCT day_order)::integer AS distinct_orders,
               count(*) FILTER (WHERE source_ref = $2)::integer AS seeded
        FROM life_history_calendar_days
        WHERE owner_entity_id = $1
        """,
        owner_id, source_ref,
    )
    if (
        persisted["total"] != len(rows)
        or persisted["seeded"] != len(rows)
        or persisted["distinct_orders"] != len(rows)
        or persisted["first_date"] != birth_date
        or persisted["last_date"] != end_date
    ):
        raise RuntimeError(
            "daily calendar index drift detected; an existing index may contain dates beyond "
            "the revised memory cutoff. Review and migrate those rows explicitly before rerunning."
        )
    return max(0, persisted["total"] - int(before_count or 0))


async def _bootstrap_calendar_sources(
    conn: asyncpg.Connection,
    *,
    calendar_seed: dict[str, Any],
) -> int:
    """Persist the approved calendar source catalog without importing unverified dates."""
    calendars = calendar_seed.get("calendars", [])
    source_ref = "seed:shen_xinmo_calendar_sources:v1"
    created = 0
    for item in calendars:
        code = item["calendar_code"]
        source_data = item
        existing = await conn.fetchrow(
            """
            SELECT region_code, title, source_data, source_ref
            FROM life_history_calendar_sources
            WHERE calendar_code = $1
            """,
            code,
        )
        if existing:
            if (
                existing["region_code"] != item["region_code"]
                or existing["title"] != item["title"]
                or _load_jsonb(existing["source_data"]) != source_data
                or existing["source_ref"] != source_ref
            ):
                raise RuntimeError(f"calendar source catalog drift requires reviewed revision: {code}")
            continue
        await conn.execute(
            """
            INSERT INTO life_history_calendar_sources(
                calendar_code, region_code, title, source_data, source_ref
            ) VALUES($1,$2,$3,$4::jsonb,$5)
            """,
            code, item["region_code"], item["title"], _dump(source_data), source_ref,
        )
        created += 1
    return created


async def _bootstrap_experience_ledger(
    conn: asyncpg.Connection,
    *,
    owner_id,
    informant_id,
    ledger_seed: dict[str, Any],
    timeline_seed: dict[str, Any],
) -> dict[str, int]:
    """Persist source-backed experience records as timeline events and provenance links."""
    if ledger_seed.get("subject") is None or ledger_seed.get("event_count") != len(ledger_seed.get("events", [])):
        raise RuntimeError("experience ledger count/subject contract is invalid")
    if any(event.get("verification") != "USER_CONFIRMED" for event in ledger_seed["events"]):
        raise RuntimeError("bootstrap accepts only user-confirmed experience ledger records")

    counts = {
        "timeline_events": 0,
        "event_people": 0,
        "event_time_bounds": 0,
        "knowledge_sources": 0,
        "memory_acquisitions": 0,
        "event_source_links": 0,
        "event_relations": 0,
        "event_retrieval_documents": 0,
        "day_event_links": 0,
    }
    anchor_ids_by_event: dict[str, list[str]] = {}
    for anchor in timeline_seed.get("confirmed_anchors", []):
        for linked_event_id in anchor.get("experience_event_ids", []):
            anchor_ids_by_event.setdefault(linked_event_id, []).append(anchor["anchor_id"])
    ledger_event_ids = {event["event_id"] for event in ledger_seed["events"]}
    if set(anchor_ids_by_event) != ledger_event_ids:
        raise RuntimeError("every confirmed experience must map to a confirmed timeline anchor")

    event_names = sorted({
        name
        for event in ledger_seed["events"]
        for name in event.get("participants", [])
    })
    entity_rows = await conn.fetch(
        """
        SELECT id, canonical_name, entity_type
        FROM entities
        WHERE canonical_name = ANY($1::text[]) AND deleted_at IS NULL
        """,
        event_names,
    )
    entity_by_name = {row["canonical_name"]: row for row in entity_rows}
    missing = sorted(set(event_names) - set(entity_by_name))
    if missing:
        raise RuntimeError(f"experience ledger references entities not bootstrapped: {missing}")

    source_cache: dict[str, Any] = {}
    acquisition_cache: dict[str, Any] = {}
    event_ids: dict[str, Any] = {}
    relation_edges = ledger_seed.get("event_relation_graph", {}).get("edges", [])

    def split_refs(value: str | None) -> list[str]:
        return [part.strip() for part in (value or "").split(";") if part.strip()]

    def stage_track(event: dict[str, Any]) -> tuple[str, str, str]:
        domain = event.get("domain", "").upper()
        if "IDENTITY" in domain:
            return "FAMILY_HOME", "IDENTITY", "life_history.identity"
        if any(token in domain for token in ("FAMILY_HOME", "CULTURAL_BACKGROUND", "FAMILY_CARE", "PARENTAL_EMPLOYMENT", "FAMILY_REUNION")):
            return "FAMILY_HOME", "FAMILY", "life_history.family"
        if any(token in domain for token in ("KINSHIP", "NEW_YEAR", "BANQUET", "SUMMER", "MATERNAL_GRANDPARENTS")):
            return "DAILY_LIFE", "DAILY_LIFE", "life_history.family"
        if "PERFORMANCE" in domain:
            return "EDUCATION", "ACADEMIC_EXPERIENCE", "life_history.education"
        if "EDUCATION" in domain or event.get("life_stage") in {"PRIMARY", "MIDDLE", "HIGH", "UNIVERSITY"}:
            return "EDUCATION", "EDUCATION_TRANSITION", "life_history.education"
        if "RELATIONSHIP" in domain or "MARRIAGE" in domain:
            return "RELATIONSHIPS", "RELATIONSHIP", "life_history.relationships"
        if "FRIEND" in domain or "READING" in domain:
            return "FRIENDS_SOCIAL", "FRIENDSHIP", "life_history.relationships"
        if "LANGUAGE" in domain or "SKILL" in domain:
            return "INTERESTS_SKILLS", "SKILL", "life_history.skills"
        if "ENTREPRENEUR" in domain or "PRODUCT" in domain or "WORK" in domain:
            return "WORK_INDEPENDENCE", "WORK", "life_history.career"
        if "RETURN" in domain:
            return "MAJOR_TURNING_POINTS", "MILESTONE", "life_history.milestones"
        return "MAJOR_TURNING_POINTS", "OTHER", "life_history.experiences"

    def time_values(event: dict[str, Any]) -> tuple[str, datetime | None, datetime | None, str, int | None, int | None]:
        temporal = event.get("time", {})
        precision = temporal.get("precision", "UNKNOWN")
        # AGE_RANGE is a seed-level precision; PostgreSQL stores its bounded interval as RANGE.
        if precision == "AGE_RANGE":
            precision = "RANGE"
        allowed_precision = {"YEAR", "TERM", "MONTH", "DAY", "DATETIME", "RANGE", "UNKNOWN"}
        if precision not in allowed_precision:
            precision = "UNKNOWN"
        # Date-only values use UTC as a neutral calendar anchor, not as an event timezone or time-of-day claim.
        tz = timezone.utc
        start_at = None
        end_at = None
        start_text = temporal.get("start")
        end_text = temporal.get("end")
        if start_text:
            start_at = datetime.combine(date.fromisoformat(start_text), time.min, tzinfo=tz)
        if end_text:
            end_at = datetime.combine(date.fromisoformat(end_text), time.max, tzinfo=tz)
        if precision == "DAY" and start_at is not None and end_at is None:
            end_at = datetime.combine(date.fromisoformat(start_text), time.max, tzinfo=tz)
        if temporal.get("age_year_start") is not None and temporal.get("age_year_end") is not None:
            label = f"{temporal['age_year_start']}至{temporal['age_year_end']}岁（{start_text or '起始日期未知'}至{end_text or '结束日期未知'}）"
        elif start_text and end_text and start_text != end_text:
            label = f"{start_text}至{end_text}"
        elif start_text:
            label = f"{start_text}（日期精度；具体时刻未知）"
        elif temporal.get("age_year") is not None:
            label = f"{temporal['age_year']}岁（具体日期未知）"
        elif temporal.get("human_time_label"):
            label = temporal["human_time_label"]
        else:
            label = "时间未知"
        # Convert an explicitly stated inclusive age-year range to completed-month bounds.
        # Do not infer a narrower age or a particular occurrence within the range.
        age_start = temporal.get("age_start_month")
        age_end = temporal.get("age_end_month")
        if age_start is None and temporal.get("age_year_start") is not None:
            age_start = temporal["age_year_start"] * 12
        if age_end is None and temporal.get("age_year_end") is not None:
            age_end = (temporal["age_year_end"] + 1) * 12 - 1
        return precision, start_at, end_at, label, age_start, age_end

    # Resolve each source conversation once. Reliability remains UNKNOWN; user confirmation
    # describes the claim's review state, not an objective source-reliability score.
    for event in ledger_seed["events"]:
        for source_ref in split_refs(event.get("source_ref")):
            if source_ref in source_cache:
                continue
            date_text = source_ref.removeprefix("conversation:")
            try:
                source_date = date.fromisoformat(date_text)
            except ValueError as exc:
                raise RuntimeError(f"unsupported experience source reference: {source_ref}") from exc
            existing_sources = await conn.fetch(
                """
                SELECT id, source_kind, source_entity_id, display_name, author_label,
                       source_date, excerpt_or_summary, source_metadata, reliability_band,
                       verification, partition, visibility, mutability, source_ref
                FROM life_history_knowledge_sources
                WHERE owner_entity_id = $1 AND source_ref = $2
                """,
                owner_id, source_ref,
            )
            source_metadata = {
                "source_ref": source_ref,
                "source_date_precision": "DAY",
                "source_channel": "CHAT_MESSAGE",
                "informant_name": "墨辞烟",
                "informant_role": "USER_SOURCE_CONTRIBUTOR",
                "verbatim_transcript_stored": False,
                "witness_status": "UNKNOWN",
            }
            expected_source = {
                "source_kind": "CHAT",
                "source_entity_id": informant_id,
                "display_name": f"用户聊天记录 {date_text}",
                "author_label": "墨辞烟（用户提供者）",
                "source_date": source_date,
                "excerpt_or_summary": "用户提供沈心沫人生经历信息；此记录不包含逐字聊天原文。",
                "source_metadata": source_metadata,
                "reliability_band": "UNKNOWN",
                "verification": "CONFIRMED_BY_USER",
                "partition": "GROWTH",
                "visibility": "PRIVATE",
                "mutability": "APPEND_ONLY",
                "source_ref": source_ref,
            }
            if len(existing_sources) > 1:
                raise RuntimeError(f"duplicate experience knowledge source: {source_ref}")
            if existing_sources:
                row = dict(existing_sources[0])
                row["source_metadata"] = _load_jsonb(row["source_metadata"])
                if any(row[key] != value for key, value in expected_source.items()):
                    raise RuntimeError(f"experience knowledge source drift requires reviewed revision: {source_ref}")
                source_id = row["id"]
            else:
                source_id = uuid4()
                await conn.execute(
                    """
                    INSERT INTO life_history_knowledge_sources(
                        id, owner_entity_id, source_kind, source_entity_id, display_name,
                        author_label, source_date, excerpt_or_summary, source_metadata,
                        reliability_band, verification, source_ref, partition, visibility, mutability
                    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9::jsonb,$10,$11,$12,$13,$14,$15)
                    """,
                    source_id, owner_id, expected_source["source_kind"],
                    expected_source["source_entity_id"], expected_source["display_name"],
                    expected_source["author_label"], expected_source["source_date"],
                    expected_source["excerpt_or_summary"], _dump(source_metadata),
                    expected_source["reliability_band"], expected_source["verification"],
                    source_ref, expected_source["partition"], expected_source["visibility"],
                    expected_source["mutability"],
                )
                counts["knowledge_sources"] += 1
            source_cache[source_ref] = source_id

    # Acquisition is claim/event-specific: one chat source may describe several events,
    # and original_event_time_known differs from claim to claim.
    for event in ledger_seed["events"]:
        for source_ref in split_refs(event.get("source_ref")):
            source_id = source_cache[source_ref]
            cache_key = f"{event['event_id']}|{source_ref}"
            temporal = event.get("time", {})
            original_time_known = bool(
                temporal.get("start") or temporal.get("end")
                or temporal.get("age_year") is not None
                or temporal.get("age_start_month") is not None
            )
            date_text = source_ref.removeprefix("conversation:")
            source_date = date.fromisoformat(date_text)
            learned_at = datetime.combine(source_date, time.min, tzinfo=timezone.utc)
            acquisition_note = (
                f"项目从{date_text}用户聊天记录获知{event['event_id']}：{event['title']}；"
                "提供者是否亲历或见证未知。"
            )
            existing_acquisitions = await conn.fetch(
                """
                SELECT id, learned_at, learned_at_precision, acquisition_note,
                       source_excerpt, source_location, source_refs, verification,
                       confidence, partition, visibility, mutability, informant_role,
                       original_event_time_known, knowledge_holder, acquisition_context,
                       knowledge_holder_note
                FROM life_history_memory_acquisitions
                WHERE owner_entity_id = $1 AND source_id = $2
                  AND acquisition_channel IN ('CHAT_MESSAGE','USER_SUPPLIED_ACCOUNT')
                  AND perspective = 'SECOND_HAND'
                  AND source_refs = $3::text[] AND acquisition_note = $4
                """,
                owner_id, source_id, [source_ref], acquisition_note,
            )
            expected_acquisition = {
                "learned_at": learned_at,
                "learned_at_precision": "DAY",
                "acquisition_note": acquisition_note,
                "source_excerpt": "",
                "source_location": "",
                "source_refs": [source_ref],
                "verification": "CONFIRMED_BY_USER",
                "confidence": None,
                "partition": "GROWTH",
                "visibility": "PRIVATE",
                "mutability": "APPEND_ONLY",
                "informant_role": "PROJECT_SOURCE_CONTRIBUTOR",
                "original_event_time_known": original_time_known,
                "knowledge_holder": "PROJECT",
                "acquisition_context": "PROJECT_INGESTION",
                "knowledge_holder_note": "这是项目从用户聊天获得的关于沈心沫的资料，不表示沈心沫本人当时知道该信息。",
            }
            if len(existing_acquisitions) > 1:
                raise RuntimeError(f"duplicate experience memory acquisition: {cache_key}")
            if existing_acquisitions:
                row = dict(existing_acquisitions[0])
                if any(row[key] != value for key, value in expected_acquisition.items()):
                    raise RuntimeError(f"experience acquisition drift requires reviewed revision: {cache_key}")
                acquisition_id = row["id"]
            else:
                acquisition_id = uuid4()
                await conn.execute(
                    """
                    INSERT INTO life_history_memory_acquisitions(
                        id, owner_entity_id, source_id, acquisition_channel, perspective,
                        learned_at, learned_at_precision, informant_role,
                        original_event_time_known, acquisition_note, source_excerpt,
                        source_location, source_refs, verification, confidence,
                        partition, visibility, mutability, knowledge_holder,
                        acquisition_context, knowledge_holder_note
                    ) VALUES ($1,$2,$3,'USER_SUPPLIED_ACCOUNT','SECOND_HAND',$4,'DAY',$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18)
                    """,
                    acquisition_id, owner_id, source_id, learned_at,
                    expected_acquisition["informant_role"], original_time_known,
                    acquisition_note, "", "", [source_ref], "CONFIRMED_BY_USER",
                    None, "GROWTH", "PRIVATE", "APPEND_ONLY",
                    "PROJECT", "PROJECT_INGESTION",
                    "这是项目从用户聊天获得的关于沈心沫的资料，不表示沈心沫本人当时知道该信息。",
                )
                counts["memory_acquisitions"] += 1
            acquisition_cache[cache_key] = acquisition_id

    # Create canonical timeline event rows before inserting any inter-event links.
    for event in ledger_seed["events"]:
        event_key = event["event_id"]
        source_refs = split_refs(event.get("source_ref"))
        if not source_refs:
            raise RuntimeError(f"experience event has no source: {event_key}")
        participant_ids = [entity_by_name[name]["id"] for name in event.get("participants", [])]
        precision, start_at, end_at, time_label, age_start, age_end = time_values(event)
        life_track, event_category, domain = stage_track(event)
        details = {
            "seed_event_id": event_key,
            "seed_record_kind": "CONFIRMED_LIFE_EXPERIENCE_LEDGER",
            "time": event.get("time", {}),
            "location": event.get("location"),
            "location_precision": event.get("location_precision", "UNKNOWN"),
            "unknowns": event.get("unknowns", []),
            "people_roles": event.get("people_roles", []),
            "causality": event.get("causality", {"status": "NOT_ESTABLISHED"}),
            "knowledge_acquisition": event.get("knowledge_acquisition", {}),
            "event_kind": event.get("event_kind", "EXPERIENCE_RECORD"),
            "component_event_ids": event.get("component_event_ids", []),
            "event_relation_edges": [
                edge for edge in relation_edges
                if edge.get("from") == event_key or edge.get("to") == event_key
            ],
            "source_seed_ref": event.get("source_seed_ref"),
            "confirmed_anchor_ids": anchor_ids_by_event[event_key],
            "summary": event["summary"],
        }
        existing_events = await conn.fetch(
            """
            SELECT id, title, narrative, domain, precision, start_at, end_at, time_label,
                   participants, details, life_stage, life_track, event_category,
                   age_start_month, age_end_month, partition, visibility, verification,
                   source_type, source_ref, clarity, time_zone, time_source,
                   time_confidence, location_label, location_precision
            FROM timeline_events
            WHERE owner_entity_id = $1 AND source_type = 'USER_SUPPLIED_CANON'
              AND details->>'seed_event_id' = $2
            """,
            owner_id, event_key,
        )
        expected_event = {
            "title": event["title"],
            "narrative": event["summary"],
            "domain": domain,
            "precision": precision,
            "start_at": start_at,
            "end_at": end_at,
            "time_label": time_label,
            "time_zone": None,
            "time_source": "USER_STATEMENT",
            "time_confidence": None,
            "location_label": event.get("location"),
            "location_precision": event.get("location_precision", "UNKNOWN"),
            "participants": participant_ids,
            "details": details,
            "life_stage": event.get("life_stage", "UNKNOWN"),
            "life_track": life_track,
            "event_category": event_category,
            "age_start_month": age_start,
            "age_end_month": age_end,
            "partition": "GROWTH",
            "visibility": "PRIVATE",
            "verification": "CONFIRMED_BY_USER",
            "source_type": "USER_SUPPLIED_CANON",
            "source_ref": source_refs[0],
            "clarity": "PARTIAL",
        }
        if len(existing_events) > 1:
            raise RuntimeError(f"duplicate timeline event seed key: {event_key}")
        if existing_events:
            row = dict(existing_events[0])
            row["details"] = _load_jsonb(row["details"])
            if any(row[key] != value for key, value in expected_event.items()):
                raise RuntimeError(f"timeline event seed drift requires reviewed revision: {event_key}")
            event_id = row["id"]
        else:
            event_id = uuid4()
            await conn.execute(
                """
                INSERT INTO timeline_events(
                    id, owner_entity_id, title, narrative, domain, precision,
                    start_at, end_at, time_label, time_zone, time_source, time_confidence,
                    location_label, location_precision, clarity, partition, visibility,
                    verification, confidence, source_type, source_ref, participants,
                    details, life_stage, life_track, event_category, age_start_month,
                    age_end_month
                ) VALUES (
                    $1,$2,$3,$4,$5,$6,$7,$8,$9,NULL,'USER_STATEMENT',NULL,$10,$11,
                    $12,$13,$14,$15,NULL,$16,$17,$18,$19::jsonb,$20,$21,$22,$23,$24
                )
                """,
                event_id, owner_id, expected_event["title"], expected_event["narrative"],
                expected_event["domain"], expected_event["precision"],
                expected_event["start_at"], expected_event["end_at"], expected_event["time_label"],
                expected_event["location_label"], expected_event["location_precision"],
                expected_event["clarity"], expected_event["partition"], expected_event["visibility"],
                expected_event["verification"], expected_event["source_type"],
                expected_event["source_ref"], expected_event["participants"], _dump(details),
                expected_event["life_stage"], expected_event["life_track"], expected_event["event_category"],
                expected_event["age_start_month"], expected_event["age_end_month"],
            )
            counts["timeline_events"] += 1
        event_ids[event_key] = event_id

        time_existing = await conn.fetchrow(
            """
            SELECT earliest_at, latest_at, precision, expression, source_refs,
                   verification, partition, visibility, mutability
            FROM life_history_event_time_bounds
            WHERE event_id = $1 AND bound_kind = 'OCCURRED'
            """,
            event_id,
        )
        time_expression = time_label
        time_expected = {
            "earliest_at": start_at,
            "latest_at": end_at,
            "precision": precision,
            "expression": time_expression,
            "source_refs": source_refs,
            "verification": "CONFIRMED_BY_USER",
            "partition": "GROWTH",
            "visibility": "PRIVATE",
            "mutability": "APPEND_ONLY",
        }
        if time_existing:
            actual = dict(time_existing)
            if any(actual[key] != value for key, value in time_expected.items()):
                raise RuntimeError(f"event time-bound drift requires reviewed revision: {event_key}")
        else:
            await conn.execute(
                """
                INSERT INTO life_history_event_time_bounds(
                    owner_entity_id, event_id, bound_kind, earliest_at, latest_at,
                    precision, expression, source_refs, verification, partition,
                    visibility, mutability
                ) VALUES ($1,$2,'OCCURRED',$3,$4,$5,$6,$7,$8,$9,$10,$11)
                """,
                owner_id, event_id, start_at, end_at, precision, time_expression,
                source_refs, "CONFIRMED_BY_USER", "GROWTH", "PRIVATE", "APPEND_ONLY",
            )
            counts["event_time_bounds"] += 1

        # Only exact day-level event dates are linked to the daily calendar.
        # Age-only or stage-only records must never be assigned a guessed calendar day.
        if precision == "DAY" and start_at is not None:
            event_date = start_at.date()
            calendar_day_id = await conn.fetchval(
                """
                SELECT id FROM life_history_calendar_days
                WHERE owner_entity_id = $1 AND calendar_date = $2
                """,
                owner_id, event_date,
            )
            if calendar_day_id is None:
                raise RuntimeError(f"dated experience has no daily calendar row: {event_key}:{event_date}")
            existing_day_link = await conn.fetchrow(
                """
                SELECT link_role, time_precision, source_ref, partition, visibility, mutability
                FROM life_history_day_event_links
                WHERE calendar_day_id = $1 AND timeline_event_id = $2
                  AND link_role = 'OCCURRED_ON'
                """,
                calendar_day_id, event_id,
            )
            day_link_expected = {
                "link_role": "OCCURRED_ON",
                "time_precision": "DAY",
                "source_ref": source_refs[0],
                "partition": "GROWTH",
                "visibility": "PRIVATE",
                "mutability": "APPEND_ONLY",
            }
            if existing_day_link:
                actual = dict(existing_day_link)
                if any(actual[key] != value for key, value in day_link_expected.items()):
                    raise RuntimeError(f"daily event link drift requires reviewed revision: {event_key}")
            else:
                await conn.execute(
                    """
                    INSERT INTO life_history_day_event_links(
                        owner_entity_id, calendar_day_id, timeline_event_id, link_role,
                        time_precision, source_ref, partition, visibility, mutability
                    ) VALUES ($1,$2,$3,'OCCURRED_ON','DAY',$4,'GROWTH','PRIVATE','APPEND_ONLY')
                    """,
                    owner_id, calendar_day_id, event_id, source_refs[0],
                )
                counts["day_event_links"] += 1

        # The timeline event is the canonical event record; the FTS projection is derived.
        entity_ids = list(dict.fromkeys([owner_id, *participant_ids]))
        body = (
            f"{ledger_seed['subject']} · {event['summary']} · 时间：{time_label} · "
            f"参与者：{'、'.join(event.get('participants', []))} · "
            f"地点：{event.get('location') or '未确认'} · "
            f"待补：{'；'.join(event.get('unknowns', []))}"
        )
        counts["event_retrieval_documents"] += int(await _upsert_retrieval_document(
            conn, source_type="TIMELINE_EVENT", source_id=event_id,
            domain=domain, title=event["title"], body=body,
            entity_ids=entity_ids, source_ref=source_refs[0],
            life_stage=event.get("life_stage", "UNKNOWN"), life_track=life_track,
            event_category=event_category, age_start_month=age_start,
            age_end_month=age_end, partition="GROWTH", visibility="PRIVATE",
            verification="CONFIRMED_BY_USER", mutability="APPEND_ONLY",
        ))

        # Person roles are explicit. Organizations/products remain event participants,
        # but are not incorrectly inserted into the person-only people table.
        role_map = {
            "SUBJECT": ("SUBJECT", "本人"),
            "CHILDHOOD_FRIEND": ("FRIEND", "青梅竹马/童年朋友"),
            "SHARED_READING_PARTNER": ("FRIEND", "共同阅读伙伴"),
            "CO_PARTICIPANT_IN_EDUCATION_DIVERGENCE": ("PARTICIPANT", "共同升学分流相关人物"),
            "SPOUSE": ("FAMILY_MEMBER", "配偶"),
            "FOUNDER": ("INITIATOR", "创办者"),
            "RELATED_PERSON": ("UNKNOWN_ROLE", "相关人物；具体参与角色未知"),
        }
        for person in event.get("people_roles", []):
            name = person["name"]
            entity = entity_by_name.get(name)
            if not entity or entity["entity_type"] != "PERSON":
                continue
            role, role_label = role_map.get(person["role"], ("UNKNOWN_ROLE", person["role"]))
            existing_person = await conn.fetchrow(
                """
                SELECT role_label, involvement, is_primary, source_refs, verification,
                       partition, visibility, mutability
                FROM life_history_event_people
                WHERE event_id = $1 AND person_entity_id = $2 AND role = $3
                """,
                event_id, entity["id"], role,
            )
            involvement = "角色来自用户提供的经历记录；是否亲历或见证未知。"
            person_expected = {
                "role_label": role_label,
                "involvement": involvement,
                "is_primary": role == "SUBJECT",
                "source_refs": source_refs,
                "verification": "CONFIRMED_BY_USER",
                "partition": "GROWTH",
                "visibility": "PRIVATE",
                "mutability": "APPEND_ONLY",
            }
            if existing_person:
                actual = dict(existing_person)
                if any(actual[key] != value for key, value in person_expected.items()):
                    raise RuntimeError(f"event people link drift requires reviewed revision: {event_key}:{name}")
            else:
                await conn.execute(
                    """
                    INSERT INTO life_history_event_people(
                        owner_entity_id, event_id, person_entity_id, role, role_label,
                        involvement, is_primary, source_refs, verification,
                        partition, visibility, mutability
                    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12)
                    """,
                    owner_id, event_id, entity["id"], role, role_label, involvement,
                    role == "SUBJECT", source_refs, "CONFIRMED_BY_USER",
                    "GROWTH", "PRIVATE", "APPEND_ONLY",
                )
                counts["event_people"] += 1

        for source_ref in source_refs:
            acquisition_id = acquisition_cache[f"{event_key}|{source_ref}"]
            link_id = await conn.fetchval(
                """
                INSERT INTO life_history_event_source_links(
                    owner_entity_id, event_id, acquisition_id, support_role,
                    claim_scope, notes, partition, visibility, mutability
                ) VALUES ($1,$2,$3,'SUPPORTS',$4,$5,'GROWTH','PRIVATE','APPEND_ONLY')
                ON CONFLICT(event_id,acquisition_id,support_role) DO NOTHING
                RETURNING id
                """,
                owner_id, event_id, acquisition_id, event["title"],
                "聊天来源支持该用户确认版本；不代表沈心沫本人第一人称回忆，提供者见证状态未知。",
            )
            counts["event_source_links"] += int(link_id is not None)

    # Temporal order, context and symmetric association are stored separately
    # from mechanistic causality. This seed currently asserts no causal edges.
    relation_map = {
        "EDUCATION_SEQUENCE": ("PRECEDES", False, "DIRECTED"),
        "EVENT_SEQUENCE": ("PRECEDES", False, "DIRECTED"),
        "RELATIONSHIP_ARC": ("PRECEDES", False, "DIRECTED"),
        "RELATIONSHIP_CONTEXT": ("CORRELATED_WITH", False, "UNDIRECTED"),
        "SHARED_LIFE_CONTEXT": ("CORRELATED_WITH", False, "UNDIRECTED"),
        "SAME_AGE_ARC": ("CORRELATED_WITH", False, "UNDIRECTED"),
        "BIOGRAPHICAL_ORIGIN_CONTEXT": ("CONTEXT_FOR", False, "DIRECTED"),
        "LIFE_CONTEXT": ("CONTEXT_FOR", False, "DIRECTED"),
        "ORGANIZATION_PRODUCT_CONTEXT": ("CONTEXT_FOR", False, "DIRECTED"),
        "COMPOUND_SUMMARY_COMPONENT": ("PART_OF", True, "DIRECTED"),
    }
    for edge in relation_edges:
        mapped = relation_map.get(edge.get("relation"))
        if not mapped:
            continue
        relation_type, reverse, directionality = mapped
        source_key = edge["to"] if reverse else edge["from"]
        target_key = edge["from"] if reverse else edge["to"]
        source_event_id = event_ids[source_key]
        target_event_id = event_ids[target_key]
        if directionality == "UNDIRECTED" and str(source_event_id) > str(target_event_id):
            source_event_id, target_event_id = target_event_id, source_event_id
        refs = split_refs(edge.get("source_ref"))
        explanation = (
            f"{edge.get('note', '')} 原始关系类型={edge['relation']}；"
            "此关系不表示直接因果。"
        )
        existing_edge = await conn.fetchrow(
            """
            SELECT directionality, explanation, source_refs, verification,
                   partition, visibility, mutability
            FROM life_history_event_relations
            WHERE owner_entity_id = $1 AND from_event_id = $2
              AND to_event_id = $3 AND relation_type = $4
            """,
            owner_id, source_event_id, target_event_id, relation_type,
        )
        edge_expected = {
            "directionality": directionality,
            "explanation": explanation,
            "source_refs": refs,
            "verification": "CONFIRMED_BY_USER",
            "partition": "GROWTH",
            "visibility": "PRIVATE",
            "mutability": "APPEND_ONLY",
        }
        if existing_edge:
            actual = dict(existing_edge)
            if any(actual[key] != value for key, value in edge_expected.items()):
                raise RuntimeError(f"event relation drift requires reviewed revision: {edge['from']}->{edge['to']}")
        else:
            await conn.execute(
                """
                INSERT INTO life_history_event_relations(
                    owner_entity_id, from_event_id, to_event_id, relation_type,
                    directionality, source_refs, verification, confidence,
                    partition, visibility, mutability, explanation
                ) VALUES ($1,$2,$3,$4,$5,$6,'CONFIRMED_BY_USER',NULL,'GROWTH','PRIVATE','APPEND_ONLY',$7)
                """,
                owner_id, source_event_id, target_event_id, relation_type,
                directionality, refs, explanation,
            )
            counts["event_relations"] += 1

    return counts



async def _bootstrap_capture_map_documents(
    conn: asyncpg.Connection,
    *,
    owner_id,
    capture_map_seed: dict[str, Any],
) -> int:
    """Project stage/track prompts into retrieval without creating biography facts."""
    if capture_map_seed.get("subject") != "沈心沫":
        raise RuntimeError("life-history capture map subject mismatch")
    canonical_stages = {
        "PRE_PRIMARY": "PRE_PRIMARY",
        "PRIMARY": "PRIMARY",
        "MIDDLE": "MIDDLE",
        "HIGH": "HIGH",
        "UNIVERSITY": "UNIVERSITY",
        "EARLY_ADULT_23_24": "EARLY_ADULT",
        "AGE_25": "EARLY_ADULT",
    }
    templates = capture_map_seed.get("track_capture_catalog", {})
    expected_tracks = {
        "FAMILY_HOME", "EDUCATION", "FRIENDS_SOCIAL", "INTERESTS_SKILLS",
        "WORK_INDEPENDENCE", "RELATIONSHIPS", "DAILY_LIFE",
        "HEALTH_DEVELOPMENT", "MAJOR_TURNING_POINTS",
    }
    if set(templates) != expected_tracks:
        raise RuntimeError("life-history capture map must define exactly the 9 canonical tracks")
    stages = capture_map_seed.get("stage_specs", [])
    if len(stages) != 7 or {item.get("stage") for item in stages} != set(canonical_stages):
        raise RuntimeError("life-history capture map must define all 7 canonical stage groups")

    created = 0
    source_ref = "seed:shen_xinmo_life_history_capture_map:v1"
    for stage in stages:
        stage_code = stage["stage"]
        life_stage = canonical_stages[stage_code]
        for track, template in templates.items():
            stable_key = f"amo:life-history-capture:{capture_map_seed['subject']}:{stage_code}:{track}:v1"
            source_id = uuid5(NAMESPACE_URL, stable_key)
            payload = {
                "stage": stage_code,
                "stage_label": stage["label"],
                "granularity": stage["granularity"],
                "slot_ids": stage["slot_ids"],
                "stage_focus": stage["focus"],
                "life_track": track,
                "track_label": template["label"],
                "fields": template["fields"],
                "questions": template["questions"],
                "unknown_policy": stage["unknown_policy"],
                "purpose": "retrieval_prompt_only_not_a_personal_fact",
            }
            created += int(await _upsert_retrieval_document(
                conn,
                source_type="LIFE_HISTORY_CAPTURE_TEMPLATE",
                source_id=source_id,
                domain=f"life_history.capture.{stage_code.lower()}",
                title=f"沈心沫 · {stage['label']} · {template['label']}记忆采集模板",
                body=_dump(payload),
                entity_ids=[owner_id],
                source_ref=source_ref,
                life_stage=life_stage,
                life_track=track,
                event_category="OTHER",
                age_start_month=None,
                age_end_month=None,
                partition="GROWTH",
                visibility="PRIVATE",
                verification="PROPOSED",
                mutability="APPEND_ONLY",
            ))
    return created



async def _bootstrap_pre_primary_capture_matrix(
    conn: asyncpg.Connection,
    *,
    owner_id,
    matrix_seed: dict[str, Any],
) -> int:
    """Index 0–5 age-year evidence cells without creating personal memories."""
    if matrix_seed.get("subject") != "沈心沫":
        raise RuntimeError("pre-primary capture matrix subject mismatch")
    periods = matrix_seed.get("periods", [])
    domains = matrix_seed.get("domain_catalog", [])
    if len(periods) != 6 or len(domains) != 19:
        raise RuntimeError("pre-primary matrix must contain six age years and nineteen domains")
    expected_domain_ids = {item["domain_id"] for item in domains}
    expected_period_ids = {f"PRE-{age:02d}" for age in range(6)}
    if {item.get("period_id") for item in periods} != expected_period_ids:
        raise RuntimeError("pre-primary matrix period IDs must cover PRE-00 through PRE-05")
    cells = [cell for period in periods for cell in period.get("cells", [])]
    dimension_prompts = sum(len(cell.get("dimensions", [])) for cell in cells)
    if len(cells) != 114 or dimension_prompts != 720:
        raise RuntimeError("pre-primary matrix must contain 114 cells and 720 dimension prompts")
    if matrix_seed.get("coverage", {}).get("capture_cells") != len(cells):
        raise RuntimeError("pre-primary capture cell count metadata mismatch")
    if matrix_seed.get("completeness", {}).get("unknown_cells") != len(cells):
        raise RuntimeError("pre-primary unknown cell count metadata mismatch")
    if matrix_seed.get("completeness", {}).get("unknown_dimension_prompts") != dimension_prompts:
        raise RuntimeError("pre-primary unknown dimension count metadata mismatch")
    seen_cells = set()
    for period in periods:
        period_domains = set()
        for cell in period["cells"]:
            if cell["cell_id"] in seen_cells or cell["domain_id"] in period_domains:
                raise RuntimeError(f"duplicate pre-primary capture cell: {cell['cell_id']}")
            seen_cells.add(cell["cell_id"])
            period_domains.add(cell["domain_id"])
            if (
                cell["domain_id"] not in expected_domain_ids
                or cell.get("status") != "UNKNOWN"
                or cell.get("facts")
                or cell.get("source_refs")
                or cell.get("evidence_records")
                or cell.get("time_precision") != "UNKNOWN"
                or any(
                    dimension.get("status") != "UNKNOWN" or dimension.get("fact_refs") or dimension.get("evidence_refs")
                    for dimension in cell.get("dimensions", [])
                )
            ):
                raise RuntimeError(f"pre-primary capture cell must remain an empty UNKNOWN prompt: {cell['cell_id']}")
        if period_domains != expected_domain_ids:
            raise RuntimeError(f"pre-primary domain coverage incomplete: {period['period_id']}")

    source_ref = "seed:shen_xinmo_pre_primary_capture_matrix:v1"
    created = 0
    for period in periods:
        age_year = int(period["age_year"])
        for cell in period["cells"]:
            stable_key = (
                f"amo:pre-primary-capture:{matrix_seed['subject']}:"
                f"{period['period_id']}:{cell['cell_id']}:v{matrix_seed.get('schema_version', 1)}"
            )
            source_id = uuid5(NAMESPACE_URL, stable_key)
            payload = {
                "record_kind": "PERSONAL_MEMORY_CAPTURE_PROMPT_NOT_A_FACT",
                "period_id": period["period_id"],
                "age_year": age_year,
                "age_label": f"{age_year}岁",
                "date_start": period["date_start"],
                "date_end": period["date_end"],
                "cell_id": cell["cell_id"],
                "domain_id": cell["domain_id"],
                "label": cell["label"],
                "life_track": cell["life_track"],
                "status": "UNKNOWN",
                "facts": [],
                "source_refs": [],
                "time_precision": "UNKNOWN",
                "dimensions": cell["dimensions"],
                "evidence_requirement": cell["evidence_requirement"],
                "note": cell["note"],
                "purpose": matrix_seed["purpose"],
                "evidence_contract": matrix_seed["evidence_contract"],
                "integrity_rules": matrix_seed["integrity_rules"],
            }
            created += int(await _upsert_retrieval_document(
                conn,
                source_type="LIFE_HISTORY_CAPTURE_TEMPLATE",
                source_id=source_id,
                domain=f"life_history.capture.pre_primary.{cell['domain_id'].lower()}",
                title=f"沈心沫 · {age_year}岁 · {cell['label']}采集单元",
                body=_dump(payload),
                entity_ids=[owner_id],
                source_ref=source_ref,
                life_stage="PRE_PRIMARY",
                life_track=cell["life_track"],
                event_category="OTHER",
                age_start_month=age_year * 12,
                age_end_month=age_year * 12 + 11,
                partition="GROWTH",
                visibility="PRIVATE",
                verification="PROPOSED",
                mutability="APPEND_ONLY",
            ))

    index_key = f"amo:pre-primary-capture-index:{matrix_seed['subject']}:v{matrix_seed.get('schema_version', 1)}"
    index_payload = {
        "record_kind": "CAPTURE_ROUTING_INDEX_NOT_A_PERSONAL_FACT",
        "coverage": matrix_seed["coverage"],
        "shared_unassigned_anchors": matrix_seed.get("shared_unassigned_anchors", []),
        "evidence_contract": matrix_seed["evidence_contract"],
        "retrieval": matrix_seed["retrieval"],
        "completeness": matrix_seed["completeness"],
        "integrity_rules": matrix_seed["integrity_rules"],
        "purpose": matrix_seed["purpose"],
    }
    created += int(await _upsert_retrieval_document(
        conn,
        source_type="LIFE_HISTORY_CAPTURE_INDEX",
        source_id=uuid5(NAMESPACE_URL, index_key),
        domain="life_history.capture.pre_primary.index",
        title="沈心沫 · 0–5岁童年记忆采集路由索引",
        body=_dump(index_payload),
        entity_ids=[owner_id],
        source_ref=source_ref,
        life_stage="PRE_PRIMARY",
        life_track="MAJOR_TURNING_POINTS",
        event_category="OTHER",
        age_start_month=0,
        age_end_month=71,
        partition="GROWTH",
        visibility="PRIVATE",
        verification="PROPOSED",
        mutability="APPEND_ONLY",
    ))
    return created




async def _bootstrap_life_history_reference_indexes(
    conn: asyncpg.Connection,
    *,
    owner_id,
    experience_ledger_seed: dict[str, Any],
    reference_indexes_seed: dict[str, dict[str, Any]],
) -> int:
    """Persist fact classification, deduplication and capture contracts as retrieval indexes."""
    required = {
        "canonical_fact_registry", "event_dedup_map", "family_network",
        "interests", "life_texture", "school_network",
    }
    if set(reference_indexes_seed) != required:
        raise RuntimeError("life-history reference index set is incomplete")
    if any(seed.get("subject") != "沈心沫" for seed in reference_indexes_seed.values()):
        raise RuntimeError("life-history reference index subject mismatch")

    event_by_id = {event["event_id"]: event for event in experience_ledger_seed["events"]}
    registry = reference_indexes_seed["canonical_fact_registry"]
    registry_facts = registry.get("facts", [])
    event_facts = [fact for fact in registry_facts if fact.get("source_event_id") is not None]
    context_facts = [fact for fact in registry_facts if fact.get("source_event_id") is None]
    if len(event_facts) != len(event_by_id) or len(context_facts) != 3:
        raise RuntimeError("canonical registry must contain twenty-three event facts and three context-only facts")
    if {fact.get("source_event_id") for fact in event_facts} != set(event_by_id):
        raise RuntimeError("canonical fact registry event references do not match ledger")
    for fact in event_facts:
        event = event_by_id[fact["source_event_id"]]
        if fact.get("source_ref") != event.get("source_ref"):
            raise RuntimeError(f"canonical fact source drift: {fact['fact_id']}")
        if fact.get("source_seed_ref") != event.get("source_seed_ref"):
            raise RuntimeError(f"canonical fact seed reference drift: {fact['fact_id']}")
    for fact in context_facts:
        if fact.get("verification") != "USER_CONFIRMED" or not fact.get("source_ref"):
            raise RuntimeError(f"context-only canonical fact lacks confirmation/source: {fact['fact_id']}")
        if fact.get("knowledge_holder") != "PROJECT" or fact.get("acquisition_context") != "PROJECT_INGESTION":
            raise RuntimeError(f"context-only fact has invalid knowledge scope: {fact['fact_id']}")

    dedup = reference_indexes_seed["event_dedup_map"]
    if len(dedup.get("groups", [])) != 5:
        raise RuntimeError("event dedup map must retain five reviewed relation groups")
    dedup_ids = set()
    for group in dedup.get("groups", []):
        for key in ("event_ids", "canonical_event_ids", "related_stage_ids", "related"):
            dedup_ids.update(group.get(key, []))
        for key in ("summary_event_id", "attribute_event_id", "summary", "attribute"):
            if group.get(key):
                dedup_ids.add(group[key])
    dedup_ids.update(dedup.get("standalone_event_ids", []))
    if not dedup_ids.issubset(set(event_by_id)):
        raise RuntimeError("event dedup map references an unknown event")
    if dedup.get("unresolved_duplicate_review"):
        raise RuntimeError("unresolved duplicate review must be resolved before bootstrap")

    family = reference_indexes_seed["family_network"]
    interests = reference_indexes_seed["interests"]
    life_texture = reference_indexes_seed["life_texture"]
    school = reference_indexes_seed["school_network"]
    if len(family.get("generations", [])) < 3 or not family.get("family_slot_catalog"):
        raise RuntimeError("family network must retain three-generation slot structure")
    if not interests.get("confirmed") or not interests.get("inventory"):
        raise RuntimeError("interest index requires confirmed and unknown inventories")
    if not life_texture.get("capture_domains") or not life_texture.get("confirmed_anchors"):
        raise RuntimeError("life texture index requires anchors and capture domains")
    if len(school.get("confirmed_sequence", [])) != 4:
        raise RuntimeError("school network must retain the four confirmed education stages")
    expected_period_counts = {"PRIMARY": 12, "MIDDLE": 6, "HIGH": 6, "UNIVERSITY": 48}
    actual_period_counts = {
        item["stage"]: item["period_count"] for item in school["confirmed_sequence"]
    }
    if actual_period_counts != expected_period_counts:
        raise RuntimeError("school period coverage does not match the 12/6/6/48 contract")

    documents = [
        {
            "key": "canonical_fact_registry",
            "source_type": "CANONICAL_FACT_REGISTRY",
            "domain": "life_history.canonical_facts",
            "title": "沈心沫 · 0–25岁规范事实注册表",
            "payload": registry,
            "life_track": "MAJOR_TURNING_POINTS",
            "verification": "USER_CONFIRMED",
            "source_ref": "seed/life_history/canonical_fact_registry.json",
        },
        {
            "key": "event_dedup_map",
            "source_type": "EVENT_DEDUP_MAP",
            "domain": "life_history.event_deduplication",
            "title": "沈心沫 · 经历事件去重与包含关系索引",
            "payload": dedup,
            "life_track": "MAJOR_TURNING_POINTS",
            "verification": "PROPOSED",
            "source_ref": "seed/life_history/event_dedup_map.json",
        },
        {
            "key": "family_network",
            "source_type": "LIFE_HISTORY_CAPTURE_INDEX",
            "domain": "life_history.capture.family_network",
            "title": "沈心沫 · 三代家庭与贾村亲缘网络采集索引",
            "payload": family,
            "life_track": "FAMILY_HOME",
            "verification": "PROPOSED",
            "source_ref": "seed/life_history/shen_xinmo_family_network.json",
        },
        {
            "key": "interests",
            "source_type": "LIFE_HISTORY_CAPTURE_INDEX",
            "domain": "life_history.capture.interests",
            "title": "沈心沫 · 兴趣、技能与阅读经历采集索引",
            "payload": interests,
            "life_track": "INTERESTS_SKILLS",
            "verification": "PROPOSED",
            "source_ref": "seed/life_history/shen_xinmo_interests.json",
        },
        {
            "key": "life_texture",
            "source_type": "LIFE_HISTORY_CAPTURE_INDEX",
            "domain": "life_history.capture.life_texture",
            "title": "沈心沫 · 生活质感与经历细节采集索引",
            "payload": life_texture,
            "life_track": "DAILY_LIFE",
            "verification": "PROPOSED",
            "source_ref": "seed/life_history/shen_xinmo_life_texture.json",
        },
        {
            "key": "school_network",
            "source_type": "LIFE_HISTORY_CAPTURE_INDEX",
            "domain": "life_history.capture.school_network",
            "title": "沈心沫 · 校园人物与学期经历采集索引",
            "payload": school,
            "life_track": "EDUCATION",
            "verification": "PROPOSED",
            "source_ref": "seed/life_history/shen_xinmo_school_network.json",
        },
    ]
    created = 0
    for document in documents:
        source_id = uuid5(NAMESPACE_URL, f"amo:life-history-reference-index:{document['key']}:v1")
        payload = {
            "record_kind": "REFERENCE_OR_CAPTURE_INDEX_NOT_A_NEW_PERSONAL_FACT",
            "index_key": document["key"],
            "source_ref": document["source_ref"],
            "content": document["payload"],
            "scope": "2001-05-20 through 2026-12-01",
        }
        created += int(await _upsert_retrieval_document(
            conn,
            source_type=document["source_type"],
            source_id=source_id,
            domain=document["domain"],
            title=document["title"],
            body=_dump(payload),
            entity_ids=[owner_id],
            source_ref=document["source_ref"],
            life_stage="UNKNOWN",
            life_track=document["life_track"],
            event_category="OTHER",
            age_start_month=0,
            age_end_month=306,
            partition="GROWTH",
            visibility="PRIVATE",
            verification=document["verification"],
            mutability="APPEND_ONLY",
        ))
    return created




async def _bootstrap_canonical_fact_registry(
    conn: asyncpg.Connection,
    *,
    owner_id,
    registry_seed: dict[str, Any],
 ) -> tuple[int, int, int, int]:
    """Bind stable FACT-* references to canonical timeline events or context facts."""
    if registry_seed.get("subject") != "沈心沫":
        raise RuntimeError("canonical fact registry subject mismatch")
    created_rows = 0
    created_source_links = 0
    created_structured_facts = 0
    created_acquisitions = 0
    for fact in registry_seed.get("facts", []):
        fact_ref = fact["fact_id"]
        source_refs = [item.strip() for item in (fact.get("source_ref") or "").split(";") if item.strip()]
        if not source_refs:
            raise RuntimeError(f"canonical fact has no source reference: {fact_ref}")
        event_ref = fact.get("source_event_id")
        timeline_event_id = None
        fact_id = None
        if event_ref:
            event_row = await conn.fetchrow(
                """
                SELECT id FROM timeline_events
                WHERE owner_entity_id=$1 AND details->>'seed_event_id'=$2
                """,
                owner_id, event_ref,
            )
            if event_row is None:
                raise RuntimeError(f"canonical fact event target is missing: {fact_ref}")
            timeline_event_id = event_row["id"]
        else:
            # Context-only canonical facts have no event; give each one a stable
            # structured facts row rather than collapsing distinct attributes.
            fact_id = uuid5(NAMESPACE_URL, f"amo:canonical-context-fact:{owner_id}:{fact_ref}")
            value = {
                "canonical_fact_ref": fact_ref,
                "title": fact.get("title", ""),
                "summary": fact.get("summary", ""),
                "classification": fact.get("classification", ""),
                "fact_nature": fact.get("fact_nature", ""),
                "source_seed_ref": fact.get("source_seed_ref"),
                "source_refs": source_refs,
                "knowledge_holder": fact.get("knowledge_holder", "UNKNOWN"),
                "acquisition_context": fact.get("acquisition_context", "UNKNOWN"),
                "fact_payload": fact,
            }
            existing_fact = await conn.fetchrow(
                "SELECT id,object_value,verification,partition,source_ref FROM facts WHERE id=$1",
                fact_id,
            )
            if existing_fact:
                if (
                    _load_jsonb(existing_fact["object_value"]) != value
                    or existing_fact["verification"] != "CONFIRMED_BY_USER"
                    or existing_fact["partition"] != "GROWTH"
                    or existing_fact["source_ref"] != source_refs[0]
                ):
                    raise RuntimeError(f"canonical context fact drift requires reviewed revision: {fact_ref}")
            else:
                await conn.execute(
                    """
                    INSERT INTO facts(
                        id,subject_id,predicate,object_value,domain,partition,visibility,
                        mutability,verification,source_type,source_ref
                    ) VALUES ($1,$2,'canonical_context_fact',$3::jsonb,$4,'GROWTH',
                              'PRIVATE','APPEND_ONLY','CONFIRMED_BY_USER',
                              'CANONICAL_FACT_REGISTRY',$5)
                    """,
                    fact_id, owner_id, _dump(value), fact["domain"], source_refs[0],
                )
                created_structured_facts += 1

        payload = fact
        verification = "CONFIRMED_BY_USER" if fact.get("verification") == "USER_CONFIRMED" else fact.get("verification", "UNKNOWN")
        existing_ref = await conn.fetchrow(
            """
            SELECT id,source_event_ref,timeline_event_id,fact_id,fact_payload,
                   source_refs,verification,knowledge_holder,acquisition_context,
                   partition,visibility,mutability
            FROM life_history_canonical_fact_registry
            WHERE owner_entity_id=$1 AND canonical_fact_ref=$2
            """,
            owner_id, fact_ref,
        )
        expected = {
            "source_event_ref": event_ref,
            "timeline_event_id": timeline_event_id,
            "fact_id": fact_id,
            "fact_payload": payload,
            "source_refs": source_refs,
            "verification": verification,
            "knowledge_holder": fact.get("knowledge_holder", "UNKNOWN"),
            "acquisition_context": fact.get("acquisition_context", "UNKNOWN"),
            "partition": "GROWTH",
            "visibility": "PRIVATE",
            "mutability": "APPEND_ONLY",
        }
        if existing_ref:
            actual = dict(existing_ref)
            actual["fact_payload"] = _load_jsonb(actual["fact_payload"])
            actual["source_refs"] = list(actual["source_refs"] or [])
            if any(actual[key] != value for key, value in expected.items()):
                raise RuntimeError(f"canonical fact identity drift requires reviewed revision: {fact_ref}")
        else:
            registry_id = uuid5(NAMESPACE_URL, f"amo:canonical-fact-registry:{owner_id}:{fact_ref}")
            await conn.execute(
                """
                INSERT INTO life_history_canonical_fact_registry(
                    id,owner_entity_id,canonical_fact_ref,source_event_ref,timeline_event_id,
                    fact_id,fact_payload,source_refs,verification,knowledge_holder,
                    acquisition_context,partition,visibility,mutability
                ) VALUES ($1,$2,$3,$4,$5,$6,$7::jsonb,$8,$9,$10,$11,
                          'GROWTH','PRIVATE','APPEND_ONLY')
                """,
                registry_id, owner_id, fact_ref, event_ref, timeline_event_id,
                fact_id, _dump(payload), source_refs, verification,
                fact.get("knowledge_holder", "UNKNOWN"),
                fact.get("acquisition_context", "UNKNOWN"),
            )
            created_rows += 1

        if fact_id is not None:
            for source_ref in source_refs:
                source_row = await conn.fetchrow(
                    """
                    SELECT id FROM life_history_knowledge_sources
                    WHERE owner_entity_id=$1 AND source_ref=$2
                    """,
                    owner_id, source_ref,
                )
                if source_row is None:
                    raise RuntimeError(f"canonical context fact source is missing: {fact_ref}:{source_ref}")
                source_id = source_row["id"]
                date_text = source_ref.removeprefix("conversation:")
                try:
                    source_date = date.fromisoformat(date_text)
                    learned_at = datetime.combine(source_date, time.min, tzinfo=timezone.utc)
                    learned_precision = "DAY"
                except ValueError:
                    learned_at = None
                    learned_precision = "UNKNOWN"
                acquisition_note = (
                    f"项目从{date_text}用户聊天记录获知规范背景事实{fact_ref}：{fact['title']}；"
                    "提供者是否亲历或见证未知。"
                )
                acquisition_id = uuid5(
                    NAMESPACE_URL,
                    f"amo:canonical-context-acquisition:{owner_id}:{fact_ref}:{source_ref}",
                )
                existing_acquisition = await conn.fetchrow(
                    """
                    SELECT id,acquisition_channel,perspective,learned_at,learned_at_precision,
                           acquisition_note,source_refs,verification,knowledge_holder,
                           acquisition_context
                    FROM life_history_memory_acquisitions
                    WHERE owner_entity_id=$1 AND source_id=$2
                      AND acquisition_channel IN ('CHAT_MESSAGE','USER_SUPPLIED_ACCOUNT')
                      AND source_refs=$3::text[] AND acquisition_note=$4
                    """,
                    owner_id, source_id, [source_ref], acquisition_note,
                )
                if existing_acquisition:
                    acquisition_id = existing_acquisition["id"]
                    if (
                        existing_acquisition["perspective"] != "SECOND_HAND"
                        or existing_acquisition["learned_at"] != learned_at
                        or existing_acquisition["learned_at_precision"] != learned_precision
                        or existing_acquisition["verification"] != "CONFIRMED_BY_USER"
                        or existing_acquisition["knowledge_holder"] != "PROJECT"
                        or existing_acquisition["acquisition_context"] != "PROJECT_INGESTION"
                    ):
                        raise RuntimeError(f"canonical context acquisition drift: {fact_ref}:{source_ref}")
                else:
                    await conn.execute(
                        """
                        INSERT INTO life_history_memory_acquisitions(
                            id,owner_entity_id,source_id,acquisition_channel,perspective,
                            learned_at,learned_at_precision,informant_role,
                            original_event_time_known,acquisition_note,source_excerpt,
                            source_location,source_refs,verification,confidence,
                            partition,visibility,mutability,knowledge_holder,
                            acquisition_context,knowledge_holder_note
                        ) VALUES ($1,$2,$3,'USER_SUPPLIED_ACCOUNT','SECOND_HAND',$4,$5,
                                  'PROJECT_SOURCE_CONTRIBUTOR',false,$6,'','',$7,
                                  'CONFIRMED_BY_USER',NULL,'GROWTH','PRIVATE','APPEND_ONLY',
                                  'PROJECT','PROJECT_INGESTION',
                                  '项目从用户对话获知规范背景事实；不表示沈心沫本人当时知道该信息。')
                        """,
                        acquisition_id, owner_id, source_id, learned_at, learned_precision,
                        acquisition_note, [source_ref],
                    )
                    created_acquisitions += 1
                link_id = await conn.fetchval(
                    """
                    INSERT INTO life_history_fact_source_links(
                        owner_entity_id,fact_id,acquisition_id,support_role,claim_scope,
                        notes,partition,visibility,mutability
                    ) VALUES ($1,$2,$3,'SUPPORTS',$4,$5,'GROWTH','PRIVATE','APPEND_ONLY')
                    ON CONFLICT(fact_id,acquisition_id,support_role) DO NOTHING
                    RETURNING id
                    """,
                    owner_id, fact_id, acquisition_id, fact_ref,
                    "Canonical context fact source link",
                )
                created_source_links += int(link_id is not None)
    return created_rows, created_source_links, created_structured_facts, created_acquisitions


async def _bootstrap_public_context_sources(
    conn: asyncpg.Connection,
    *,
    owner_id,
    source_seed: dict[str, Any],
) -> tuple[int, int, int]:
    """Persist public source provenance and retrieval projections, never personal events."""
    if source_seed.get("subject") != "沈心沫":
        raise RuntimeError("public context source catalog subject mismatch")
    sources = source_seed.get("sources", [])
    if not sources:
        raise RuntimeError("public context source catalog cannot be empty")
    allowed_source_kinds = {
        "PERSON", "WEBSITE", "WEB_PAGE", "BOOK", "PAPER", "NEWS", "OFFICIAL_RECORD",
        "PHOTO", "VIDEO", "AUDIO", "CHAT", "EMAIL", "SOCIAL_POST", "DATABASE",
        "DIRECT_OBSERVATION", "PERSONAL_EXPERIENCE", "OTHER", "UNKNOWN",
    }
    allowed_reliability = {"HIGH", "MEDIUM", "LOW", "UNKNOWN", "CONTESTED"}
    seen = set()
    created_sources = 0
    created_acquisitions = 0
    created_documents = 0
    for source in sources:
        source_key = source.get("source_id")
        url = source.get("url")
        if not source_key or source_key in seen or not url or not source.get("claims"):
            raise RuntimeError("public context sources require unique IDs, URLs and claims")
        seen.add(source_key)
        if source.get("source_kind") not in allowed_source_kinds:
            raise RuntimeError(f"unsupported public context source kind: {source_key}")
        if source.get("reliability_band") not in allowed_reliability:
            raise RuntimeError(f"unsupported public context reliability band: {source_key}")
        if source.get("acquisition_channel") != "WEB_SEARCH":
            raise RuntimeError(f"public context source must use WEB_SEARCH acquisition: {source_key}")

        stable_key = f"amo:public-context:{source_key}:v{source_seed.get('schema_version', 1)}"
        source_id = uuid5(NAMESPACE_URL, stable_key)
        source_date_raw = source.get("source_date")
        source_date = date.fromisoformat(source_date_raw[:10]) if source_date_raw else None
        accessed_at_raw = source.get("accessed_at")
        accessed_at = (
            datetime.fromisoformat(f"{accessed_at_raw}T00:00:00+00:00")
            if accessed_at_raw else None
        )
        source_ref = f"public_web:{source_key}:{url}"
        claims_excerpt = _dump(source["claims"])
        metadata = {
            "source_id": source_key,
            "title": source["title"],
            "source_date_label": source_date_raw,
            "retrieval_method": source.get("retrieval_method", "UNKNOWN"),
            "acquisition_channel": source["acquisition_channel"],
            "perspective": source["perspective"],
            "claim_scope": source["claim_scope"],
            "limitations": source.get("limitations", []),
            "source_url_ref": source.get("source_url_ref"),
            "source_lines": source.get("source_lines", []),
            "scope": "PUBLIC_INSTITUTIONAL_CONTEXT_NOT_SUBJECT_PERSONAL_EXPERIENCE",
            "no_personal_inference": True,
        }
        content_hash = hashlib.sha256(_dump({
            "title": source["title"],
            "publisher": source["publisher"],
            "claims": source["claims"],
            "limitations": source.get("limitations", []),
        }).encode("utf-8")).hexdigest()

        existing_source = await conn.fetchrow(
            """
            SELECT id, source_kind, display_name, canonical_uri, publisher,
                   source_date, content_hash, reliability_band, verification,
                   source_ref, source_metadata
            FROM life_history_knowledge_sources
            WHERE owner_entity_id = $1 AND canonical_uri = $2
            """,
            owner_id, url,
        )
        if existing_source:
            if (
                existing_source["source_kind"] != source["source_kind"]
                or existing_source["display_name"] != source["title"]
                or existing_source["publisher"] != source["publisher"]
                or existing_source["source_date"] != source_date
                or existing_source["content_hash"] != content_hash
                or existing_source["reliability_band"] != source["reliability_band"]
                or existing_source["verification"] != "OBSERVED"
                or existing_source["source_ref"] != source_ref
            ):
                raise RuntimeError(f"public knowledge source drift requires reviewed revision: {source_key}")
            source_id = existing_source["id"]
        else:
            await conn.execute(
                """
                INSERT INTO life_history_knowledge_sources(
                    id, owner_entity_id, source_kind, display_name, canonical_uri,
                    publisher, source_date, accessed_at, content_hash,
                    excerpt_or_summary, source_metadata, reliability_band,
                    verification, source_ref, partition, visibility, mutability
                ) VALUES (
                    $1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11::jsonb,$12,
                    'OBSERVED',$13,'GROWTH','PRIVATE','APPEND_ONLY'
                )
                """,
                source_id, owner_id, source["source_kind"], source["title"], url,
                source["publisher"], source_date, accessed_at, content_hash,
                claims_excerpt, _dump(metadata), source["reliability_band"], source_ref,
            )
            created_sources += 1

        acquisition_key = f"{stable_key}:acquisition:WEB_SEARCH:PUBLIC_INFORMATION"
        acquisition_id = uuid5(NAMESPACE_URL, acquisition_key)
        acquisition_note = (
            "通过网页检索找到来源，并打开阅读完整页面；只保存机构公开背景。"
            "不得将来源中的课程、活动、校历或设施写成沈心沫个人经历。"
        )
        source_location = f"{url}#lines={','.join(str(x) for x in source.get('source_lines', []))}"
        acquisition_refs = [source_ref]
        existing_acquisition = await conn.fetchrow(
            """
            SELECT id, source_id, acquisition_channel, perspective, learned_at,
                   learned_at_precision, acquisition_note, source_excerpt,
                   source_location, source_refs, verification, knowledge_holder,
                   acquisition_context, knowledge_holder_note
            FROM life_history_memory_acquisitions
            WHERE id = $1
            """,
            acquisition_id,
        )
        if existing_acquisition:
            if (
                existing_acquisition["source_id"] != source_id
                or existing_acquisition["acquisition_channel"] != "WEB_SEARCH"
                or existing_acquisition["perspective"] != "PUBLIC_INFORMATION"
                or existing_acquisition["learned_at_precision"] != "DAY"
                or existing_acquisition["acquisition_note"] != acquisition_note
                or existing_acquisition["source_excerpt"] != claims_excerpt
                or existing_acquisition["source_location"] != source_location
                or list(existing_acquisition["source_refs"] or []) != acquisition_refs
                or existing_acquisition["verification"] != "OBSERVED"
                or existing_acquisition["knowledge_holder"] != "PROJECT"
                or existing_acquisition["acquisition_context"] != "PROJECT_INGESTION"
                or existing_acquisition["knowledge_holder_note"] != "项目通过网页检索并打开页面获得公开信息；不表示沈心沫本人曾搜索、阅读或知道该信息。"
            ):
                raise RuntimeError(f"public knowledge acquisition drift requires reviewed revision: {source_key}")
        else:
            await conn.execute(
                """
                INSERT INTO life_history_memory_acquisitions(
                    id, owner_entity_id, source_id, acquisition_channel, perspective,
                    learned_at, learned_at_precision, informant_entity_id, informant_role,
                    original_event_time_known, acquisition_note, source_excerpt,
                    source_location, source_refs, verification, confidence,
                    partition, visibility, mutability, knowledge_holder,
                    acquisition_context, knowledge_holder_note
                ) VALUES (
                    $1,$2,$3,'WEB_SEARCH','PUBLIC_INFORMATION',$4,'DAY',NULL,'',
                    false,$5,$6,$7,$8,'OBSERVED',NULL,'GROWTH','PRIVATE','APPEND_ONLY',
                    'PROJECT','PROJECT_INGESTION',$9
                )
                """,
                acquisition_id, owner_id, source_id, accessed_at, acquisition_note,
                claims_excerpt, source_location, acquisition_refs,
                "项目通过网页检索并打开页面获得公开信息；不表示沈心沫本人曾搜索、阅读或知道该信息。",
            )
            created_acquisitions += 1

        retrieval_payload = {
            "source_id": source_key,
            "source_kind": source["source_kind"],
            "title": source["title"],
            "publisher": source["publisher"],
            "url": url,
            "source_date": source_date_raw,
            "accessed_at": accessed_at_raw,
            "acquisition_channel": "WEB_SEARCH",
            "retrieval_method": source.get("retrieval_method", "UNKNOWN"),
            "perspective": "PUBLIC_INFORMATION",
            "reliability_band": source["reliability_band"],
            "claim_scope": source["claim_scope"],
            "claims": source["claims"],
            "limitations": source.get("limitations", []),
            "scope": "PUBLIC_INSTITUTIONAL_CONTEXT_NOT_SUBJECT_PERSONAL_EXPERIENCE",
            "no_personal_inference": True,
        }
        created_documents += int(await _upsert_retrieval_document(
            conn,
            source_type="PUBLIC_CONTEXT_SOURCE",
            source_id=source_id,
            domain="life_history.public_education_context",
            title=source["title"],
            body=_dump(retrieval_payload),
            entity_ids=[owner_id],
            source_ref=source_ref,
            life_stage="UNKNOWN",
            life_track="EDUCATION",
            event_category="OTHER",
            age_start_month=None,
            age_end_month=None,
            partition="GROWTH",
            visibility="PRIVATE",
            verification="OBSERVED",
            mutability="APPEND_ONLY",
        ))
    return created_sources, created_acquisitions, created_documents



async def bootstrap_life_history(
    conn: asyncpg.Connection,
    seed: dict[str, Any],
    relationship_seed: dict[str, Any] | None = None,
    wedding_seed: dict[str, Any] | None = None,
    timeline_seed: dict[str, Any] | None = None,
    personality_seed: dict[str, Any] | None = None,
    calendar_sources_seed: dict[str, Any] | None = None,
    experience_ledger_seed: dict[str, Any] | None = None,
    capture_map_seed: dict[str, Any] | None = None,
    public_context_seed: dict[str, Any] | None = None,
    pre_primary_capture_seed: dict[str, Any] | None = None,
    reference_indexes_seed: dict[str, dict[str, Any]] | None = None,
    coverage_seed: dict[str, Any] | None = None,
) -> dict[str, int]:
    """Load the approved seed atomically; safe to re-run without duplicates."""
    allowed = await conn.fetchval(
        "SELECT pg_has_role(current_user, 'amo_data_bootstrap', 'member')"
    )
    if not allowed:
        raise PermissionError("bootstrap requires membership in amo_data_bootstrap")

    created = {
        "entities": 0, "facts": 0, "relationships": 0, "memories": 0,
        "coverage_cells": 0, "periods": 0, "period_track_cells": 0, "capture_templates": 0, "public_context_sources": 0,
        "personality_traits": 0,
        "timeline_events": 0, "event_people": 0, "event_time_bounds": 0,
        "knowledge_sources": 0, "memory_acquisitions": 0,
        "event_source_links": 0, "event_relations": 0, "event_retrieval_documents": 0, "day_event_links": 0,
        "monthly_periods": 0, "retrieval_points": 0, "daily_calendar_days": 0,
        "calendar_sources": 0,
        "pre_primary_capture_documents": 0,
        "life_history_reference_indexes": 0,
        "canonical_fact_registry_rows": 0,
        "canonical_fact_source_links": 0,
        "confirmed_coverage_cells": 0,
    }
    async with conn.transaction():
        subject = seed["subject"]
        person_id, fresh = await _get_or_create_entity(
            conn,
            entity_type="PERSON",
            name=subject["canonical_name"],
            aliases=subject["aliases"],
            attributes={
                "birth_date": subject["birth_date"]["value"],
                "ethnicity": subject["ethnicity"]["value"],
                "birthplace_and_home_village": subject["birthplace_and_home_village"]["value"],
                "family_structure": subject["family_structure"],
                "languages": subject["languages"],
            },
            source_ref="conversation:2026-12-04",
        )
        created["entities"] += int(fresh)

        personality_seed = personality_seed or json.loads(
            (ROOT / "seed" / "life_history" / "shen_xinmo_personality.json").read_text(encoding="utf-8")
        )
        if personality_seed.get("subject") != subject["canonical_name"]:
            raise RuntimeError("personality seed subject does not match canonical profile")
        for trait in personality_seed["traits"]:
            _, fresh = await _get_or_create_personality_trait(
                conn, owner_id=person_id, trait=trait,
                source_ref=personality_seed["source_ref"],
            )
            created["personality_traits"] += int(fresh)

        fact_specs = [
            ("birth_date", subject["birth_date"]["value"], "life_history.identity", subject["birth_date"]["source_ref"]),
            ("ethnicity", subject["ethnicity"]["value"], "life_history.identity", subject["ethnicity"]["source_ref"]),
            ("birthplace_and_home_village", subject["birthplace_and_home_village"]["value"], "life_history.identity", subject["birthplace_and_home_village"]["source_ref"]),
            ("family_structure", subject["family_structure"], "life_history.family", subject["family_structure"]["source_ref"]),
            ("languages", subject["languages"], "life_history.skills", "conversation:2026-12-04"),
            ("education_sequence", seed["education_sequence"], "life_history.education", "conversation:2026-12-05"),
        ]
        for predicate, value, domain, source_ref in fact_specs:
            _, fresh = await _get_or_create_fact(
                conn,
                subject_id=person_id,
                subject_name=subject["canonical_name"],
                predicate=predicate,
                value=value,
                domain=domain,
                source_ref=source_ref,
            )
            created["facts"] += int(fresh)

        for school in seed["education_sequence"]:
            institution = school["institution"]
            aliases = [school["institution_original_name"]] if school.get("institution_original_name") else []
            entity_id, fresh = await _get_or_create_entity(
                conn,
                entity_type="EDUCATIONAL_INSTITUTION",
                name=institution,
                aliases=aliases,
                attributes={"stage": school["stage"]},
                source_ref=school["source_ref"],
            )
            created["entities"] += int(fresh)
            _, fresh = await _get_or_create_relationship(
                conn,
                from_id=person_id,
                to_id=entity_id,
                relation_type="EDUCATED_AT",
                attributes={
                    "stage": school["stage"],
                    "sequence_order": school["sequence_order"],
                    "attendance_dates": school["attendance_dates"],
                },
                source_ref=school["source_ref"],
            )
            created["relationships"] += int(fresh)

        university = seed["education_sequence"][-1]
        _, fresh = await _get_or_create_fact(
            conn,
            subject_id=person_id,
            subject_name=subject["canonical_name"],
            predicate="university_major_direction",
            value=university["major_direction"],
            domain="life_history.education",
            source_ref=university["source_ref"],
        )
        created["facts"] += int(fresh)

        company = seed["organization_and_product"]["organization"]
        company_id, fresh = await _get_or_create_entity(
            conn,
            entity_type="ORGANIZATION",
            name=company["name"],
            aliases=[],
            attributes={"founder_title": company["title"]},
            source_ref=company["source_ref"],
        )
        created["entities"] += int(fresh)
        _, fresh = await _get_or_create_relationship(
            conn,
            from_id=person_id,
            to_id=company_id,
            relation_type="FOUNDER_AND_PRESIDENT_OF",
            attributes={"title": company["title"]},
            source_ref=company["source_ref"],
        )
        created["relationships"] += int(fresh)

        ai_brand = seed["organization_and_product"].get("ai_model_brand")
        if ai_brand:
            brand_id, fresh = await _get_or_create_entity(
                conn,
                entity_type="AI_MODEL_BRAND",
                name=ai_brand["name"],
                aliases=[],
                attributes={"category": ai_brand["category"], "group": company["name"]},
                source_ref=ai_brand["source_ref"],
            )
            created["entities"] += int(fresh)
            _, fresh = await _get_or_create_relationship(
                conn,
                from_id=brand_id,
                to_id=company_id,
                relation_type="BRAND_OF",
                attributes={"brand_role": ai_brand["category"]},
                source_ref=ai_brand["source_ref"],
            )
            created["relationships"] += int(fresh)

        architecture_reference = seed["organization_and_product"].get("architecture_reference")
        if architecture_reference:
            _, fresh = await _get_or_create_fact(
                conn,
                subject_id=company_id,
                subject_name=company["name"],
                predicate="architecture_reference",
                value=architecture_reference,
                domain="company.architecture",
                source_ref=architecture_reference["source_ref"],
            )
            created["facts"] += int(fresh)

        relationship_seed = relationship_seed or json.loads((ROOT / "seed" / "life_history" / "shen_xinmo_relationship.json").read_text(encoding="utf-8"))
        wedding_seed = wedding_seed or json.loads((ROOT / "seed" / "life_history" / "shen_xinmo_wedding.json").read_text(encoding="utf-8"))

        spouse_name = relationship_seed["participants"][1]["canonical_name"]
        spouse_aliases = [relationship_seed["participants"][1].get("alias", "阿墨")]
        spouse_id, fresh = await _get_or_create_entity(
            conn, entity_type="PERSON", name=spouse_name, aliases=spouse_aliases,
            attributes={"relationship_context": "用户本人；沈心沫的丈夫"},
            source_ref=relationship_seed["provenance"]["source_ref"],
        )
        created["entities"] += int(fresh)
        _, fresh = await _get_or_create_relationship(
            conn, from_id=person_id, to_id=spouse_id,
            relation_type="SPOUSE_OF",
            attributes={
                "relationship_type": relationship_seed["relationship_type"],
                "origin": relationship_seed["canonical_summary"],
                "status": "MARRIED",
            },
            source_ref=relationship_seed["provenance"]["source_ref"],
        )
        created["relationships"] += int(fresh)

        milestone_memory_ids = {}
        for milestone in relationship_seed["milestones"]:
            temporal = milestone["time"]
            precision = temporal.get("precision", "UNKNOWN")
            milestone_memory_id, fresh = await _get_or_create_memory(
                conn, owner_id=person_id, owner_name=subject["canonical_name"],
                memory_key=f"shen-xinmo:{milestone['id']}",
                memory_type="LIFE_EVENT", domain="life_history.relationships",
                title=milestone["title"], summary=milestone["summary"],
                content=_dump({"unknowns": milestone.get("unknowns", []), "time": temporal}),
                event_precision=precision,
                life_stage=milestone["life_stage"],
                life_track=milestone["life_track"],
                event_category=milestone["event_category"],
                age_start_month=temporal.get("age_start_month"),
                age_end_month=temporal.get("age_end_month"),
                participants=[spouse_id], verification=VERIFICATION,
                source_ref=milestone["source_ref"],
                importance=95 if milestone["id"] in {"REL-001", "REL-005"} else 85,
            )
            milestone_memory_ids[milestone["id"]] = milestone_memory_id
            created["memories"] += int(fresh)

        wedding_source = wedding_seed["provenance"]["source_ref"]
        wedding_anchor = wedding_seed["timeline_anchor"]
        _, fresh = await _get_or_create_memory(
            conn, owner_id=person_id, owner_name=subject["canonical_name"],
            memory_key="shen-xinmo:wedding:confirmed-style",
            memory_type="LIFE_EVENT", domain="life_history.wedding",
            title="沈心沫与墨辞烟的完整中式婚礼",
            summary="沈心沫25岁回国后与墨辞烟结婚，婚礼设定为完整中式婚礼。",
            content=_dump({"confirmed_facts": wedding_seed["confirmed_facts"], "timeline_anchor": wedding_anchor}),
            event_precision="UNKNOWN", life_stage="EARLY_ADULT",
            life_track="RELATIONSHIPS", event_category="MILESTONE",
            age_start_month=300, age_end_month=311,
            participants=[spouse_id], verification=VERIFICATION,
            source_ref=wedding_source, importance=100,
        )
        created["memories"] += int(fresh)

        _, fresh = await _get_or_create_memory(
            conn, owner_id=person_id, owner_name=subject["canonical_name"],
            memory_key="shen-xinmo:wedding:ceremony-framework",
            memory_type="WEDDING_CEREMONY_FRAMEWORK", domain="life_history.wedding",
            title="完整中式婚礼仪式流程框架（待核实实际细节）",
            summary="包含婚前六礼框架、迎亲、出阁、敬茶、拜堂、结发合卺、婚宴、洞房礼及回门。",
            content=_dump(wedding_seed["ceremony_framework"]),
            event_precision="UNKNOWN", life_stage="EARLY_ADULT",
            life_track="RELATIONSHIPS", event_category="MILESTONE",
            age_start_month=300, age_end_month=311,
            participants=[spouse_id], verification="PROPOSED",
            source_ref=wedding_source, importance=90, clarity="PARTIAL",
            partition="GROWTH", visibility="PRIVATE", mutability="APPEND_ONLY",
        )
        created["memories"] += int(fresh)

        product = seed["organization_and_product"]["product"]
        product_id, fresh = await _get_or_create_entity(
            conn,
            entity_type="SOFTWARE_PRODUCT",
            name=product["name"],
            aliases=[],
            attributes={"category": product["category"]},
            source_ref=product["source_ref"],
        )
        created["entities"] += int(fresh)
        _, fresh = await _get_or_create_relationship(
            conn,
            from_id=company_id,
            to_id=product_id,
            relation_type="DEVELOPS",
            attributes={"category": product["category"]},
            source_ref=product["source_ref"],
        )
        created["relationships"] += int(fresh)

        # Confirmed long-term life anchors that are not yet date-anchored.
        # UNKNOWN temporal precision is deliberate; do not infer a founding or launch date.
        confirmed_life_anchors = [
            {
                "memory_key": "shen-xinmo:skill:japanese-fluent",
                "memory_type": "LIFE_FACT",
                "domain": "life_history.skills",
                "title": "沈心沫日语熟练",
                "summary": "沈心沫的日语水平熟练。",
                "content": {"confirmed_fact": "日语熟练", "unknowns": ["开始学习的时间", "学习路径", "具体等级或考试成绩"]},
                "life_track": "INTERESTS_SKILLS",
                "event_category": "SKILL",
                "participants": [],
                "source_ref": subject["languages"][0]["source_ref"],
                "importance": 80,
            },
            {
                "memory_key": "shen-xinmo:career:founder-wisdom-hypercube",
                "memory_type": "LIFE_EVENT",
                "domain": "life_history.career",
                "title": "创立智慧幻方科技集团",
                "summary": "沈心沫创立智慧幻方科技集团，并担任创始人、总裁。",
                "content": {"confirmed_fact": "创立智慧幻方科技集团并担任创始人、总裁", "unknowns": ["创立日期", "创立地点", "早期团队与发展过程"]},
                "life_track": "WORK_INDEPENDENCE",
                "event_category": "WORK",
                "participants": [company_id],
                "source_ref": company["source_ref"],
                "importance": 90,
            },
            {
                "memory_key": "shen-xinmo:product:read-unwilling-to-put-down",
                "memory_type": "LIFE_FACT",
                "domain": "life_history.product",
                "title": "智慧幻方开发阅读软件读不舍手",
                "summary": "智慧幻方科技集团开发了阅读软件「读不舍手」。",
                "content": {"confirmed_fact": "读不舍手是智慧幻方开发的阅读软件", "unknowns": ["立项与上线日期", "产品功能细节", "沈心沫个人参与的具体环节"]},
                "life_track": "WORK_INDEPENDENCE",
                "event_category": "WORK",
                "participants": [company_id, product_id],
                "source_ref": product["source_ref"],
                "importance": 85,
            },
            {
                "memory_key": "shen-xinmo:education:academic-performance",
                "memory_type": "LIFE_FACT",
                "domain": "life_history.education",
                "title": "求学阶段学习成绩很好",
                "summary": "沈心沫在求学阶段学习成绩很好。",
                "content": {"confirmed_fact": "求学阶段学习成绩很好", "unknowns": ["具体分数和排名", "各学校、各学期的成绩差异", "是否获得过奖项或荣誉"]},
                "life_track": "EDUCATION",
                "event_category": "ACADEMIC_EXPERIENCE",
                "participants": [],
                "source_ref": "conversation:2026-12-04",
                "importance": 80,
            },
        ]
        for anchor in confirmed_life_anchors:
            _, fresh = await _get_or_create_memory(
                conn, owner_id=person_id, owner_name=subject["canonical_name"],
                memory_key=anchor["memory_key"],
                memory_type=anchor["memory_type"], domain=anchor["domain"],
                title=anchor["title"], summary=anchor["summary"],
                content=_dump(anchor["content"]),
                event_precision="UNKNOWN", life_stage="UNKNOWN",
                life_track=anchor["life_track"], event_category=anchor["event_category"],
                age_start_month=None, age_end_month=None,
                participants=anchor["participants"], verification=VERIFICATION,
                partition="GROWTH", visibility="PRIVATE", mutability="APPEND_ONLY",
                source_ref=anchor["source_ref"], importance=anchor["importance"],
            )
            created["memories"] += int(fresh)

        bands = ["0_2", "3_5", "6_11", "12_14", "15_17", "18_22", "23_25"]
        tracks = [
            "FAMILY_HOME", "EDUCATION", "FRIENDS_SOCIAL", "INTERESTS_SKILLS",
            "WORK_INDEPENDENCE", "RELATIONSHIPS", "DAILY_LIFE",
            "HEALTH_DEVELOPMENT", "MAJOR_TURNING_POINTS",
        ]
        rows = await conn.fetch(
            """
            INSERT INTO life_history_coverage(owner_entity_id, age_band, life_track)
            SELECT $1, bands.age_band, tracks.life_track
            FROM unnest($2::text[]) AS bands(age_band)
            CROSS JOIN unnest($3::text[]) AS tracks(life_track)
            ON CONFLICT(owner_entity_id, age_band, life_track) DO NOTHING
            RETURNING id
            """,
            person_id,
            bands,
            tracks,
        )
        created["coverage_cells"] = len(rows)

        timeline_seed = timeline_seed or json.loads(
            (ROOT / "seed" / "life_history" / "shen_xinmo_timeline_0_25.json").read_text(encoding="utf-8")
        )
        created["periods"], created["period_track_cells"] = await _bootstrap_period_grid(
            conn, owner_id=person_id, timeline_seed=timeline_seed,
        )
        created["monthly_periods"], created["retrieval_points"] = await _bootstrap_monthly_retrieval_grid(
            conn, owner_id=person_id, timeline_seed=timeline_seed,
        )
        created["daily_calendar_days"] = await _bootstrap_daily_calendar(
            conn, owner_id=person_id, timeline_seed=timeline_seed,
        )

        experience_ledger_seed = experience_ledger_seed or json.loads(
            (ROOT / "seed" / "life_history" / "shen_xinmo_experience_ledger.json").read_text(encoding="utf-8")
        )
        event_counts = await _bootstrap_experience_ledger(
            conn, owner_id=person_id, informant_id=spouse_id,
            ledger_seed=experience_ledger_seed, timeline_seed=timeline_seed,
        )
        for key, value in event_counts.items():
            created[key] += value
        capture_map_seed = capture_map_seed or json.loads(
            (ROOT / "seed" / "life_history" / "shen_xinmo_life_history_capture_map.json").read_text(encoding="utf-8")
        )
        created["capture_templates"] = await _bootstrap_capture_map_documents(
            conn, owner_id=person_id, capture_map_seed=capture_map_seed,
        )
        pre_primary_capture_seed = pre_primary_capture_seed or json.loads(
            (ROOT / "seed" / "life_history" / "stages" / "pre_primary_capture_matrix.json").read_text(encoding="utf-8")
        )
        created["pre_primary_capture_documents"] = await _bootstrap_pre_primary_capture_matrix(
            conn, owner_id=person_id, matrix_seed=pre_primary_capture_seed,
        )
        reference_indexes_seed = reference_indexes_seed or {
            "canonical_fact_registry": json.loads((ROOT / "seed" / "life_history" / "canonical_fact_registry.json").read_text(encoding="utf-8")),
            "event_dedup_map": json.loads((ROOT / "seed" / "life_history" / "event_dedup_map.json").read_text(encoding="utf-8")),
            "family_network": json.loads((ROOT / "seed" / "life_history" / "shen_xinmo_family_network.json").read_text(encoding="utf-8")),
            "interests": json.loads((ROOT / "seed" / "life_history" / "shen_xinmo_interests.json").read_text(encoding="utf-8")),
            "life_texture": json.loads((ROOT / "seed" / "life_history" / "shen_xinmo_life_texture.json").read_text(encoding="utf-8")),
            "school_network": json.loads((ROOT / "seed" / "life_history" / "shen_xinmo_school_network.json").read_text(encoding="utf-8")),
        }
        created["life_history_reference_indexes"] = await _bootstrap_life_history_reference_indexes(
            conn, owner_id=person_id, experience_ledger_seed=experience_ledger_seed,
            reference_indexes_seed=reference_indexes_seed,
        )
        canonical_fact_counts = await _bootstrap_canonical_fact_registry(
            conn, owner_id=person_id,
            registry_seed=reference_indexes_seed["canonical_fact_registry"],
        )
        created["canonical_fact_registry_rows"] = canonical_fact_counts[0]
        created["canonical_fact_source_links"] = canonical_fact_counts[1]
        created["facts"] += canonical_fact_counts[2]
        created["memory_acquisitions"] += canonical_fact_counts[3]
        public_context_seed = public_context_seed or json.loads(
            (ROOT / "seed" / "life_history" / "shen_xinmo_public_context_sources.json").read_text(encoding="utf-8")
        )
        source_counts = await _bootstrap_public_context_sources(
            conn, owner_id=person_id, source_seed=public_context_seed,
        )
        created["knowledge_sources"] += source_counts[0]
        created["memory_acquisitions"] += source_counts[1]
        created["public_context_sources"] += source_counts[2]
        if calendar_sources_seed is not None:
            created["calendar_sources"] = await _bootstrap_calendar_sources(
                conn, calendar_seed=calendar_sources_seed,
            )

        # 已确认覆盖格以 shen_xinmo_coverage.json 为唯一来源，不在代码里重复维护。
        # 该文件同时驱动 tests/test_life_history_contract.py；bootstrap 必须把其中
        # 所有 USER_CONFIRMED 单元格写库，否则 seed 与数据库会长期不一致。
        coverage_seed = coverage_seed or json.loads(
            (ROOT / "seed" / "life_history" / "shen_xinmo_coverage.json").read_text(encoding="utf-8")
        )
        confirmed_cells = [
            cell for cell in coverage_seed.get("cells", [])
            if cell.get("status") == "USER_CONFIRMED"
        ]
        for cell in confirmed_cells:
            review_note = cell.get("review_note") or cell.get("note") or ""
            evidence_refs = cell.get("evidence_refs") or []
            result = await conn.execute(
                """
                UPDATE life_history_coverage
                SET coverage_status = 'USER_CONFIRMED',
                    evidence_refs = $4::text[],
                    review_note = $5,
                    updated_at = now()
                WHERE owner_entity_id = $1 AND age_band = $2 AND life_track = $3
                  AND coverage_status = 'UNKNOWN'
                """,
                person_id, cell["age_band"], cell["life_track"],
                evidence_refs, review_note,
            )
            created["confirmed_coverage_cells"] += int(result.split()[-1])

        marriage_memory_id = milestone_memory_ids["REL-005"]
        age_25_period_id = await conn.fetchval(
            """
            SELECT id FROM life_history_periods
            WHERE owner_entity_id = $1 AND slot_id = 'EARLY-ADULT-25'
            """,
            person_id,
        )
        for track_name in ("RELATIONSHIPS", "MAJOR_TURNING_POINTS"):
            current_period_cell = await conn.fetchrow(
                """
                SELECT coverage_status, evidence_refs, event_ids
                FROM life_history_period_coverage
                WHERE period_id = $1 AND life_track = $2
                """,
                age_25_period_id, track_name,
            )
            if current_period_cell and current_period_cell["coverage_status"] == "UNKNOWN":
                await conn.execute(
                    """
                    UPDATE life_history_period_coverage
                    SET coverage_status = 'USER_CONFIRMED',
                        evidence_refs = ARRAY['conversation:2026-12-05']::text[],
                        event_ids = ARRAY[$3]::uuid[],
                        review_note = '25岁回国并与墨辞烟结婚；准确日期和婚礼细节仍未知。',
                        updated_at = now()
                    WHERE period_id = $1 AND life_track = $2
                    """,
                    age_25_period_id, track_name, marriage_memory_id,
                )

        await conn.execute(
            """
            INSERT INTO audit_events(
                action, resource_type, resource_id, outcome, request_id, metadata
            ) VALUES ('BOOTSTRAP','LIFE_HISTORY',$1,'ALLOW',$2,$3::jsonb)
            """,
            str(person_id),
            str(uuid4()),
            _dump({"created": created, "seed_schema_version": seed["schema_version"]}),
        )
    return created


async def main() -> None:
    settings = get_settings()
    dsn = settings.migration_database_url or settings.database_url
    seed = json.loads(DEFAULT_SEED.read_text(encoding="utf-8"))
    relationship_seed = json.loads((ROOT / "seed" / "life_history" / "shen_xinmo_relationship.json").read_text(encoding="utf-8"))
    wedding_seed = json.loads((ROOT / "seed" / "life_history" / "shen_xinmo_wedding.json").read_text(encoding="utf-8"))
    timeline_seed = json.loads((ROOT / "seed" / "life_history" / "shen_xinmo_timeline_0_25.json").read_text(encoding="utf-8"))
    personality_seed = json.loads((ROOT / "seed" / "life_history" / "shen_xinmo_personality.json").read_text(encoding="utf-8"))
    calendar_sources_seed = json.loads((ROOT / "seed" / "life_history" / "shen_xinmo_calendar_sources.json").read_text(encoding="utf-8"))
    experience_ledger_seed = json.loads((ROOT / "seed" / "life_history" / "shen_xinmo_experience_ledger.json").read_text(encoding="utf-8"))
    capture_map_seed = json.loads((ROOT / "seed" / "life_history" / "shen_xinmo_life_history_capture_map.json").read_text(encoding="utf-8"))
    public_context_seed = json.loads((ROOT / "seed" / "life_history" / "shen_xinmo_public_context_sources.json").read_text(encoding="utf-8"))
    pre_primary_capture_seed = json.loads((ROOT / "seed" / "life_history" / "stages" / "pre_primary_capture_matrix.json").read_text(encoding="utf-8"))
    conn = await asyncpg.connect(dsn)
    try:
        result = await bootstrap_life_history(conn, seed, relationship_seed, wedding_seed, timeline_seed, personality_seed, calendar_sources_seed, experience_ledger_seed, capture_map_seed, public_context_seed, pre_primary_capture_seed)
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main())
