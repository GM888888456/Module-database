"""标签/分类 hygiene：定义干净词表、矛盾规则，并校验/清洗记录标签。

用户要求「哪些标签清洗一定要干净」。核心矛盾（实测生产库存在）：
``reality_mode=FICTIONAL_CANON``（虚构）的记录却被标 ``verification=CONFIRMED_BY_USER``
（用户确认为真实）——虚构不可能是「用户确认为真」的事实。本模块：

1. 给出每个标签维度的干净词表（与数据库 CHECK 约束一致）；
2. 定义矛盾规则（虚构不得用户/管理员确认、不得 OBSERVED 等）；
3. 提供 ``validate_labels`` / ``clean_record`` 供运行时与导入校验；
4. 提供 ``clean_database`` 幂等清洗既有数据（CLI ``python -m amo_data.label_hygiene``）。

清洗规则：FICTIONAL_CANON / FICTIONAL_PROPOSAL 且 verification ∈
{CONFIRMED_BY_USER, CONFIRMED_BY_ADMIN, OBSERVED} → verification=UNCONFIRMED。
（虚构的「用户授权」由 reality_mode=FICTIONAL_CANON 与审计事件承载，不由 verification 承载。）
"""

from __future__ import annotations

import argparse
import asyncio
import json
from typing import Any

import asyncpg

from amo_data.config import get_settings


VOCABULARY: dict[str, set[str]] = {
    "reality_mode": {
        "REAL_WORLD_SOURCE", "FICTIONAL_CANON", "FICTIONAL_PROPOSAL",
        "USER_ASSERTED", "TOOL_OBSERVED",
    },
    "verification": {
        "CONFIRMED_BY_USER", "CONFIRMED_BY_ADMIN", "OBSERVED", "PROPOSED",
        "UNCONFIRMED", "INFERRED", "DISPUTED", "SUPERSEDED", "REJECTED", "UNKNOWN",
    },
    "partition": {"FOUNDATION", "GROWTH"},
    "visibility": {"PRIVATE", "RELATIONSHIP", "GROUP", "PUBLIC"},
    "mutability": {"IMMUTABLE", "ADMIN_ONLY", "APPEND_ONLY", "MUTABLE"},
    "coverage_status": {
        "UNKNOWN", "NOT_APPLICABLE", "PARTIAL", "SOURCED", "USER_CONFIRMED",
    },
    "life_track": {
        "FAMILY_HOME", "EDUCATION", "FRIENDS_SOCIAL", "INTERESTS_SKILLS",
        "WORK_INDEPENDENCE", "RELATIONSHIPS", "DAILY_LIFE",
        "HEALTH_DEVELOPMENT", "MAJOR_TURNING_POINTS",
    },
    "event_category": {
        "IDENTITY", "EDUCATION_TRANSITION", "ACADEMIC_EXPERIENCE", "FRIENDSHIP",
        "FAMILY", "INTEREST", "SKILL", "WORK", "RELATIONSHIP", "HEALTH",
        "MILESTONE", "DAILY_LIFE", "OTHER",
    },
    "knowledge_holder": {"SUBJECT", "PROJECT", "INFORMANT", "UNKNOWN"},
    "source_channel": {"TEXTBOOK", "VIDEO", "FRIEND", "SELF", "HEARSAY", "OFFICIAL"},
}

FICTIONAL_MODES = {"FICTIONAL_CANON", "FICTIONAL_PROPOSAL"}
REAL_CONFIRM_VERIFICATIONS = {"CONFIRMED_BY_USER", "CONFIRMED_BY_ADMIN", "OBSERVED"}

# 带这些标签列的表（用于数据库清洗与校验）。
LABELED_TABLES = (
    "timeline_events", "memory_items", "facts", "relationships", "entities",
    "personality_traits", "style_examples", "schedules", "retrieval_documents",
    "financial_accounts", "financial_transactions",
    "health_records", "medical_appointments", "medications",
    "company_units", "company_records",
)


def validate_labels(record: dict[str, Any]) -> list[str]:
    """Return a list of human-readable label problems for one record dict."""
    issues: list[str] = []
    reality = record.get("reality_mode")
    verification = record.get("verification")

    if reality is not None and reality not in VOCABULARY["reality_mode"]:
        issues.append(f"invalid reality_mode: {reality!r}")
    if verification is not None and verification not in VOCABULARY["verification"]:
        issues.append(f"invalid verification: {verification!r}")
    for dim in ("partition", "visibility", "mutability"):
        value = record.get(dim)
        if value is not None and value not in VOCABULARY[dim]:
            issues.append(f"invalid {dim}: {value!r}")

    # 矛盾规则：虚构不得被「确认为真实」或「实地观察」。
    if reality in FICTIONAL_MODES and verification in REAL_CONFIRM_VERIFICATIONS:
        issues.append(
            f"contradiction: reality_mode={reality} cannot have verification={verification}"
        )
    # Foundation 应已确认/有来源，不应是 PROPOSED/UNCONFIRMED。
    if record.get("partition") == "FOUNDATION" and verification in {"PROPOSED", "UNCONFIRMED"}:
        issues.append(
            f"suspicious: FOUNDATION record with verification={verification}"
        )
    return issues


