from pathlib import Path

ROOT = Path(__file__).parents[1]


def test_period_coverage_routes_are_registered_and_domain_scoped():
    main = (ROOT / "src/amo_data/main.py").read_text(encoding="utf-8")
    routes = (ROOT / "src/amo_data/life_history_routes.py").read_text(encoding="utf-8")
    assert "app.include_router(life_history_router)" in main
    assert '@router.get("/period-coverage/{owner_entity_id}")' in routes
    assert '@router.put("/period-coverage")' in routes
    assert 'require_domain_scope(principal, "read", "life_history")' in routes
    assert 'require_domain_scope(principal, "write", "life_history")' in routes
    assert "_require_private_read(principal)" in routes


def test_period_coverage_confirmation_and_event_link_ownership_are_guarded():
    routes = (ROOT / "src/amo_data/life_history_routes.py").read_text(encoding="utf-8")
    assert '"data:verify:domain:life_history"' in routes
    assert '"data:confirm:user"' in routes
    assert "owner_entity_id = $1" in routes
    assert "AND life_track = $3" in routes
    assert "confirmed_period_coverage_requires_admin_revision" in routes
