"""Mainline port of akc/48h-unification tests/test_migrate.py.

Adapted for the merged mainline migration runner: the runner keeps the
world-model advisory lock and adds the akc dynamic discovered/applied/pending
status accounting (001-051 chain).
"""

import hashlib
from types import SimpleNamespace

import pytest

from amo_data.migrate import (
    MigrationStatus,
    format_migration_status,
    inspect_migration_status,
    show_status,
)


class FakeMigrationConnection:
    def __init__(self, *, ledger_exists, rows=()):
        self.ledger_exists = ledger_exists
        self.rows = list(rows)
        self.calls = []

    async def fetchval(self, query):
        self.calls.append(("fetchval", query))
        return self.ledger_exists

    async def fetch(self, query):
        self.calls.append(("fetch", query))
        return self.rows


@pytest.mark.asyncio
async def test_status_on_fresh_database_is_read_only_and_discovers_all_files(tmp_path):
    (tmp_path / "001_first.sql").write_text("SELECT 1;", encoding="utf-8")
    (tmp_path / "002_second.sql").write_text("SELECT 2;", encoding="utf-8")
    conn = FakeMigrationConnection(ledger_exists=False)

    status = await inspect_migration_status(conn, tmp_path)

    assert status.discovered == ("001_first.sql", "002_second.sql")
    assert status.applied == ()
    assert status.pending == ("001_first.sql", "002_second.sql")
    assert status.checksum_mismatches == ()
    assert status.orphaned_ledger_entries == ()
    assert status.ledger_exists is False
    # No execute/DDL method is called; a fresh-database status check is read-only.
    assert [kind for kind, _ in conn.calls] == ["fetchval"]


@pytest.mark.asyncio
async def test_status_counts_applied_pending_and_detects_drift(tmp_path):
    first = tmp_path / "001_first.sql"
    second = tmp_path / "002_second.sql"
    third = tmp_path / "003_third.sql"
    first.write_text("SELECT 1;", encoding="utf-8")
    second.write_text("SELECT 2;", encoding="utf-8")
    third.write_text("SELECT 3;", encoding="utf-8")

    conn = FakeMigrationConnection(
        ledger_exists=True,
        rows=[
            {
                "version": first.name,
                "checksum": hashlib.sha256(first.read_bytes()).hexdigest(),
            },
            {"version": second.name, "checksum": "not-the-current-checksum"},
            {"version": "099_removed.sql", "checksum": "legacy-checksum"},
        ],
    )

    status = await inspect_migration_status(conn, tmp_path)

    assert status.discovered == (
        "001_first.sql",
        "002_second.sql",
        "003_third.sql",
    )
    assert status.applied == ("001_first.sql",)
    assert status.pending == ("003_third.sql",)
    assert status.checksum_mismatches == ("002_second.sql",)
    assert status.orphaned_ledger_entries == ("099_removed.sql",)
    assert status.ledger_exists is True
    assert [kind for kind, _ in conn.calls] == ["fetchval", "fetch"]


def test_status_formatter_reports_dynamic_counts_and_problem_files():
    rendered = format_migration_status(
        MigrationStatus(
            discovered=("001_a.sql", "002_b.sql"),
            applied=("001_a.sql",),
            pending=("002_b.sql",),
            checksum_mismatches=(),
            orphaned_ledger_entries=("000_removed.sql",),
            ledger_exists=True,
        )
    )

    assert "discovered=2 applied=1 pending=1" in rendered
    assert "orphaned_ledger=1 ledger=present" in rendered
    assert "002_b.sql" in rendered
    assert "000_removed.sql" in rendered


@pytest.mark.asyncio
@pytest.mark.skipif(
    not __import__("os").getenv("AMO_DATA_TEST_RUNTIME_DSN"),
    reason="PostgreSQL runtime DSN not configured",
)
async def test_status_command_reports_migrated_postgres_without_writes(
    monkeypatch, capsys
):
    import os

    from amo_data import migrate as migration_module

    runtime_dsn = os.environ["AMO_DATA_TEST_RUNTIME_DSN"]
    monkeypatch.setattr(
        migration_module,
        "get_settings",
        lambda: SimpleNamespace(database_url=runtime_dsn),
    )

    exit_code = await show_status()
    output = capsys.readouterr().out

    assert exit_code == 0
    assert "discovered=" in output
    assert "pending=0" in output
    assert "checksum_mismatch=0" in output
    assert "orphaned_ledger=0" in output
