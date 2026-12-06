"""Chinese full-text search (Jieba) contract.

Migration 053 adds ``zh_tokens`` + ``search_vector_zh`` so multi-word Chinese
queries match (the default ``simple`` tokenizer keeps a contiguous CJK run as one
token). These tests cover the query-segmentation helper and the generated-column
invariant.
"""

from __future__ import annotations

import os
from uuid import uuid4

import asyncpg
import pytest

from amo_data.routes import _zh_tokens

OWNER_DSN = os.getenv("AMO_DATA_TEST_OWNER_DSN")


def test_zh_tokens_segments_chinese_and_filters_punctuation():
    tokens = _zh_tokens("她在梅子小学上学，家乡是贾村。")
    assert "梅子" in tokens and "小学" in tokens and "家乡" in tokens
    # punctuation-only and whitespace tokens are dropped
    assert "，" not in tokens and "。" not in tokens
    # space-joined (ready for plainto / | -join)
    assert " " in tokens


def test_zh_tokens_empty_and_punctuation_only():
    assert _zh_tokens("") == ""
    assert _zh_tokens("。。。 ，，") == ""


def test_zh_tokens_or_join_form():
    segmented = _zh_tokens("梅子小学 上学")
    or_query = segmented.replace(" ", " | ")
    assert "|" in or_query
    assert "梅子" in or_query and "小学" in or_query


@pytest.mark.asyncio
@pytest.mark.skipif(not OWNER_DSN, reason="PostgreSQL owner DSN not configured")
async def test_search_vector_zh_is_generated_from_zh_tokens_and_matches():
    conn = await asyncpg.connect(OWNER_DSN)
    transaction = conn.transaction()
    await transaction.start()
    try:
        source_id = uuid4()
        await conn.execute(
            """
            INSERT INTO retrieval_documents(
                source_type, source_id, domain, title, body, zh_tokens,
                partition, visibility, verification, mutability, reality_mode
            ) VALUES ('TEST_ZH',$1,'life_history.test','梅子小学','她就读梅子小学',
                      '梅子 小学 就读','GROWTH','PRIVATE','UNCONFIRMED','MUTABLE','FICTIONAL_CANON')
            """,
            source_id,
        )
        # search_vector_zh is GENERATED from zh_tokens; a segmented multi-word
        # OR query must match even though the raw contiguous body would not.
        matched = await conn.fetchval(
            """
            SELECT count(*) FROM retrieval_documents
            WHERE source_type='TEST_ZH' AND source_id=$1
              AND search_vector_zh @@ to_tsquery('simple', $2)
            """,
            source_id, "梅子 | 小学",
        )
        assert matched == 1
        # raw contiguous body does NOT segment, so the plain search_vector misses
        # the two-token OR — this is exactly why zh_tokens exists.
        raw = await conn.fetchval(
            """
            SELECT count(*) FROM retrieval_documents
            WHERE source_type='TEST_ZH' AND source_id=$1
              AND search_vector @@ to_tsquery('simple', $2)
            """,
            source_id, "梅子 | 小学",
        )
        assert raw == 0
    finally:
        await transaction.rollback()
        await conn.close()
