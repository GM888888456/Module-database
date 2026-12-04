from typing import Any

import httpx


class AmoDataError(RuntimeError):
    def __init__(self, status_code: int, detail: Any):
        self.status_code = status_code
        self.detail = detail
        super().__init__(f"Amo data API returned HTTP {status_code}: {detail}")


class AmoDataClient:
    """Thin async HTTP client. It never opens a database connection."""

    def __init__(
        self,
        base_url: str,
        token: str,
        *,
        timeout: float = 8.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            headers={"Authorization": f"Bearer {token}"},
            timeout=httpx.Timeout(timeout),
            transport=transport,
        )

    async def __aenter__(self) -> "AmoDataClient":
        return self

    async def __aexit__(self, exc_type, exc, traceback) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _request(self, method: str, path: str, **kwargs) -> Any:
        response = await self._client.request(method, path, **kwargs)
        if response.is_error:
            try:
                detail = response.json()
            except ValueError:
                detail = response.text[:1000]
            raise AmoDataError(response.status_code, detail)
        if response.status_code == 204 or not response.content:
            return None
        return response.json()

    async def health(self) -> dict[str, Any]:
        return await self._request("GET", "/health/ready")

    async def retrieve_context(self, **query: Any) -> dict[str, Any]:
        return await self._request("POST", "/v1/context/retrieve", json=query)

    async def retrieve_profile(
        self,
        entity_id: str,
        *,
        include_identity: bool = True,
        include_traits: bool = True,
        include_style_examples: bool = True,
        include_proposed: bool = False,
        trait_limit: int = 64,
        style_limit: int = 12,
    ) -> dict[str, Any]:
        """Retrieve the bounded identity/personality/style profile for one entity."""
        return await self._request(
            "POST",
            "/v1/profile/retrieve",
            json={
                "entity_id": entity_id,
                "include_identity": include_identity,
                "include_traits": include_traits,
                "include_style_examples": include_style_examples,
                "include_proposed": include_proposed,
                "trait_limit": trait_limit,
                "style_limit": style_limit,
            },
        )

    async def create_entity(self, **record: Any) -> dict[str, Any]:
        return await self._request("POST", "/v1/entities", json=record)

    async def create_fact(self, **record: Any) -> dict[str, Any]:
        return await self._request("POST", "/v1/facts", json=record)

    async def create_relationship(self, **record: Any) -> dict[str, Any]:
        return await self._request("POST", "/v1/relationships", json=record)

    async def create_timeline_event(self, **record: Any) -> dict[str, Any]:
        return await self._request("POST", "/v1/timeline", json=record)

    async def create_memory(self, **record: Any) -> dict[str, Any]:
        return await self._request("POST", "/v1/memories", json=record)

    async def create_personality_trait(self, **record: Any) -> dict[str, Any]:
        return await self._request("POST", "/v1/personality/traits", json=record)

    async def create_style_example(self, **record: Any) -> dict[str, Any]:
        return await self._request("POST", "/v1/personality/style-examples", json=record)

    async def verify_record(
        self, record_type: str, record_id: str, **verification: Any
    ) -> dict[str, Any]:
        return await self._request(
            "POST",
            f"/v1/records/{record_type}/{record_id}/verification",
            json=verification,
        )

    async def create_schedule(self, **schedule: Any) -> dict[str, Any]:
        return await self._request("POST", "/v1/schedules", json=schedule)

    async def update_schedule(self, schedule_id: str, **changes: Any) -> dict[str, Any]:
        return await self._request("PATCH", f"/v1/schedules/{schedule_id}", json=changes)

    async def enqueue_job(self, **job: Any) -> dict[str, Any]:
        return await self._request("POST", "/v1/jobs", json=job)

    async def claim_job(self) -> dict[str, Any] | None:
        return await self._request("POST", "/v1/jobs/claim")

    async def heartbeat_job(self, job_id: str, lease_owner: str) -> dict[str, Any]:
        return await self._request(
            "POST",
            f"/v1/jobs/{job_id}/heartbeat",
            json={"lease_owner": lease_owner},
        )

    async def complete_job(
        self, job_id: str, lease_owner: str, result_ref: str | None = None
    ) -> dict[str, Any]:
        return await self._request(
            "POST",
            f"/v1/jobs/{job_id}/complete",
            json={"lease_owner": lease_owner, "result_ref": result_ref},
        )

    async def fail_job(
        self,
        job_id: str,
        lease_owner: str,
        error_code: str,
        error_summary: str,
        *,
        permanent: bool = False,
    ) -> dict[str, Any]:
        return await self._request(
            "POST",
            f"/v1/jobs/{job_id}/fail",
            json={
                "lease_owner": lease_owner,
                "error_code": error_code,
                "error_summary": error_summary,
                "permanent": permanent,
            },
        )
