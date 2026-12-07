#!/usr/bin/env python3
"""人文知识语料入库（domain=humanities，GROWTH 分区，PUBLIC 可见性）。

把 ``knowledge/humanities/<category>/*.md`` 经平台自身解析/分块管线
（``extract_document`` → 按 ``##`` 标题拆节 → ``chunk_document`` →
``tokenize_local_text``）写入：

  * ``knowledge_source_registry``（source_type=TEXTBOOK, reliability=EDITORIAL,
    reality_mode=REAL_WORLD_SOURCE, freshness=CURRENT, visibility=PUBLIC）
  * ``knowledge_documents``（domain=humanities）
  * ``knowledge_document_chunks``（section_title=二级标题, tags=[humanities,
    category, ...]，search_text 与 API 导入同口径 jieba 分词）

与 ``POST /v1/knowledge/local-documents`` 的 SQL 完全同构（含 advisory lock、
dedup 查询、幂等键），另补 category/tags 字段。

幂等与并行安全：
  * 以 (domain, content_sha256, visibility) 先查后插，重复即跳过；
  * source_id / document_id 用 uuid5 确定性生成（重跑同值）；
  * 所有 INSERT 均 ON CONFLICT DO NOTHING 兜底，与其他 kb agent 并行灌库不冲突。

用法::

    PYTHONPATH=src python3 tools/seed_humanities_corpus.py --dry-run   # 只规划
    PYTHONPATH=src python3 tools/seed_humanities_corpus.py             # 入库
    # 容器内：docker exec amo-data-platform-api-1 python3 /tmp/seed_humanities_corpus.py
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
import uuid
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
_SRC = ROOT / "src"
if _SRC.is_dir() and str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from amo_data.local_document_ingest import (  # noqa: E402
    ExtractedDocument,
    ExtractedSection,
    chunk_document,
    extract_document,
    tokenize_local_text,
)

DOMAIN = "humanities"
VISIBILITY = "PUBLIC"
PARTITION = "GROWTH"
DEFAULT_DSN_ENV = "AMO_DATA_DATABASE_URL"
TERMINAL_PRINCIPAL_CODE = "terminal"

# 目录 → (category, 附加标签)。tags 写入 chunk.tags 与 registry.applicability。
CATEGORY_TAGS: dict[str, tuple[str, list[str]]] = {
    "history": ("history", ["chinese_history", "world_history"]),
    "geography": ("geography", ["china_geography", "world_geography", "local_geography"]),
    "culture": ("culture", ["festivals", "philosophy", "classics"]),
    "literature": ("literature", ["chinese_literature", "foreign_literature"]),
    "art_music": ("art_music", ["fine_art", "music", "calligraphy"]),
}

# 文件名关键词 → 细化标签（用于检索增强，可按需扩展）。
KEYWORD_TAGS: list[tuple[str, str]] = [
    ("朝代", "dynasties"), ("近代史", "modern_history"), ("改革开放", "reform_and_opening"),
    ("大国兴衰", "great_power_rise_fall"), ("战争与革命", "wars_and_revolution"),
    ("冷战", "cold_war"), ("地形", "terrain"), ("气候", "climate"), ("河流", "rivers"),
    ("格局", "world_order"), ("自然条件", "natural_geography"), ("铜仁", "tongren"),
    ("德江", "dejiang"), ("贵阳", "guiyang"), ("节日", "festivals"), ("节气", "solar_terms"),
    ("民俗", "folk_customs"), ("诸子", "hundred_schools"), ("名著", "four_classics"),
    ("诗词", "poetry"), ("典故", "allusions"), ("鲁迅", "lu_xun"), ("老舍", "lao_she"),
    ("莎翁", "shakespeare"), ("莎士比亚", "shakespeare"), ("马尔克斯", "marquez"),
    ("魔幻", "magical_realism"), ("世界文学", "world_literature"), ("美术", "fine_art"),
    ("名画", "paintings"), ("书画", "calligraphy_painting"), ("五线谱", "staff_notation"),
    ("音阶", "scales"), ("乐器", "instruments"), ("名曲", "famous_pieces"),
]


def build_tags(category_dir: str, file_name: str) -> list[str]:
    category, base = CATEGORY_TAGS[category_dir]
    tags = [DOMAIN, category, *base]
    tags.extend(kw_tag for kw, kw_tag in KEYWORD_TAGS if kw in file_name)
    # 去重保序
    seen: set[str] = set()
    out: list[str] = []
    for tag in tags:
        if tag not in seen:
            seen.add(tag)
            out.append(tag)
    return out


def split_sections(text: str, doc_title: str) -> list[ExtractedSection]:
    """按二级标题（## ）拆节；首个 ## 之前的引言归入文档总标题节。"""
    sections: list[ExtractedSection] = []
    lines = text.splitlines(keepends=True)
    current_title: str | None = None
    buf: list[str] = []
    for line in lines:
        if line.startswith("## "):
            if buf and "".join(buf).strip():
                sections.append(ExtractedSection(text="".join(buf), page=1,
                                                 title=current_title))
            buf = []
            current_title = line[3:].strip() or doc_title
            continue
        if line.startswith("# ") and current_title is None:
            continue  # 文档主标题行（已用作 doc_title）
        buf.append(line)
    if buf and "".join(buf).strip():
        sections.append(ExtractedSection(text="".join(buf), page=1, title=current_title))
    return sections or [ExtractedSection(text=text.strip(), page=1, title=doc_title)]


