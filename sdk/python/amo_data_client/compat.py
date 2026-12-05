from __future__ import annotations

import hashlib
import logging
import os
import re
import threading
from collections import OrderedDict
from typing import Any

import httpx

SHIM_VERSION = 2
_LOG = logging.getLogger("amo_data_client.compat")
_LOCK = threading.RLock()
_SEEN_LIMIT = 512
_STATE = {
    "seen": OrderedDict(),
    "counters": {
        "calls": 0, "added": 0, "duplicate": 0, "skipped": 0,
        "denied": 0, "error": 0, "disabled": 0,
    },
}
_DOMAIN_BY_MODULE = {"knowledge": "knowledge.general"}
_TRACK_BY_MODULE = {
    "knowledge": "INTERESTS_SKILLS",
    "terminal": "DAILY_LIFE",
    "relationship": "RELATIONSHIPS",
    "finance": "WORK_INDEPENDENCE",
    "medical": "HEALTH_DEVELOPMENT",
    "market": "WORK_INDEPENDENCE",
}
_CATEGORY_BY_MODULE = {
    "knowledge": "OTHER",
    "terminal": "DAILY_LIFE",
    "relationship": "RELATIONSHIP",
    "finance": "WORK",
    "medical": "HEALTH",
    "market": "WORK",
}


def _config(plugin=None):
    base_url = str(os.environ.get("AMO_DATA_API_URL") or "").strip()
    token = str(os.environ.get("AMO_DATA_API_TOKEN") or "").strip()
    owner_id = str(os.environ.get("AMO_DATA_OWNER_ENTITY_ID") or "").strip()
    enabled = str(os.environ.get("AMO_KNOWLEDGE_DISABLE") or "") != "1"
    if enabled and str(os.environ.get("AMO_KNOWLEDGE_MODULES") or "") == "1":
        pass
    elif enabled and str(os.environ.get("AMO_KNOWLEDGE") or "") == "1":
        pass
    else:
        try:
            enabled = enabled and bool(plugin.cfg_bool("enable_knowledge_module", False))
        except Exception:
            enabled = False
    return base_url, token, owner_id, enabled


