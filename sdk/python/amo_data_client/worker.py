import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

from amo_data_client.client import AmoDataClient, AmoDataError


class PermanentTaskError(RuntimeError):
    pass


TaskHandler = Callable[[dict[str, Any]], Awaitable[str | None]]


class AmoDataWorker:
    """Background executor helper for a plugin-owned task handler registry."""

    def __init__(
        self,
        client: AmoDataClient,
        handlers: dict[str, TaskHandler],
        *,
        poll_interval: float = 1.0,
    ) -> None:
        if poll_interval <= 0:
            raise ValueError("poll_interval must be positive")
        self.client = client
        self.handlers = handlers
        self.poll_interval = poll_interval
        self._stop = asyncio.Event()

    def stop(self) -> None:
        self._stop.set()

    async def _wait_or_stop(self, delay: float) -> None:
        try:
            await asyncio.wait_for(self._stop.wait(), timeout=delay)
        except TimeoutError:
            pass

    async def _heartbeat(self, job: dict[str, Any]) -> None:
        interval = max(1.0, float(job["lease_seconds"]) / 3)
        while not self._stop.is_set():
            await asyncio.sleep(interval)
            await self.client.heartbeat_job(job["id"], job["lease_owner"])

    async def run_once(self) -> bool:
        job = await self.client.claim_job()
        if job is None:
            return False

        handler = self.handlers.get(job["job_type"])
        if handler is None:
            await self.client.fail_job(
                job["id"],
                job["lease_owner"],
                "handler_not_registered",
                f"No handler registered for {job['job_type']}",
                permanent=True,
            )
            return True

        heartbeat = asyncio.create_task(self._heartbeat(job))
        execution = asyncio.create_task(handler(job["payload"]))
        try:
            done, _ = await asyncio.wait(
                {heartbeat, execution},
                return_when=asyncio.FIRST_COMPLETED,
            )
            if heartbeat in done:
                error = heartbeat.exception()
                if error is not None:
                    execution.cancel()
                    await asyncio.gather(execution, return_exceptions=True)
                    if isinstance(error, AmoDataError) and error.status_code == 409:
                        return True
                    raise error

            try:
                result_ref = await execution
            except PermanentTaskError as error:
                await self.client.fail_job(
                    job["id"], job["lease_owner"], type(error).__name__, str(error),
                    permanent=True,
                )
            except Exception as error:
                await self.client.fail_job(
                    job["id"], job["lease_owner"], type(error).__name__, str(error),
                )
            else:
                await self.client.complete_job(job["id"], job["lease_owner"], result_ref)
            return True
        finally:
            if not heartbeat.done():
                heartbeat.cancel()
            await asyncio.gather(heartbeat, return_exceptions=True)

    async def run_forever(self) -> None:
        while not self._stop.is_set():
            claimed = await self.run_once()
            if not claimed:
                await self._wait_or_stop(self.poll_interval)