def doc_title_of(text: str, fallback: str) -> str:
    for line in text.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return fallback


def deterministic_id(seed: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"amo-kb::humanities::{seed}")


async def fetch_created_by(conn: Any) -> uuid.UUID | None:
    row = await conn.fetchrow(
        "SELECT id FROM principals WHERE code = $1", TERMINAL_PRINCIPAL_CODE)
    return row["id"] if row else None


async def ingest_file(conn: Any, path: Path, created_by: uuid.UUID | None,
                      dry_run: bool) -> dict[str, Any]:
    rel = path.name
    category_dir = path.parent.name
    raw = path.read_bytes()
    text = raw.decode("utf-8-sig")
    extracted = extract_document(path.name, raw)
    title = doc_title_of(text, path.stem)
    sections = split_sections(text, title)
    doc = ExtractedDocument(
        sha256=extracted.sha256, byte_size=len(raw),
        parser_name=extracted.parser_name, parser_version=extracted.parser_version,
        sections=tuple(sections),
    )
    chunks = chunk_document(doc)
    tags = build_tags(category_dir, path.name)
    category = CATEGORY_TAGS[category_dir][0]
    source_id = deterministic_id(f"source::{rel}")
    document_id = deterministic_id(f"document::{rel}")
    summary: dict[str, Any] = {
        "file": str(path), "title": title, "category": category, "tags": tags,
        "sha256": extracted.sha256[:12], "bytes": len(raw),
        "sections": len(sections), "chunks": len(chunks), "source_id": str(source_id),
        "status": "planned",
    }
    if dry_run:
        return summary

    async with conn.transaction():
        await conn.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended($1, 0))",
            f"{DOMAIN}:{extracted.sha256}:{VISIBILITY}",
        )
        existing = await conn.fetchrow(
            """SELECT d.id FROM knowledge_documents d
               WHERE d.domain = $1 AND d.content_sha256 = $2 AND d.visibility = $3""",
            DOMAIN, extracted.sha256, VISIBILITY,
        )
        if existing:
            summary["status"] = "skip_duplicate"
            summary["document_id"] = str(existing["id"])
            return summary

        await conn.execute(
            """
            INSERT INTO knowledge_source_registry(
                id, domain, source_type, title, publisher, canonical_uri,
                language_code, jurisdiction, reliability, applicability,
                checksum, source_ref, verification, visibility, partition,
                reality_mode, freshness, metadata, idempotency_key, created_by
            ) VALUES (
                $1,$2,'TEXTBOOK',$3,'KB_HUMANITIES_CORPUS',NULL,$4,NULL,
                'EDITORIAL',$5::jsonb,$6,$7,'UNCONFIRMED',$8,$9,
                'REAL_WORLD_SOURCE','CURRENT',$10::jsonb,$11,$12
            )
            ON CONFLICT (id) DO NOTHING
            """,
            source_id, DOMAIN, title, "zh",
            json.dumps({"category": category, "tags": tags}),
            extracted.sha256, f"local://sha256/{extracted.sha256}",
            VISIBILITY, PARTITION,
            json.dumps({
                "file_name": rel, "media_type": "text/markdown",
                "parser": extracted.parser_name, "parser_version": extracted.parser_version,
                "local_only": True, "corpus": "kb-humanities",
            }),
            f"local-document:{DOMAIN}:{extracted.sha256}:{VISIBILITY}",
            created_by,
        )
        inserted_doc = await conn.fetchrow(
            """
            INSERT INTO knowledge_documents(
                id, source_id, domain, title, file_name, media_type, file_extension,
                content_sha256, original_bytes, original_size_bytes,
                extracted_characters, parser_name, parser_version,
                language_code, visibility, partition, source_ref, imported_by
            ) VALUES (
                $1,$2,$3,$4,$5,'text/markdown','.md',$6,$7,$8,
                $9,$10,$11,'zh',$12,$13,$14,$15
            )
            ON CONFLICT (domain, content_sha256, visibility) DO NOTHING
            RETURNING id
            """,
            document_id, source_id, DOMAIN, title, rel,
            extracted.sha256, raw, extracted.byte_size,
            sum(len(section.text) for section in extracted.sections),
            extracted.parser_name, extracted.parser_version,
            VISIBILITY, PARTITION, f"local://sha256/{extracted.sha256}", created_by,
        )
        if inserted_doc is None:
            # 并发重复：以库内既有文档为准。
            row = await conn.fetchrow(
                """SELECT id FROM knowledge_documents
                   WHERE domain = $1 AND content_sha256 = $2 AND visibility = $3""",
                DOMAIN, extracted.sha256, VISIBILITY,
            )
            summary["status"] = "skip_duplicate_concurrent"
            summary["document_id"] = str(row["id"]) if row else None
            return summary

        await conn.executemany(
            """
            INSERT INTO knowledge_document_chunks(
                document_id, source_id, domain, chunk_index, section_title,
                page_start, page_end, character_start, character_end,
                content, search_text, visibility, partition, source_ref,
                tags, reality_mode, freshness
            ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17)
            ON CONFLICT (document_id, chunk_index) DO NOTHING
            """,
            [
                (
                    document_id, source_id, DOMAIN, chunk["chunk_index"],
                    chunk["section_title"], chunk["page_start"], chunk["page_end"],
                    chunk["character_start"], chunk["character_end"],
                    chunk["content"], " ".join(tokenize_local_text(chunk["content"])),
                    VISIBILITY, PARTITION, f"local://sha256/{extracted.sha256}",
                    tags, "REAL_WORLD_SOURCE", "CURRENT",
                )
                for chunk in chunks
            ],
        )
    summary["status"] = "inserted"
    summary["document_id"] = str(document_id)
    return summary


