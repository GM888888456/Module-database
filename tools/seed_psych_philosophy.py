#!/usr/bin/env python3
"""心理/哲学/情感语料播种 SQL 生成器（2026-12-07 · kb-psy）。

读取 seed/psych_philosophy/psych_philosophy_corpus.json，生成幂等 SQL：
  * knowledge_source_registry / knowledge_documents / knowledge_document_chunks /
    knowledge_local_terms 四表插入，全部 ON CONFLICT DO NOTHING；
  * 所有 id 用 uuid5 确定性生成（重跑同值、不重复、不覆盖）；
  * domain='psych_philosophy'（扁平；检索路由支持 psych_philosophy.% 子域，
    本语料全部落在主域），category 编码进 chunks.tags / registry.metadata /
    source_ref / 文档标题；
  * partition='GROWTH'（FOUNDATION 受 protect_world_knowledge_foundation 触发器
    保护，仅 bootstrap 角色可写）；knowledge_local_terms 的 partition 默认是
    FOUNDATION，必须显式写 GROWTH；
  * visibility='PUBLIC'（通用公开知识，任何持 data:read 的 principal 可读，
    不依赖私有 scope）；reality_mode='REAL_WORLD_SOURCE'，freshness='CURRENT'。

用法::

    python3 tools/seed_psych_philosophy.py \
        > seed/psych_philosophy/psych_philosophy_seed.sql

    docker exec -i amo-data-platform-postgres-1 \
        psql -U amo_data -d amo_data \
        < seed/psych_philosophy/psych_philosophy_seed.sql
"""
from __future__ import annotations

import hashlib
import json
import uuid
from pathlib import Path

ROOT = Path(__file__).parents[1]
CANON = ROOT / "seed" / "psych_philosophy" / "psych_philosophy_corpus.json"

NS = uuid.UUID("6ba7b810-9dad-11d1-80b4-00c04fd430c8")  # uuid NAMESPACE_URL
DOMAIN = "psych_philosophy"
PARSER = "psych_philosophy_seed"
PARSER_VERSION = "1.0"


def q(value: str) -> str:
    """SQL 字面量：单引号转义。"""
    return "'" + value.replace("'", "''") + "'"


def uuid5_id(kind: str, key: str) -> str:
    return str(uuid.uuid5(NS, f"amo-knowledge::{DOMAIN}::{kind}::{key}"))


def sql_array(items: list[str]) -> str:
    return "ARRAY[" + ", ".join(q(item) for item in items) + "]::text[]"


def build() -> str:
    canon = json.loads(CANON.read_text(encoding="utf-8"))
    categories: dict[str, str] = canon["categories"]
    entries = canon["entries"]
    stmts: list[str] = [
        "-- 心理/哲学/情感语料播种（幂等，可重复执行）",
        "-- 生成：tools/seed_psych_philosophy.py；源数据：seed/psych_philosophy/psych_philosophy_corpus.json",
        "BEGIN;",
    ]

    for entry in entries:
        eid = entry["id"]
        cat = entry["category"]
        cat_label = categories.get(cat, cat)
        title = entry["title"]
        keywords = entry["keywords"]
        principle = entry["principle"]

        part0 = f"# {title}\n\n{entry['content']}"
        part1 = f"## 原理\n\n{principle}"
        md = f"{part0}\n\n{part1}\n"
        md_bytes = md.encode("utf-8")
        sha = hashlib.sha256(md_bytes).hexdigest()
        source_ref = f"seed/psych_philosophy/psych_philosophy_corpus.json#{eid}"

        reg_id = uuid5_id("registry", eid)
        doc_id = uuid5_id("doc", eid)
        chunk0_id = uuid5_id("chunk", f"{eid}::0")
        chunk1_id = uuid5_id("chunk", f"{eid}::1")

        tags = [f"category:{cat}", f"category_label:{cat_label}"] + keywords[:8]

        stmts.append(f"""
-- {cat_label} · {title}
INSERT INTO knowledge_source_registry(
    id, domain, source_type, title, publisher, canonical_uri,
    language_code, reliability, applicability, checksum, source_ref,
    verification, visibility, partition, mutability, metadata, idempotency_key
) VALUES (
    '{reg_id}', {q(DOMAIN)}, 'REFERENCE', {q(title)}, 'amo-local-knowledge', NULL,
    'zh', 'EDITORIAL', '{json.dumps({"category": cat, "category_label": cat_label}, ensure_ascii=False)}'::jsonb,
    {q(sha)}, {q(source_ref)},
    'UNCONFIRMED', 'PUBLIC', 'GROWTH', 'APPEND_ONLY',
    '{json.dumps({"category": cat, "category_label": cat_label, "keywords": keywords, "seed_file": "seed/psych_philosophy/psych_philosophy_corpus.json", "local_only": True}, ensure_ascii=False)}'::jsonb,
    {q(f"psych-philosophy::{eid}")}
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_documents(
    id, source_id, domain, title, file_name, media_type, file_extension,
    content_sha256, original_bytes, original_size_bytes, extracted_characters,
    parser_name, parser_version, language_code, visibility, partition, source_ref
) VALUES (
    '{doc_id}', '{reg_id}', {q(DOMAIN)}, {q(title)}, {q(f"{DOMAIN}/{eid}.md")},
    'text/markdown', '.md', {q(sha)}, decode('{md_bytes.hex()}', 'hex'),
    {len(md_bytes)}, {len(md)},
    {q(PARSER)}, {q(PARSER_VERSION)}, 'zh', 'PUBLIC', 'GROWTH', {q(source_ref)}
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    '{chunk0_id}', '{doc_id}', '{reg_id}', {q(DOMAIN)}, 0, {q(f"{cat_label}·{title}")},
    NULL, NULL, 0, {len(part0)},
    {q(part0)}, {q(part0 + chr(10) + " ".join(keywords))}, 'PUBLIC', 'GROWTH', {q(source_ref)},
    'REAL_WORLD_SOURCE', 'CURRENT', {sql_array(tags)}
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    '{chunk1_id}', '{doc_id}', '{reg_id}', {q(DOMAIN)}, 1, {q("原理")},
    NULL, NULL, {len(part0) + 2}, {len(md)},
    {q(part1)}, {q(part1 + chr(10) + " ".join(keywords))}, 'PUBLIC', 'GROWTH', {q(source_ref)},
    'REAL_WORLD_SOURCE', 'CURRENT', {sql_array(tags)}
) ON CONFLICT (id) DO NOTHING;""")

    for term in canon.get("local_terms", []):
        canonical = term["canonical_term"]
        alias = term["alias_term"]
        term_id = uuid5_id("term", f"{canonical}::{alias}")
        stmts.append(f"""
INSERT INTO knowledge_local_terms(
    id, domain, canonical_term, alias_term, language_code, weight,
    visibility, partition, source_ref
) VALUES (
    '{term_id}', {q(DOMAIN)}, {q(canonical)}, {q(alias)}, 'zh', 0.9,
    'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#local_terms'
) ON CONFLICT (domain, canonical_term, alias_term, visibility) DO NOTHING;""")

    stmts.append("COMMIT;")
    return "\n".join(stmts) + "\n"


if __name__ == "__main__":
    print(build(), end="")