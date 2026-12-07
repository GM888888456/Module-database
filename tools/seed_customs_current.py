"""Seed loader for the customs_current corpus (风土/时事/技能/网络文化).

Reads every Markdown file under ``seed/customs_current/<category>/`` and writes
one ``knowledge_source_registry`` row + one ``knowledge_documents`` row + N
``knowledge_document_chunks`` rows per file, reusing the platform's own
chunking pipeline (``amo_data.local_document_ingest``: 1800-char chunks with
180-char overlap, jieba-tokenized ``search_text``) so the rows are indexed and
retrieved exactly like API-imported documents.

Category lives in two places (the knowledge tables have no category column):
  * ``knowledge_source_registry.metadata->>'category'`` (document level);
  * ``knowledge_document_chunks.tags`` (chunk level, ``category:<cat>`` plus
    optional place tags).

Idempotent: documents are skipped when ``(domain, content_sha256, visibility)``
already exists; registry rows carry ``idempotency_key``; lexicon terms use
``ON CONFLICT DO NOTHING``.

Run inside the API image (jieba + asyncpg available), e.g.:

    docker cp seed/customs_current amo-data-platform-api-1:/tmp/customs_current
    docker cp tools/seed_customs_current.py amo-data-platform-api-1:/tmp/
    docker exec amo-data-platform-api-1 \
      python /tmp/seed_customs_current.py --src /tmp/customs_current
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path

import asyncpg

from amo_data.local_document_ingest import (
    ExtractedDocument,
    ExtractedSection,
    chunk_document,
    tokenize_local_text,
)

DOMAIN = "customs_current"
VISIBILITY = "PRIVATE"
PARTITION = "GROWTH"
PARSER_NAME = "amo_data.local_document_ingest"
PARSER_VERSION = "1"

CATEGORY_BY_DIR = {
    "hometown": ("家乡风土", "CURRENT"),
    "current": ("时事常识", "NEEDS_REVIEW"),
    "skills": ("实用技能", "CURRENT"),
    "netculture": ("网络文化", "CURRENT"),
}

PLACE_TAGS = {
    "01_dejiang": ["德江", "铜仁"],
    "02_tongren": ["铜仁", "梵净山"],
    "03_guiyang": ["贵阳"],
    "04_guizhou_food": ["贵州"],
    "05_jinhua_overview": ["金华"],
    "06_jinhua_food": ["金华"],
    "07_jinhua_places": ["金华"],
    "08_south_climate": ["南方气候"],
    "09_dialect_glossary": ["方言"],
}


def parse_markdown(raw: bytes, fallback_title: str) -> tuple[str, list[ExtractedSection]]:
    """Split a corpus markdown file into (title, sections by '## ' headings)."""
    text = raw.decode("utf-8")
    lines = text.splitlines()
    title = fallback_title
    title_found = False
    sections: list[tuple[str | None, list[str]]] = []
    current_title: str | None = None
    current_body: list[str] = []
    for line in lines:
        if not title_found and line.startswith("# "):
            title = line[2:].strip()
            title_found = True
            continue
        if line.startswith("## "):
            if current_title is not None or current_body:
                sections.append((current_title, current_body))
            current_title = line[3:].strip()
            current_body = []
            continue
        current_body.append(line)
    if current_title is not None or current_body:
        sections.append((current_title, current_body))
    out: list[ExtractedSection] = []
    for sec_title, body in sections:
        body_text = "\n".join(body).strip()
        if body_text:
            out.append(ExtractedSection(text=body_text, title=sec_title))
    return title, out


async def seed(src: Path, lexicon_path: Path | None, dsn: str) -> dict:
    conn = await asyncpg.connect(dsn)
    stats = {
        "documents_total": 0, "documents_inserted": 0, "documents_skipped": 0,
        "chunks_inserted": 0, "terms_inserted": 0, "terms_skipped": 0,
        "errors": [],
    }
    try:
        terminal = await conn.fetchrow("SELECT id FROM principals WHERE code='terminal'")
        created_by = terminal["id"] if terminal else None
        files = sorted(
            p for p in src.rglob("*.md")
            if p.parent.name in CATEGORY_BY_DIR
        )
        for path in files:
            category, freshness = CATEGORY_BY_DIR[path.parent.name]
            slug = path.stem
            raw = path.read_bytes()
            sha = hashlib.sha256(raw).hexdigest()
            title, sections = parse_markdown(raw, slug)
            if not sections:
                stats["errors"].append(f"{slug}: no_sections")
                continue
            extracted = ExtractedDocument(
                sha256=sha, byte_size=len(raw),
                parser_name=PARSER_NAME, parser_version=PARSER_VERSION,
                sections=tuple(sections),
            )
            chunks = chunk_document(extracted)
            stats["documents_total"] += 1
            async with conn.transaction():
                existing = await conn.fetchval(
                    "SELECT id FROM knowledge_documents "
                    "WHERE domain=$1 AND content_sha256=$2 AND visibility=$3",
                    DOMAIN, sha, VISIBILITY,
                )
                if existing:
                    stats["documents_skipped"] += 1
                    continue
                source_id = await conn.fetchval(
                    """
                    INSERT INTO knowledge_source_registry(
                        domain, source_type, title, publisher, canonical_uri,
                        language_code, jurisdiction, reliability, applicability,
                        checksum, source_ref, verification, visibility, partition,
                        mutability, metadata, idempotency_key, created_by
                    ) VALUES (
                        $1,'REFERENCE',$2,'AMO_SEED',NULL,'zh','CN','EDITORIAL',
                        '{}'::jsonb,$3,$4,'UNCONFIRMED',$5,$6,
                        'APPEND_ONLY',$7::jsonb,$8,$9
                    )
                    ON CONFLICT (created_by, idempotency_key) DO NOTHING
                    RETURNING id
                    """,
                    DOMAIN, title, sha, f"corpus://customs_current/{slug}",
                    VISIBILITY, PARTITION,
                    json.dumps({
                        "category": category,
                        "file": str(path.relative_to(src)),
                        "generated_by": "kb-customs",
                        "generated_at": "2026-12-07",
                        "note": "model-generated general knowledge; verify time-sensitive claims",
                    }, ensure_ascii=False),
                    f"{DOMAIN}:{sha}", created_by,
                )
                if source_id is None:
                    # Registry row already existed; reuse it.
                    source_id = await conn.fetchval(
                        """
                        SELECT id FROM knowledge_source_registry
                        WHERE idempotency_key=$1 AND created_by IS NOT DISTINCT FROM $2
                        """,
                        f"{DOMAIN}:{sha}", created_by,
                    )
                doc_id = await conn.fetchval(
                    """
                    INSERT INTO knowledge_documents(
                        source_id, domain, title, file_name, media_type,
                        file_extension, content_sha256, original_bytes,
                        original_size_bytes, extracted_characters, parser_name,
                        parser_version, language_code, jurisdiction, edition,
                        published_at, visibility, partition, source_ref, imported_by
                    ) VALUES (
                        $1,$2,$3,$4,'text/markdown','.md',$5,$6,$7,$8,$9,$10,
                        'zh','CN',NULL,NULL,$11,$12,$13,NULL
                    )
                    RETURNING id
                    """,
                    source_id, DOMAIN, title, f"{slug}.md", sha, raw,
                    len(raw), sum(len(s.text) for s in sections),
                    PARSER_NAME, PARSER_VERSION,
                    VISIBILITY, PARTITION, f"corpus://customs_current/{slug}",
                )
                place_tags = PLACE_TAGS.get(slug, [])
                tags = [f"category:{category}"] + [f"place:{p}" for p in place_tags]
                for chunk in chunks:
                    # search_text indexes document title + section heading + body,
                    # so heading-only terms (e.g. 海姆立克) stay retrievable even
                    # though the endpoint's ILIKE/trigram path reads only content.
                    searchable = " ".join(
                        part for part in (title, chunk["section_title"] or "", chunk["content"])
                        if part
                    )
                    await conn.execute(
                        """
                        INSERT INTO knowledge_document_chunks(
                            document_id, source_id, domain, chunk_index,
                            section_title, page_start, page_end, character_start,
                            character_end, content, search_text, visibility,
                            partition, source_ref, reality_mode, freshness,
                            product_key, tags
                        ) VALUES (
                            $1,$2,$3,$4,$5,NULL,NULL,$6,$7,$8,$9,$10,
                            $11,$12,'REAL_WORLD_SOURCE',$13,$14,$15::text[]
                        )
                        """,
                        doc_id, source_id, DOMAIN, chunk["chunk_index"],
                        chunk["section_title"], chunk["character_start"],
                        chunk["character_end"], chunk["content"],
                        " ".join(tokenize_local_text(searchable)),
                        VISIBILITY, PARTITION,
                        f"corpus://customs_current/{slug}", freshness,
                        DOMAIN, tags,
                    )
                    stats["chunks_inserted"] += 1
                stats["documents_inserted"] += 1
        if lexicon_path and lexicon_path.exists():
            terms = json.loads(lexicon_path.read_text())
            for term in terms:
                result = await conn.execute(
                    """
                    INSERT INTO knowledge_local_terms(
                        domain, canonical_term, alias_term, language_code,
                        weight, visibility, partition, source_ref
                    ) VALUES ($1,$2,$3,'zh',$4,'PUBLIC','GROWTH',$5)
                    ON CONFLICT (domain, canonical_term, alias_term, visibility)
                    DO NOTHING
                    """,
                    DOMAIN, term["canonical_term"], term["alias_term"],
                    float(term.get("weight", 1.0)),
                    f"corpus://customs_current/lexicon",
                )
                if result.endswith("0"):
                    stats["terms_skipped"] += 1
                else:
                    stats["terms_inserted"] += 1
    finally:
        await conn.close()
    return stats


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--src", default="seed/customs_current", type=Path)
    parser.add_argument("--lexicon", type=Path, default=None)
    parser.add_argument("--dsn", default=os.environ.get("AMO_DATA_DATABASE_URL", ""))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    lexicon = args.lexicon or (args.src / "lexicon_terms.json")
    if args.dry_run:
        report = []
        total_docs = total_chunks = 0
        for path in sorted(args.src.rglob("*.md")):
            if path.parent.name not in CATEGORY_BY_DIR:
                continue
            raw = path.read_bytes()
            title, sections = parse_markdown(raw, path.stem)
            extracted = ExtractedDocument(
                sha256=hashlib.sha256(raw).hexdigest(), byte_size=len(raw),
                parser_name=PARSER_NAME, parser_version=PARSER_VERSION,
                sections=tuple(sections),
            )
            chunks = chunk_document(extracted)
            total_docs += 1
            total_chunks += len(chunks)
            report.append(f"{path.parent.name}/{path.name}: title={title!r} "
                          f"sections={len(sections)} chunks={len(chunks)} "
                          f"chars={sum(len(s.text) for s in sections)}")
        print("\n".join(report))
        print(f"TOTAL docs={total_docs} chunks={total_chunks}")
        return
    stats = asyncio.run(seed(args.src, lexicon, args.dsn))
    print(json.dumps(stats, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()