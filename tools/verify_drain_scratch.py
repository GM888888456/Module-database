# Agent3 临时库验证：ingest → drain_memory_events → memory_items/audit 落库。
import asyncio

from amo_data.db import database
from amo_data.memory_events import ingest_event
from amo_data.memory_lifecycle_jobs import drain_memory_events

OWNER = "22222222-2222-2222-2222-222222222222"


async def main() -> None:
    await database.connect()
    try:
        async with database.connection() as conn:
            await conn.execute(
                "INSERT INTO entities (id, entity_type, canonical_name, partition,"
                " verification, source_type)"
                " VALUES ($1,'PERSON','Agent3验证实体','FOUNDATION',"
                " 'CONFIRMED_BY_USER','USER_CONFIRMED_SEED')",
                OWNER,
            )
        r1 = await ingest_event(
            "ConversationTurn", "verify",
            {"text": "会议决定：采用方案B，下周一上线。"},
            owner_entity_id=OWNER, dedup_key="verify:decision",
        )
        r2 = await ingest_event(
            "ConversationTurn", "verify",
            {"text": "他可能下周回来，也许吧，我不确定。"},
            owner_entity_id=OWNER, dedup_key="verify:uncertain",
        )
        r3 = await ingest_event(
            "ConversationTurn", "verify",
            {"text": "决定采用方案C。"},
            dedup_key="verify:noowner",
        )
        print("ingested created:", r1.created, r2.created, r3.created)

        stats = await drain_memory_events(batch_size=10)
        print("drain stats:", stats)

        async with database.connection() as conn:
            rows = await conn.fetch(
                "SELECT task_state, attempts, dedup_key FROM memory_events ORDER BY created_at"
            )
            for row in rows:
                print("event:", dict(row))
            items = await conn.fetch(
                "SELECT memory_type, domain, verification, epistemic_status, sensitivity,"
                " source_type, source_ref, (content_hash IS NOT NULL) AS has_hash"
                " FROM memory_items"
            )
            for item in items:
                print("memory_item:", dict(item))
            audits = await conn.fetch(
                "SELECT action, resource_type, outcome, reason_code"
                " FROM audit_events ORDER BY occurred_at"
            )
            for audit in audits:
                print("audit:", dict(audit))
    finally:
        await database.close()


asyncio.run(main())