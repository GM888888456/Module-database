"""Generate idempotent SQL that loads the life_commonsense corpus into the
knowledge_* tables, using the platform's own ingest functions so rows match
what POST /v1/knowledge/local-documents would produce (plus the structured
reason/principle fields in knowledge_source_registry.metadata, which the API
path cannot set and which is append-only afterwards).

Run inside an amo-data API container (has amo_data.local_document_ingest+jieba):

    python /tmp/life_commonsense/generate_load_sql.py > load_life_commonsense.sql

Then apply with psql (idempotent: existing sha256 rows are skipped):

    docker exec -i amo-data-platform-postgres-1 psql -U amo_data -d amo_data \
        -v ON_ERROR_STOP=1 < load_life_commonsense.sql
"""
from __future__ import annotations

import json
from pathlib import Path

from amo_data.local_document_ingest import chunk_document, extract_document

BASE = Path(__file__).resolve().parent
DOMAIN = "life_commonsense"
VISIBILITY = "PRIVATE"
PRINCIPAL_SQL = "(SELECT id FROM principals WHERE code = 'kb_life_commonsense')"


def q(text: str) -> str:
    return "'" + str(text).replace("'", "''") + "'"


def main() -> None:
    manifest = json.loads((BASE / "manifest.json").read_text(encoding="utf-8"))
    print("BEGIN;")
    for item in manifest["items"]:
        raw = (BASE / "items" / item["file"]).read_bytes()
        extracted = extract_document(item["file"], raw)
        chunks = chunk_document(extracted)
        sha = extracted.sha256
        source_ref = f"local://sha256/{sha}"
        idempotency_key = f"local-document:{DOMAIN}:{sha}:{VISIBILITY}"
        chars = sum(len(section.text) for section in extracted.sections)
        metadata = {
            "file_name": item["file"],
            "media_type": "text/markdown",
            "parser": extracted.parser_name,
            "parser_version": extracted.parser_version,
            "local_only": True,
            "item_id": item["id"],
            "category": item["category"],
            "category_zh": item["category_zh"],
            "rule": item["rule"],
            "reason": item["reason"],
            "principle": item["principle"],
            "tags": item.get("tags", []),
        }
        print(f"""
DO $do$
DECLARE
    v_source_id uuid;
    v_doc_id uuid;
BEGIN
    IF EXISTS (SELECT 1 FROM knowledge_documents
               WHERE domain = {q(DOMAIN)} AND content_sha256 = {q(sha)}
                 AND visibility = {q(VISIBILITY)}) THEN
        RAISE NOTICE 'skip {item["id"]} (already loaded)';
        RETURN;
    END IF;
    INSERT INTO knowledge_source_registry(
        domain, source_type, title, publisher, canonical_uri, language_code,
        reliability, applicability, checksum, source_ref, verification,
        visibility, mutability, metadata, idempotency_key, created_by,
        reality_mode, freshness
    ) VALUES (
        {q(DOMAIN)}, 'REFERENCE', {q(item["title"])}, 'LOCAL_IMPORT', NULL, 'zh',
        'EDITORIAL', '{{}}'::jsonb, {q(sha)}, {q(source_ref)}, 'UNCONFIRMED',
        {q(VISIBILITY)}, 'APPEND_ONLY', {q(json.dumps(metadata, ensure_ascii=False))}::jsonb,
        {q(idempotency_key)}, {PRINCIPAL_SQL}, 'REAL_WORLD_SOURCE', 'NEEDS_REVIEW'
    ) RETURNING id INTO v_source_id;

    INSERT INTO knowledge_documents(
        source_id, domain, title, file_name, media_type, file_extension,
        content_sha256, original_bytes, original_size_bytes, extracted_characters,
        parser_name, parser_version, language_code, visibility, source_ref,
        imported_by
    ) VALUES (
        v_source_id, {q(DOMAIN)}, {q(item["title"])}, {q(item["file"])},
        'text/markdown', '.md', {q(sha)}, '\\x{raw.hex()}'::bytea, {len(raw)},
        {chars}, {q(extracted.parser_name)}, {q(extracted.parser_version)}, 'zh',
        {q(VISIBILITY)}, {q(source_ref)}, {PRINCIPAL_SQL}
    ) RETURNING id INTO v_doc_id;
""")
        tags_sql = ", ".join(q(tag) for tag in item.get("tags", []))
        for chunk in chunks:
            print(f"""    INSERT INTO knowledge_document_chunks(
        document_id, source_id, domain, chunk_index, section_title,
        character_start, character_end, content, search_text,
        visibility, source_ref, tags
    ) VALUES (
        v_doc_id, v_source_id, {q(DOMAIN)}, {chunk["chunk_index"]},
        {q(item["title"])}, {chunk["character_start"]}, {chunk["character_end"]},
        {q(chunk["content"])}, {q(chunk["search_text"])},
        {q(VISIBILITY)}, {q(source_ref)}, ARRAY[{tags_sql}]::text[]
    );
""")
        print(f"""    RAISE NOTICE 'loaded {item["id"]} -> doc % chunks %', v_doc_id, {len(chunks)};
END $do$;""")
    print("COMMIT;")


if __name__ == "__main__":
    main()
