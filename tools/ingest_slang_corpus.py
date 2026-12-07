"""黑话语料入库脚本（slang corpus → knowledge_* 三表）。

读取 ``seed/slang/slang_corpus.json``，为每条黑话生成：
  1 行 knowledge_source_registry（source_type=REFERENCE, reliability=COMMUNITY）
  1 行 knowledge_documents（domain=slang, partition=GROWTH, visibility=PRIVATE）
  1 行 knowledge_document_chunks（chunk_index=0, tags 含 category:<cat>）

UUID 用 uuid5 按词条确定性派生，INSERT 全部带 ``ON CONFLICT (id) DO NOTHING``，
重复执行不产生重复行、也不会因 FK 悬空失败。
用法：
    python tools/ingest_slang_corpus.py [--json PATH] [--out SQL_PATH]
输出 SQL 到 stdout（或 --out 文件），由 psql 执行。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import uuid
from collections import Counter
from pathlib import Path

DOMAIN = "slang"
PARTITION = "GROWTH"
VISIBILITY = "PRIVATE"
CORPUS_ID = "slang-corpus-2026-12-07"
PARSER = "amo_slang_curator"
PARSER_VERSION = "1.0"
_NAMESPACE = uuid.UUID("6ba7b810-9dad-11d1-80b4-00c04fd430c8")  # uuid.NAMESPACE_URL


def q(text: str) -> str:
    """SQL 字符串字面量（单引号转义）。"""
    return "'" + text.replace("'", "''") + "'"


def det_uuid(*parts: str) -> str:
    return str(uuid.uuid5(_NAMESPACE, "|".join(parts)))


def build_inserts(entries: list[dict]) -> tuple[list[str], Counter]:
    counts: Counter = Counter()
    statements: list[str] = []
    for entry in entries:
        term = entry["term"].strip()
        cat = entry["cat"].strip()
        counts[cat] += 1
        category_label = entry.get("_category_label", cat)
        verification = "CONFIRMED_BY_USER" if entry.get("user_listed") else "OBSERVED"
        body = f"【{term}】（{category_label}）\n释义：{entry['meaning']}\n例句：{entry['example']}"
        body_bytes = body.encode("utf-8")
        sha = hashlib.sha256(body_bytes).hexdigest()
        key = f"{CORPUS_ID}:{cat}:{term}"
        source_id = det_uuid("source", key)
        document_id = det_uuid("document", key)
        chunk_id = det_uuid("chunk", key)
        slug = hashlib.sha1(term.encode("utf-8")).hexdigest()[:12]
        file_name = f"slang/{cat}/{slug}_{term}.txt"
        source_ref = f"curated:{CORPUS_ID}"
        idem_key = f"{CORPUS_ID}:{cat}:{slug}"
        tags = q(f"category:{cat}") + ", " + q(f"term:{term}")
        metadata = json.dumps(
            {"category": category_label, "corpus_id": CORPUS_ID, "term": term},
            ensure_ascii=False,
        )
        statements.append(
            f"""
-- {cat}/{term}
INSERT INTO knowledge_source_registry
    (id, domain, source_type, title, publisher, language_code, reliability,
     source_ref, verification, visibility, partition, mutability, metadata,
     idempotency_key, reality_mode, freshness)
VALUES
    ({q(source_id)}::uuid, {q(DOMAIN)}, 'REFERENCE',
     {q(term + '（' + category_label + '）')}, 'Amo 语料整理（社区用法汇编）',
     'zh-Hans', 'COMMUNITY', {q(source_ref)}, {q(verification)},
     {q(VISIBILITY)}, {q(PARTITION)}, 'APPEND_ONLY',
     {q(metadata)}::jsonb, {q(idem_key)}, 'REAL_WORLD_SOURCE', 'CURRENT')
ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_documents
    (id, source_id, domain, title, file_name, media_type, file_extension,
     content_sha256, original_bytes, original_size_bytes, extracted_characters,
     parser_name, parser_version, language_code, visibility, partition,
     source_ref)
VALUES
    ({q(document_id)}::uuid, {q(source_id)}::uuid, {q(DOMAIN)},
     {q(term + '（' + category_label + '）')}, {q(file_name)}, 'text/plain', '.txt',
     {q(sha)}, {q(body)}::bytea, {len(body_bytes)}, {len(body)},
     {q(PARSER)}, {q(PARSER_VERSION)}, 'zh-Hans', {q(VISIBILITY)},
     {q(PARTITION)}, {q(source_ref)})
ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks
    (id, document_id, source_id, domain, chunk_index, section_title,
     character_start, character_end, content, search_text, visibility,
     partition, source_ref, reality_mode, freshness, tags)
VALUES
    ({q(chunk_id)}::uuid, {q(document_id)}::uuid, {q(source_id)}::uuid,
     {q(DOMAIN)}, 0, {q(term)}, 0, {len(body)}, {q(body)}, {q(body)},
     {q(VISIBILITY)}, {q(PARTITION)}, {q(source_ref)},
     'REAL_WORLD_SOURCE', 'CURRENT', ARRAY[{tags}]::text[])
ON CONFLICT (id) DO NOTHING;
"""
        )
    return statements, counts


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", default="seed/slang/slang_corpus.json")
    parser.add_argument("--out", default=None)
    args = parser.parse_args()
    data = json.loads(Path(args.json).read_text(encoding="utf-8"))
    labels = data.get("categories", {})
    entries = data["entries"]
    for entry in entries:
        entry["_category_label"] = labels.get(entry["cat"], entry["cat"])
    statements, counts = build_inserts(entries)
    sql = "-- slang corpus ingest (idempotent)\nBEGIN;\n" + "\n".join(statements) + "COMMIT;\n"
    if args.out:
        Path(args.out).write_text(sql, encoding="utf-8")
    else:
        print(sql)
    total = sum(counts.values())
    print(
        f"-- entries: total={total} "
        + " ".join(f"{k}={v}" for k, v in sorted(counts.items())),
        flush=True,
    )


if __name__ == "__main__":
    main()