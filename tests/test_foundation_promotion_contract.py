from pathlib import Path

ROOT = Path(__file__).parents[1]


def test_foundation_promotion_is_scope_checked_and_append_only():
    migration = (ROOT / "migrations/017_verified_memory_foundation_promotion.sql").read_text(encoding="utf-8")
    route = (ROOT / "src/amo_data/write_routes.py").read_text(encoding="utf-8")
    assert "SECURITY DEFINER" in migration
    assert "data:promote:foundation" in migration
    assert "data:confirm:user" in migration
    assert "CONFIRMED_BY_USER" in migration
    assert "source_record.partition <> 'GROWTH'" in migration
    assert "'FOUNDATION','PRIVATE'" in migration
    assert "supersedes_id" in migration
    assert "'SUPERSEDED'" in migration
    assert "UPDATE life_history_period_coverage" in migration
    assert "REVOKE ALL ON FUNCTION promote_confirmed_memory_to_foundation" in migration
    assert "TO amo_data_runtime" in migration
    assert "TO PUBLIC" not in migration
    assert "promote_confirmed_memory_to_foundation" in route
    assert "data:promote:foundation" in route


def test_promotion_preserves_idempotency_and_exposes_sdk_method():
    migration = (ROOT / "migrations/017_verified_memory_foundation_promotion.sql").read_text(encoding="utf-8")
    client = (ROOT / "sdk/python/amo_data_client/client.py").read_text(encoding="utf-8")
    assert "idempotency_key" in migration
    assert "request_hash" in migration
    assert "promote_memory_to_foundation" in client
