import asyncio

from amo_data.db import database
from amo_data.memory_instrumentation import (
    instrument_lifecycle_handlers,
    record_scheduler_boot,
)
from amo_data.memory_lifecycle_jobs import (
    recover_stale_lifecycle_jobs,
    run_lifecycle_worker,
    seed_lifecycle_schedules,
)
from amo_data.scheduler import run_scheduler

LIFECYCLE_WORKER_ID = "scheduler-main:lifecycle"


async def _startup_recovery() -> None:
    """Restart recovery + idempotent periodic-schedule seeding (spec §6).

    Stale RUNNING lifecycle jobs are audited here; ``claim_next_job``
    re-claims them automatically (LEASE_EXPIRED attempt), so nothing is lost
    across scheduler restarts. Seeding makes the consolidation/maintenance
    periodic tasks real: ``enqueue_due_schedules`` turns them into
    MEMORY_CONSOLIDATION / MEMORY_MAINTENANCE jobs.
    """
    async with database.connection() as conn:
        await seed_lifecycle_schedules(conn)
        await recover_stale_lifecycle_jobs(conn)


async def main() -> None:
    await database.connect()
    try:
        await _startup_recovery()
        # Agent 7：就地包装巩固/维护 handler（worker 每轮读 dict，即时生效），
        # 作业延迟与成功/失败结局进入 memory_observability。
        instrument_lifecycle_handlers()
        record_scheduler_boot()
        await asyncio.gather(
            run_scheduler(),
            run_lifecycle_worker(LIFECYCLE_WORKER_ID),
        )
    finally:
        await database.close()


if __name__ == "__main__":
    asyncio.run(main())