#!/usr/bin/env python3
"""Amo v4 人格播种 runner（部署 runbook §5.2 · 生产首次启用 persona 路由用）。

从人设 canon 提取稳定人格特征写入 persona_traits（FOUNDATION partition、
IMMUTABLE、带 source_ref），并初始化 emotion_states / physical_states /
expression_styles 三张默认状态表（calm/steady 中性默认）。

canon → traits 映射：
  * seed/life_history/shen_xinmo_personality.json
      → 14 条人格特征（TEMPERAMENT/AGENCY/RELATIONSHIP/VOICE/PRIVACY/TRUTH/WORK…）；
        canon 的 SOCIAL 域不在 056 trait_domain CHECK 白名单内，映射为 BOUNDARY
        （公开距离与礼节＝公共边界语义）；其余域原样。
  * seed/life_history/shen_xinmo_interests.json
      → 1 条 INTEREST 特征（interest_and_skill_domains）：value 保留 skill_domains
        与 inventory 的采集状态；UNKNOWN 为待采集占位，**不是**确认兴趣（不伪造）。
  * seed/life_history/shen_xinmo_relationship.json
      → 1 条 RELATIONSHIP 特征（core_relationship）：participants +
        relationship_type + canonical_summary（CONFIRMED_BY_USER）。

幂等：
  * traits：INSERT … ON CONFLICT (subject_id, trait_key, version) DO NOTHING；
    trait_id 用 uuid5(subject::key::version) 确定性生成，重跑同值。
  * 三张状态表：ON CONFLICT (subject_id) DO NOTHING——重跑**不覆盖**已被经历
    驱动演化过的状态（情绪/身体/表达一旦有真实经历，播种不得回写默认值）。

用法::

    # 计划报告（不连库）
    PYTHONPATH=src python3 tools/seed_persona.py --dry-run

    # 播种（runtime DSN；部署后由 lead 对生产执行）
    PYTHONPATH=src python3 tools/seed_persona.py --dsn "$RUNTIME_DSN" [--subject 沈心沫]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).parents[1]
_SRC = ROOT / "src"
if _SRC.is_dir() and str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from amo_data.persona_state import (  # noqa: E402
    BASE_INTENSITY,
    EMOTION_BEHAVIOR_EFFECTS,
    MOOD_DEFAULT,
    AsyncpgPersonaStateStore,
    TraitRecord,
)

DEFAULT_SUBJECT = "沈心沫"
CANON_DIR = ROOT / "seed" / "life_history"
SEED_SOURCE_REF = "seed:persona-canon"
INITIAL_CHANGED_BECAUSE = "初始状态，尚无经历事件"

# 056 trait_domain CHECK 白名单（迁移已上生产，不得越界）。
ALLOWED_DOMAINS = frozenset({
    "TEMPERAMENT", "HABIT", "INTEREST", "PREFERENCE", "OPINION", "BOUNDARY",
    "VOICE", "RELATIONSHIP", "AGENCY", "WORK", "PRIVACY", "TRUTH",
})
# canon SOCIAL 域不在白名单 → 公开距离/礼节按公共边界语义归入 BOUNDARY。
DOMAIN_REMAP = {"SOCIAL": "BOUNDARY"}

# 三张状态表的默认行（ON CONFLICT DO NOTHING：不覆盖已演化状态）。
_EMOTION_SQL = """
INSERT INTO emotion_states
    (subject_id, emotion, intensity, mood, mood_pressure, source_event_ref,
     since, last_changed_at, last_decay_at, mood_updated_at,
     changed_because, behavior_effect, revision)
