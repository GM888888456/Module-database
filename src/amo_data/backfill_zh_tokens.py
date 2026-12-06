"""Idempotent Jieba backfill for ``retrieval_documents.zh_tokens``.

Migration 053 adds a Jieba-segmented mirror column + ``search_vector_zh`` so
natural multi-word Chinese queries match. This script populates ``zh_tokens`` for
existing rows (title + body segmented with Jieba). It is idempotent: only rows
where ``zh_tokens IS NULL`` are filled. Most rows are APPEND_ONLY/IMMUTABLE, so
the mutability trigger is disabled for the duration and re-enabled afterwards;
the capacity trigger stays enabled and accounts the size delta correctly.

Usage::

    AMO_DATA_MIGRATION_DATABASE_URL=postgresql://amo_data:***@host/db \
        python -m amo_data.backfill_zh_tokens [--batch 500]
"""

from __future__ import annotations

import argparse
import asyncio

import asyncpg

from amo_data.config import get_settings


_jieba = None


def _segment(title: str | None, body: str | None) -> str:
    global _jieba
    if _jieba is None:
        import jieba

        try:
            jieba.setLogLevel(60)
        except Exception:
            pass
        _jieba = jieba
    text = f"{title or ''} {body or ''}".strip()
    if not text:
        return ""
    return " ".join(_jieba.cut(text))


async def backfill_zh_tokens(conn: asyncpg.Connection, batch: int = 500) -> dict[str, int]:
    triggers = await conn.fetch(
        """
        SELECT tgname FROM pg_trigger
        WHERE tgrelid = 'retrieval_documents'::regclass AND NOT tgisinternal
          AND tgfoid = (SELECT oid FROM pg_proc WHERE proname = 'reject_foundation_mutation')
        """
    )
    for trigger in triggers:
        await conn.execute(f'ALTER TABLE retrieval_documents DISABLE TRIGGER "{trigger["tgname"]}"')
    filled = 0
    try:
        while True:
            rows = await conn.fetch(
                """
                SELECT id, title, body FROM retrieval_documents
                WHERE zh_tokens IS NULL LIMIT $1
                """,
                batch,
            )
            if not rows:
                break
            await conn.executemany(
                "UPDATE retrieval_documents SET zh_tokens = $1 WHERE id = $2",
                [(_segment(row["title"], row["body"]), row["id"]) for row in rows],
            )
            filled += len(rows)
            if len(rows) < batch:
                break
    finally:
        for trigger in triggers:
            await conn.execute(f'ALTER TABLE retrieval_documents ENABLE TRIGGER "{trigger["tgname"]}"')
    remaining = await conn.fetchval(
        "SELECT count(*) FROM retrieval_documents WHERE zh_tokens IS NULL"
    )
    return {"filled": filled, "remaining_null": int(remaining or 0)}


async def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill retrieval_documents.zh_tokens with Jieba")
    parser.add_argument("--batch", type=int, default=500)
    args = parser.parse_args()
    settings = get_settings()
    dsn = settings.migration_database_url or settings.database_url
    conn = await asyncpg.connect(dsn)
    try:
        result = await backfill_zh_tokens(conn, batch=args.batch)
    finally:
        await conn.close()
    import json

    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
