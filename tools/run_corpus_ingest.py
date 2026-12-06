#!/usr/bin/env python3
"""Amo 语料导入 runner（Sprint 3 ingestion · 生产 runner）。

读 ``corpus_staging/memory_corpus_manifest.csv``，幂等导入生产库
``retrieval_documents``（partition=GROWTH）。支持 checkpoint 断点续跑、
审计（audit_events）、可撤回（revoke/takedown）。

双 DSN（与 grant_runtime 权限模型一致）：
  * ingest（INSERT/UPDATE/审计 INSERT）-> runtime DSN
    （``--runtime-dsn`` 或 ``AMO_DATA_DATABASE_URL`` / ``AMO_DATA_TEST_RUNTIME_DSN``）；
    runtime 角色无 DELETE 权限，故导入只写入、不删除。
  * revoke/takedown（DELETE ＋ ``ALTER TABLE DISABLE TRIGGER``）-> owner DSN
    （``--owner-dsn`` 或 ``AMO_DATA_MIGRATION_DATABASE_URL``）；DISABLE TRIGGER 需 owner，
    DELETE 权限仅 owner 有。未提供 owner DSN 时回退 runtime 并告警（可能因权限被拒）。

推荐流程（先小批后全量，**先 dry-run 不写库**）：
  1. 纯规划报告（不连库）：  ``--staging DIR --dry-run``
  2. 小批验证（仍不写库）：  ``--staging DIR --dry-run --limit 50``
     （如给 ``--runtime-dsn`` 则只读核对库中已有哈希，报告净新增）
  3. 全量导入（写 runtime 库）：``--staging DIR --runtime-dsn DSN [--limit N]``
  4. 撤回某来源（owner）：    ``--revoke-source URI --owner-dsn DSN``

用法::

    PYTHONPATH=src python3 tools/run_corpus_ingest.py --staging amo/corpus_staging --dry-run
    PYTHONPATH=src python3 tools/run_corpus_ingest.py --staging DIR --runtime-dsn "$RUNTIME" --limit 50
    PYTHONPATH=src python3 tools/run_corpus_ingest.py --staging DIR --runtime-dsn "$RUNTIME"
    PYTHONPATH=src python3 tools/run_corpus_ingest.py --revoke-source "$URI" --owner-dsn "$OWNER"
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).parents[1]
_SRC = ROOT / "src"
if _SRC.is_dir() and str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from amo_data import corpus_ingest as ci  # noqa: E402

DEFAULT_STAGING = os.environ.get("AMO_CORPUS_STAGING", str(ROOT.parent / "corpus_staging"))
DEFAULT_CHECKPOINT_NAME = ".corpus_ingest_checkpoint.json"


# --------------------------------------------------------------------------- #
# DSN 解析（绝不硬编码；与 amo_acceptance_run.py 约定一致）
# --------------------------------------------------------------------------- #

def resolve_runtime_dsn(cli: str | None) -> str | None:
    return (cli or os.environ.get("AMO_DATA_DATABASE_URL")
            or os.environ.get("AMO_DATA_TEST_RUNTIME_DSN"))


def resolve_owner_dsn(cli: str | None) -> str | None:
    return cli or os.environ.get("AMO_DATA_MIGRATION_DATABASE_URL")


# --------------------------------------------------------------------------- #
# dry-run 报告（纯规划；行数 / bytes / 分域 / 认识论分布）
# --------------------------------------------------------------------------- #

def build_dry_run_report(rows: list[ci.ManifestRow], staging_root: Path,
                         existing: ci.ExistingHashes | None = None,
                         limit: int | None = None) -> dict[str, Any]:
    plan = ci.plan_ingest(
        rows,
        existing=existing or ci.ExistingHashes(),
        checkpoint=None,
        body_resolver=lambda row: ci.resolve_body(row, staging_root),
        limit=limit,
    )
    inserts = [p for p in plan if p.action == "insert" and p.record is not None]
    total_bytes = 0
    by_domain: dict[str, dict[str, int]] = {}
    by_epistemic: dict[str, int] = {}
    by_sensitivity: dict[str, int] = {}
    for p in inserts:
        rec = p.record
        nbytes = len(rec.body.encode("utf-8"))
        total_bytes += nbytes
        dom = by_domain.setdefault(rec.domain, {"documents": 0, "bytes": 0})
        dom["documents"] += 1
        dom["bytes"] += nbytes
        by_epistemic[rec.epistemic_status] = by_epistemic.get(rec.epistemic_status, 0) + 1
        by_sensitivity[rec.sensitivity] = by_sensitivity.get(rec.sensitivity, 0) + 1
    skipped: dict[str, int] = {}
    for p in plan:
        if p.action != "insert":
            skipped[p.action] = skipped.get(p.action, 0) + 1

    # 基于 manifest 元数据的估算：不依赖正文文件是否落盘，始终可报告
    # （暂存区重建期间 normalized/ 可能暂缺，此时 would_insert=0 但估算仍有效）。
    kept_rows = [r for r in rows if (r.dedup_status or "") in ci.INGESTIBLE_DEDUP_STATUSES]

    def _row_bytes(r: ci.ManifestRow) -> int:
        for field in (r.normalized_bytes, r.deduplicated_bytes, r.raw_bytes):
            try:
                if field:
                    return int(field)
            except (TypeError, ValueError):
                continue
        return 0

    manifest_bytes = sum(_row_bytes(r) for r in kept_rows)
    manifest_by_domain: dict[str, dict[str, int]] = {}
    for r in kept_rows:
        dom = ci.derive_domain(r)
        entry = manifest_by_domain.setdefault(dom, {"documents": 0, "bytes": 0})
        entry["documents"] += 1
        entry["bytes"] += _row_bytes(r)

    return {
        "manifest_documents": len(rows),
        "manifest_kept": len(kept_rows),
        "manifest_estimated_bytes": manifest_bytes,
        "manifest_estimated_mib": round(manifest_bytes / 1048576, 3),
        "manifest_by_domain": dict(sorted(manifest_by_domain.items(), key=lambda kv: -kv[1]["bytes"])),
        "ready_would_insert": len(inserts),
        "ready_estimated_body_bytes": total_bytes,
        "ready_estimated_body_mib": round(total_bytes / 1048576, 3),
        "by_domain": dict(sorted(by_domain.items(), key=lambda kv: -kv[1]["bytes"])),
        "by_epistemic_status": dict(sorted(by_epistemic.items(), key=lambda kv: -kv[1])),
        "by_sensitivity": by_sensitivity,
        "skipped": skipped,
        "limit": limit,
    }


# --------------------------------------------------------------------------- #
# 编排
# --------------------------------------------------------------------------- #

async def _run_ingest_async(args: argparse.Namespace, rows: list[ci.ManifestRow],
                            runtime_dsn: str) -> dict[str, Any]:
    import asyncpg

    staging_root = Path(args.staging)
    checkpoint = ci.Checkpoint.load(
        Path(args.checkpoint) if args.checkpoint else staging_root / DEFAULT_CHECKPOINT_NAME)
    conn = await asyncpg.connect(runtime_dsn)
    try:
        # dry-run + DSN：只读核对库中已有哈希，报告净新增（不写库）。
        if args.dry_run:
            existing = await ci.fetch_existing_hashes(conn)
            report = build_dry_run_report(rows, staging_root, existing=existing, limit=args.limit)
            report["mode"] = "dry-run(net-of-db)"
            return report
        summary = await ci.run_ingest(
            conn, rows, staging_root=staging_root, checkpoint=checkpoint,
            limit=args.limit, dry_run=False, audit=True)
        return {"mode": "ingest", **summary.as_dict(),
                "checkpoint": str(checkpoint.path) if checkpoint.path else None}
    finally:
        await conn.close()


async def _run_revoke_async(args: argparse.Namespace, owner_dsn: str | None,
                            runtime_dsn: str | None) -> dict[str, Any]:
    import asyncpg

    dsn = owner_dsn or runtime_dsn
    if not dsn:
        raise SystemExit("revoke/takedown requires --owner-dsn (or AMO_DATA_MIGRATION_DATABASE_URL)")
    if not owner_dsn:
        print("WARNING: no owner DSN; falling back to runtime DSN — DELETE/DISABLE TRIGGER "
              "may be rejected (runtime role lacks DELETE).", file=sys.stderr)
    conn = await asyncpg.connect(dsn)
    try:
        if args.revoke_source:
            deleted = await ci.run_revoke_source(conn, args.revoke_source)
            return {"mode": "revoke", "source_uri": args.revoke_source, "deleted": deleted}
        deleted = await ci.run_takedown(conn, document_id=args.takedown,
                                        content_hash=args.takedown_hash,
                                        source_uri=args.takedown_uri)
        return {"mode": "takedown", "target": args.takedown or args.takedown_hash or args.takedown_uri,
                "deleted": deleted}
    finally:
        await conn.close()


async def _amain(args: argparse.Namespace) -> int:
    staging_root = Path(args.staging)
    manifest_path = staging_root / "memory_corpus_manifest.csv"
    if not manifest_path.exists():
        raise SystemExit(f"manifest not found: {manifest_path}")
    rows = ci.load_manifest(manifest_path)

    runtime_dsn = resolve_runtime_dsn(args.runtime_dsn)
    owner_dsn = resolve_owner_dsn(args.owner_dsn)

    # 撤回 / 下架：走 owner 连接。
    if args.revoke_source or args.takedown or args.takedown_hash or args.takedown_uri:
        result = await _run_revoke_async(args, owner_dsn, runtime_dsn)
    elif not runtime_dsn:
        # 无 DSN：纯规划 dry-run 报告（不连库、零生产接触）。
        result = build_dry_run_report(rows, staging_root, limit=args.limit)
        result["mode"] = "dry-run(plan-only,no-db)"
        result["manifest"] = str(manifest_path)
    else:
        result = await _run_ingest_async(args, rows, runtime_dsn)

    rendered = json.dumps(result, ensure_ascii=False, indent=1)
    print(rendered)
    if args.report_json:
        Path(args.report_json).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report_json).write_text(rendered, encoding="utf-8")
        print(f"[report written to {args.report_json}]", file=sys.stderr)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Amo corpus ingestion production runner")
    parser.add_argument("--staging", default=DEFAULT_STAGING, help="corpus_staging 目录")
    parser.add_argument("--runtime-dsn", default=None,
                        help="runtime DSN（ingest；缺省读 AMO_DATA_DATABASE_URL/AMO_DATA_TEST_RUNTIME_DSN）")
    parser.add_argument("--owner-dsn", default=None,
                        help="owner DSN（revoke/takedown；缺省读 AMO_DATA_MIGRATION_DATABASE_URL）")
    parser.add_argument("--checkpoint", default=None, help="断点续跑 checkpoint 路径")
    parser.add_argument("--limit", type=int, default=None, help="本次最多入库条数（小批验证）")
    parser.add_argument("--dry-run", action="store_true", help="只规划/只读核对，不写库")
    parser.add_argument("--report-json", default=None, help="把报告写入 JSON 文件")
    parser.add_argument("--revoke-source", default=None, help="撤回该 source_uri 的全部文档（owner）")
    parser.add_argument("--takedown", default=None, help="下架单文档（document_id）")
    parser.add_argument("--takedown-hash", default=None, help="下架单文档（content_sha256）")
    parser.add_argument("--takedown-uri", default=None, help="下架单文档（source_uri）")
    args = parser.parse_args(argv)
    return asyncio.run(_amain(args))


if __name__ == "__main__":
    raise SystemExit(main())