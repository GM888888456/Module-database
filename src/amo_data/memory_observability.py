"""Amo 主动记忆系统可观测性组件（memory_observability）。

规格映射（ACTIVE_MEMORY_ARCHITECTURE.md）：

- §3 ``memory_observability``：延迟、召回率、写入率、失败率和审计；
- §6 自主运行保障：队列深度、死信数、任务状态、预算、速率限制、熔断、
  worker 心跳与审计持久化。

设计要点：

- 指标在进程内内存聚合，``threading.RLock`` 保护；延迟指标用有界滑动窗口
  （默认 2048 样本）计算 P50/P95/P99，防止内存无限增长；指标名基数上限
  1024，超限丢弃并计入 ``dropped_metrics``（观测系统自身不得成为故障源）。
- ``snapshot()`` 返回 JSON 可序列化快照（计数器/延迟分位/仪表/控制状态），
  可直接写入 ``audit_events`` 或导出给 Prometheus 类系统。
- ``health()`` 聚合失败率、死信数、索引新鲜度、熔断/预算/限流状态与 worker
  心跳，输出 ``ok / degraded / unhealthy`` 判定，供调度器与部署探针使用。
- 持久化是可选且 fail-safe 的：``persist_snapshot_to_audit(conn)`` 把快照写入
  追加型 ``audit_events``（运行角色只有 INSERT、无 UPDATE，审计链不可篡改，
  见 ``grant_runtime.grant_statements``）；``register_persister`` 可挂接后台
  flush 任务（如 async_jobs 周期作业）。持久化异常只计入 ``persister_errors``，
  不向主路径抛出。
- 内置预算（``BudgetTracker``）、速率限制（``TokenBucketLimiter``）、熔断
  （``CircuitBreaker``）最小实现；``bind_control`` 绑定后自动进入
  snapshot/health，对应 §6“预算、速率限制和熔断”。

典型用法::

    from amo_data.memory_observability import observability

    with observability.observe("memory.write"):
        ...                      # 自动记录延迟(ms)与成功/失败结局
    observability.record_queue_depth(17)
    observability.record_index_freshness(45.0)
    observability.record_dead_letter()
    status = observability.health()
"""

from __future__ import annotations

import inspect
import json
import threading
import time
from collections import deque
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Callable, Iterator

__all__ = [
    "BudgetTracker",
    "CircuitBreaker",
    "MemoryObservability",
    "TokenBucketLimiter",
    "observability",
    "record_metric",
    "snapshot",
    "health",
    "heartbeat",
    "register_persister",
    "record_write_latency",
    "record_recall_latency",
    "record_index_freshness",
    "record_queue_depth",
    "record_dead_letter",
    "record_access_decision",
]

OUTCOME_SUCCESS = "success"
OUTCOME_FAILURE = "failure"

_KIND_LATENCY = "latency"
_KIND_GAUGE = "gauge"
_KIND_COUNTER = "counter"

DEFAULT_LATENCY_WINDOW = 2048
DEFAULT_OUTCOME_WINDOW = 1000
MAX_METRIC_NAMES = 1024

# health() 判定阈值（构造时可覆盖）。
DEFAULT_MAX_FAILURE_RATE = 0.05
DEFAULT_DEAD_LETTER_WARN_COUNT = 1
DEFAULT_DEAD_LETTER_ERROR_COUNT = 10
# §7 验证指标：索引新鲜度 P95 <= 2 分钟。
DEFAULT_MAX_INDEX_FRESHNESS_SECONDS = 120.0
DEFAULT_MAX_HEARTBEAT_AGE_SECONDS = 30.0


def _percentile(sorted_values: list[float], quantile: float) -> float | None:
    """Nearest-rank percentile over an already-sorted sample list."""
    if not sorted_values:
        return None
    if len(sorted_values) == 1:
        return sorted_values[0]
    rank = int(round(quantile * (len(sorted_values) - 1)))
    rank = max(0, min(len(sorted_values) - 1, rank))
    return sorted_values[rank]


