"""Idempotent, owner-credential bootstrap for the confirmed Shen Xinmo profile.

This command writes only confirmed foundation facts from the reviewed seed file.
It deliberately creates no dated timeline events for unknown school years or
unprovided childhood experiences.
"""
import asyncio
import json
from pathlib import Path
from typing import Any
from uuid import uuid4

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
) -> None:
    existing = await conn.fetchrow(
        """
        SELECT domain, title, body, partition, visibility, verification,
               source_ref, entity_ids, mutability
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
            "partition": PARTITION,
            "visibility": VISIBILITY,
            "verification": VERIFICATION,
            "source_ref": source_ref,
            "entity_ids": entity_ids,
            "mutability": MUTABILITY,
        }
        actual = dict(existing)
        if any(actual[key] != value for key, value in expected.items()):
            raise RuntimeError(
                f"retrieval projection drift requires reviewed foundation revision: {source_type}:{source_id}"
            )
        return

    await conn.execute(
        """
        INSERT INTO retrieval_documents(
            source_type, source_id, domain, title, body, partition, visibility,
            verification, source_ref, entity_ids, mutability
        ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)
        """,
        source_type,
        source_id,
        domain,
        title,
        body,
        PARTITION,
        VISIBILITY,
        VERIFICATION,
        source_ref,
        entity_ids,
        MUTABILITY,
    )


async def bootstrap_life_history(
    conn: asyncpg.Connection,
    seed: dict[str, Any],
) -> dict[str, int]:
    """Load the approved seed atomically; safe to re-run without duplicates."""
    allowed = await conn.fetchval(
        "SELECT pg_has_role(current_user, 'amo_data_bootstrap', 'member')"
    )
    if not allowed:
        raise PermissionError("bootstrap requires membership in amo_data_bootstrap")

    created = {"entities": 0, "facts": 0, "relationships": 0, "coverage_cells": 0}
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

        await _upsert_retrieval_document(
            conn,
            source_type="ENTITY",
            source_id=person_id,
            domain="life_history.profile",
            title=subject["canonical_name"],
            body=f"{subject['canonical_name']} · 已确认身份与成长档案索引",
            entity_ids=[person_id],
            source_ref="conversation:2026-12-04",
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
    conn = await asyncpg.connect(dsn)
    try:
        result = await bootstrap_life_history(conn, seed)
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main())
