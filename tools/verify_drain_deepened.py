# Agent3 深化捕获临时库验证：057 CHECK 扩展 + 四类新事件 ingest→drain→memory_items。
import asyncio

from amo_data.db import database
from amo_data.memory_events import ingest_event
from amo_data.memory_lifecycle_jobs import drain_memory_events

OWNER = "22222222-2222-2222-2222-222222222222"

EVENTS = (
    ("InterestExpressed", "我最近迷上了手冲咖啡", "v2:int"),
    ("PromiseMade", "我答应你每周都去", "v2:pro"),
    ("ScheduleMentioned", "周末待会儿一起去", "v2:sch"),
    ("EmotionTriggered", "今天好难过", "v2:emo"),
)


async def main() -> None:
    await database.connect()
    try:
        async with database.connection() as conn:
            await conn.execute(
                "INSERT INTO entities (id, entity_type, canonical_name, partition,"
                " verification, source_type)"
                " VALUES ($1,'PERSON','Agent3深化验证','FOUNDATION',"
                " 'CONFIRMED_BY_USER','USER_CONFIRMED_SEED')",
                OWNER,
            )
        for event_type, text, key in EVENTS:
            result = await ingest_event(
                event_type, "verify", {"text": text, "category": event_type},
                owner_entity_id=OWNER, dedup_key=key,
            )
            print("ingest", event_type, "created:", result.created)

        stats = await drain_memory_events(batch_size=10)
        print("drain stats:", stats)

        async with database.connection() as conn:
            rows = await conn.fetch(
                "SELECT memory_type, source_ref, verification, epistemic_status"
                " FROM memory_items ORDER BY memory_type"
            )
            for row in rows:
                print("memory_item:", dict(row))
            events = await conn.fetch(
                "SELECT event_type, task_state FROM memory_events ORDER BY created_at"
            )
            for event in events:
                print("event:", dict(event))
    finally:
        await database.close()


asyncio.run(main())