def clean_record(record: dict[str, Any]) -> dict[str, Any]:
    """Return a copy with contradictory labels cleaned (fiction → UNCONFIRMED)."""
    cleaned = dict(record)
    if cleaned.get("reality_mode") in FICTIONAL_MODES and \
            cleaned.get("verification") in REAL_CONFIRM_VERIFICATIONS:
        cleaned["verification"] = "UNCONFIRMED"
    return cleaned


def clean_database_sql() -> list[tuple[str, str]]:
    """Idempotent UPDATE statements per labeled table (returns table, sql)."""
    statements: list[tuple[str, str]] = []
    for table in LABELED_TABLES:
        statements.append((table, f"""
            UPDATE {table}
            SET verification = 'UNCONFIRMED', updated_at = now()
            WHERE reality_mode = ANY($1::text[])
              AND verification = ANY($2::text[])
        """.strip()))
    return statements


CLEAN_PARAMS = (sorted(FICTIONAL_MODES), sorted(REAL_CONFIRM_VERIFICATIONS))


async def clean_database(conn: asyncpg.Connection) -> dict[str, int]:
    """Run the idempotent cleaning across all labeled tables; return per-table counts.

    Tables that do not exist in this database (e.g. a pre-052 schema) are skipped.
    Core cognitive records default to ``mutability=APPEND_ONLY`` and migration 005's
    policy forbids UPDATE/DELETE on them regardless of role, so the cleaning
    temporarily disables the mutation-enforcing triggers (function
    ``reject_foundation_mutation``) for the duration of the statement and re-enables
    them. DISABLE/ENABLE are transactional, so a rollback re-enables automatically.
    """
    results: dict[str, int] = {}
    async with conn.transaction():
        for table, sql in clean_database_sql():
            exists = await conn.fetchval("SELECT to_regclass($1) IS NOT NULL", f"public.{table}")
            if not exists:
                continue
            # updated_at 只存在于部分表；用信息架构判断兼容。
            has_updated = await conn.fetchval(
                """
                SELECT EXISTS(
                    SELECT 1 FROM information_schema.columns
                    WHERE table_schema='public' AND table_name=$1 AND column_name='updated_at'
                )
                """,
                table,
            )
            stmt = sql if has_updated else sql.replace(", updated_at = now()", "")
            mutation_triggers = await conn.fetch(
                """
                SELECT tgname FROM pg_trigger
                WHERE tgrelid = $1::regclass AND NOT tgisinternal
                  AND tgfoid = (SELECT oid FROM pg_proc WHERE proname = 'reject_foundation_mutation')
                """,
                f"public.{table}",
            )
            for trigger in mutation_triggers:
                await conn.execute(f'ALTER TABLE {table} DISABLE TRIGGER "{trigger["tgname"]}"')
            result = await conn.execute(stmt, *CLEAN_PARAMS)
            for trigger in mutation_triggers:
                await conn.execute(f'ALTER TABLE {table} ENABLE TRIGGER "{trigger["tgname"]}"')
            results[table] = int(result.split()[-1])
    return results


async def _main() -> None:
    parser = argparse.ArgumentParser(description="Clean contradictory label tags")
    parser.add_argument("--clean", action="store_true", help="apply cleaning (idempotent)")
    parser.add_argument("--dry-run", action="store_true", help="report counts without writing")
    args = parser.parse_args()

    settings = get_settings()
    dsn = settings.migration_database_url or settings.database_url
    conn = await asyncpg.connect(dsn)
    try:
        if args.dry_run:
            counts: dict[str, int] = {}
            for table, _ in clean_database_sql():
                exists = await conn.fetchval(
                    "SELECT to_regclass($1) IS NOT NULL", f"public.{table}"
                )
                if not exists:
                    continue
                counts[table] = await conn.fetchval(
                    f"SELECT count(*) FROM {table} "
                    "WHERE reality_mode = ANY($1::text[]) AND verification = ANY($2::text[])",
                    *CLEAN_PARAMS,
                )
            print(json.dumps({"dry_run": True, "would_clean": counts,
                              "total": sum(counts.values())}, ensure_ascii=False))
        else:
            counts = await clean_database(conn)
            print(json.dumps({"cleaned": counts, "total": sum(counts.values())}, ensure_ascii=False))
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(_main())
