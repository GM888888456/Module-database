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

    async def retrieve_memory(
        self,
        query: str,
        owner_entity_id: str,
        *,
        scope_type: str = "PRIVATE",
        limit: int = 20,
    ) -> dict[str, Any]:
        """Scoped autonomous recall with mandatory owner/group entity anchoring."""
        return await self._request(
            "POST",
            "/v1/memory/retrieve",
            json={
                "query": query,
                "owner_entity_id": owner_entity_id,
                "scope_type": scope_type,
                "limit": limit,
            },
        )

    async def persona_traits(
        self, subject_id: str, *, key_prefix: str = "", domain: str = ""
    ) -> list[dict[str, Any]]:
        """GET /v1/persona/traits → latest-version trait rows for ``subject_id``.

        Each row is a TraitRecord dict (``key``/``value``/``contexts``/…). The
        liberal-arts profile is ``key=knowledge_<subject>`` with ``value``
        carrying level/her_view/associations/feeling (Japanese adds
        ability/phrases). Envelope is unwrapped: callers get the bare row list
        that plugin-side consumers (e.g. amo_core/liberal_arts.py) normalize.
        Optional filters: ``key_prefix`` (e.g. ``knowledge_``), ``domain``.
        """
        params: dict[str, Any] = {"subject_id": subject_id}
        if key_prefix:
            params["key_prefix"] = key_prefix
        if domain:
            params["domain"] = domain
        body = await self._request("GET", "/v1/persona/traits", params=params)
        return list((body or {}).get("traits") or [])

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

    async def promote_memory_to_foundation(self, memory_id: str, **promotion: Any) -> dict[str, Any]:
        return await self._request(
            "POST", f"/v1/memories/{memory_id}/promote-to-foundation", json=promotion
        )

    async def revise_memory(self, memory_id: str, **revision: Any) -> dict[str, Any]:
        """Append a corrected memory version; require source_ref and idempotency_key."""
        return await self._request(
            "POST", f"/v1/memories/{memory_id}/revisions", json=revision
        )

    async def resolve_entity(self, canonical_name: str) -> dict[str, Any]:
        return await self._request(
            "GET", "/v1/entities/resolve", params={"canonical_name": canonical_name}
        )

    async def get_life_history_coverage(self, owner_entity_id: str) -> dict[str, Any]:
        return await self._request(
            "GET", f"/v1/life-history/coverage/{owner_entity_id}"
        )

    async def get_period_coverage(self, owner_entity_id: str) -> dict[str, Any]:
        return await self._request(
            "GET", f"/v1/life-history/period-coverage/{owner_entity_id}"
        )

    async def update_period_coverage(self, **coverage: Any) -> dict[str, Any]:
        return await self._request(
            "PUT", "/v1/life-history/period-coverage", json=coverage
        )

    async def verify_record(
        self, record_type: str, record_id: str, **verification: Any
    ) -> dict[str, Any]:
        return await self._request(
            "POST",
            f"/v1/records/{record_type}/{record_id}/verification",
            json=verification,
        )

    async def list_knowledge_acquisition_routes(self, domain: str) -> dict[str, Any]:
        return await self._request(
            "GET", "/v1/knowledge/acquisition-routes", params={"domain": domain}
        )

    async def register_knowledge_source(self, **source: Any) -> dict[str, Any]:
        return await self._request("POST", "/v1/knowledge/sources", json=source)

    async def save_knowledge_interpretation(self, **interpretation: Any) -> dict[str, Any]:
        return await self._request(
            "POST", "/v1/knowledge/interpretations", json=interpretation
        )

    async def save_knowledge_learning_log(self, **learning_log: Any) -> dict[str, Any]:
        return await self._request(
            "POST", "/v1/knowledge/learning-logs", json=learning_log
        )

    async def create_world_profile(self, **profile: Any) -> dict[str, Any]:
        return await self._request("POST", "/v1/world/profiles", json=profile)

    async def create_knowledge_concept(self, **concept: Any) -> dict[str, Any]:
        return await self._request("POST", "/v1/knowledge/concepts", json=concept)

    async def create_knowledge_claim(self, **claim: Any) -> dict[str, Any]:
        return await self._request("POST", "/v1/knowledge/claims", json=claim)

    async def search_knowledge(self, query: str, domain: str, *, limit: int = 12) -> dict[str, Any]:
        return await self._request(
            "GET", "/v1/knowledge/search",
            params={"q": query, "domain": domain, "limit": limit},
        )

    async def import_local_document(
        self,
        *,
        domain: str,
        title: str,
        file_name: str,
        content: bytes,
        content_type: str = "application/octet-stream",
        visibility: str = "PRIVATE",
        language_code: str | None = None,
        jurisdiction: str | None = None,
        edition: str | None = None,
    ) -> dict[str, Any]:
        """Upload bytes to the self-hosted corpus; parsing/indexing are local and model-free."""
        params: dict[str, Any] = {
            "domain": domain,
            "title": title,
            "file_name": file_name,
            "visibility": visibility,
        }
        for key, value in (
            ("language_code", language_code),
            ("jurisdiction", jurisdiction),
            ("edition", edition),
        ):
            if value is not None:
                params[key] = value
        return await self._request(
            "POST",
            "/v1/knowledge/local-documents",
            params=params,
            content=content,
            headers={"Content-Type": content_type},
        )

    async def search_local_documents(
        self, query: str, domain: str, *, limit: int = 8
    ) -> dict[str, Any]:
        """Search the local PostgreSQL FTS/Jieba/trigram corpus; zero LLM or remote calls."""
        return await self._request(
            "GET",
            "/v1/knowledge/local-search",
            params={"q": query, "domain": domain, "limit": limit},
        )

    async def download_local_document(self, document_id: str) -> bytes:
        """Download the exact original bytes from the self-hosted local corpus."""
        response = await self._client.get(
            f"/v1/knowledge/local-documents/{document_id}/download"
        )
        if response.is_error:
            try:
                detail = response.json()
            except ValueError:
                detail = response.text[:1000]
            raise AmoDataError(response.status_code, detail)
        return response.content

    async def get_local_document_chunks(
        self, document_id: str, *, offset: int = 0, limit: int = 50
    ) -> dict[str, Any]:
        return await self._request(
            "GET",
            f"/v1/knowledge/local-documents/{document_id}/chunks",
            params={"offset": offset, "limit": limit},
        )

    async def create_local_knowledge_term(self, **term: Any) -> dict[str, Any]:
        """Add a permission-scoped, source-backed local synonym."""
        return await self._request("POST", "/v1/knowledge/local-terms", json=term)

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