VALUES ($1, 'calm', $2, $3, 0, $4, $5, $5, $5, $5, $6, $7::jsonb, 1)
ON CONFLICT (subject_id) DO NOTHING
"""
_PHYSICAL_SQL = """
INSERT INTO physical_states (subject_id, fatigue, sleep_quality, notes, source_event_ref)
VALUES ($1, 0, NULL, '', $2)
ON CONFLICT (subject_id) DO NOTHING
"""
_EXPRESSION_SQL = """
INSERT INTO expression_styles (subject_id, style, reason, source_ref)
VALUES ($1, 'natural', '', '')
ON CONFLICT (subject_id) DO NOTHING
"""
# 注意：expression_styles.source_ref 留空——非空 source_ref 语义是「手动设定优先」，
# 会永久压过情绪×关系的自动适配；播种初始化行必须留空（自动适配生效）。


def _load_canon(canon_dir: Path, name: str) -> dict[str, Any]:
    return json.loads((canon_dir / name).read_text(encoding="utf-8"))


def _trait_id(subject: str, key: str, version: int = 1) -> str:
    """确定性 uuid5：重跑同值，配合 UNIQUE(subject_id, trait_key, version) 幂等。"""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"amo-persona::{subject}::{key}::v{version}"))


def build_trait_records(subject: str, canon_dir: Path = CANON_DIR) -> list[TraitRecord]:
    """canon → TraitRecord 列表（FOUNDATION / IMMUTABLE / 带 source_ref）。"""
    records: list[TraitRecord] = []

    # 1) 人格 canon：14 条基础人格与语气/边界/隐私/真实性特征。
    personality = _load_canon(canon_dir, "shen_xinmo_personality.json")
    partition = str(personality.get("partition") or "FOUNDATION")
    mutability = str(personality.get("mutability") or "IMMUTABLE")
    verification = personality.get("verification")
    for trait in personality.get("traits") or []:
        key = str(trait["key"])
        domain = DOMAIN_REMAP.get(str(trait["domain"]), str(trait["domain"]))
        records.append(TraitRecord(
            trait_id=_trait_id(subject, key),
            subject_id=subject,
            domain=domain,
            key=key,
            version=1,
            partition=partition,
            mutability=mutability,
            value=dict(trait.get("value") or {}),
            expression_rules=dict(trait.get("rules") or {}),
            contexts=[str(c) for c in (trait.get("contexts") or [])],
            revision=0,
            source_ref=f"seed/life_history/shen_xinmo_personality.json#{key}",
            verification=str(verification) if verification is not None else None,
        ))

    # 2) 兴趣/技能域 canon：保留采集状态；UNKNOWN 占位不伪造成确认兴趣。
    interests = _load_canon(canon_dir, "shen_xinmo_interests.json")
    records.append(TraitRecord(
        trait_id=_trait_id(subject, "interest_and_skill_domains"),
        subject_id=subject,
        domain="INTEREST",
        key="interest_and_skill_domains",
        version=1,
        partition=partition,
        mutability=mutability,
        value={
            "skill_domains": interests.get("skill_domains") or [],
            "inventory": [
                {"domain": item.get("domain"), "status": item.get("status")}
                for item in (interests.get("inventory") or [])
            ],
            "note": "UNKNOWN/PARTIAL 为采集状态；UNKNOWN 是待采集占位，非确认兴趣。",
        },
        expression_rules={},
        contexts=["ALL"],
        revision=0,
        source_ref="seed/life_history/shen_xinmo_interests.json",
        verification=str(interests["confirmed"]) if interests.get("confirmed") else None,
    ))

    # 3) 核心关系 canon：participants + canonical_summary（CONFIRMED_BY_USER）。
    relationship = _load_canon(canon_dir, "shen_xinmo_relationship.json")
    records.append(TraitRecord(
        trait_id=_trait_id(subject, "core_relationship"),
        subject_id=subject,
        domain="RELATIONSHIP",
        key="core_relationship",
        version=1,
        partition=partition,
        mutability=mutability,
        value={
            "relationship_id": relationship.get("relationship_id"),
            "participants": relationship.get("participants") or [],
            "relationship_type": relationship.get("relationship_type"),
            "canonical_summary": relationship.get("canonical_summary"),
        },
        expression_rules={},
        contexts=["RELATIONSHIP", "PRIVATE_CHAT"],
        revision=0,
        source_ref="seed/life_history/shen_xinmo_relationship.json",
        verification="CONFIRMED_BY_USER",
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
        "state_tables": ["emotion_states", "physical_states", "expression_styles"],
        "idempotency": "ON CONFLICT DO NOTHING（traits 按 subject+key+version；状态表按 subject，不覆盖已演化状态）",
    }


async def seed_all(
    conn: Any,
    subject: str,
    records: list[TraitRecord],
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """写入 traits + 初始化三张默认状态表；返回播种摘要。"""
    when = now or datetime.now(timezone.utc)
    store = AsyncpgPersonaStateStore()
    inserted_traits = await store.seed_traits(conn, records)

    await conn.execute(
        _EMOTION_SQL,
        subject,
        BASE_INTENSITY,
        MOOD_DEFAULT,
        SEED_SOURCE_REF,
        when,
        INITIAL_CHANGED_BECAUSE,
        json.dumps(dict(EMOTION_BEHAVIOR_EFFECTS["calm"]), ensure_ascii=False),
    )
    await conn.execute(_PHYSICAL_SQL, subject, SEED_SOURCE_REF)
    await conn.execute(_EXPRESSION_SQL, subject)

    return {
        "subject_id": subject,
        "traits_planned": len(records),
        "traits_inserted": inserted_traits,
        "traits_already_present": len(records) - inserted_traits,
        "states_initialized": ["emotion_states", "physical_states", "expression_styles"],
        "seeded_at": when.isoformat(),
    }


async def _run(dsn: str, subject: str, canon_dir: Path) -> dict[str, Any]:
    import asyncpg

    conn = await asyncpg.connect(dsn=dsn, timeout=15)
    try:
        records = build_trait_records(subject, canon_dir)
        return await seed_all(conn, subject, records)
    finally:
        await conn.close()


def main(argv: list[str] | None = None) -> int:
    import os

    parser = argparse.ArgumentParser(description="Amo v4 人格 canon 播种（幂等）")
    parser.add_argument("--dsn", default="", help="PostgreSQL DSN（缺省取 AMO_DATA_DATABASE_URL）")
    parser.add_argument("--subject", default=DEFAULT_SUBJECT)
    parser.add_argument("--canon-dir", default=str(CANON_DIR))
    parser.add_argument("--dry-run", action="store_true", help="只打印计划，不连库")
    args = parser.parse_args(argv)

    canon_dir = Path(args.canon_dir)
    if args.dry_run:
        print(json.dumps(plan(args.subject, canon_dir), ensure_ascii=False, indent=2))
        return 0

    dsn = args.dsn or os.environ.get("AMO_DATA_DATABASE_URL", "")
    if not dsn:
        parser.error("需要 --dsn 或 AMO_DATA_DATABASE_URL（或改用 --dry-run）")
    summary = asyncio.run(_run(dsn, args.subject, canon_dir))
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())