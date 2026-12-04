from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import re
from datetime import datetime
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

import asyncpg

from amo_data.config import get_settings


ROOT = Path(__file__).resolve().parents[2]
HEADING_RE = re.compile(r"^###\s+(.+?)\s*$")


def split_markdown_sections(markdown: str) -> list[tuple[str, str]]:
    """Split a Markdown source on level-three headings, preserving section text."""
    lines = markdown.splitlines()
    sections: list[tuple[str, list[str]]] = []
    current_heading: str | None = None
    current_lines: list[str] = []

    for line in lines:
        match = HEADING_RE.match(line)
        if match:
            if current_heading is not None:
                sections.append((current_heading, current_lines))
            current_heading = match.group(1).strip()
            current_lines = []
        elif current_heading is not None:
            current_lines.append(line)

    if current_heading is not None:
        sections.append((current_heading, current_lines))

    return [
        (heading, "\n".join(body).strip())
        for heading, body in sections
        if "\n".join(body).strip()
    ]


def _aware_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.utcoffset() is None:
        raise ValueError("source_date must include a timezone offset")
    return parsed


def _load_seed(manifest_path: Path) -> tuple[dict, str, str]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    source_meta = manifest["source"]
    source_path = ROOT / source_meta["file"]
    raw = source_path.read_bytes()
    markdown = raw.decode("utf-8")
    digest = hashlib.sha256(raw).hexdigest()
    return manifest, markdown, digest


