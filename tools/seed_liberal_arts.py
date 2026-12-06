#!/usr/bin/env python3
"""Amo 文科知识画像播种（2026-12-06 用户设定 · GROWTH/SLOW_DRIFT → persona_traits）。

从 seed/life_history/shen_xinmo_liberal_arts.json（record_kind=LIBERAL_ARTS_KNOWLEDGE_PROFILE）
把历史/地理/生物/语文/日语五科 load 进 persona_traits：
  * trait_key = knowledge_<subject>（history/geography/biology/chinese/japanese），
    插件侧 amo_core/liberal_arts.py 按该前缀取用；
  * trait_domain = INTEREST（056 白名单内；与 interest_and_skill_domains 同域）；
  * trait_partition / mutability 取 seed 文件声明（GROWTH / SLOW_DRIFT），
    缺失时兜底同值——她答知识题时的观点/联想/感受允许随经历缓慢漂移；
  * value 携带她自己的理解：level/grounded/her_view（观点）/associations（联想）/
    feeling（感受），日语另带 ability/phrases——这是「不是答复机器」的内容本体；
  * source_ref 指回 canon 文件对应科目锚点，verification 取 seed 声明（USER_CONFIRMED）。

幂等：
  * INSERT … ON CONFLICT (subject_id, trait_key, version) DO NOTHING（复用
    AsyncpgPersonaStateStore.seed_traits）；trait_id 用 uuid5(subject::key::version)
    确定性生成，重跑同值、不重复插入、不覆盖已有版本。
  * 不动 emotion_states / physical_states / expression_styles（那是 seed_persona 的事）。

用法::

    # 计划报告（不连库）
    PYTHONPATH=src python3 tools/seed_liberal_arts.py --dry-run

    # 播种（runtime DSN；缺省取 AMO_DATA_DATABASE_URL）
    PYTHONPATH=src python3 tools/seed_liberal_arts.py --dsn "$RUNTIME_DSN" [--subject 沈心沫]

    # 可选：导出一份画像快照 JSON（插件 liberal_arts 的本地 fail-open 兜底用）
    PYTHONPATH=src python3 tools/seed_liberal_arts.py --export /path/to/snapshot.json
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import uuid
from pathlib import Path
from typing import Any

ROOT = Path(__file__).parents[1]
_SRC = ROOT / "src"
if _SRC.is_dir() and str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from amo_data.persona_state import (  # noqa: E402
    AsyncpgPersonaStateStore,
    TraitRecord,
)

DEFAULT_SUBJECT = "沈心沫"
CANON_DIR = ROOT / "seed" / "life_history"
CANON_NAME = "shen_xinmo_liberal_arts.json"
TRAIT_KEY_PREFIX = "knowledge_"

# 056 trait_domain CHECK 白名单（与 seed_persona 同口径，不得越界）。
ALLOWED_DOMAINS = frozenset({
    "TEMPERAMENT", "HABIT", "INTEREST", "PREFERENCE", "OPINION", "BOUNDARY",
    "VOICE", "RELATIONSHIP", "AGENCY", "WORK", "PRIVACY", "TRUTH",
})
TRAIT_DOMAIN = "INTEREST"

# 科目固定顺序（与 seed 文件 subjects 键对应；缺科不伪造）。
SUBJECT_ORDER = ("history", "geography", "biology", "chinese", "japanese")

# value 里随 trait 走的字段（她自己的理解本体）；日语另有 ability/phrases。
_VALUE_FIELDS = ("name", "level", "grounded", "her_view", "associations", "feeling")
_JP_EXTRA_FIELDS = ("ability", "phrases")


def _load_canon(canon_dir: Path, name: str = CANON_NAME) -> dict[str, Any]:
    return json.loads((canon_dir / name).read_text(encoding="utf-8"))


def _trait_id(subject: str, key: str, version: int = 1) -> str:
    """确定性 uuid5：重跑同值，配合 UNIQUE(subject_id, trait_key, version) 幂等。"""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"amo-persona::{subject}::{key}::v{version}"))


def build_trait_records(
    subject: str, canon_dir: Path = CANON_DIR, name: str = CANON_NAME
) -> list[TraitRecord]:
    """canon → TraitRecord 列表（GROWTH / SLOW_DRIFT / 带 her_view+associations+feeling）。"""
    canon = _load_canon(canon_dir, name)
    partition = str(canon.get("partition") or "GROWTH")
    mutability = str(canon.get("mutability") or "SLOW_DRIFT")
    verification = canon.get("verification")
    source_ref_base = f"seed/life_history/{name}"
    subjects = canon.get("subjects") or {}

    records: list[TraitRecord] = []
    for subj_key in SUBJECT_ORDER:
        entry = subjects.get(subj_key)
        if not isinstance(entry, dict):
            continue  # canon 缺科不伪造
        key = f"{TRAIT_KEY_PREFIX}{subj_key}"
        value: dict[str, Any] = {"subject_key": subj_key}
        for field in _VALUE_FIELDS:
            if field in entry:
                value[field] = entry[field]
        if subj_key == "japanese":
            for field in _JP_EXTRA_FIELDS:
                if field in entry:
                    value[field] = entry[field]
        records.append(TraitRecord(
            trait_id=_trait_id(subject, key),
            subject_id=subject,
            domain=TRAIT_DOMAIN,
            key=key,
            version=1,
            partition=partition,
            mutability=mutability,
            value=value,
            expression_rules={},
            contexts=["KNOWLEDGE_QA"],
            revision=0,
            source_ref=f"{source_ref_base}#{subj_key}",
            verification=str(verification) if verification is not None else None,
        ))
    return records


def plan(subject: str, canon_dir: Path = CANON_DIR) -> dict[str, Any]:
    """不连库的播种计划（dry-run 与单测用）。"""
    records = build_trait_records(subject, canon_dir)
    domains: dict[str, int] = {}
    for record in records:
        domains[record.domain] = domains.get(record.domain, 0) + 1
    return {
        "subject_id": subject,
        "trait_count": len(records),
        "domains": domains,
        "partitions": sorted({r.partition for r in records}),
        "mutabilities": sorted({r.mutability for r in records}),
        "trait_keys": [r.key for r in records],
        "idempotency": "ON CONFLICT (subject_id, trait_key, version) DO NOTHING（重跑不重复插入、不覆盖）",
    }


async def seed_all(
    conn: Any,
    subject: str,
    records: list[TraitRecord],
) -> dict[str, Any]:
    """写入 traits；返回播种摘要（只动 persona_traits，不碰状态表）。"""
    store = AsyncpgPersonaStateStore()
    inserted_traits = await store.seed_traits(conn, records)
    return {
        "subject_id": subject,
        "traits_planned": len(records),
        "traits_inserted": inserted_traits,
        "traits_already_present": len(records) - inserted_traits,
    }


async def _run(dsn: str, subject: str, canon_dir: Path) -> dict[str, Any]:
    import asyncpg

    conn = await asyncpg.connect(dsn=dsn, timeout=15)
    try:
        records = build_trait_records(subject, canon_dir)
        return await seed_all(conn, subject, records)
    finally:
        await conn.close()


def export_snapshot(canon_dir: Path, out_path: Path, name: str = CANON_NAME) -> dict[str, Any]:
    """把 canon 画像导出为快照 JSON（插件 liberal_arts 本地 fail-open 兜底用）。"""
    canon = _load_canon(canon_dir, name)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(canon, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return {"exported": str(out_path), "subjects": sorted((canon.get("subjects") or {}).keys())}


def main(argv: list[str] | None = None) -> int:
    import os

    parser = argparse.ArgumentParser(description="Amo 文科知识画像播种（幂等）")
    parser.add_argument("--dsn", default="", help="PostgreSQL DSN（缺省取 AMO_DATA_DATABASE_URL）")
    parser.add_argument("--subject", default=DEFAULT_SUBJECT)
    parser.add_argument("--canon-dir", default=str(CANON_DIR))
    parser.add_argument("--dry-run", action="store_true", help="只打印计划，不连库")
    parser.add_argument("--export", default="", help="导出画像快照 JSON 到该路径（不连库）")
    args = parser.parse_args(argv)

    canon_dir = Path(args.canon_dir)
    if args.export:
        print(json.dumps(export_snapshot(canon_dir, Path(args.export)), ensure_ascii=False, indent=2))
        return 0
    if args.dry_run:
        print(json.dumps(plan(args.subject, canon_dir), ensure_ascii=False, indent=2))
        return 0

    dsn = args.dsn or os.environ.get("AMO_DATA_DATABASE_URL", "")
    if not dsn:
        parser.error("需要 --dsn 或 AMO_DATA_DATABASE_URL（或改用 --dry-run / --export）")
    summary = asyncio.run(_run(dsn, args.subject, canon_dir))
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())