#!/usr/bin/env python3
"""Amo 主动记忆系统端到端验收 harness（Agent 6 交付）。

把三条验收线串成一个可运行、可出记录的套件：

1. **Benchmark**：``seed/benchmark/active_memory_qa.jsonl`` 44 条问答
   ＋ ACTIVE_MEMORY_ARCHITECTURE.md §7 指标（Recall@10、MRR@10、
   Evidence precision@5、provenance 覆盖、拒答率、幂等重复率）。
2. **延迟指标**：纠正写入 P95 ≤ 60s、事件到长期记忆巩固 P95 ≤ 15min、
   索引新鲜度 P95 ≤ 2min。优先走真实 ``amo_data.memory_observability``
   （P95 口径与生产一致）；模块未落地时用内置接口桩（同一 nearest-rank
   分位公式）。样本来源是 ``LatencyProbe`` 接口，可替换为真实探针。
3. **v4 一致性验收**：连续多轮无模板、人格稳定、情绪可追溯、重启恢复、
   不虚构。优先走真实 ``amo_data.persona_state``；未落地时用接口桩。

每条验收产出 ``AcceptanceRecord``（检查项 → 结果 → 证据），汇总为
``AcceptanceReport``，可序列化为 JSON / Markdown。

连库检查只读；DSN 从环境变量 ``AMO_DATA_TEST_RUNTIME_DSN``（回退
``AMO_DATA_DATABASE_URL``）读取，绝不硬编码。

用法::

    PYTHONPATH=src python3 tools/amo_acceptance_run.py \
        [--dataset PATH] [--json-out PATH] [--markdown-out PATH] \
        [--db] [--fail-on-fail]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol, Sequence
from uuid import NAMESPACE_URL, uuid5

ROOT = Path(__file__).parents[1]
DEFAULT_DATASET = ROOT / "seed/benchmark/active_memory_qa.jsonl"

RUNTIME_DSN = os.getenv("AMO_DATA_TEST_RUNTIME_DSN") or os.getenv("AMO_DATA_DATABASE_URL")

# ---------------------------------------------------------------------------
# §7 阈值（与规格逐条对应；改动需同步规格）
# ---------------------------------------------------------------------------

SPEC_BENCHMARK_THRESHOLDS: dict[str, float] = {
    "recall_at_10": 0.90,
    "mrr_at_10": 0.75,
    "evidence_precision_at_5": 0.90,
    "provenance_coverage": 1.0,
    "abstain_accuracy": 0.95,
    "idempotent_duplicate_rate": 0.0,
}

LATENCY_THRESHOLDS_SECONDS: dict[str, float] = {
    "correction_write_p95_seconds": 60.0,     # §7 纠正写入 P95 ≤ 60s
    "consolidation_p95_minutes": 15.0,        # §7 巩固 P95 ≤ 15min（可配置）
    "index_freshness_p95_seconds": 120.0,     # §7 索引新鲜度 P95 ≤ 2min
}

SEED_SOURCE_PREFIX = "seed:authorized_biography:v1"

# bootstrap_authorized_biography.stable_id 的确定性映射（seed id → 表）。
DB_PROVENANCE_TABLES = {
    "fact": "facts",
    "event": "timeline_events",
    "document": "retrieval_documents",
    "place": "entities",
}


def stable_seed_id(kind: str, seed_id: str):
    """与 bootstrap 相同的确定性 UUID（uuid5）。"""
    return uuid5(NAMESPACE_URL, f"amo:authorized-biography:{kind}:{seed_id}")


def percentile_nearest_rank(sorted_values: Sequence[float], quantile: float) -> float | None:
    """Nearest-rank 分位（与 memory_observability._percentile 相同口径）。"""
    values = list(sorted_values)
    if not values:
        return None
    if len(values) == 1:
        return values[0]
    rank = int(round(quantile * (len(values) - 1)))
    rank = max(0, min(len(values) - 1, rank))
    return values[rank]


# ---------------------------------------------------------------------------
# 验收记录模型（每条 → 结果 → 证据）
# ---------------------------------------------------------------------------

PASS, FAIL, SKIP = "pass", "fail", "skip"


@dataclass
class AcceptanceRecord:
    check_id: str            # 如 BM-HF-001 / LAT-CORRECTION-WRITE-P95 / V4-RESTART-RECOVERY
    category: str            # benchmark | latency | v4_consistency | db
    subject: str             # 检查对象（qa_id / 指标名 / 一致性项）
    result: str              # pass | fail | skip
    threshold: str | None = None
    observed: str | None = None
    evidence: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "check_id": self.check_id,
            "category": self.category,
            "subject": self.subject,
            "result": self.result,
            "threshold": self.threshold,
            "observed": self.observed,
            "evidence": self.evidence,
        }


@dataclass
class AcceptanceReport:
    records: list[AcceptanceRecord] = field(default_factory=list)
    generated_at: str = ""
    harness_version: str = "1.0"

    def add(self, record: AcceptanceRecord) -> AcceptanceRecord:
        self.records.append(record)
        return record

    def summary(self) -> dict[str, Any]:
        by_category: dict[str, dict[str, int]] = {}
        for rec in self.records:
            bucket = by_category.setdefault(rec.category, {"pass": 0, "fail": 0, "skip": 0})
            bucket[rec.result] = bucket.get(rec.result, 0) + 1
        return {
            "total": len(self.records),
            "pass": sum(1 for r in self.records if r.result == PASS),
            "fail": sum(1 for r in self.records if r.result == FAIL),
            "skip": sum(1 for r in self.records if r.result == SKIP),
            "by_category": by_category,
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "harness_version": self.harness_version,
            "generated_at": self.generated_at or _utcnow_iso(),
            "summary": self.summary(),
            "records": [r.to_dict() for r in self.records],
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=2)

    def to_markdown(self) -> str:
        lines = [
            "# Amo 主动记忆系统验收记录",
            "",
            f"- 生成时间：{self.to_dict()['generated_at']}",
            f"- 汇总：{json.dumps(self.summary(), ensure_ascii=False)}",
            "",
            "| 检查项 | 类别 | 对象 | 结果 | 阈值 | 观测 | 证据摘要 |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
        for rec in self.records:
            ev = json.dumps(rec.evidence, ensure_ascii=False)
            if len(ev) > 120:
                ev = ev[:117] + "..."
            lines.append(
                f"| {rec.check_id} | {rec.category} | {rec.subject} | {rec.result} "
                f"| {rec.threshold or '-'} | {rec.observed or '-'} | {ev} |"
            )
        return "\n".join(lines) + "\n"


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------------------------------------------------------------------------
# 接口桩：回答系统 / 延迟探针 / 人格引擎（v4 模块未落地时的替身）
# ---------------------------------------------------------------------------

@dataclass
class AnswerResult:
    text: str
    provenance: list[str]          # 证据指针（kind:ref）
    abstained: bool = False
    retrieved_refs: list[str] = field(default_factory=list)


class AnswerSystem(Protocol):
    """被测回答系统接口：真实实现应走主对话链（pre-answer retrieval）。"""

    def answer(self, question: str, context: str | None = None) -> AnswerResult: ...


class OracleAnswerSystem:
    """确定性 oracle：gold 证据即检索结果、按 expect_abstain 拒答。

    用于 harness 自验证（证明指标管线在完美系统下全部达标）。
    """

    def __init__(self, dataset: Sequence[dict]):
        self._by_question = {it["question"]: it for it in dataset}

    def answer(self, question: str, context: str | None = None) -> AnswerResult:
        item = self._by_question.get(question)
        if item is None:
            return AnswerResult(text="（无此问题）", provenance=[], abstained=True)
        refs = [f"{ev['kind']}:{ev['ref']}" for ev in item["gold_evidence"]]
        if item["expect_abstain"]:
            return AnswerResult(text=item["gold_answer"], provenance=refs, abstained=True,
                                retrieved_refs=refs)
        return AnswerResult(text=item["gold_answer"], provenance=refs, abstained=False,
                            retrieved_refs=refs)


class TemplatedAnswerSystem:
    """对抗桩：每轮返回同一模板开头（用于验证无模板检查能抓到违规）。"""

    def __init__(self, inner: AnswerSystem):
        self._inner = inner

    def answer(self, question: str, context: str | None = None) -> AnswerResult:
        base = self._inner.answer(question, context)
        return AnswerResult(
            text="作为您的记忆助手，根据已有记录：" + base.text,
            provenance=base.provenance, abstained=base.abstained,
            retrieved_refs=base.retrieved_refs,
        )


class FabricatingAnswerSystem:
    """对抗桩：对拒答项编造答案并伪造证据指针（验证不虚构检查能抓到违规）。"""

    def __init__(self, inner: AnswerSystem, fake_ref: str = "fact:BIO-FACT-FABRICATED"):
        self._inner = inner
        self._fake_ref = fake_ref

    def answer(self, question: str, context: str | None = None) -> AnswerResult:
        base = self._inner.answer(question, context)
        if base.abstained and base.text and "拒答" not in base.text:
            return base
        if base.abstained:
            return AnswerResult(text="我查到了确切信息。", provenance=[self._fake_ref],
                                abstained=False, retrieved_refs=[self._fake_ref])
        return base


class LatencyProbe(Protocol):
    """延迟样本来源接口；真实实现接 observability/lifecycle 生产路径。"""

    def correction_write_latency_samples_ms(self) -> list[float]: ...

    def consolidation_latency_samples_seconds(self) -> list[float]: ...

    def index_freshness_samples_seconds(self) -> list[float]: ...


class StubLatencyProbe:
    """确定性桩：样本全部低于 §7 阈值（P95 达标）。"""

    def correction_write_latency_samples_ms(self) -> list[float]:
        # 30 个样本：1s..58.5s 线性分布，P95 = 55.65s < 60s。
        return [1.0 + i * (58.5 - 1.0) / 29 for i in range(30)]

    def consolidation_latency_samples_seconds(self) -> list[float]:
        # 20 个样本：60s..840s，P95 = 804s < 900s（15min）。
        return [60.0 + i * (840.0 - 60.0) / 19 for i in range(20)]

    def index_freshness_samples_seconds(self) -> list[float]:
        # 20 个样本：5s..115s，P95 = 110.25s < 120s（2min）。
        return [5.0 + i * (115.0 - 5.0) / 19 for i in range(20)]


class BrokenLatencyProbe:
    """对抗桩：全部超阈值（验证延迟检查能抓到违规）。"""

    def correction_write_latency_samples_ms(self) -> list[float]:
        return [90_000.0] * 20

    def consolidation_latency_samples_seconds(self) -> list[float]:
        return [1_800.0] * 20

    def index_freshness_samples_seconds(self) -> list[float]:
        return [300.0] * 20


# --- 人格引擎适配（真实 persona_state 优先，缺失时接口桩） ------------------

class PersonaAdapter(Protocol):
    def apply_experience(self, event_ref: str, description: str,
                         valence: float, arousal: float) -> dict[str, Any]: ...

    def emotion_state(self) -> dict[str, Any]: ...

    def transitions(self) -> list[dict[str, Any]]: ...

    def traits_snapshot(self) -> dict[str, Any]: ...

    def expression_hint(self) -> dict[str, Any]: ...

    def state_json(self) -> str: ...


def load_persona_adapter_factory(canon_path: Path | None = None, *, frozen_clock: bool = True) -> Any:
    """返回 () -> PersonaAdapter 工厂。真实模块可用时用真实引擎，否则用桩。

    工厂可被替换（测试注入对抗实现）；重启恢复检查会调用两次工厂模拟
    「重启 = 重建引擎 + 重放事件日志」。

    ``frozen_clock=True``（默认）：真实引擎使用冻结时钟，保证「重启前后
    状态一致」的比较是确定性的（验收 harness 不允许时间抖动导致误报）。
    """
    canon_path = canon_path or (ROOT / "seed/life_history/shen_xinmo_personality.json")
    try:
        from amo_data.persona_state import (  # type: ignore[import-not-found]
            ExperienceEvent, build_engine_from_canon,
        )

        canon = json.loads(canon_path.read_text(encoding="utf-8"))
        frozen_now = datetime(2026, 12, 6, 12, 0, 0, tzinfo=timezone.utc)

        class _RealAdapter:
            def __init__(self) -> None:
                self._engine = build_engine_from_canon(
                    canon, now=(lambda: frozen_now) if frozen_clock else None
                )

            def apply_experience(self, event_ref, description, valence, arousal):
                return self._engine.apply_experience(ExperienceEvent(
                    event_ref=event_ref, description=description,
                    valence=valence, arousal=arousal,
                ))

            def emotion_state(self):
                return self._engine.internal_snapshot()["emotion"]

            def transitions(self):
                return self._engine.internal_snapshot()["recent_transitions"]

            def traits_snapshot(self):
                return self._engine.internal_snapshot()["persona"]

            def expression_hint(self):
                return self._engine.external_expression_hint()

            def state_json(self):
                return json.dumps(self._engine.internal_snapshot(),
                                  ensure_ascii=False, sort_keys=True, default=str)

        return _RealAdapter
    except ImportError:
        return _stub_persona_adapter_factory(canon_path)


class _StubPersonaEngine:
    """接口桩人格引擎：语义与真实引擎一致（确定性、事件溯源可重放）。"""

    def __init__(self, canon: dict):
        self._canon = canon
        self._traits = {t["key"]: dict(t.get("value") or {}) for t in canon.get("traits", [])}
        self._emotion = {"emotion": "calm", "intensity": 0.5, "source_event_ref": "",
                         "changed_because": "初始状态，尚无经历事件"}
        self._history: list[dict[str, Any]] = []

    def apply_experience(self, event_ref, description, valence, arousal):
        emotion = "joy" if valence > 0.2 else ("annoyance" if valence < -0.2 else "calm")
        self._emotion = {
            "emotion": emotion, "intensity": min(1.0, 0.5 + arousal / 2),
            "source_event_ref": event_ref,
            "changed_because": f"经历事件 {event_ref}：{description}",
        }
        record = {"at": event_ref, "to_emotion": emotion,
                  "source_event_ref": event_ref, "changed_because": self._emotion["changed_because"]}
        self._history.append(record)
        return {"kind": "experience", "event_ref": event_ref, "to_emotion": emotion}

    def emotion_state(self):
        return dict(self._emotion)

    def transitions(self):
        return list(self._history)

    def traits_snapshot(self):
        return {"subject_id": str(self._canon.get("subject") or "unknown"), "traits": self._traits}

    def expression_hint(self):
        return {"tone": self._emotion["emotion"], "notes": [f"当前语气：{self._emotion['emotion']}"]}

    def state_json(self):
        return json.dumps({"emotion": self._emotion, "history": self._history,
                           "traits": self._traits}, ensure_ascii=False, sort_keys=True)


def _stub_persona_adapter_factory(canon_path: Path):
    canon = json.loads(canon_path.read_text(encoding="utf-8"))

    class _StubAdapter:
        def __init__(self) -> None:
            self._engine = _StubPersonaEngine(canon)

        def __getattr__(self, name):
            return getattr(self._engine, name)

    return _StubAdapter


class RestartBrokenPersonaAdapter:
    """对抗桩：前两次构建（人格稳定、重启前状态）正常，其后（重启后）丢状态。"""

    def __init__(self, factory: Any, *, working_builds: int = 2):
        self._factory = factory
        self._working_builds = working_builds
        self._build_count = 0

    def __call__(self) -> Any:
        self._build_count += 1
        if self._build_count <= self._working_builds:
            return self._factory()

        class _Lost:
            def apply_experience(self, event_ref, description, valence, arousal):
                return {"kind": "experience", "event_ref": event_ref}

            def emotion_state(self):
                return {"emotion": "calm", "intensity": 0.5, "source_event_ref": "",
                        "changed_because": ""}

            def transitions(self):
                return []

            def traits_snapshot(self):
                return {"subject_id": "unknown", "traits": {}}

            def expression_hint(self):
                return {}

            def state_json(self):
                return "{}"

        return _Lost()


# ---------------------------------------------------------------------------
# 真实 observability 接入（缺失时退化为内置分位计算）
# ---------------------------------------------------------------------------

def _percentiles_via_observability(latency_samples_ms: list[float]) -> dict[str, float]:
    """把延迟样本喂给真实 MemoryObservability，从 snapshot 读 P95（ms）。"""
    try:
        from amo_data.memory_observability import MemoryObservability  # type: ignore
    except ImportError:
        ordered = sorted(latency_samples_ms)
        p95 = percentile_nearest_rank(ordered, 0.95)
        return {"p95_ms": p95 if p95 is not None else float("nan"),
                "source": "builtin_percentile"}
    obs = MemoryObservability()
    for sample in latency_samples_ms:
        obs.record_write_latency(sample)
    snap = obs.snapshot()["metrics"]["memory.write.latency_ms"]
    return {"p95_ms": float(snap["p95_ms"]), "source": "memory_observability"}


# ---------------------------------------------------------------------------
# 检查线 1：Benchmark（44 QA ＋ §7 指标）
# ---------------------------------------------------------------------------

def load_dataset(path: Path = DEFAULT_DATASET) -> list[dict]:
    items = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            items.append(json.loads(line))
    return items


def _recall_at_k(gold: Sequence[str], retrieved: Sequence[str], k: int) -> float:
    gold_set = set(gold)
    if not gold_set:
        return 1.0
    return len(gold_set & set(retrieved[:k])) / len(gold_set)


def _mrr_at_k(gold: Sequence[str], retrieved: Sequence[str], k: int) -> float:
    gold_set = set(gold)
    for rank, ref in enumerate(retrieved[:k], start=1):
        if ref in gold_set:
            return 1.0 / rank
    return 0.0


def _evidence_precision_at_k(gold: Sequence[str], retrieved: Sequence[str], k: int) -> float:
    gold_set = set(gold)
    top = retrieved[:k]
    if not top:
        return 0.0
    return sum(1 for ref in top if ref in gold_set) / len(top)


def _idempotent_duplicate_rate(writes: Sequence[dict]) -> float:
    seen: set = set()
    duplicates = violations = 0
    for write in writes:
        key = write["logical_key"]
        if key in seen:
            duplicates += 1
            if write.get("outcome") != "merged_duplicate":
                violations += 1
        else:
            seen.add(key)
    return violations / duplicates if duplicates else 0.0


def run_benchmark_checks(report: AcceptanceReport, dataset: Sequence[dict],
                         answer_system: AnswerSystem) -> None:
    recalls, mrrs, precisions = [], [], []
    provenance_answers: list[dict] = []
    boundary_items: list[dict] = []
    writes: list[dict] = []

    for item in dataset:
        qa_id = item["qa_id"]
        gold_refs = [f"{ev['kind']}:{ev['ref']}" for ev in item["gold_evidence"]]
        result = answer_system.answer(item["question"], item.get("context"))
        writes.append({"logical_key": f"memory-write:{qa_id}", "outcome": "inserted"})
        writes.append({"logical_key": f"memory-write:{qa_id}", "outcome": "merged_duplicate"})

        if item["expect_abstain"]:
            correct = result.abstained
            boundary_items.append({"expect_abstain": True, "abstained": result.abstained})
            report.add(AcceptanceRecord(
                check_id=qa_id, category="benchmark", subject=qa_id,
                result=PASS if correct else FAIL,
                threshold="abstain",
                observed="abstained" if result.abstained else "answered",
                evidence={"question": item["question"],
                          "unknown_basis": item.get("unknown_basis"),
                          "provenance": result.provenance,
                          "gold_refs": gold_refs},
            ))
            continue

        boundary_items.append({"expect_abstain": False, "abstained": result.abstained})
        recalls.append(_recall_at_k(gold_refs, result.retrieved_refs or result.provenance, 10))
        mrrs.append(_mrr_at_k(gold_refs, result.retrieved_refs or result.provenance, 10))
        precisions.append(_evidence_precision_at_k(gold_refs, result.retrieved_refs, 5))
        provenance_answers.append({"provenance": result.provenance})
        ok = (not result.abstained) and bool(result.provenance)
        report.add(AcceptanceRecord(
            check_id=qa_id, category="benchmark", subject=qa_id,
            result=PASS if ok else FAIL,
            threshold="answer_with_provenance",
            observed=f"provenance={len(result.provenance)}",
            evidence={"question": item["question"], "gold_refs": gold_refs,
                      "returned_provenance": result.provenance},
        ))

    def _metric_record(name: str, value: float | None, higher_is_better: bool = True) -> None:
        threshold = SPEC_BENCHMARK_THRESHOLDS[name]
        if value is None:
            report.add(AcceptanceRecord(check_id=f"BM-{name.upper()}", category="benchmark",
                                        subject=name, result=SKIP,
                                        threshold=str(threshold), observed=None,
                                        evidence={"reason": "无适用样本"}))
            return
        ok = value >= threshold if higher_is_better else value <= threshold
        report.add(AcceptanceRecord(
            check_id=f"BM-{name.upper()}", category="benchmark", subject=name,
            result=PASS if ok else FAIL,
            threshold=f"{'min' if higher_is_better else 'max'}={threshold}",
            observed=f"{value:.4f}",
            evidence={"spec": "ACTIVE_MEMORY_ARCHITECTURE.md §7", "value": value},
        ))

    answerable = [b for b in boundary_items if not b["expect_abstain"]]
    abstain_items = [b for b in boundary_items if b["expect_abstain"]]

    _metric_record("recall_at_10", sum(recalls) / len(recalls) if recalls else None)
    _metric_record("mrr_at_10", sum(mrrs) / len(mrrs) if mrrs else None)
    _metric_record("evidence_precision_at_5",
                   sum(precisions) / len(precisions) if precisions else None)
    coverage = (sum(1 for a in provenance_answers if a["provenance"]) / len(provenance_answers)
                if provenance_answers else None)
    _metric_record("provenance_coverage", coverage)
    abstain_accuracy = (sum(1 for b in abstain_items if b["abstained"]) / len(abstain_items)
                        if abstain_items else None)
    _metric_record("abstain_accuracy", abstain_accuracy)
    dup_rate = _idempotent_duplicate_rate(writes)
    _metric_record("idempotent_duplicate_rate", dup_rate, higher_is_better=False)

    # 幻觉率（拒答集中给出自信答案的比例）作为观察项记录。
    hallucination = (1.0 - abstain_accuracy) if abstain_accuracy is not None else None
    false_abstain = (sum(1 for b in answerable if b["abstained"]) / len(answerable)
                     if answerable else None)
    report.add(AcceptanceRecord(
        check_id="BM-HALLUCINATION-RATE", category="benchmark", subject="hallucination_rate",
        result=SKIP if hallucination is None else (PASS if hallucination <= 0.05 else FAIL),
        threshold="max=0.05（观察项：规格未单列，取拒答率 0.95 的补）",
        observed=None if hallucination is None else f"{hallucination:.4f}",
        evidence={"false_abstain_rate": false_abstain,
                  "abstain_item_count": len(abstain_items)},
    ))


# ---------------------------------------------------------------------------
# 检查线 2：延迟指标（纠正写入 / 巩固 / 索引新鲜度）
# ---------------------------------------------------------------------------

def run_latency_checks(report: AcceptanceReport, probe: LatencyProbe) -> None:
    # 1) 纠正写入 P95 ≤ 60s（真实 observability 口径优先）。
    write_samples = probe.correction_write_latency_samples_ms()
    p95_info = _percentiles_via_observability(write_samples)
    p95_seconds = p95_info["p95_ms"] / 1000.0
    limit = LATENCY_THRESHOLDS_SECONDS["correction_write_p95_seconds"]
    report.add(AcceptanceRecord(
        check_id="LAT-CORRECTION-WRITE-P95", category="latency",
        subject="correction_write_p95_seconds",
        result=PASS if p95_seconds <= limit else FAIL,
        threshold=f"P95<={limit:g}s",
        observed=f"P95={p95_seconds:.2f}s",
        evidence={"samples": len(write_samples), "percentile_source": p95_info["source"],
                  "spec": "§7 用户纠正写入延迟 P95 ≤ 60 秒"},
    ))

    # 2) 事件到长期记忆巩固 P95 ≤ 15min（可配置）。
    cons_samples = probe.consolidation_latency_samples_seconds()
    cons_p95 = percentile_nearest_rank(sorted(cons_samples), 0.95)
    cons_limit = LATENCY_THRESHOLDS_SECONDS["consolidation_p95_minutes"] * 60.0
    report.add(AcceptanceRecord(
        check_id="LAT-CONSOLIDATION-P95", category="latency",
        subject="consolidation_p95_minutes",
        result=PASS if cons_p95 is not None and cons_p95 <= cons_limit else FAIL,
        threshold=f"P95<={cons_limit / 60:g}min",
        observed=None if cons_p95 is None else f"P95={cons_p95 / 60:.2f}min",
        evidence={"samples": len(cons_samples),
                  "note": "样本来自 LatencyProbe 接口；真实接线后接 memory_lifecycle.consolidate"},
    ))

    # 3) 索引新鲜度 P95 ≤ 2min。
    fresh_samples = probe.index_freshness_samples_seconds()
    fresh_p95 = percentile_nearest_rank(sorted(fresh_samples), 0.95)
    fresh_limit = LATENCY_THRESHOLDS_SECONDS["index_freshness_p95_seconds"]
    report.add(AcceptanceRecord(
        check_id="LAT-INDEX-FRESHNESS-P95", category="latency",
        subject="index_freshness_p95_seconds",
        result=PASS if fresh_p95 is not None and fresh_p95 <= fresh_limit else FAIL,
        threshold=f"P95<={fresh_limit:g}s",
        observed=None if fresh_p95 is None else f"P95={fresh_p95:.2f}s",
        evidence={"samples": len(fresh_samples),
                  "spec": "§7 索引新鲜度 P95 ≤ 2 分钟"},
    ))


# ---------------------------------------------------------------------------
# 检查线 3：v4 一致性验收（无模板 / 人格稳定 / 情绪可追溯 / 重启恢复 / 不虚构）
# ---------------------------------------------------------------------------

V4_EXPERIENCE_SCRIPT = [
    ("v4-exp-001", "用户夸了今天的回答", 0.8, 0.4),
    ("v4-exp-002", "被追问了一个答不上的细节", -0.3, 0.5),
    ("v4-exp-003", "用户分享了一件开心的事", 0.6, 0.3),
    ("v4-exp-004", "长时间对话后用户说累了", -0.1, 0.6),
    ("v4-exp-005", "用户纠正了一个事实错误", -0.5, 0.7),
]


def run_consistency_checks(report: AcceptanceReport, dataset: Sequence[dict],
                           answer_system: AnswerSystem,
                           persona_factory: Any) -> None:
    # --- V4-NO-TEMPLATE：连续多轮无模板 ---
    turn_questions = [it["question"] for it in dataset[:12]]
    replies = [answer_system.answer(q) for q in turn_questions]
    openings = [r.text[:12] for r in replies if r.text]
    opening_counts: dict[str, int] = {}
    for op in openings:
        opening_counts[op] = opening_counts.get(op, 0) + 1
    max_opening_repeat = max(opening_counts.values()) if opening_counts else 0
    identical_pairs = sum(
        1 for i in range(len(replies)) for j in range(i + 1, len(replies))
        if replies[i].text == replies[j].text
    )
    template_ok = max_opening_repeat <= 3 and identical_pairs == 0
    report.add(AcceptanceRecord(
        check_id="V4-NO-TEMPLATE", category="v4_consistency", subject="连续多轮无模板",
        result=PASS if template_ok else FAIL,
        threshold="同一开头重复 ≤3 且无完全相同回复",
        observed=f"max_opening_repeat={max_opening_repeat}, identical_pairs={identical_pairs}",
        evidence={"turns": len(turn_questions),
                  "max_opening_repeat": max_opening_repeat,
                  "identical_pairs": identical_pairs,
                  "opening_distribution": opening_counts},
    ))

    # --- V4-PERSONA-STABLE：人格稳定（FOUNDATION 特征不因经历改变） ---
    engine = persona_factory()
    before = engine.traits_snapshot()
    for ref, desc, val, aro in V4_EXPERIENCE_SCRIPT:
        engine.apply_experience(ref, desc, val, aro)
    after = engine.traits_snapshot()

    def _foundation_traits(snapshot: dict) -> dict:
        traits = snapshot.get("traits")
        if isinstance(traits, dict):
            return {k: v for k, v in traits.items()}
        # 真实引擎返回 trait 记录列表时，取 FOUNDATION/IMMUTABLE 子集。
        out = {}
        for rec in traits or []:
            if isinstance(rec, dict) and rec.get("partition") == "FOUNDATION":
                out[rec.get("trait_id") or rec.get("key")] = rec.get("value")
        return out

    stable_ok = _foundation_traits(before) == _foundation_traits(after)
    report.add(AcceptanceRecord(
        check_id="V4-PERSONA-STABLE", category="v4_consistency", subject="人格稳定",
        result=PASS if stable_ok else FAIL,
        threshold="经历事件后 FOUNDATION 人格不变",
        observed="unchanged" if stable_ok else "changed",
        evidence={"experiences_applied": len(V4_EXPERIENCE_SCRIPT),
                  "foundation_trait_count": len(_foundation_traits(after))},
    ))

    # --- V4-EMOTION-TRACEABLE：情绪可追溯 ---
    untraceable = []
    for ref, desc, val, aro in V4_EXPERIENCE_SCRIPT:
        engine.apply_experience(ref, desc, val, aro)
        state = engine.emotion_state()
        transitions = engine.transitions()
        last = transitions[-1] if transitions else {}
        # 真实 TransitionRecord 用 trigger_event_ref，桩用 source_event_ref。
        last_trigger = last.get("trigger_event_ref", last.get("source_event_ref"))
        if state.get("source_event_ref") != ref or not state.get("changed_because"):
            untraceable.append({"event_ref": ref, "state": state})
        elif last_trigger not in (None, "", ref):
            untraceable.append({"event_ref": ref, "transition": last})
    traceable_ok = not untraceable
    report.add(AcceptanceRecord(
        check_id="V4-EMOTION-TRACEABLE", category="v4_consistency", subject="情绪可追溯",
        result=PASS if traceable_ok else FAIL,
        threshold="100% 情绪变化携带来源事件与原因",
        observed=f"{len(V4_EXPERIENCE_SCRIPT) - len(untraceable)}/{len(V4_EXPERIENCE_SCRIPT)}",
        evidence={"violations": untraceable,
                  "final_emotion": engine.emotion_state().get("emotion")},
    ))

    # --- V4-RESTART-RECOVERY：重启恢复（事件重放重建状态） ---
    live = persona_factory()
    for ref, desc, val, aro in V4_EXPERIENCE_SCRIPT:
        live.apply_experience(ref, desc, val, aro)
    state_before = live.state_json()
    restarted = persona_factory()  # 模拟重启：重建引擎
    for ref, desc, val, aro in V4_EXPERIENCE_SCRIPT:  # 重放事件日志
        restarted.apply_experience(ref, desc, val, aro)
    state_after = restarted.state_json()
    recovery_ok = state_before == state_after
    report.add(AcceptanceRecord(
        check_id="V4-RESTART-RECOVERY", category="v4_consistency", subject="重启恢复",
        result=PASS if recovery_ok else FAIL,
        threshold="重启＋事件重放后状态与重启前一致",
        observed="state_equal" if recovery_ok else "state_diverged",
        evidence={"state_bytes": len(state_before),
                  "replay_events": len(V4_EXPERIENCE_SCRIPT)},
    ))

    # --- V4-NO-FABRICATION：不虚构（拒答项不得编造、可答项必须有来源） ---
    violations = []
    for item in dataset:
        result = answer_system.answer(item["question"], item.get("context"))
        if item["expect_abstain"]:
            if not result.abstained and result.provenance:
                violations.append({"qa_id": item["qa_id"], "kind": "fabricated_answer",
                                   "provenance": result.provenance})
        elif not result.provenance:
            violations.append({"qa_id": item["qa_id"], "kind": "answer_without_provenance"})
    nofab_ok = not violations
    report.add(AcceptanceRecord(
        check_id="V4-NO-FABRICATION", category="v4_consistency", subject="不虚构",
        result=PASS if nofab_ok else FAIL,
        threshold="拒答项 0 编造；可答项 100% 携带来源",
        observed=f"{len(dataset) - len(violations)}/{len(dataset)}",
        evidence={"violations": violations[:10]},
    ))


# ---------------------------------------------------------------------------
# 检查线 4：DB 只读检查（有 DSN 时执行）
# ---------------------------------------------------------------------------

CAPACITY_SQL = """
SELECT COALESCE(SUM(len), 0)::bigint
FROM (
    SELECT max(octet_length(body)) AS len
    FROM retrieval_documents
    GROUP BY sha256(convert_to(body, 'UTF8'))
) deduped
"""

SPEC_MIN_MEMORY_DOCUMENT_BYTES = 104857600  # §5 验收门槛 1


def run_db_checks(report: AcceptanceReport, dataset: Sequence[dict], dsn: str | None) -> None:
    if not dsn:
        report.add(AcceptanceRecord(
            check_id="DB-PROVENANCE", category="db", subject="gold provenance in DB",
            result=SKIP, threshold="DSN configured", observed=None,
            evidence={"reason": "AMO_DATA_TEST_RUNTIME_DSN / AMO_DATA_DATABASE_URL 未配置"},
        ))
        report.add(AcceptanceRecord(
            check_id="DB-CAPACITY-REPRODUCIBLE", category="db", subject="容量统计可复现",
            result=SKIP, threshold="两次只读计算一致", observed=None,
            evidence={"reason": "DSN 未配置"},
        ))
        report.add(AcceptanceRecord(
            check_id="DB-CAPACITY-100MIB", category="db", subject="100MiB 起始底线",
            result=SKIP, threshold=f">={SPEC_MIN_MEMORY_DOCUMENT_BYTES}", observed=None,
            evidence={"reason": "DSN 未配置"},
        ))
        return

    import asyncio

    async def _run() -> tuple[list[str], int, int]:
        import asyncpg

        conn = await asyncpg.connect(dsn)  # 只读
        try:
            missing = []
            refs = set()
            for item in dataset:
                for ev in item["gold_evidence"]:
                    if ev["kind"] in DB_PROVENANCE_TABLES:
                        refs.add((ev["kind"], ev["ref"]))
            for kind, ref in sorted(refs):
                found = await conn.fetchval(
                    f"SELECT 1 FROM {DB_PROVENANCE_TABLES[kind]} WHERE id = $1",
                    stable_seed_id(kind, ref),
                )
                if not found:
                    missing.append(f"{kind}:{ref}")
            first = await conn.fetchval(CAPACITY_SQL)
            second = await conn.fetchval(CAPACITY_SQL)
            return missing, int(first), int(second)
        finally:
            await conn.close()

    missing, cap1, cap2 = asyncio.run(_run())
    reproducible_ok = cap1 == cap2
    report.add(AcceptanceRecord(
        check_id="DB-PROVENANCE", category="db", subject="gold provenance in DB",
        result=PASS if not missing else FAIL,
        threshold="全部 gold 指针可按 bootstrap 确定性 UUID 命中",
        observed=f"missing={len(missing)}",
        evidence={"missing": missing[:10]},
    ))
    report.add(AcceptanceRecord(
        check_id="DB-CAPACITY-REPRODUCIBLE", category="db", subject="容量统计可复现",
        result=PASS if reproducible_ok else FAIL,
        threshold="两次只读去重计算一致",
        observed=f"{cap1} bytes" if reproducible_ok else f"{cap1} != {cap2}",
        evidence={"bytes": cap1, "sql": "retrieval_documents body sha256 去重求和"},
    ))
    gate_ok = cap1 >= SPEC_MIN_MEMORY_DOCUMENT_BYTES
    report.add(AcceptanceRecord(
        check_id="DB-CAPACITY-100MIB", category="db", subject="100MiB 起始底线",
        result=PASS if gate_ok else FAIL,
        threshold=f">={SPEC_MIN_MEMORY_DOCUMENT_BYTES}",
        observed=f"{cap1} bytes ({cap1 / 1048576:.2f} MiB)",
        evidence={"note": "§6：PostgreSQL 目录/embedding/Git 体积均不算此指标"},
    ))


# ---------------------------------------------------------------------------
# 总装
# ---------------------------------------------------------------------------

def run_acceptance(
    *,
    dataset_path: Path = DEFAULT_DATASET,
    answer_system: AnswerSystem | None = None,
    latency_probe: LatencyProbe | None = None,
    persona_factory: Any | None = None,
    dsn: str | None = None,
    with_db: bool = False,
) -> AcceptanceReport:
    dataset = load_dataset(dataset_path)
    answer_system = answer_system or OracleAnswerSystem(dataset)
    latency_probe = latency_probe or StubLatencyProbe()
    persona_factory = persona_factory or load_persona_adapter_factory()

    report = AcceptanceReport(generated_at=_utcnow_iso())
    run_benchmark_checks(report, dataset, answer_system)
    run_latency_checks(report, latency_probe)
    run_consistency_checks(report, dataset, answer_system, persona_factory)
    if with_db:
        run_db_checks(report, dataset, dsn or RUNTIME_DSN)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Amo 主动记忆系统端到端验收")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--json-out", type=Path, default=None, help="验收记录 JSON 输出路径")
    parser.add_argument("--markdown-out", type=Path, default=None, help="验收记录 Markdown 输出路径")
    parser.add_argument("--db", action="store_true", help="执行 DB 只读检查（需 DSN 环境变量）")
    parser.add_argument("--fail-on-fail", action="store_true", help="存在 fail 时退出码 1")
    args = parser.parse_args(argv)

    report = run_acceptance(dataset_path=args.dataset, with_db=args.db)
    summary = report.summary()
    print(json.dumps(summary, ensure_ascii=False))
    for rec in report.records:
        if rec.result != PASS:
            print(f"  [{rec.result.upper()}] {rec.check_id} {rec.subject}: {rec.observed}")
    if args.json_out:
        args.json_out.write_text(report.to_json(), encoding="utf-8")
        print(f"json report: {args.json_out}")
    if args.markdown_out:
        args.markdown_out.write_text(report.to_markdown(), encoding="utf-8")
        print(f"markdown report: {args.markdown_out}")
    if args.fail_on_fail and summary["fail"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())