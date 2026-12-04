"""Synchronous compatibility bridge for legacy plugin knowledge_link imports.

New integrations should use AmoDataClient asynchronously. This module preserves
the old remember/search/stats shape while moving storage and retrieval to AKC HTTP.
It never imports Terminal internals or opens a database connection.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
from collections import Counter
from typing import Any

import httpx

SHIM_VERSION = 2
SHIM_SOURCE = "akc_http"

_LOG = logging.getLogger(__name__)
_LOCK = threading.RLock()
_LINKS: dict[tuple[str, int], "KnowledgeLink"] = {}
_COUNTERS: Counter[str] = Counter()


def _env(name: str, default: str = "") -> str:
    return str(os.environ.get(name, default) or "").strip()


class KnowledgeLink:
    def __init__(self, plugin=None, module: str = "terminal", logger=None):
        self.plugin = plugin
        self.module = str(module or "terminal").strip().lower() or "terminal"
        self.logger = logger or _LOG
        self.base_url = _env("AMO_DATA_API_URL")
        token_suffix = "".join(
            ch if ch.isalnum() else "_" for ch in self.module.upper()
        )
        self.token = _env("AMO_DATA_API_TOKEN_" + token_suffix) or _env("AMO_DATA_API_TOKEN")
        self.owner_entity_id = _env("AMO_DATA_OWNER_ENTITY_ID")
        self.timeout = float(_env("AMO_DATA_HTTP_TIMEOUT", "3.0"))
        self.domain = "module_" + "".join(
            ch if ch.isalnum() or ch in "_-" else "_" for ch in self.module
        )
        self._seen: dict[str, str] = {}
        self._seen_lock = threading.RLock()

    def enabled(self) -> bool:
        if _env("AMO_KNOWLEDGE_DISABLE") == "1":
            return False
        if not self.base_url or not self.token:
            return False
        try:
            if self.plugin is not None:
                configured = self.plugin.cfg_bool("enable_knowledge_module", True)
                return configured is not False
        except Exception:
            pass
        return _env("AMO_KNOWLEDGE", "1") != "0"

    def _request(self, method: str, path: str, **kwargs) -> Any:
        if not self.base_url or not self.token:
            raise RuntimeError("AKC HTTP endpoint or token is not configured")
        response = httpx.request(
            method,
            self.base_url.rstrip("/") + path,
            headers={"Authorization": f"Bearer {self.token}"},
            timeout=self.timeout,
            **kwargs,
        )
        if response.is_error:
            try:
                detail = response.json()
            except ValueError:
                detail = response.text[:500]
            raise RuntimeError(f"AKC HTTP {response.status_code}: {detail}")
        if not response.content:
            return None
        return response.json()

    def available(self) -> bool:
        if not self.enabled():
            return False
        try:
            result = self._request("GET", "/health/ready")
            return result.get("status") == "ready"
        except Exception:
            return False

    def remember(
        self,
        text: str,
        *,
        kind: str = "",
        origin_id: str = "",
        idempotency_key: str = "",
        metadata=None,
        source_type: str = "PLUGIN_EVENT",
        category: str = "",
    ) -> dict:
        with _LOCK:
            _COUNTERS["calls"] += 1
        if not self.enabled():
            with _LOCK:
                _COUNTERS["disabled"] += 1
            return {"ok": False, "status": "disabled", "reason": "AKC is not configured or disabled"}

        body = str(text or "").strip()
        if len(body) < 8:
            with _LOCK:
                _COUNTERS["skipped"] += 1
            return {"ok": False, "status": "skipped", "reason": "too_short"}
        if not self.owner_entity_id:
            with _LOCK:
                _COUNTERS["error"] += 1
            return {
                "ok": False,
                "status": "unavailable",
                "reason": "AMO_DATA_OWNER_ENTITY_ID is required for memory writes",
            }

        key = str(idempotency_key or hashlib.sha256(
            (self.module + "\\0" + body).encode("utf-8")
        ).hexdigest())
        with self._seen_lock:
            existing = self._seen.get(key)
        if existing:
            with _LOCK:
                _COUNTERS["duplicate"] += 1
            return {"ok": True, "status": "duplicate", "id": existing, "cached": True}

        source_ref = "plugin:%s:%s:%s" % (
            self.module,
            str(source_type or "PLUGIN_EVENT")[:80],
            str(origin_id or key)[:300],
        )
        emotional_context = {
            "source_type": str(source_type or "PLUGIN_EVENT"),
            "origin_id": str(origin_id or ""),
            "module": self.module,
            "category": str(category or ""),
            "metadata": metadata if isinstance(metadata, (dict, list, str, int, float, bool)) else {},
        }
        payload = {
            "owner_entity_id": self.owner_entity_id,
            "memory_type": str(kind or "module_result")[:60],
            "domain": self.domain,
            "title": str(category or kind or self.module)[:300],
            "summary": "",
            "content": body[:30000],
            "event_precision": "RANGE",
            "clarity": "UNKNOWN",
            "importance": 50,
            "emotional_context": emotional_context,
            "participants": [],
            "visibility": "PRIVATE",
            "verification": "UNCONFIRMED",
            "source_ref": source_ref[:500],
        }
        try:
            result = self._request("POST", "/v1/memories", json=payload)
        except Exception as exc:
            with _LOCK:
                _COUNTERS["error"] += 1
            self.logger.debug("[akc] memory write failed: %s", exc)
            return {"ok": False, "status": "error", "error": str(exc)}

        record_id = str(result.get("id") or "")
        with self._seen_lock:
            self._seen[key] = record_id
            if len(self._seen) > 2048:
                self._seen.pop(next(iter(self._seen)))
        with _LOCK:
            _COUNTERS["added"] += 1
        return {
            "ok": True,
            "status": "added",
            "id": record_id,
            "verification": result.get("verification", "UNCONFIRMED"),
        }

    def search(
        self,
        query: str,
        *,
        domains: list[str] | None = None,
        product_key: str | None = None,
        limit: int = 5,
        budget_chars: int = 600,
    ) -> dict:
        if not self.enabled():
            return {"ok": False, "items": [], "text": "", "reason": "disabled"}
        try:
            domain_filter = domains or list(dict.fromkeys([
                self.domain,
                "public_product_knowledge",
            ]))
            result = self._request(
                "POST",
                "/v1/context/retrieve",
                json={
                    "query": str(query or "")[:4000],
                    "domains": domain_filter,
                    "product_key": product_key,
                    "limit": max(1, min(int(limit), 50)),
                },
            )
            items = result.get("items") or []
            rendered = []
            remaining = max(0, int(budget_chars))
            for item in items:
                snippet = str(item.get("body") or "")
                if remaining <= 0:
                    break
                snippet = snippet[:remaining]
                rendered.append(snippet)
                remaining -= len(snippet)
            text = "\n".join(rendered)
            return {"ok": True, "items": items, "text": text, "chars": len(text)}
        except Exception as exc:
            self.logger.debug("[akc] retrieval failed: %s", exc)
            return {"ok": False, "items": [], "text": "", "reason": str(exc)}

    def stats(self) -> dict:
        with _LOCK:
            counters = dict(_COUNTERS)
        return {
            "ok": self.available(),
            "stats": {
                "backend": "AKC_HTTP",
                "module": self.module,
                "domain": self.domain,
                "counters": counters,
            },
        }


def get_link(plugin=None, module: str = "terminal", logger=None) -> KnowledgeLink:
    key = (str(module or "terminal").strip().lower(), id(plugin))
    with _LOCK:
        link = _LINKS.get(key)
        if link is None:
            link = KnowledgeLink(plugin, module=module, logger=logger)
            _LINKS[key] = link
        elif plugin is not None and link.plugin is None:
            link.plugin = plugin
        return link


def remember(text, *, plugin=None, module: str = "terminal", **kwargs) -> dict:
    return get_link(plugin, module).remember(text, **kwargs)


def search(query, *, plugin=None, module: str = "terminal", **kwargs) -> dict:
    return get_link(plugin, module).search(query, **kwargs)


def available(plugin=None, module: str = "terminal") -> bool:
    return get_link(plugin, module).available()


def stats(plugin=None, module: str = "terminal") -> dict:
    return get_link(plugin, module).stats()


def counters() -> dict:
    with _LOCK:
        return dict(_COUNTERS)