class KnowledgeLink:
    """Synchronous compatibility facade over the shared PostgreSQL HTTP API.

    Each module writes and searches only its own dot-delimited domain. The
    facade never creates a local database and fails closed when configuration,
    credentials, or the API are unavailable.
    """

    def __init__(self, plugin=None, module: str = "terminal", logger=None, *, transport=None):
        self.plugin = plugin
        self.module = re.sub(r"[^a-z0-9_-]", "", str(module or "terminal").strip().lower()) or "terminal"
        self.logger = logger or _LOG
        self.base_url, self.token, self.owner_id, self._enabled = _config(plugin)
        self.domain = _DOMAIN_BY_MODULE.get(self.module, "module." + self.module)
        self._client = None
        if self.base_url and self.token and self.owner_id:
            self._client = httpx.Client(
                base_url=self.base_url.rstrip("/"),
                headers={"Authorization": "Bearer " + self.token},
                timeout=httpx.Timeout(8.0),
                transport=transport,
            )

    def close(self):
        if self._client is not None:
            self._client.close()
            self._client = None

    def enabled(self) -> bool:
        return bool(self._enabled)

    def available(self) -> bool:
        return bool(self.enabled() and self._client is not None and self.owner_id)

    def _request(self, method: str, path: str, **kwargs) -> Any:
        if self._client is None:
            raise RuntimeError("amo_data_api_not_configured")
        response = self._client.request(method, path, **kwargs)
        if response.is_error:
            try:
                detail = response.json()
            except ValueError:
                detail = response.text[:1000]
            error = RuntimeError("HTTP %s: %s" % (response.status_code, detail))
            error.status_code = response.status_code
            raise error
        if response.status_code == 204 or not response.content:
            return None
        return response.json()

    def remember(
        self,
        text: str,
        *,
        kind: str = "",
        origin_id: str = "",
        idempotency_key: str = "",
        metadata=None,
        source_type: str = "tool",
        category: str = "",
    ) -> dict:
        with _LOCK:
            _STATE["counters"]["calls"] += 1
        if not self.enabled():
            with _LOCK:
                _STATE["counters"]["disabled"] += 1
            return {"ok": False, "status": "disabled", "reason": "module_knowledge_write_disabled"}
        body = str(text or "").strip()
        if len(body) < 8:
            with _LOCK:
                _STATE["counters"]["skipped"] += 1
            return {"ok": False, "status": "skipped", "reason": "too_short"}
        if not self.available():
            with _LOCK:
                _STATE["counters"]["error"] += 1
            return {"ok": False, "status": "unavailable", "reason": "amo_data_api_not_configured"}

        digest = hashlib.sha256((self.module + "\0" + body).encode("utf-8")).hexdigest()
        key = str(idempotency_key or ("module:" + self.module + ":" + digest))[:200]
        cache_key = (self.module, key)
        with _LOCK:
            cached = _STATE["seen"].get(cache_key)
            if cached:
                _STATE["counters"]["duplicate"] += 1
                return {"ok": True, "status": "duplicate", "id": cached, "cached": True}

        category_value = str(category or _CATEGORY_BY_MODULE.get(self.module, "OTHER")).upper()
        allowed_categories = {
            "IDENTITY", "EDUCATION_TRANSITION", "ACADEMIC_EXPERIENCE", "FRIENDSHIP",
            "FAMILY", "INTEREST", "SKILL", "WORK", "RELATIONSHIP", "HEALTH",
            "MILESTONE", "DAILY_LIFE", "OTHER",
        }
        if category_value not in allowed_categories:
            category_value = _CATEGORY_BY_MODULE.get(self.module, "OTHER")
        memory_type = re.sub(r"[^A-Z0-9_]", "_", str(kind or "MODULE_RESULT").upper())[:60] or "MODULE_RESULT"
        source_ref = "module:%s:%s" % (
            self.module,
            str(origin_id or key)[:400],
        )
        extra = metadata if isinstance(metadata, dict) else ({"metadata": metadata} if metadata else {})
        payload = {
            "owner_entity_id": self.owner_id,
            "memory_type": memory_type,
            "domain": self.domain,
            "title": str(extra.get("title") or body[:300])[:300],
            "summary": str(extra.get("summary") or body[:500])[:2000],
            "content": body[:30000],
            "event_precision": "UNKNOWN",
            "clarity": "PARTIAL",
            "importance": 50,
            "emotional_context": {"module": self.module, "source_type": source_type, **extra},
            "participants": [],
            "visibility": "PRIVATE",
            "verification": "UNCONFIRMED",
            "confidence": 0.65,
            "source_ref": source_ref,
            "idempotency_key": key,
            "life_stage": "UNKNOWN",
            "life_track": _TRACK_BY_MODULE.get(self.module, "MAJOR_TURNING_POINTS"),
            "event_category": category_value,
        }
        try:
            result = self._request("POST", "/v1/memories", json=payload)
            record_id = str((result or {}).get("id") or "")
            if not record_id:
                raise RuntimeError("memory_api_response_missing_id")
            with _LOCK:
                _STATE["seen"][cache_key] = record_id
                _STATE["seen"].move_to_end(cache_key)
                while len(_STATE["seen"]) > _SEEN_LIMIT:
                    _STATE["seen"].popitem(last=False)
                _STATE["counters"]["added"] += 1
            return {"ok": True, "status": "added", "id": record_id, "reason": ""}
        except Exception as exc:
            status = getattr(exc, "status_code", None)
            counter = "denied" if status == 403 else "error"
            with _LOCK:
                _STATE["counters"][counter] += 1
            try:
                self.logger.debug("[amo-data] module memory write failed: %s", exc)
            except Exception:
                pass
            return {"ok": False, "status": "denied" if status == 403 else "error",
                    "reason": str(exc)}

    def search(self, query: str, *, limit: int = 5, budget_chars: int = 600) -> dict:
        if not self.available():
            return {"ok": False, "items": [], "text": "", "reason": "unavailable"}
        text = str(query or "").strip()
        if not text:
            return {"ok": True, "items": [], "text": "", "chars": 0}
        try:
            payload = {
                "query": text,
                "domains": [self.domain],
                "entity_ids": [self.owner_id],
                "scope_type": "PRIVATE",
                "visibility": ["PRIVATE"],
                "limit": max(1, min(50, int(limit))),
            }
            response = self._request("POST", "/v1/context/retrieve", json=payload) or {}
            items = response.get("items") or []
            pieces = []
            used = 0
            for item in items:
                title = str(item.get("title") or "").strip()
                body = str(item.get("body") or "").strip()
                verification = str(item.get("verification") or "UNCONFIRMED")
                status_label = {
                    "CONFIRMED_BY_USER": "[已确认]",
                    "CONFIRMED_BY_ADMIN": "[管理员确认]",
                    "OBSERVED": "[来源观察]",
                    "UNCONFIRMED": "[待核验]",
                    "INFERRED": "[推断]",
                    "PROPOSED": "[提议]",
                }.get(verification, "[待核验]")
                source_ref = str(item.get("source_ref") or "").strip()
                line_body = body if title and body.startswith(title) else (title + ": " + body).strip(": ")
                line = (status_label + " " + line_body).strip(": ")
                if source_ref:
                    line += "（来源：" + source_ref[:80] + "）"
                if not line:
                    continue
                remaining = max(0, int(budget_chars) - used)
                if remaining <= 0:
                    break
                line = line[:remaining]
                pieces.append(line)
                used += len(line)
            return {"ok": True, "items": items, "text": "\n".join(pieces), "chars": used}
        except Exception as exc:
            try:
                self.logger.debug("[amo-data] module memory search failed: %s", exc)
            except Exception:
                pass
            return {"ok": False, "items": [], "text": "", "reason": str(exc)}

    def stats(self) -> dict:
        with _LOCK:
            counters_snapshot = dict(_STATE["counters"])
        return {
            "ok": True,
            "stats": {
                "module": self.module,
                "domain": self.domain,
                "api_configured": self._client is not None,
                "enabled": self.enabled(),
                "counters": counters_snapshot,
            },
        }


_LINKS = {}


def _reset_for_tests():
    with _LOCK:
        for link in _LINKS.values():
            try:
                link.close()
            except Exception:
                pass
        _LINKS.clear()
        _STATE["seen"].clear()
        for key in _STATE["counters"]:
            _STATE["counters"][key] = 0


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
        return dict(_STATE["counters"])


__all__ = [
    "SHIM_VERSION", "KnowledgeLink", "available", "counters",
    "get_link", "remember", "search", "stats", "_reset_for_tests",
]