class _LatencyStat:
    __slots__ = ("count", "total_ms", "max_ms", "samples", "labels")

    def __init__(self, window: int) -> None:
        self.count = 0
        self.total_ms = 0.0
        self.max_ms = 0.0
        self.samples: deque[float] = deque(maxlen=max(1, window))
        self.labels: dict[str, Any] | None = None


class _OutcomeStat:
    __slots__ = ("success", "failure", "recent")

    def __init__(self, window: int) -> None:
        self.success = 0
        self.failure = 0
        # True=success, False=failure; 有界窗口用于“近期失败率”。
        self.recent: deque[bool] = deque(maxlen=max(1, window))


class _GaugeStat:
    __slots__ = ("value", "updated_at_iso")

    def __init__(self, value: float, updated_at_iso: str) -> None:
        self.value = value
        self.updated_at_iso = updated_at_iso


# ---------------------------------------------------------------------------
# §6 控制原语：预算 / 速率限制 / 熔断
# ---------------------------------------------------------------------------


class CircuitBreaker:
    """三态熔断器：CLOSED --(连续失败达阈值)--> OPEN --(恢复窗口)--> HALF_OPEN。

    HALF_OPEN 只放行至多 ``half_open_max_calls`` 个探测调用：成功则回到
    CLOSED，失败则重新 OPEN。用于保护下游模型/API，避免 §6 禁止的
    “后台无限调用模型”。
    """

    CLOSED = "CLOSED"
    OPEN = "OPEN"
    HALF_OPEN = "HALF_OPEN"

    def __init__(
        self,
        failure_threshold: int = 5,
        recovery_seconds: float = 60.0,
        half_open_max_calls: int = 1,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if failure_threshold < 1:
            raise ValueError("failure_threshold must be >= 1")
        if recovery_seconds < 0:
            raise ValueError("recovery_seconds must be >= 0")
        self._lock = threading.Lock()
        self._failure_threshold = failure_threshold
        self._recovery_seconds = recovery_seconds
        self._half_open_max_calls = half_open_max_calls
        self._clock = clock
        self._state = self.CLOSED
        self._consecutive_failures = 0
        self._opened_at: float | None = None
        self._half_open_calls = 0

    @property
    def state(self) -> str:
        with self._lock:
            return self._state

    def allow(self) -> bool:
        with self._lock:
            if self._state == self.CLOSED:
                return True
            if self._state == self.OPEN:
                opened_at = self._opened_at
                if opened_at is not None and self._clock() - opened_at >= self._recovery_seconds:
                    self._state = self.HALF_OPEN
                    self._half_open_calls = 1
                    return True
                return False
            # HALF_OPEN：限制并发探测数量。
            if self._half_open_calls < self._half_open_max_calls:
                self._half_open_calls += 1
                return True
            return False

    def record_success(self) -> None:
        with self._lock:
            if self._state == self.HALF_OPEN:
                self._state = self.CLOSED
                self._consecutive_failures = 0
                self._opened_at = None

    def record_failure(self) -> None:
        with self._lock:
            if self._state == self.HALF_OPEN:
                self._trip()
                return
            self._consecutive_failures += 1
            if self._consecutive_failures >= self._failure_threshold:
                self._trip()

    def _trip(self) -> None:
        self._state = self.OPEN
        self._opened_at = self._clock()
        self._consecutive_failures = 0

    def describe(self) -> dict[str, Any]:
        with self._lock:
            opened_at = self._opened_at
            return {
                "state": self._state,
                "consecutive_failures": self._consecutive_failures,
                "opened_age_seconds": (
                    round(self._clock() - opened_at, 3) if opened_at is not None else None
                ),
                "failure_threshold": self._failure_threshold,
                "recovery_seconds": self._recovery_seconds,
            }


class TokenBucketLimiter:
    """令牌桶速率限制器：``rate_per_second`` 速率补充，``capacity`` 封顶。

    ``try_acquire`` 永不阻塞、永不抛错；拿不到令牌即拒绝（调用方应排队或
    退避），保证后台循环不会无限消耗 API（§6）。
    """

    def __init__(
        self,
        rate_per_second: float,
        capacity: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if rate_per_second < 0 or capacity <= 0:
            raise ValueError("rate_per_second must be >= 0 and capacity > 0")
        self._lock = threading.Lock()
        self._rate = float(rate_per_second)
        self._capacity = float(capacity)
        self._clock = clock
        self._tokens = float(capacity)
        self._updated_at = clock()

    def try_acquire(self, tokens: float = 1.0) -> bool:
        with self._lock:
            now = self._clock()
            self._tokens = min(
                self._capacity, self._tokens + (now - self._updated_at) * self._rate
            )
            self._updated_at = now
            if self._tokens >= tokens:
                self._tokens -= tokens
                return True
            return False

    def describe(self) -> dict[str, Any]:
        with self._lock:
            return {
                "state": "available" if self._tokens >= 1.0 else "exhausted",
                "tokens": round(self._tokens, 3),
                "rate_per_second": self._rate,
                "capacity": self._capacity,
            }


class BudgetTracker:
    """滑动窗口预算：``window_seconds`` 内最多消耗 ``limit`` 个单位。

    单位可以是 API 调用次数、token 数或字节数；超预算后 ``consume`` 返回
    False（拒绝而非静默丢弃），调用方负责退避或进入死信。
    """

    def __init__(
        self,
        limit: float,
        window_seconds: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if limit <= 0 or window_seconds <= 0:
            raise ValueError("limit and window_seconds must be > 0")
        self._lock = threading.Lock()
        self._limit = float(limit)
        self._window = float(window_seconds)
        self._clock = clock
        self._entries: deque[tuple[float, float]] = deque()

    def _prune(self, now: float) -> None:
        cutoff = now - self._window
        while self._entries and self._entries[0][0] < cutoff:
            self._entries.popleft()

    def used(self) -> float:
        with self._lock:
            self._prune(self._clock())
            return sum(units for _, units in self._entries)

    def remaining(self) -> float:
        return max(0.0, self._limit - self.used())

    def consume(self, units: float = 1.0) -> bool:
        with self._lock:
            now = self._clock()
            self._prune(now)
            current = sum(entries for _, entries in self._entries)
            if current + units > self._limit:
                return False
            self._entries.append((now, units))
            return True

    def describe(self) -> dict[str, Any]:
        used = self.used()
        return {
            "state": "exhausted" if used >= self._limit else "within_budget",
            "used": round(used, 3),
            "limit": self._limit,
            "window_seconds": self._window,
        }


# ---------------------------------------------------------------------------
# 指标注册表
# ---------------------------------------------------------------------------


class MemoryObservability:
    """线程安全的进程内指标注册表 + 健康判定 + 可选审计持久化。"""

    def __init__(
        self,
        *,
        latency_window: int = DEFAULT_LATENCY_WINDOW,
        outcome_window: int = DEFAULT_OUTCOME_WINDOW,
        max_metric_names: int = MAX_METRIC_NAMES,
        max_failure_rate: float = DEFAULT_MAX_FAILURE_RATE,
        dead_letter_warn_count: int = DEFAULT_DEAD_LETTER_WARN_COUNT,
        dead_letter_error_count: int = DEFAULT_DEAD_LETTER_ERROR_COUNT,
        max_index_freshness_seconds: float = DEFAULT_MAX_INDEX_FRESHNESS_SECONDS,
        max_heartbeat_age_seconds: float = DEFAULT_MAX_HEARTBEAT_AGE_SECONDS,
        max_queue_depth: int | None = None,
    ) -> None:
        self._lock = threading.RLock()
        self._started_monotonic = time.monotonic()
        self._latency_window = max(1, int(latency_window))
        self._outcome_window = max(1, int(outcome_window))
        self._max_metric_names = max(1, int(max_metric_names))
        self._max_failure_rate = max_failure_rate
        self._dead_letter_warn_count = dead_letter_warn_count
        self._dead_letter_error_count = dead_letter_error_count
        self._max_index_freshness_seconds = max_index_freshness_seconds
        self._max_heartbeat_age_seconds = max_heartbeat_age_seconds
        self._max_queue_depth = max_queue_depth

        self._latency: dict[str, _LatencyStat] = {}
        self._gauges: dict[str, _GaugeStat] = {}
        self._counters: dict[str, float] = {}
        self._outcomes: dict[str, _OutcomeStat] = {}
        self._controls: dict[str, Any] = {}
        self._persisters: list[Callable[[dict[str, Any]], Any]] = []
        self._persister_errors = 0
        self._dropped_metrics = 0
        self._dead_letter_count = 0
        self._last_heartbeat_monotonic: float | None = None

    # -- 记录 -------------------------------------------------------------

    def record_metric(
        self,
        name: str,
        value: float | None = None,
        *,
        kind: str | None = None,
        labels: dict[str, Any] | None = None,
        outcome: str | None = None,
    ) -> bool:
        """记录一个指标点。

        - ``kind="latency"``：``value`` 为毫秒，进入有界窗口分位统计；
        - ``kind="gauge"``：``value`` 为最新仪表值（队列深度、索引新鲜度等）；
        - ``kind="counter"``（默认，``value`` 缺省为 1）：累计计数；
        - ``outcome`` ∈ {"success","failure"}：额外记入失败率窗口；
          权限 DENY 不属于失败（正确防御），请勿以 failure 上报。

        返回 False 表示指标名超过基数上限被丢弃（已计数告警）。
        """
        if not name or not isinstance(name, str):
            raise ValueError("metric name must be a non-empty string")
        if outcome is not None and outcome not in (OUTCOME_SUCCESS, OUTCOME_FAILURE):
            raise ValueError("outcome must be 'success' or 'failure'")
        with self._lock:
            known = (
                name in self._latency
                or name in self._gauges
                or name in self._counters
                or name in self._outcomes
            )
            if not known and (
                len(self._latency)
                + len(self._gauges)
                + len(self._counters)
                + len(self._outcomes)
            ) >= self._max_metric_names:
                self._dropped_metrics += 1
                return False
            if kind is None:
                kind = _KIND_GAUGE if value is not None else _KIND_COUNTER

            if kind == _KIND_LATENCY:
                if value is None:
                    raise ValueError("latency metric requires a numeric value")
                stat = self._latency.get(name)
                if stat is None:
                    stat = _LatencyStat(self._latency_window)
                    self._latency[name] = stat
                ms = float(value)
                stat.count += 1
                stat.total_ms += ms
                if ms > stat.max_ms:
                    stat.max_ms = ms
                stat.samples.append(ms)
                if labels is not None:
                    stat.labels = dict(labels)
            elif kind == _KIND_GAUGE:
                if value is None:
                    raise ValueError("gauge metric requires a numeric value")
                self._gauges[name] = _GaugeStat(
                    float(value),
                    datetime.now(timezone.utc).isoformat(timespec="seconds"),
                )
            elif kind == _KIND_COUNTER:
                step = 1.0 if value is None else float(value)
                self._counters[name] = self._counters.get(name, 0.0) + step
            else:
                raise ValueError(f"unknown metric kind: {kind!r}")

            if outcome is not None:
                stat = self._outcomes.get(name)
                if stat is None:
                    stat = _OutcomeStat(self._outcome_window)
                    self._outcomes[name] = stat
                if outcome == OUTCOME_SUCCESS:
                    stat.success += 1
                else:
                    stat.failure += 1
                stat.recent.append(outcome == OUTCOME_SUCCESS)
            return True

    @contextmanager
    def observe(self, name: str, *, labels: dict[str, Any] | None = None) -> Iterator[None]:
        """上下文管理器：自动记录耗时（毫秒）与成功/失败结局。"""
        start = time.perf_counter()
        outcome = OUTCOME_SUCCESS
        try:
            yield
        except BaseException:
            outcome = OUTCOME_FAILURE
            raise
        finally:
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            self.record_metric(
                name,
                elapsed_ms,
                kind=_KIND_LATENCY,
                labels=labels,
                outcome=outcome,
            )

    # -- 具名指标（对应规格观测面） ---------------------------------------

    def record_write_latency(self, milliseconds: float, **kwargs: Any) -> None:
        """记忆写入延迟（ms）；§7 要求用户纠正写入 P95 <= 60s。"""
        self.record_metric(
            "memory.write.latency_ms", milliseconds, kind=_KIND_LATENCY, **kwargs
        )

    def record_recall_latency(self, milliseconds: float, **kwargs: Any) -> None:
        """召回延迟（ms）；pre-answer retrieval 每次回答默认执行。"""
        self.record_metric(
            "memory.recall.latency_ms", milliseconds, kind=_KIND_LATENCY, **kwargs
        )

    def record_index_freshness(self, seconds: float) -> None:
        """索引新鲜度（秒）；§7 要求 P95 <= 120s。"""
        self.record_metric(
            "memory.index.freshness_seconds", seconds, kind=_KIND_GAUGE
        )

    def record_queue_depth(self, depth: float) -> None:
        """可靠队列当前深度（条）。"""
        self.record_metric("memory.queue.depth", depth, kind=_KIND_GAUGE)

    def record_dead_letter(self, count: float = 1) -> None:
        """死信计数；死信必须可重放（§6），任何非零值都触发健康降级。"""
        with self._lock:
            self._dead_letter_count += max(0, float(count))
        self.record_metric("memory.dead_letter", count, kind=_KIND_COUNTER)

    def set_dead_letter_count(self, count: float) -> None:
        """从数据库真值幂等设置死信总数（调度器轮询侧使用；与累计计数区分）。"""
        with self._lock:
            self._dead_letter_count = max(0.0, float(count))

    @property
    def current_dead_letter_count(self) -> float:
        """当前死信总数（DB 真值或累计计数；轻量读取，不走完整 snapshot）。"""
        with self._lock:
            return self._dead_letter_count

    def record_outcome_batch(self, name: str, *, success: int = 0, failure: int = 0) -> None:
        """批量记录结局（轮询侧聚合统计使用）；进入近期失败率窗口。"""
        with self._lock:
            stat = self._outcomes.get(name)
            if stat is None:
                stat = _OutcomeStat(self._outcome_window)
                self._outcomes[name] = stat
            stat.success += max(0, int(success))
            stat.failure += max(0, int(failure))
            for _ in range(max(0, int(success))):
                stat.recent.append(True)
            for _ in range(max(0, int(failure))):
                stat.recent.append(False)

    def record_access_decision(self, decision: str, *, labels: dict[str, Any] | None = None) -> None:
        """记录审计裁决（对齐 ``AuditOutcome``）。

        ALLOW→成功结局；ERROR→失败结局；DENY→单独的 ``memory.access.denied``
        计数器，不计入失败率——权限拒绝是正确防御而非系统故障。
        """
        decision = str(decision).upper()
        if decision == "ALLOW":
            self.record_metric(
                "memory.access.decisions",
                kind=_KIND_COUNTER,
                outcome=OUTCOME_SUCCESS,
                labels=labels,
            )
        elif decision == "DENY":
            self.record_metric("memory.access.denied", kind=_KIND_COUNTER, labels=labels)
        elif decision == "ERROR":
            self.record_metric(
                "memory.access.decisions",
                kind=_KIND_COUNTER,
                outcome=OUTCOME_FAILURE,
                labels=labels,
            )
        else:
            raise ValueError(f"unknown access decision: {decision!r}")

    def heartbeat(self) -> None:
        """worker 心跳（§6：worker 健康检查和心跳）。"""
        with self._lock:
            self._last_heartbeat_monotonic = time.monotonic()

    # -- 控制绑定 ----------------------------------------------------------

    def bind_control(self, name: str, control: Any) -> None:
        """绑定预算/限流/熔断对象；其 ``describe()`` 进入 snapshot 与 health。"""
        if not hasattr(control, "describe"):
            raise TypeError("control object must implement describe()")
        with self._lock:
            self._controls[name] = control

    # -- 快照与健康 --------------------------------------------------------

    def snapshot(self, *, include_samples: bool = False, sample_limit: int = 64) -> dict[str, Any]:
        """返回 JSON 可序列化的全量指标快照（深拷贝，可安全对外暴露）。"""
        now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._lock:
            metrics: dict[str, Any] = {}
            for name in sorted(self._latency):
                stat = self._latency[name]
                samples = sorted(stat.samples)
                entry: dict[str, Any] = {
                    "kind": _KIND_LATENCY,
                    "count": stat.count,
                    "total_ms": round(stat.total_ms, 3),
                    "avg_ms": round(stat.total_ms / stat.count, 3) if stat.count else None,
                    "p50_ms": _percentile(samples, 0.50),
                    "p95_ms": _percentile(samples, 0.95),
                    "p99_ms": _percentile(samples, 0.99),
                    "max_ms": round(stat.max_ms, 3),
                    "window_samples": len(samples),
                }
                if include_samples:
                    entry["recent_samples_ms"] = [round(s, 3) for s in samples[-sample_limit:]]
                if stat.labels is not None:
                    entry["labels"] = dict(stat.labels)
                metrics[name] = entry
            for name in sorted(self._gauges):
                gauge = self._gauges[name]
                metrics[name] = {
                    "kind": _KIND_GAUGE,
                    "value": gauge.value,
                    "updated_at": gauge.updated_at_iso,
                }
            for name in sorted(self._counters):
                metrics[name] = {"kind": _KIND_COUNTER, "total": self._counters[name]}
            for name in sorted(self._outcomes):
                outcome_stat = self._outcomes[name]
                entry = metrics.setdefault(name, {"kind": _KIND_COUNTER, "total": 0.0})
                entry["success"] = outcome_stat.success
                entry["failure"] = outcome_stat.failure
                recent = list(outcome_stat.recent)
                entry["recent_failure_rate"] = (
                    round(sum(1 for ok in recent if not ok) / len(recent), 4)
                    if recent
                    else None
                )

            recent_all = [ok for stat in self._outcomes.values() for ok in stat.recent]
            cumulative_success = sum(stat.success for stat in self._outcomes.values())
            cumulative_failure = sum(stat.failure for stat in self._outcomes.values())
            cumulative_total = cumulative_success + cumulative_failure
            failure_rate = {
                "cumulative_success": cumulative_success,
                "cumulative_failure": cumulative_failure,
                "cumulative_rate": (
                    round(cumulative_failure / cumulative_total, 4) if cumulative_total else None
                ),
                "recent_window_size": len(recent_all),
                "recent_rate": (
                    round(sum(1 for ok in recent_all if not ok) / len(recent_all), 4)
                    if recent_all
                    else None
                ),
            }
            controls = {name: control.describe() for name, control in self._controls.items()}
            dead_letter_count = self._dead_letter_count
            dropped_metrics = self._dropped_metrics
            persister_errors = self._persister_errors

        return {
            "generated_at": now_iso,
            "uptime_seconds": round(time.monotonic() - self._started_monotonic, 3),
            "metrics": metrics,
            "failure_rate": failure_rate,
            "controls": controls,
            "dead_letter_count": dead_letter_count,
            "dropped_metrics": dropped_metrics,
            "persister_errors": persister_errors,
        }

    def health(self) -> dict[str, Any]:
        """健康判定：任一 error→unhealthy，任一 warn→degraded，否则 ok。

        检查面（§6/§7）：失败率、死信数、索引新鲜度、熔断/预算/限流状态、
        worker 心跳、（可选）队列深度。
        """
        snap = self.snapshot()
        checks: dict[str, dict[str, Any]] = {}

        def _check(name: str, status: str, detail: str) -> None:
            checks[name] = {"status": status, "detail": detail}

        rate = snap["failure_rate"]
        effective_rate = (
            rate["recent_rate"] if rate["recent_rate"] is not None else rate["cumulative_rate"]
        )
        if effective_rate is None:
            _check("failure_rate", "ok", "no outcome samples yet")
        elif effective_rate <= self._max_failure_rate:
            _check("failure_rate", "ok", f"rate={effective_rate}")
        elif effective_rate <= 2 * self._max_failure_rate:
            _check("failure_rate", "warn", f"rate={effective_rate} > {self._max_failure_rate}")
        else:
            _check(
                "failure_rate", "error",
                f"rate={effective_rate} > 2x threshold {self._max_failure_rate}",
            )

        dead_letters = snap["dead_letter_count"]
        if dead_letters <= 0:
            _check("dead_letter", "ok", "dead_letter_count=0")
        elif dead_letters < self._dead_letter_error_count:
            _check("dead_letter", "warn", f"dead_letter_count={dead_letters}, replay required")
        else:
            _check(
                "dead_letter", "error",
                f"dead_letter_count={dead_letters} >= {self._dead_letter_error_count}",
            )

        freshness_metric = snap["metrics"].get("memory.index.freshness_seconds")
        if freshness_metric is None:
            _check("index_freshness", "ok", "not reported")
        else:
            freshness = float(freshness_metric["value"])
            limit = self._max_index_freshness_seconds
            if freshness > limit:
                _check("index_freshness", "error", f"freshness={freshness}s > {limit}s")
            elif freshness > limit / 2:
                _check("index_freshness", "warn", f"freshness={freshness}s > {limit / 2}s")
            else:
                _check("index_freshness", "ok", f"freshness={freshness}s")

        breaker_states: dict[str, str] = {}
        control_problems: list[str] = []
        for name, description in snap["controls"].items():
            state = str(description.get("state", "unknown"))
            breaker_states[name] = state
            if state in {"OPEN", "exhausted"}:
                control_problems.append(f"{name}={state}")
        if not snap["controls"]:
            _check("controls", "ok", "no controls bound")
        elif any(state == "OPEN" for state in breaker_states.values()):
            _check("controls", "error", f"open breaker(s): {', '.join(control_problems)}")
        elif control_problems:
            _check("controls", "warn", f"degraded control(s): {', '.join(control_problems)}")
        else:
            _check("controls", "ok", f"states={breaker_states}")

        with self._lock:
            heartbeat_at = self._last_heartbeat_monotonic
            max_heartbeat_age = self._max_heartbeat_age_seconds
            max_queue_depth = self._max_queue_depth
        if heartbeat_at is None:
            _check("heartbeat", "ok", "no heartbeat reported")
        else:
            age = time.monotonic() - heartbeat_at
            if age > max_heartbeat_age:
                _check("heartbeat", "error", f"last heartbeat {age:.1f}s ago")
            else:
                _check("heartbeat", "ok", f"last heartbeat {age:.1f}s ago")

        depth_metric = snap["metrics"].get("memory.queue.depth")
        if max_queue_depth is None or depth_metric is None:
            pass  # 队列深度阈值未配置或无上报：不做健康判定。
        else:
            depth = float(depth_metric["value"])
            if depth > 5 * max_queue_depth:
                _check("queue_depth", "error", f"depth={depth} > 5x {max_queue_depth}")
            elif depth > max_queue_depth:
                _check("queue_depth", "warn", f"depth={depth} > {max_queue_depth}")
            else:
                _check("queue_depth", "ok", f"depth={depth}")

        statuses = {check["status"] for check in checks.values()}
        overall = "unhealthy" if "error" in statuses else ("degraded" if "warn" in statuses else "ok")
        return {
            "status": overall,
            "checks": checks,
            "generated_at": snap["generated_at"],
            "uptime_seconds": snap["uptime_seconds"],
            "failure_rate": snap["failure_rate"],
            "dead_letter_count": snap["dead_letter_count"],
            "controls": snap["controls"],
        }

    # -- 可选持久化（fail-safe） -------------------------------------------

    def register_persister(self, persister: Callable[[dict[str, Any]], Any]) -> None:
        """注册快照持久化回调（同步或异步）；由后台任务周期调用 ``flush``。"""
        if not callable(persister):
            raise TypeError("persister must be callable")
        with self._lock:
            self._persisters.append(persister)

    async def flush(self) -> int:
        """把当前快照推给所有已注册 persister；返回失败个数（不抛出）。"""
        snap = self.snapshot()
        with self._lock:
            persisters = list(self._persisters)
        errors = 0
        for persister in persisters:
            try:
                result = persister(snap)
                if inspect.isawaitable(result):
                    await result
            except Exception:
                errors += 1
        with self._lock:
            self._persister_errors += errors
        return errors

    async def persist_snapshot_to_audit(
        self,
        conn: Any,
        *,
        principal_id: Any = None,
        action: str = "MEMORY_METRICS_SNAPSHOT",
    ) -> None:
        """把快照写入追加型 ``audit_events``（§6 审计）。

        ``conn`` 为 asyncpg 连接；运行角色对 ``audit_events`` 只有
        INSERT（无 UPDATE），审计链不可篡改。调用方负责事务与异常处理；
        本方法自身不做兜底，因为审计失败必须被部署侧感知。
        """
        snap = self.snapshot()
        await conn.execute(
            """
            INSERT INTO audit_events
                (principal_id, action, resource_type, resource_id, outcome, metadata)
            VALUES ($1,$2,'MEMORY_OBSERVABILITY',NULL,'ALLOW',$3::jsonb)
            """,
            principal_id,
            action,
            json.dumps(snap, ensure_ascii=False, default=str),
        )

    # -- 测试辅助 ----------------------------------------------------------

    def reset(self) -> None:
        """清空全部状态（仅测试/进程重启恢复使用）。"""
        with self._lock:
            self._latency.clear()
            self._gauges.clear()
            self._counters.clear()
            self._outcomes.clear()
            self._controls.clear()
            self._dropped_metrics = 0
            self._persister_errors = 0
            self._dead_letter_count = 0
            self._last_heartbeat_monotonic = None
            self._started_monotonic = time.monotonic()


# ---------------------------------------------------------------------------
# 模块级默认实例与快捷函数（memory_routes /v1/memory/health 直接调用）
# ---------------------------------------------------------------------------

observability = MemoryObservability()


def record_metric(name: str, value: float | None = None, **kwargs: Any) -> bool:
    return observability.record_metric(name, value, **kwargs)


def snapshot(**kwargs: Any) -> dict[str, Any]:
    return observability.snapshot(**kwargs)


def health() -> dict[str, Any]:
    return observability.health()


def heartbeat() -> None:
    observability.heartbeat()


@contextmanager
def observe(name: str, **kwargs: Any) -> Iterator[None]:
    """模块级快捷方式：委托给默认实例的 observe（scheduler 主循环使用）。"""
    with observability.observe(name, **kwargs):
        yield


def register_persister(persister: Callable[[dict[str, Any]], Any]) -> None:
    observability.register_persister(persister)


def record_write_latency(milliseconds: float, **kwargs: Any) -> None:
    observability.record_write_latency(milliseconds, **kwargs)


def record_recall_latency(milliseconds: float, **kwargs: Any) -> None:
    observability.record_recall_latency(milliseconds, **kwargs)


def record_index_freshness(seconds: float) -> None:
    observability.record_index_freshness(seconds)


def record_queue_depth(depth: float) -> None:
    observability.record_queue_depth(depth)


def record_dead_letter(count: float = 1) -> None:
    observability.record_dead_letter(count)


def record_access_decision(decision: str, **kwargs: Any) -> None:
    observability.record_access_decision(decision, **kwargs)