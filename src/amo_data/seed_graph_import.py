from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

import asyncpg

from amo_data.config import get_settings


ROOT = Path(__file__).resolve().parents[2]


def stable_entity_id(key: str):
    return uuid5(NAMESPACE_URL, "amo-entity:" + key)


def stable_relationship_id(source_key: str, key: str):
    return uuid5(NAMESPACE_URL, "amo-relationship:%s:%s" % (source_key, key))


def load_manifest(path: Path) -> tuple[dict, str, str]:
    raw = path.read_bytes()
    text = raw.decode("utf-8")
    manifest = json.loads(text)
    return manifest, text, hashlib.sha256(raw).hexdigest()


def validate_canon_manifest(manifest: dict) -> dict:
    """Reject unconfirmed or mutable data before it can enter FOUNDATION."""
    required_policy = {
        "reality_mode": "FICTIONAL_CANON",
        "verification": "CONFIRMED_BY_USER",
        "partition": "FOUNDATION",
        "mutability": "IMMUTABLE",
    }
    for field, expected in required_policy.items():
        if manifest.get(field) != expected:
            raise ValueError(
                f"canon manifest {field} must be {expected}, got {manifest.get(field)!r}"
            )

    source_key = manifest.get("source_key")
    source_ref = manifest.get("source_ref")
    if not isinstance(source_key, str) or not source_key.strip():
        raise ValueError("canon manifest source_key is required")
    if not isinstance(source_ref, str) or not source_ref.startswith("user:"):
        raise ValueError("canon manifest source_ref must identify a user-confirmed source")

    entities = manifest.get("entities")
    relationships = manifest.get("relationships")
    if not isinstance(entities, list) or not entities:
        raise ValueError("canon manifest must contain at least one entity")
    if not isinstance(relationships, list):
        raise ValueError("canon manifest relationships must be a list")

    allowed_visibility = {"PUBLIC", "GROUP", "RELATIONSHIP", "PRIVATE"}
    entity_keys: list[str] = []
    canonical_names: list[str] = []
    for item in entities:
        if not isinstance(item, dict):
            raise ValueError("each canon entity must be an object")
        for field in ("key", "entity_type", "canonical_name", "domain", "visibility"):
            value = item.get(field)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"canon entity requires non-empty {field}")
        if item["visibility"] not in allowed_visibility:
            raise ValueError(f"unsupported entity visibility: {item['visibility']}")
        if not isinstance(item.get("attributes", {}), dict):
            raise ValueError(f"entity attributes must be an object: {item['key']}")
        aliases = item.get("aliases", [])
        if not isinstance(aliases, list) or any(not isinstance(alias, str) for alias in aliases):
            raise ValueError(f"entity aliases must be a list of strings: {item['key']}")
        entity_keys.append(item["key"])
        canonical_names.append(item["canonical_name"])

    if len(entity_keys) != len(set(entity_keys)):
        raise ValueError("canon entity keys must be unique")
    if len(canonical_names) != len(set(canonical_names)):
        raise ValueError("canon canonical names must be unique")

    relationship_keys: list[str] = []
    known_entities = set(entity_keys)
    for item in relationships:
        if not isinstance(item, dict):
            raise ValueError("each canon relationship must be an object")
        for field in ("key", "from_key", "to_key", "relation_type", "domain", "directionality", "visibility"):
            value = item.get(field)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"canon relationship requires non-empty {field}")
        if item["from_key"] not in known_entities or item["to_key"] not in known_entities:
            raise ValueError(f"canon relationship references an unknown entity: {item['key']}")
        if item["directionality"] not in {"DIRECTED", "SYMMETRIC"}:
            raise ValueError(f"unsupported relationship directionality: {item['directionality']}")
        if item["visibility"] not in allowed_visibility:
            raise ValueError(f"unsupported relationship visibility: {item['visibility']}")
        if not isinstance(item.get("attributes", {}), dict):
            raise ValueError(f"relationship attributes must be an object: {item['key']}")
        relationship_keys.append(item["key"])

    if len(relationship_keys) != len(set(relationship_keys)):
        raise ValueError("canon relationship keys must be unique")
    return manifest