async def run(corpus_dir: Path, dry_run: bool) -> int:
    files = sorted(corpus_dir.glob("*/*.md"))
    if not files:
        print(f"no corpus files under {corpus_dir}", file=sys.stderr)
        return 1
    dsn = os.environ.get(DEFAULT_DSN_ENV)
    if not dsn and not dry_run:
        print(f"missing {DEFAULT_DSN_ENV}", file=sys.stderr)
        return 1

    import asyncpg  # noqa: PLC0415  (dry-run 不连库)

    conn = None
    created_by = None
    if not dry_run:
        conn = await asyncpg.connect(dsn)
        created_by = await fetch_created_by(conn)

    results: list[dict[str, Any]] = []
    try:
        for path in files:
            if path.parent.name not in CATEGORY_TAGS:
                print(f"skip unknown category dir: {path.parent.name}", file=sys.stderr)
                continue
            result = await ingest_file(conn, path, created_by, dry_run)
            results.append(result)
            print(f"[{result['status']:>24}] {result['category']:<10} "
                  f"{result['title']}  (chunks={result['chunks']}, "
                  f"bytes={result['bytes']})")
    finally:
        if conn is not None:
            await conn.close()

    inserted = [r for r in results if r["status"] == "inserted"]
    skipped = [r for r in results if r["status"].startswith("skip")]
    by_category: dict[str, int] = {}
    chunk_total = 0
    for r in results:
        by_category[r["category"]] = by_category.get(r["category"], 0) + 1
        chunk_total += r["chunks"]
    print("-" * 72)
    print(f"files={len(results)} inserted={len(inserted)} skipped={len(skipped)} "
          f"planned_chunks={chunk_total}")
    for category, count in sorted(by_category.items()):
        print(f"  category={category}: documents={count}")
    if dry_run:
        print(json.dumps(results, ensure_ascii=False, indent=1))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", default=str(ROOT / "knowledge" / "humanities"),
                        help="corpus root directory (default: knowledge/humanities)")
    parser.add_argument("--dry-run", action="store_true", help="plan only, no DB write")
    args = parser.parse_args()
    return asyncio.run(run(Path(args.corpus), args.dry_run))


if __name__ == "__main__":
    sys.exit(main())