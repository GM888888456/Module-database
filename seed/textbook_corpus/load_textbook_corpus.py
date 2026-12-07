# -*- coding: utf-8 -*-
"""把课本知识语料灌入 knowledge_* 表（domain=textbook，GROWTH 分区）。

幂等：按 (domain, content_sha256, visibility) 跳过已存在文档；按 concept_key / claim_text 去重。
运行环境：amo-data-platform-api 容器（含 jieba + asyncpg + amo_data）。
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import sys
from typing import Any

sys.path.insert(0, "/app")  # container site-packages path fallback
from textbook_corpus import DOCS, DOMAIN, VISIBILITY, PARTITION  # noqa: E402

try:
    from amo_data.local_document_ingest import tokenize_local_text
except Exception:  # noqa: BLE001
    def tokenize_local_text(text: str) -> list[str]:
        import re
        try:
            import jieba
            raw = jieba.cut_for_search(text, HMM=False)
        except Exception:  # noqa: BLE001
            raw = [text]
        tokens: list[str] = []
        seen: set[str] = set()
        for t in raw:
            t = re.sub(r"[^0-9A-Za-z_\u4e00-\u9fff]+", "", t).strip()
            if t and t not in seen:
                seen.add(t)
                tokens.append(t)
        return tokens or [text]


SOURCE_REF_BASE = "textbook://self-generated"


def slug_key(stage: str, subject: str, key: str) -> str:
    stage_map = {"小学": "primary", "初中": "middle", "高中": "high", "大学": "univ", "留学衔接": "study_abroad"}
    return f"{stage_map.get(stage, stage)}.{key}"


def build_full_text(doc: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
    """拼接 topics 为全文，并计算每个 chunk 的字符偏移。"""
    parts: list[str] = []
    chunks: list[dict[str, Any]] = []
    offset = 0
    for idx, (section, content) in enumerate(doc["topics"]):
        start = offset
        parts.append(content)
        chunks.append({
            "chunk_index": idx,
            "section_title": f"{doc['subject']}·{section}",
            "character_start": start,
            "character_end": start + len(content),
            "content": content,
        })
        offset += len(content) + 1
    full = "\n".join(parts)
    return full, chunks


async def run(dsn: str) -> dict[str, Any]:
    import asyncpg

    conn = await asyncpg.connect(dsn)
    summary: dict[str, Any] = {
        "documents": 0, "chunks": 0, "concepts": 0, "claims": 0,
        "sources": 0, "skipped_existing": 0, "errors": [],
    }
    try:
        for doc in DOCS:
            stage, subject = doc["stage"], doc["subject"]
            full_text, chunks = build_full_text(doc)
            raw = full_text.encode("utf-8")
            sha = hashlib.sha256(raw).hexdigest()
            source_ref = f"{SOURCE_REF_BASE}/{stage}/{subject}"
            file_name = f"{stage}_{subject}_textbook.md"
            category = f"{stage}/{subject}"
            tags = [f"学段:{stage}", f"学科:{subject}", f"category:{category}", "route:cs+study_abroad"]

            async with conn.transaction():
                existing = await conn.fetchval(
                    "SELECT id FROM knowledge_documents WHERE domain=$1 AND content_sha256=$2 AND visibility=$3",
                    DOMAIN, sha, VISIBILITY,
                )
                if existing:
                    summary["skipped_existing"] += 1
                    continue

                # source registry
                source = await conn.fetchrow(
                    """
                    INSERT INTO knowledge_source_registry(
                        domain, source_type, title, publisher, canonical_uri,
                        language_code, jurisdiction, reliability, applicability,
                        checksum, source_ref, verification, visibility, metadata,
                        idempotency_key, reality_mode, freshness
                    ) VALUES (
                        $1,'TEXTBOOK',$2,$3,NULL,$4,$5,'EDITORIAL',$6::jsonb,
                        $7,$8,'UNCONFIRMED',$9,$10::jsonb,$11,'USER_ASSERTED','NEEDS_REVIEW'
                    )
                    RETURNING id
                    """,
                    DOMAIN, doc["doc_title"], "自建课本知识语料",
                    "en" if subject == "英语" else "zh",
                    "CN" if stage != "留学衔接" else "CN;JP",
                    json.dumps({"stage": stage, "subject": subject, "category": category,
                                "route": "计算机+留学(御茶水)"}, ensure_ascii=False),
                    sha, source_ref, VISIBILITY,
                    json.dumps({"file_name": file_name, "parser": "self_generated_textbook",
                                "parser_version": "1", "category": category, "local_only": True},
                               ensure_ascii=False),
                    f"textbook:{stage}:{subject}",
                )
                summary["sources"] += 1

                # document
                document = await conn.fetchrow(
                    """
                    INSERT INTO knowledge_documents(
                        source_id, domain, title, file_name, media_type, file_extension,
                        content_sha256, original_bytes, original_size_bytes,
                        extracted_characters, parser_name, parser_version,
                        language_code, jurisdiction, edition, visibility,
                        partition, source_ref
                    ) VALUES (
                        $1,$2,$3,$4,'text/markdown','.md',$5,$6,$7,$8,
                        'self_generated_textbook','1',$9,$10,'2026',$11,$12,$13
                    )
                    RETURNING id
                    """,
                    source["id"], DOMAIN, doc["doc_title"], file_name,
                    sha, raw, len(raw), len(full_text),
                    "en" if subject == "英语" else "zh",
                    "CN" if stage != "留学衔接" else "CN;JP",
                    VISIBILITY, PARTITION, source_ref,
                )
                summary["documents"] += 1

                # chunks
                for ch in chunks:
                    search_text = " ".join(tokenize_local_text(ch["content"])) or ch["content"]
                    await conn.execute(
                        """
                        INSERT INTO knowledge_document_chunks(
                            document_id, source_id, domain, chunk_index, section_title,
                            character_start, character_end, content, search_text,
                            visibility, partition, source_ref, tags
                        ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13::text[])
                        """,
                        document["id"], source["id"], DOMAIN, ch["chunk_index"],
                        ch["section_title"], ch["character_start"], ch["character_end"],
                        ch["content"], search_text, VISIBILITY, PARTITION, source_ref, tags,
                    )
                    summary["chunks"] += 1

                # concepts
                for concept in doc.get("concepts", []):
                    key = slug_key(stage, subject, concept[0])
                    exists = await conn.fetchval(
                        "SELECT id FROM knowledge_concepts WHERE domain=$1 AND concept_key=$2",
                        DOMAIN, key,
                    )
                    if exists:
                        continue
                    await conn.execute(
                        """
                        INSERT INTO knowledge_concepts(
                            domain, subject, concept_key, title, definition,
                            education_level, visibility, partition, source_ref
                        ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9)
                        """,
                        DOMAIN, subject, key, concept[1], concept[2],
                        stage, VISIBILITY, PARTITION, source_ref,
                    )
                    summary["concepts"] += 1

                # claims
                for claim in doc.get("claims", []):
                    exists = await conn.fetchval(
                        "SELECT id FROM knowledge_claims WHERE domain=$1 AND claim_text=$2",
                        DOMAIN, claim[1],
                    )
                    if exists:
                        continue
                    await conn.execute(
                        """
                        INSERT INTO knowledge_claims(
                            domain, claim_kind, claim_text, confidence,
                            visibility, partition, source_ref
                        ) VALUES ($1,$2,$3,$4::numeric,$5,$6,$7)
                        """,
                        DOMAIN, claim[0], claim[1], claim[2],
                        VISIBILITY, PARTITION, source_ref,
                    )
                    summary["claims"] += 1
    finally:
        await conn.close()
    return summary


if __name__ == "__main__":
    import os
    dsn = os.environ.get("AMO_DATA_DATABASE_URL") or sys.argv[1]
    result = asyncio.run(run(dsn))
    print(json.dumps(result, ensure_ascii=False, indent=1))