async def import_canon(manifest_path: Path) -> dict:
    settings = get_settings()
    if not settings.migration_database_url:
        raise RuntimeError(
            "Set AMO_DATA_MIGRATION_DATABASE_URL to the trusted migration/bootstrap DSN"
        )

    manifest, raw_text, content_hash = load_manifest(manifest_path)
    validate_canon_manifest(manifest)
    source_key = manifest["source_key"]
    source_ref = "canon:" + source_key
    source_id = uuid5(NAMESPACE_URL, "amo-canon-source:" + source_key)
    entity_ids = {
        item["key"]: stable_entity_id(item["key"])
        for item in manifest["entities"]
    }

    conn = await asyncpg.connect(settings.migration_database_url)
    try:
        async with conn.transaction():
            existing_source = await conn.fetchrow(
                "SELECT id, content_sha256 FROM knowledge_sources WHERE source_key = $1",
                source_key,
            )
            if existing_source and existing_source["content_sha256"] != content_hash:
                raise RuntimeError(
                    "canon source key already exists with different content; create a new version"
                )
            if not existing_source:
                await conn.execute(
                    """
                    INSERT INTO knowledge_sources (
                        id, source_key, title, original_filename, source_kind,
                        source_date, reality_mode, verification, freshness,
                        visibility, access_scope, partition, mutability,
                        content, content_sha256, metadata, source_ref
                    ) VALUES (
                        $1,$2,'智慧幻方核心设定','wisdom_huantu_core.json',
                        'USER_CONFIRMED_CANON_MANIFEST',NULL,$3,$4,'CURRENT',
                        'PRIVATE','PRIVATE',$5,$6,$7,$8,$9::jsonb,$10
                    )
                    """,
                    source_id,
                    source_key,
                    manifest["reality_mode"],
                    manifest["verification"],
                    manifest["partition"],
                    manifest["mutability"],
                    raw_text,
                    content_hash,
                    json.dumps({
                        "manifest_version": manifest.get("manifest_version", 1),
                        "manifest_source_ref": manifest["source_ref"],
                        "not_yet_confirmed": manifest.get("not_yet_confirmed", []),
                    }, ensure_ascii=False),
                    source_ref,
                )

            for item in manifest["entities"]:
                entity_id = entity_ids[item["key"]]
                existing = await conn.fetchrow(
                    """
                    SELECT id, entity_type, canonical_name, source_ref, reality_mode
                    FROM entities WHERE id = $1
                    """,
                    entity_id,
                )
                if existing:
                    if (
                        existing["entity_type"] != item["entity_type"]
                        or existing["canonical_name"] != item["canonical_name"]
                        or existing["source_ref"] != source_ref
                        or existing["reality_mode"] != manifest["reality_mode"]
                    ):
                        raise RuntimeError("existing entity conflicts with canon seed: " + item["key"])
                else:
                    duplicate = await conn.fetchrow(
                        """
                        SELECT id, source_ref FROM entities
                        WHERE canonical_name = $1 AND deleted_at IS NULL
                        LIMIT 1
                        """,
                        item["canonical_name"],
                    )
                    if duplicate:
                        raise RuntimeError(
                            "canonical name already exists under another ID: " + item["canonical_name"]
                        )
                    await conn.execute(
                        """
                        INSERT INTO entities (
                            id, entity_type, canonical_name, aliases, attributes,
                            partition, visibility, verification, confidence,
                            source_type, source_ref, mutability, created_by, reality_mode
                        ) VALUES (
                            $1,$2,$3,$4,$5::jsonb,$6,$7,$8,1.0,
                            'SEED_CANON',$9,$10,NULL,$11
                        )
                        """,
                        entity_id,
                        item["entity_type"],
                        item["canonical_name"],
                        item.get("aliases", []),
                        json.dumps(item.get("attributes", {}), ensure_ascii=False),
                        manifest["partition"],
                        item["visibility"],
                        manifest["verification"],
                        source_ref,
                        manifest["mutability"],
                        manifest["reality_mode"],
                    )

                projection = await conn.fetchval(
                    "SELECT 1 FROM retrieval_documents WHERE source_type = 'ENTITY' AND source_id = $1",
                    entity_id,
                )
                if not projection:
                    product_key = item["key"].split(":", 1)[1] if item["entity_type"] == "PRODUCT" else None
                    body = " ".join([item["canonical_name"], *item.get("aliases", [])])
                    await conn.execute(
                        """
                        INSERT INTO retrieval_documents (
                            source_type, source_id, domain, title, body, partition,
                            visibility, verification, source_ref, entity_ids,
                            confidence, mutability, reality_mode, freshness,
                            product_key, tags
                        ) VALUES (
                            'ENTITY',$1,$2,$3,$4,$5,$6,$7,$8,ARRAY[$1]::uuid[],
                            1.0,$9,$10,'CURRENT',$11,$12
                        )
                        """,
                        entity_id,
                        item["domain"],
                        item["canonical_name"],
                        body,
                        manifest["partition"],
                        item["visibility"],
                        manifest["verification"],
                        source_ref,
                        manifest["mutability"],
                        manifest["reality_mode"],
                        product_key,
                        ["fictional_canon", item["entity_type"].lower(), item["key"]],
                    )

            for item in manifest["relationships"]:
                relationship_id = stable_relationship_id(source_key, item["key"])
                from_id = entity_ids[item["from_key"]]
                to_id = entity_ids[item["to_key"]]
                existing = await conn.fetchrow(
                    """
                    SELECT id, from_entity_id, to_entity_id, relation_type, domain, source_ref
                    FROM relationships WHERE id = $1
                    """,
                    relationship_id,
                )
                if existing:
                    if (
                        existing["from_entity_id"] != from_id
                        or existing["to_entity_id"] != to_id
                        or existing["relation_type"] != item["relation_type"]
                        or existing["domain"] != item["domain"]
                        or existing["source_ref"] != source_ref
                    ):
                        raise RuntimeError("existing relationship conflicts with canon seed: " + item["key"])
                else:
                    await conn.execute(
                        """
                        INSERT INTO relationships (
                            id, from_entity_id, to_entity_id, relation_type, directionality,
                            status, partition, visibility, verification, source_type,
                            source_ref, attributes, mutability, created_by, domain, reality_mode
                        ) VALUES (
                            $1,$2,$3,$4,$5,'ACTIVE',$6,$7,$8,'SEED_CANON',
                            $9,$10::jsonb,$11,NULL,$12,$13
                        )
                        """,
                        relationship_id,
                        from_id,
                        to_id,
                        item["relation_type"],
                        item["directionality"],
                        manifest["partition"],
                        item["visibility"],
                        manifest["verification"],
                        source_ref,
                        json.dumps(item.get("attributes", {}), ensure_ascii=False),
                        manifest["mutability"],
                        item["domain"],
                        manifest["reality_mode"],
                    )

                projection = await conn.fetchval(
                    "SELECT 1 FROM retrieval_documents WHERE source_type = 'RELATIONSHIP' AND source_id = $1",
                    relationship_id,
                )
                if not projection:
                    from_name = next(x["canonical_name"] for x in manifest["entities"] if x["key"] == item["from_key"])
                    to_name = next(x["canonical_name"] for x in manifest["entities"] if x["key"] == item["to_key"])
                    await conn.execute(
                        """
                        INSERT INTO retrieval_documents (
                            source_type, source_id, domain, title, body, partition,
                            visibility, verification, source_ref, entity_ids,
                            confidence, mutability, reality_mode, freshness, tags
                        ) VALUES (
                            'RELATIONSHIP',$1,$2,$3,$4,$5,$6,$7,$8,$9,
                            1.0,$10,$11,'CURRENT',$12
                        )
                        """,
                        relationship_id,
                        item["domain"],
                        item["relation_type"],
                        "%s %s %s" % (from_name, item["relation_type"], to_name),
                        manifest["partition"],
                        item["visibility"],
                        manifest["verification"],
                        source_ref,
                        [from_id, to_id],
                        manifest["mutability"],
                        manifest["reality_mode"],
                        ["fictional_canon", "relationship", item["key"]],
                    )

            await conn.execute(
                """
                INSERT INTO audit_events (
                    action, resource_type, resource_id, outcome, metadata
                ) VALUES ('SEED_IMPORT','CANON_GRAPH',$1,'ALLOW',$2::jsonb)
                """,
                str(source_id),
                json.dumps({
                    "source_key": source_key,
                    "content_sha256": content_hash,
                    "entity_count": len(manifest["entities"]),
                    "relationship_count": len(manifest["relationships"]),
                }, ensure_ascii=False),
            )

        return {
            "status": "imported_or_reconciled",
            "source_id": str(source_id),
            "entities": len(entity_ids),
            "relationships": len(manifest["relationships"]),
            "content_sha256": content_hash,
        }
    finally:
        await conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Import confirmed fictional canon entities and relationships")
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args()
    path = args.manifest if args.manifest.is_absolute() else ROOT / args.manifest
    result = asyncio.run(import_canon(path))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