async def import_seed(manifest_path: Path) -> dict:
    settings = get_settings()
    if not settings.migration_database_url:
        raise RuntimeError(
            "Set AMO_DATA_MIGRATION_DATABASE_URL to the trusted migration/bootstrap DSN"
        )

    manifest, markdown, content_hash = _load_seed(manifest_path)
    source_meta = manifest["source"]
    retrieval_meta = manifest["retrieval"]
    source_key = source_meta["source_id"]
    source_id = uuid5(NAMESPACE_URL, "amo-knowledge-source:" + source_key)
    source_date = _aware_datetime(source_meta.get("source_date"))
    entity_key = retrieval_meta.get("entity_key")
    entity_ids = [uuid5(NAMESPACE_URL, "amo-entity:" + entity_key)] if entity_key else []
    sections = split_markdown_sections(markdown)
    freshness_by_heading = {
        item["heading"]: item for item in manifest.get("sections", [])
    }

    conn = await asyncpg.connect(settings.migration_database_url)
    try:
        async with conn.transaction():
            existing = await conn.fetchrow(
                "SELECT id, content_sha256 FROM knowledge_sources WHERE source_key = $1",
                source_key,
            )
            if existing:
                if existing["content_sha256"] != content_hash:
                    raise RuntimeError(
                        "source_key already exists with different bytes; create a new source version"
                    )
                chunk_count = await conn.fetchval(
                    "SELECT count(*) FROM knowledge_chunks WHERE source_id = $1",
                    existing["id"],
                )
                return {
                    "status": "already_imported",
                    "source_id": str(existing["id"]),
                    "chunks": int(chunk_count),
                }

            source_ref = "%s#%s" % (
                source_meta.get("original_filename", "source"),
                source_meta.get("source_date", ""),
            )
            if entity_ids:
                linked_entity = await conn.fetchval(
                    "SELECT 1 FROM entities WHERE id = $1 AND deleted_at IS NULL",
                    entity_ids[0],
                )
                if not linked_entity:
                    raise RuntimeError(
                        "linked product entity is missing; import the canon graph first"
                    )
            metadata = {
                "fictional_context": manifest.get("fictional_context", {}),
                "retrieval": retrieval_meta,
                "ingestion_policy": manifest.get("ingestion_policy", {}),
                "manifest_version": manifest.get("manifest_version", 1),
            }
            await conn.execute(
                """
                INSERT INTO knowledge_sources (
                    id, source_key, title, original_filename, source_kind,
                    source_date, reality_mode, verification, freshness,
                    visibility, access_scope, partition, mutability,
                    content, content_sha256, metadata, source_ref
                ) VALUES (
                    $1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,'GROWTH',
                    'APPEND_ONLY',$12,$13,$14::jsonb,$15
                )
                """,
                source_id,
                source_key,
                source_meta["title"],
                source_meta["original_filename"],
                source_meta["source_kind"],
                source_date,
                source_meta["reality_mode"],
                source_meta["verification"],
                source_meta["freshness"],
                source_meta["visibility"],
                source_meta.get("access_scope", "GLOBAL"),
                markdown,
                content_hash,
                json.dumps(metadata, ensure_ascii=False),
                source_ref,
            )

            for index, (heading, body) in enumerate(sections):
                section_meta = freshness_by_heading.get(heading, {})
                freshness = section_meta.get("freshness", source_meta["freshness"])
                section_key = section_meta.get("key", f"section_{index}")
                chunk_id = uuid5(
                    NAMESPACE_URL,
                    "amo-knowledge-chunk:%s:%s" % (source_key, section_key),
                )
                title = "%s · %s" % (source_meta["title"], heading)
                chunk_metadata = {
                    "section_key": section_key,
                    "review_notes": section_meta.get("notes", ""),
                    "source_key": source_key,
                }
                tags = [
                    "product:" + retrieval_meta["product_key"],
                    "source:faq",
                    section_key,
                ]
                await conn.execute(
                    """
                    INSERT INTO knowledge_chunks (
                        id, source_id, chunk_index, heading, domain, product_key,
                        title, body, source_date, reality_mode, verification,
                        freshness, visibility, partition, mutability, tags, metadata
                    ) VALUES (
                        $1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,
                        'GROWTH','APPEND_ONLY',$14,$15::jsonb
                    )
                    """,
                    chunk_id,
                    source_id,
                    index,
                    heading,
                    retrieval_meta["domain"],
                    retrieval_meta["product_key"],
                    title,
                    body,
                    source_date,
                    source_meta["reality_mode"],
                    source_meta["verification"],
                    freshness,
                    source_meta["visibility"],
                    tags,
                    json.dumps(chunk_metadata, ensure_ascii=False),
                )
                await conn.execute(
                    """
                    INSERT INTO retrieval_documents (
                        source_type, source_id, domain, title, body, partition,
                        visibility, verification, source_ref, entity_ids,
                        mutability, source_date, freshness, reality_mode,
                        product_key, tags
                    ) VALUES (
                        'KNOWLEDGE_CHUNK',$1,$2,$3,$4,'GROWTH',$5,$6,$7,
                        $8::uuid[],'APPEND_ONLY',$9,$10,$11,$12,$13
                    )
                    """,
                    chunk_id,
                    retrieval_meta["domain"],
                    title,
                    body,
                    source_meta["visibility"],
                    source_meta["verification"],
                    source_ref + "#" + section_key,
                    entity_ids,
                    source_date,
                    freshness,
                    source_meta["reality_mode"],
                    retrieval_meta["product_key"],
                    tags,
                )

            await conn.execute(
                """
                INSERT INTO audit_events (
                    action, resource_type, resource_id, outcome, metadata
                ) VALUES ('SEED_IMPORT','KNOWLEDGE_SOURCE',$1,'ALLOW',$2::jsonb)
                """,
                str(source_id),
                json.dumps(
                    {
                        "source_key": source_key,
                        "content_sha256": content_hash,
                        "chunk_count": len(sections),
                    },
                    ensure_ascii=False,
                ),
            )

        return {
            "status": "imported",
            "source_id": str(source_id),
            "chunks": len(sections),
            "content_sha256": content_hash,
        }
    finally:
        await conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Import a versioned AKC knowledge source")
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args()
    manifest_path = args.manifest
    if not manifest_path.is_absolute():
        manifest_path = ROOT / manifest_path
    result = asyncio.run(import_seed(manifest_path))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
