"""标签 hygiene 契约测试。

用户要求「哪些标签清洗一定要干净」。核心矛盾：FICTIONAL_CANON（虚构）不得携带
CONFIRMED_BY_USER/CONFIRMED_BY_ADMIN/OBSERVED（确认为真实/实地观察）。
"""

from __future__ import annotations

import os

import asyncpg
import pytest

from amo_data.label_hygiene import (
    FICTIONAL_MODES,
    REAL_CONFIRM_VERIFICATIONS,
    VOCABULARY,
    clean_record,
    validate_labels,
)

OWNER_DSN = os.getenv("AMO_DATA_TEST_OWNER_DSN")


def test_fictional_with_user_confirmation_is_flagged():
    record = {"reality_mode": "FICTIONAL_CANON", "verification": "CONFIRMED_BY_USER"}
    issues = validate_labels(record)
    assert any("contradiction" in i for i in issues)


def test_fictional_cleaned_to_unconfirmed():
    record = {"reality_mode": "FICTIONAL_CANON", "verification": "CONFIRMED_BY_USER"}
    cleaned = clean_record(record)
    assert cleaned["verification"] == "UNCONFIRMED"
    assert validate_labels(cleaned) == []


def test_user_asserted_keeps_confirmation():
    record = {"reality_mode": "USER_ASSERTED", "verification": "CONFIRMED_BY_USER"}
    assert validate_labels(record) == []
    assert clean_record(record) == record


def test_fictional_observed_also_flagged():
    record = {"reality_mode": "FICTIONAL_PROPOSAL", "verification": "OBSERVED"}
    assert any("contradiction" in i for i in validate_labels(record))


def test_vocabulary_matches_db_constraints():
    # 词表必须覆盖数据库 CHECK 约束的全部取值。
    assert VOCABULARY["reality_mode"] == {
        "REAL_WORLD_SOURCE", "FICTIONAL_CANON", "FICTIONAL_PROPOSAL",
        "USER_ASSERTED", "TOOL_OBSERVED",
    }
    assert "UNCONFIRMED" in VOCABULARY["verification"]
    assert FICTIONAL_MODES == {"FICTIONAL_CANON", "FICTIONAL_PROPOSAL"}
    assert REAL_CONFIRM_VERIFICATIONS == {"CONFIRMED_BY_USER", "CONFIRMED_BY_ADMIN", "OBSERVED"}


def test_invalid_label_values_flagged():
    record = {"reality_mode": "NOT_A_MODE", "verification": "ALSO_NOT"}
    issues = validate_labels(record)
    assert any("invalid reality_mode" in i for i in issues)
    assert any("invalid verification" in i for i in issues)


@pytest.mark.asyncio
@pytest.mark.skipif(not OWNER_DSN, reason="PostgreSQL owner DSN not configured")
async def test_clean_database_fixes_contradictory_rows_in_transaction():
    from amo_data.label_hygiene import clean_database

    conn = await asyncpg.connect(OWNER_DSN)
    transaction = conn.transaction()
    await transaction.start()
    try:
        owner_id = await conn.fetchval(
            """
            INSERT INTO entities(entity_type, canonical_name, partition, visibility,
                                 verification, source_type, mutability)
            VALUES ('PERSON',$1,'GROWTH','PRIVATE','UNCONFIRMED','INTEGRATION_TEST','APPEND_ONLY')
            RETURNING id
            """,
            f"hygiene-owner-{__import__('uuid').uuid4()}",
        )
        # 插入一条矛盾记录：FICTIONAL_CANON + CONFIRMED_BY_USER
        await conn.execute(
            """
            INSERT INTO timeline_events(
                owner_entity_id, title, narrative, domain, precision, partition,
                visibility, verification, source_type, reality_mode
            ) VALUES ($1,'矛盾测试','','life_history.test','UNKNOWN','GROWTH',
                      'PRIVATE','CONFIRMED_BY_USER','INTEGRATION_TEST','FICTIONAL_CANON')
            """,
            owner_id,
        )
        before = await conn.fetchval(
            """
            SELECT count(*) FROM timeline_events
            WHERE reality_mode = ANY($1::text[]) AND verification = ANY($2::text[])
            """,
            sorted(FICTIONAL_MODES), sorted(REAL_CONFIRM_VERIFICATIONS),
        )
        assert before >= 1

        results = await clean_database(conn)
        assert sum(results.values()) >= 1

        after = await conn.fetchval(
            """
            SELECT count(*) FROM timeline_events
            WHERE reality_mode = ANY($1::text[]) AND verification = ANY($2::text[])
            """,
            sorted(FICTIONAL_MODES), sorted(REAL_CONFIRM_VERIFICATIONS),
        )
        assert after == before - sum(
            c for t, c in results.items() if t == "timeline_events"
        ) or after < before
        # 清洗后该记录变为 UNCONFIRMED
        cleaned_row = await conn.fetchval(
            "SELECT verification FROM timeline_events WHERE owner_entity_id=$1 AND title='矛盾测试'",
            owner_id,
        )
        assert cleaned_row == "UNCONFIRMED"
    finally:
        await transaction.rollback()
        await conn.close()
