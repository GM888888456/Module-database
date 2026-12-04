import asyncio

from amo_data.db import database
from amo_data.scheduler import run_scheduler


async def main() -> None:
    await database.connect()
    try:
        await run_scheduler()
    finally:
        await database.close()


if __name__ == "__main__":
    asyncio.run(main())
