"""Agent 7：备份/恢复演练（规格 §6“备份、恢复、迁移和索引重建流程”；
INITIAL_MEMORY_REQUIREMENTS §5.9“备份恢复演练通过”）。

流程（对源库全程只读；清理只用 DROP DATABASE / 文件操作，**无任何
DELETE/TRUNCATE**——运行角色本无 DELETE 权限，见 grant_runtime）：

1. ``backup``   pg_dump -Fc 自定义格式导出 → ``output_dir/amo_data_<utc>.dump``；
   同步生成 manifest：每表行数 + 内容 hash（md5 of ordered row hashes）、
   dump 文件 sha256、备份前后 ``pg_current_wal_lsn()``、WAL 归档配置。
2. WAL 归档     记录 ``archive_mode``/``archive_command`` 与当前 WAL 位置；
   可选校验归档目录存在且可写（``--wal-archive-dir``）。
3. ``restore``  演练恢复：CREATE DATABASE <scratch>（需 owner/admin DSN）→
   pg_restore → 逐表比对 manifest 行数/hash → DROP DATABASE <scratch>。
   源库不受任何影响；临时库用后即毁（``--keep-scratch`` 可保留取证）。
4. ``drill``    backup → restore → verify → cleanup 一键演练；
   ``drill_passed`` 以行数/hash 全量一致为准。
5. 观测：备份/恢复时长与结局写入 memory_observability；可选写 audit_events。

用法::

    python -m amo_data.backup_drill drill --output-dir /tmp/amo_backups
    python -m amo_data.backup_drill backup --output-dir /tmp/amo_backups
    python -m amo_data.backup_drill restore --dump f.dump --manifest m.json

DSN 选择：CREATE/DROP DATABASE 需要 owner 权限——优先
``AMO_DATA_MIGRATION_DATABASE_URL``，缺省回退 ``AMO_DATA_DATABASE_URL``
（与 grant_runtime 同一约定）。pg_dump/pg_restore 必须在 PATH 中
（生产环境用 postgres 容器：``docker exec ... pg_dump``）。
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse, urlunparse

import asyncpg

from amo_data.config import get_settings

__all__ = [
    "DEFAULT_TABLES",
    "scratch_database_name",
    "pg_dump_command",
    "pg_restore_command",
    "scratch_dsn_from",
    "row_count_and_hash_sql",
    "build_manifest",
    "compare_manifests",
    "collect_manifest",
    "run_backup",
    "run_restore_drill",
    "run_full_drill",
    "main",
]

DEFAULT_TABLES: tuple[str, ...] = (
    "memory_items",
    "retrieval_documents",
    "facts",
    "memory_events",
    "async_jobs",
    "audit_events",
    "entities",
    "principals",
)

_IDENTIFIER_RE = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")
_DUMP_TIMEOUT_SECONDS = 3600


# ---------------------------------------------------------------------------
# 纯函数：命令构造 / manifest / 比对（可单测，无需 DB）
# ---------------------------------------------------------------------------


def scratch_database_name(prefix: str = "amo_drill") -> str:
    """生成合法且唯一的临时库名（防注入：小写标识符白名单）。"""
    name = (
        f"{prefix}_{datetime.now(timezone.utc):%Y%m%d%H%M%S}_{os.urandom(4).hex()}"
    )
    if not _IDENTIFIER_RE.match(name):
        raise ValueError(f"generated scratch database name is invalid: {name!r}")
    return name


def pg_dump_command(dsn: str, dump_path: str) -> list[str]:
    return ["pg_dump", "-Fc", "--no-password", "-d", dsn, "-f", dump_path]


def pg_restore_command(dsn: str, dump_path: str) -> list[str]:
    return ["pg_restore", "--no-password", "--no-owner", "--no-privileges",
            "-d", dsn, dump_path]


def scratch_dsn_from(admin_dsn: str, scratch_db: str) -> str:
    """把管理 DSN 的库路径替换为临时库（URL 形式 DSN）。"""
    parsed = urlparse(admin_dsn)
    return urlunparse(parsed._replace(path=f"/{scratch_db}"))


def row_count_and_hash_sql(table: str) -> str:
    """每表行数 + 内容 hash：md5(string_agg(每行 md5, 按 hash 排序))。

    排序保证与物理顺序无关的可复现 hash；表大时较慢，演练可接受。
    """
    if not _IDENTIFIER_RE.match(table):
        raise ValueError(f"invalid table identifier: {table!r}")
    return f"""
        SELECT count(*) AS row_count,
               coalesce(md5(string_agg(t.row_hash, '' ORDER BY t.row_hash)), '') AS content_hash
        FROM (SELECT md5(t::text) AS row_hash FROM {table} t) t
    """


def build_manifest(
    *,
    dump_path: str,
    dump_sha256: str,
    dump_bytes: int,
    tables: dict[str, dict[str, Any]],
    wal_lsn_before: str | None,
    wal_lsn_after: str | None,
    wal_archive: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "dump": {
            "path": dump_path,
            "sha256": dump_sha256,
            "bytes": dump_bytes,
        },
        "tables": tables,
        "wal": {
            "lsn_before": wal_lsn_before,
            "lsn_after": wal_lsn_after,
            "archive": wal_archive or {},
        },
    }


def compare_manifests(
    expected: dict[str, dict[str, Any]],
    actual: dict[str, dict[str, Any]],
) -> list[str]:
    """比对恢复库与 manifest；返回差异列表（空 = 演练通过）。"""
    diffs: list[str] = []
    for table, want in sorted(expected.items()):
        if want.get("skipped"):
            continue  # 备份时即不存在的表：恢复库同样缺席属正常。
        got = actual.get(table)
        if got is None:
            diffs.append(f"{table}: missing in restored database")
            continue
        if got.get("skipped"):
            diffs.append(f"{table}: table missing in restored database")
            continue
        if int(got.get("row_count", -1)) != int(want.get("row_count", -2)):
            diffs.append(
                f"{table}: row_count {got.get('row_count')} != {want.get('row_count')}"
            )
        if got.get("content_hash") != want.get("content_hash"):
            diffs.append(f"{table}: content_hash mismatch")
    for table in sorted(actual):
        if table not in expected and not actual[table].get("skipped"):
            diffs.append(f"{table}: unexpected table in restored database")
    return diffs


# ---------------------------------------------------------------------------
# DB 侧：manifest 采集 / 备份 / 恢复演练
# ---------------------------------------------------------------------------


async def _wal_lsn(conn: Any) -> str | None:
    try:
        return await conn.fetchval("SELECT pg_current_wal_lsn()::text")
    except Exception:
        return None  # 只读副本/权限不足时降级。


async def _wal_archive_state(conn: Any) -> dict[str, Any]:
    state: dict[str, Any] = {}
    for setting in ("archive_mode", "archive_command", "wal_level"):
        try:
            state[setting] = await conn.fetchval(f"SHOW {setting}")
        except Exception:
            state[setting] = None
    return state


async def collect_manifest(conn: Any, tables: tuple[str, ...] = DEFAULT_TABLES) -> dict[str, Any]:
    """采集每表行数/hash（只读 SELECT；缺表记录 skipped）。"""
    collected: dict[str, dict[str, Any]] = {}
    for table in tables:
        exists = await conn.fetchval("SELECT to_regclass($1) IS NOT NULL", f"public.{table}")
        if not exists:
            collected[table] = {"skipped": "table_missing"}
            continue
        row = await conn.fetchrow(row_count_and_hash_sql(table))
        collected[table] = {
            "row_count": int(row["row_count"]),
            "content_hash": row["content_hash"],
        }
    return collected


def _sha256_file(path: str) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
            size += len(block)
    return digest.hexdigest(), size


def _tool_version(binary: str) -> str | None:
    try:
        completed = subprocess.run(
            [binary, "--version"], capture_output=True, text=True, timeout=10
        )
        return completed.stdout.strip() or None
    except Exception:
        return None


def _major_number(version_text: str | None) -> int | None:
    match = re.search(r"(\d+)\.\d+", version_text or "")
    return int(match.group(1)) if match else None


async def run_backup(
    dsn: str,
    output_dir: str,
    *,
    tables: tuple[str, ...] = DEFAULT_TABLES,
    wal_archive_dir: str | None = None,
) -> dict[str, Any]:
    """pg_dump 备份 + manifest；对源库只读。"""
    if shutil.which("pg_dump") is None:
        raise RuntimeError("pg_dump not found in PATH (run inside the postgres container)")
    os.makedirs(output_dir, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    dump_path = str(Path(output_dir) / f"amo_data_{stamp}.dump")

    conn = await asyncpg.connect(dsn)
    try:
        server_version = await conn.fetchval("SHOW server_version")
        wal_lsn_before = await _wal_lsn(conn)
        wal_archive = await _wal_archive_state(conn)
        tables_state = await collect_manifest(conn, tables)
        wal_lsn_after = await _wal_lsn(conn)
    finally:
        await conn.close()

    pg_dump_version = _tool_version("pg_dump")
    server_major = _major_number(server_version)
    dump_major = _major_number(pg_dump_version)
    version_mismatch = bool(
        server_major is not None and dump_major is not None and dump_major > server_major
    )

    subprocess.run(
        pg_dump_command(dsn, dump_path),
        check=True,
        capture_output=True,
        timeout=_DUMP_TIMEOUT_SECONDS,
    )
    dump_sha256, dump_bytes = _sha256_file(dump_path)

    if wal_archive_dir is not None:
        archive_path = Path(wal_archive_dir)
        wal_archive["dir_exists"] = archive_path.is_dir()
        wal_archive["dir_writable"] = os.access(archive_path, os.W_OK)

    manifest = build_manifest(
        dump_path=dump_path,
        dump_sha256=dump_sha256,
        dump_bytes=dump_bytes,
        tables=tables_state,
        wal_lsn_before=wal_lsn_before,
        wal_lsn_after=wal_lsn_after,
        wal_archive=wal_archive,
    )
    # 工具/服务端版本记录：pg_dump 客户端主版本高于服务端时，dump 会携带
    # 高版本 GUC 会话设置（如 PG17 的 transaction_timeout），低版本服务端
    # 恢复时报可忽略错误——版本错配必须可见。
    manifest["tools"] = {
        "pg_dump": pg_dump_version,
        "server_version": server_version,
        "version_mismatch": version_mismatch,
    }
    manifest_path = str(Path(output_dir) / f"amo_data_{stamp}.manifest.json")
    with open(manifest_path, "w", encoding="utf-8") as handle:
        json.dump(manifest, handle, ensure_ascii=False, indent=2)
    manifest["manifest_path"] = manifest_path
    return manifest


async def run_restore_drill(
    dump_path: str,
    manifest: dict[str, Any],
    admin_dsn: str,
    *,
    keep_scratch: bool = False,
    tables: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    """临时库恢复 + 行数/hash 校验 + 清理；源库零写入。"""
    if shutil.which("pg_restore") is None:
        raise RuntimeError("pg_restore not found in PATH (run inside the postgres container)")
    scratch = scratch_database_name()
    admin_conn = await asyncpg.connect(admin_dsn)
    try:
        # CREATE DATABASE 不能在事务块内执行；asyncpg 默认自动提交。
        await admin_conn.execute(f'CREATE DATABASE "{scratch}"')
    finally:
        await admin_conn.close()

    result: dict[str, Any] = {
        "scratch_database": scratch,
        "dump_path": dump_path,
        "verified": False,
        "diffs": [],
    }
    try:
        completed = subprocess.run(
            pg_restore_command(scratch_dsn_from(admin_dsn, scratch), dump_path),
            capture_output=True,
            text=True,
            timeout=_DUMP_TIMEOUT_SECONDS,
        )
        restore_stderr = (completed.stderr or "").strip()
        result["pg_restore_version"] = _tool_version("pg_restore")
        if completed.returncode != 0:
            # 版本错配产生的会话设置错误（SET transaction_timeout 等）属
            # “errors ignored”类可容忍警告；恢复完整性由 manifest 行数/hash
            # 校验把关，不以退出码为准。其他错误必须硬失败。
            if "errors ignored on restore" not in restore_stderr:
                raise RuntimeError(
                    f"pg_restore failed (rc={completed.returncode}): "
                    f"{restore_stderr[:500]}"
                )
            result["restore_warnings"] = restore_stderr.splitlines()[:10]
        verify_conn = await asyncpg.connect(scratch_dsn_from(admin_dsn, scratch))
        try:
            table_names = tuple(tables) if tables else tuple(manifest.get("tables", {}))
            actual = await collect_manifest(verify_conn, table_names)
        finally:
            await verify_conn.close()
        expected_tables = manifest.get("tables", {})
        result["diffs"] = compare_manifests(expected_tables, actual)
        result["verified"] = not result["diffs"]
        result["restored_tables"] = {
            name: state for name, state in actual.items() if not state.get("skipped")
        }
    finally:
        if not keep_scratch:
            cleanup_conn = await asyncpg.connect(admin_dsn)
            try:
                try:
                    await cleanup_conn.execute(f'DROP DATABASE "{scratch}" WITH (FORCE)')
                except asyncpg.PostgresError:
                    # PG < 16 无 WITH (FORCE)：回退普通 DROP。
                    await cleanup_conn.execute(f'DROP DATABASE IF EXISTS "{scratch}"')
            finally:
                await cleanup_conn.close()
            result["scratch_dropped"] = True
    return result


async def run_full_drill(
    dsn: str,
    output_dir: str,
    *,
    tables: tuple[str, ...] = DEFAULT_TABLES,
    wal_archive_dir: str | None = None,
    keep_scratch: bool = False,
) -> dict[str, Any]:
    """一键演练：backup → restore → verify → cleanup；返回 drill_passed。"""
    started = time.monotonic()
    manifest = await run_backup(dsn, output_dir, tables=tables, wal_archive_dir=wal_archive_dir)
    restore = await run_restore_drill(
        manifest["dump"]["path"], manifest, dsn, keep_scratch=keep_scratch, tables=tables
    )
    drill_passed = bool(restore.get("verified"))
    duration_ms = round((time.monotonic() - started) * 1000.0, 3)

    from amo_data import memory_observability

    memory_observability.record_metric(
        "memory.backup.drill_ms", duration_ms, kind="latency"
    )
    memory_observability.record_metric(
        "memory.backup.drills",
        kind="counter",
        outcome=(
            memory_observability.OUTCOME_SUCCESS
            if drill_passed
            else memory_observability.OUTCOME_FAILURE
        ),
    )
    if not drill_passed:
        memory_observability.record_dead_letter()  # 演练失败需要人工跟进（告警语义）
    return {
        "drill_passed": drill_passed,
        "duration_ms": duration_ms,
        "manifest_path": manifest.get("manifest_path"),
        "dump_sha256": manifest["dump"]["sha256"],
        "wal": manifest.get("wal"),
        "restore": restore,
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _admin_dsn(explicit: str | None) -> str:
    settings = get_settings()
    return explicit or settings.migration_database_url or settings.database_url


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="amo_data.backup_drill", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    backup = sub.add_parser("backup", help="pg_dump + manifest")
    backup.add_argument("--output-dir", required=True)
    backup.add_argument("--dsn", default=None)
    backup.add_argument("--wal-archive-dir", default=None)

    restore = sub.add_parser("restore", help="restore into scratch DB and verify")
    restore.add_argument("--dump", required=True)
    restore.add_argument("--manifest", required=True)
    restore.add_argument("--dsn", default=None)
    restore.add_argument("--keep-scratch", action="store_true")

    drill = sub.add_parser("drill", help="backup → restore → verify → cleanup")
    drill.add_argument("--output-dir", required=True)
    drill.add_argument("--dsn", default=None)
    drill.add_argument("--wal-archive-dir", default=None)
    drill.add_argument("--keep-scratch", action="store_true")

    args = parser.parse_args(argv)

    async def _run() -> dict[str, Any]:
        if args.command == "backup":
            manifest = await run_backup(
                _admin_dsn(args.dsn), args.output_dir, wal_archive_dir=args.wal_archive_dir
            )
            return {"manifest_path": manifest["manifest_path"],
                    "dump_sha256": manifest["dump"]["sha256"]}
        if args.command == "restore":
            with open(args.manifest, encoding="utf-8") as handle:
                manifest = json.load(handle)
            return await run_restore_drill(
                args.dump, manifest, _admin_dsn(args.dsn), keep_scratch=args.keep_scratch
            )
        return await run_full_drill(
            _admin_dsn(args.dsn), args.output_dir,
            wal_archive_dir=args.wal_archive_dir, keep_scratch=args.keep_scratch,
        )

    result = asyncio.run(_run())
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    if args.command == "drill" and not result.get("drill_passed"):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())