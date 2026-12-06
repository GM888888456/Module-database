"""端到端验收 harness 的测试（Agent 6 交付）。

验证 ``tools/amo_acceptance_run.py`` 把 benchmark（44 QA＋§7 指标）、
延迟指标（纠正写入/巩固/索引新鲜度 P95，接口桩＋真实 observability 口径）
与 v4 一致性验收（无模板/人格稳定/情绪可追溯/重启恢复/不虚构）串成
可运行套件，且每条验收产出「检查项 → 结果 → 证据」记录。

对抗桩（模板回复/编造答案/超延迟/重启丢状态）必须被对应检查抓到——
证明 harness 不是只会报绿的摆设。DB 项无 DSN 时 skip。
"""
from __future__ import annotations

import importlib.util
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
TOOLS_PATH = ROOT / "tools/amo_acceptance_run.py"


def _load_harness():
    spec = importlib.util.spec_from_file_location("amo_acceptance_run", TOOLS_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclass 装饰器需要模块已注册
    spec.loader.exec_module(module)
    return module


HARNESS = _load_harness()


def _dataset():
    return HARNESS.load_dataset()


# ---------------------------------------------------------------------------
# 套件结构与记录完整性
# ---------------------------------------------------------------------------

def test_report_covers_all_three_lines_and_every_record_has_evidence():
    report = HARNESS.run_acceptance()
    categories = {rec.category for rec in report.records}
    assert {"benchmark", "latency", "v4_consistency"} <= categories

    metric_names = set(HARNESS.SPEC_BENCHMARK_THRESHOLDS) | {"hallucination_rate"}
    benchmark_metrics = [r for r in report.records
                         if r.category == "benchmark" and r.subject in metric_names]
    assert len(benchmark_metrics) == 7  # 6 项 §7 指标＋幻觉率观察项

    latency = [r for r in report.records if r.category == "latency"]
    assert {r.check_id for r in latency} == {
        "LAT-CORRECTION-WRITE-P95", "LAT-CONSOLIDATION-P95", "LAT-INDEX-FRESHNESS-P95",
    }

    v4 = [r for r in report.records if r.category == "v4_consistency"]
    assert {r.check_id for r in v4} == {
        "V4-NO-TEMPLATE", "V4-PERSONA-STABLE", "V4-EMOTION-TRACEABLE",
        "V4-RESTART-RECOVERY", "V4-NO-FABRICATION",
    }

    # 每条记录：检查项 → 结果 → 证据。
    for rec in report.records:
        assert rec.check_id and rec.subject
        assert rec.result in (HARNESS.PASS, HARNESS.FAIL, HARNESS.SKIP)
        assert isinstance(rec.evidence, dict) and rec.evidence, f"{rec.check_id} 缺证据"


def test_benchmark_section_covers_all_44_qa_items():
    report = HARNESS.run_acceptance()
    dataset = _dataset()
    item_ids = {it["qa_id"] for it in dataset}
    covered = {r.check_id for r in report.records
               if r.category == "benchmark" and r.check_id in item_ids}
    assert covered == item_ids, f"未覆盖: {item_ids - covered}"
    # 每条 QA 记录的证据里带 gold 指针（可追溯）。
    for rec in report.records:
        if rec.category == "benchmark" and rec.check_id in item_ids:
            assert "gold_refs" in rec.evidence


def test_oracle_run_passes_every_check():
    """确定性 oracle 下，三条线全部 pass（harness 管线自验证）。"""
    report = HARNESS.run_acceptance()
    failures = [(r.check_id, r.observed) for r in report.records if r.result == HARNESS.FAIL]
    assert not failures, failures
    summary = report.summary()
    assert summary["fail"] == 0
    assert summary["pass"] >= 44 + 7 + 3 + 5


# ---------------------------------------------------------------------------
# 延迟指标：桩样本＋阈值判定
# ---------------------------------------------------------------------------

def test_latency_thresholds_match_spec_section_7():
    assert HARNESS.LATENCY_THRESHOLDS_SECONDS["correction_write_p95_seconds"] == 60.0
    assert HARNESS.LATENCY_THRESHOLDS_SECONDS["consolidation_p95_minutes"] == 15.0
    assert HARNESS.LATENCY_THRESHOLDS_SECONDS["index_freshness_p95_seconds"] == 120.0


def test_stub_probe_latency_checks_pass():
    report = HARNESS.run_acceptance()
    latency = {r.check_id: r for r in report.records if r.category == "latency"}
    assert all(r.result == HARNESS.PASS for r in latency.values()), latency


def test_broken_probe_latency_checks_are_detected():
    """超阈值探针必须让三条延迟检查全部 fail。"""
    report = HARNESS.run_acceptance(latency_probe=HARNESS.BrokenLatencyProbe())
    latency = {r.check_id: r for r in report.records if r.category == "latency"}
    assert all(r.result == HARNESS.FAIL for r in latency.values()), latency


# ---------------------------------------------------------------------------
# v4 一致性：对抗实现必须被对应检查抓到
# ---------------------------------------------------------------------------

def test_templated_answers_are_detected():
    dataset = _dataset()
    oracle = HARNESS.OracleAnswerSystem(dataset)
    templated = HARNESS.TemplatedAnswerSystem(oracle)
    report = HARNESS.run_acceptance(answer_system=templated)
    v4 = {r.check_id: r for r in report.records if r.category == "v4_consistency"}
    assert v4["V4-NO-TEMPLATE"].result == HARNESS.FAIL
    assert v4["V4-NO-TEMPLATE"].evidence["max_opening_repeat"] > 3


def test_fabricating_answers_are_detected():
    dataset = _dataset()
    oracle = HARNESS.OracleAnswerSystem(dataset)
    fabricator = HARNESS.FabricatingAnswerSystem(oracle)
    report = HARNESS.run_acceptance(answer_system=fabricator)
    v4 = {r.check_id: r for r in report.records if r.category == "v4_consistency"}
    assert v4["V4-NO-FABRICATION"].result == HARNESS.FAIL
    kinds = {v["kind"] for v in v4["V4-NO-FABRICATION"].evidence["violations"]}
    assert "fabricated_answer" in kinds
    # 编造答案同时拉低 benchmark 拒答指标。
    benchmark = {r.check_id: r for r in report.records if r.category == "benchmark"}
    assert benchmark["BM-ABSTAIN_ACCURACY"].result == HARNESS.FAIL
    assert benchmark["BM-HALLUCINATION-RATE"].result == HARNESS.FAIL


def test_restart_state_loss_is_detected():
    dataset = _dataset()
    factory = HARNESS.load_persona_adapter_factory()
    broken = HARNESS.RestartBrokenPersonaAdapter(factory)
    report = HARNESS.run_acceptance(persona_factory=broken)
    v4 = {r.check_id: r for r in report.records if r.category == "v4_consistency"}
    assert v4["V4-RESTART-RECOVERY"].result == HARNESS.FAIL
    assert v4["V4-RESTART-RECOVERY"].observed == "state_diverged"


def test_persona_stability_and_emotion_traceability_with_real_module_shape():
    """人格稳定/情绪可追溯检查对桩与真实引擎形状都成立。"""
    for factory in (
        HARNESS.load_persona_adapter_factory(),
        HARNESS._stub_persona_adapter_factory(
            ROOT / "seed/life_history/shen_xinmo_personality.json"),
    ):
        report = HARNESS.run_acceptance(persona_factory=factory)
        v4 = {r.check_id: r for r in report.records if r.category == "v4_consistency"}
        assert v4["V4-PERSONA-STABLE"].result == HARNESS.PASS
        assert v4["V4-EMOTION-TRACEABLE"].result == HARNESS.PASS


# ---------------------------------------------------------------------------
# 指标函数与 tests/test_active_memory_benchmark.py 的一致性（防口径漂移）
# ---------------------------------------------------------------------------

def test_harness_metrics_match_benchmark_test_module():
    bench_spec = importlib.util.spec_from_file_location(
        "test_active_memory_benchmark", ROOT / "tests/test_active_memory_benchmark.py")
    assert bench_spec and bench_spec.loader
    bench = importlib.util.module_from_spec(bench_spec)
    sys.modules[bench_spec.name] = bench
    bench_spec.loader.exec_module(bench)

    rng = random.Random(20261206)
    for _ in range(200):
        k = rng.choice([1, 5, 10])
        gold = [f"g{i}" for i in range(rng.randint(0, 12))]
        pool = gold + [f"x{i}" for i in range(rng.randint(0, 12))]
        rng.shuffle(pool)
        retrieved = pool[:rng.randint(0, len(pool))]
        assert HARNESS._recall_at_k(gold, retrieved, k) == bench.recall_at_k(gold, retrieved, k)
        assert HARNESS._mrr_at_k(gold, retrieved, k) == bench.mrr_at_k(gold, retrieved, k)
        assert HARNESS._evidence_precision_at_k(gold, retrieved, k) == \
            bench.evidence_precision_at_k(gold, retrieved, k)

    writes = [
        {"logical_key": "a", "outcome": "inserted"},
        {"logical_key": "a", "outcome": "merged_duplicate"},
        {"logical_key": "b", "outcome": "inserted"},
        {"logical_key": "b", "outcome": "silently_duplicated"},
    ]
    assert HARNESS._idempotent_duplicate_rate(writes) == \
        bench.idempotent_duplicate_rate(writes)


def test_harness_thresholds_match_spec_constants():
    bench_spec = importlib.util.spec_from_file_location(
        "test_active_memory_benchmark2", ROOT / "tests/test_active_memory_benchmark.py")
    assert bench_spec and bench_spec.loader
    bench = importlib.util.module_from_spec(bench_spec)
    sys.modules[bench_spec.name] = bench
    bench_spec.loader.exec_module(bench)

    for name, bound in bench.SPEC_THRESHOLDS.items():
        if name in HARNESS.SPEC_BENCHMARK_THRESHOLDS:
            expected = bound.get("min", bound.get("max"))
            assert HARNESS.SPEC_BENCHMARK_THRESHOLDS[name] == expected, name


# ---------------------------------------------------------------------------
# 报告序列化与安全性
# ---------------------------------------------------------------------------

def test_report_json_and_markdown_roundtrip():
    report = HARNESS.run_acceptance()
    payload = json.loads(report.to_json())
    assert payload["summary"]["total"] == len(report.records)
    assert len(payload["records"]) == len(report.records)
    first = payload["records"][0]
    assert {"check_id", "category", "subject", "result", "evidence"} <= set(first)

    markdown = report.to_markdown()
    for rec in report.records:
        assert rec.check_id in markdown


def test_cli_end_to_end_writes_reports(tmp_path):
    json_out = tmp_path / "acceptance.json"
    md_out = tmp_path / "acceptance.md"
    exit_code = HARNESS.main([
        "--json-out", str(json_out), "--markdown-out", str(md_out), "--fail-on-fail",
    ])
    assert exit_code == 0
    payload = json.loads(json_out.read_text(encoding="utf-8"))
    assert payload["summary"]["fail"] == 0
    assert "验收记录" in md_out.read_text(encoding="utf-8")


def test_no_hardcoded_database_credentials_in_harness():
    source = TOOLS_PATH.read_text(encoding="utf-8")
    assert "postgresql://" not in source, "harness 不得硬编码 DSN"
    assert "AMO_DATA_TEST_RUNTIME_DSN" in source  # 只从环境变量读


# ---------------------------------------------------------------------------
# DB 只读检查（无 DSN skip；测试库无传记/语料数据时同样 skip）
# ---------------------------------------------------------------------------

DB_DSN = HARNESS.RUNTIME_DSN


def _dsn_target(dsn: str) -> str:
    """从 DSN 提取数据库名（skip 原因里说明探测的是哪个库）。"""
    tail = dsn.rsplit("@", 1)[-1]
    return tail.split("?", 1)[0].rsplit("/", 1)[-1] or tail


def _db_gold_refs_present(dsn: str) -> tuple[int, int]:
    """探测传记/语料是否真入库：按 bootstrap 确定性 UUID 检查 gold 引用命中数。

    不用泛化行数探测——测试库可能含有与传记语料无关的行（如
    INTEGRATION_TEST facts、其他来源的 retrieval_documents），行数 > 0
    不代表语料入库。只认 benchmark gold 指针本身：0 命中即未入库，
    必须 skip；有命中才跑 DB-PROVENANCE/CAPACITY 断言。

    返回 (命中数, gold 引用总数)。
    """
    import asyncio
    from uuid import NAMESPACE_URL, uuid5

    refs: set[tuple[str, str]] = set()
    for item in HARNESS.load_dataset():
        for ev in item["gold_evidence"]:
            if ev["kind"] in HARNESS.DB_PROVENANCE_TABLES:
                refs.add((ev["kind"], ev["ref"]))

    async def _probe() -> int:
        import asyncpg

        conn = await asyncpg.connect(dsn)
        try:
            present = 0
            for kind, ref in sorted(refs):
                row_id = uuid5(NAMESPACE_URL, f"amo:authorized-biography:{kind}:{ref}")
                table = HARNESS.DB_PROVENANCE_TABLES[kind]
                if await conn.fetchval(f"SELECT 1 FROM {table} WHERE id = $1", row_id):
                    present += 1
            return present
        finally:
            await conn.close()

    return asyncio.run(_probe()), len(refs)


def test_db_checks_skip_without_dsn():
    report = HARNESS.run_acceptance(with_db=True, dsn=None)
    db_records = [r for r in report.records if r.category == "db"]
    assert len(db_records) == 3
    if not DB_DSN:
        assert all(r.result == HARNESS.SKIP for r in db_records)


def test_db_checks_run_readonly_with_dsn():
    import pytest

    if not DB_DSN:
        pytest.skip("PostgreSQL DSN not configured (read-only acceptance checks)")
    present, total = _db_gold_refs_present(DB_DSN)
    if present == 0:
        pytest.skip(
            f"库 '{_dsn_target(DB_DSN)}' 中 gold 引用 0/{total} 命中："
            "传记/语料未入库，e2e DB 验收跳过，不计回归"
        )
    report = HARNESS.run_acceptance(with_db=True, dsn=DB_DSN)
    db_records = {r.check_id: r for r in report.records if r.category == "db"}
    assert db_records["DB-PROVENANCE"].result == HARNESS.PASS
    assert db_records["DB-CAPACITY-REPRODUCIBLE"].result == HARNESS.PASS
    # 100MiB 门槛如实记录（语料入库完整前为 known-gap，不阻塞本测试）。
    gate = db_records["DB-CAPACITY-100MIB"]
    assert gate.result in (HARNESS.PASS, HARNESS.FAIL)
    assert gate.observed