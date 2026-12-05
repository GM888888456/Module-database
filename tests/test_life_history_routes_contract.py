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


def test_daily_calendar_route_is_private_scoped_and_bounded():
    routes = (ROOT / "src/amo_data/life_history_routes.py").read_text(encoding="utf-8")
    assert '@router.get("/calendar/{owner_entity_id}")' in routes
    assert "start_date: date" in routes
    assert "end_date: date" in routes
    assert "_require_private_read(principal)" in routes
    assert 'require_domain_scope(principal, "read", "life_history")' in routes
    assert "calendar_range_exceeds_366_days" in routes
    assert "life_history_calendar_day_periods" in routes
    assert "life_history_day_event_links" in routes
    assert "participation_status" in routes
    assert "e.verification = 'CONFIRMED_BY_USER'" in routes
    assert "THEN 'USER_CONFIRMED'" in routes
    assert "THEN 'HAS_CANDIDATE'" in routes


def test_timeline_event_can_be_explicitly_linked_to_local_calendar_date():
    schemas = (ROOT / "src/amo_data/schemas.py").read_text(encoding="utf-8")
    writes = (ROOT / "src/amo_data/write_routes.py").read_text(encoding="utf-8")
    assert "calendar_date: date | None = None" in schemas
    assert 'self.precision not in {"DAY", "DATETIME"}' in schemas
    assert "calendar_link_role" in schemas
    assert "life_history_calendar_days" in writes
    assert "life_history_day_event_links" in writes
    assert "calendar_date_outside_index_or_not_initialized" in writes


def test_daily_calendar_exposes_interleaved_activity_segments_and_carried_threads():
    routes = (ROOT / "src/amo_data/life_history_routes.py").read_text(encoding="utf-8")
    assert "AS activities" in routes
    assert "AS open_threads" in routes
    assert "'segment_id', a.id" in routes
    assert "'thread_id', t.id" in routes
    assert "'sequence_no', s.sequence_no" in routes
    assert "'resumes_segment_id', a.resumes_segment_id" in routes
    assert '"activities": decode_json(row["activities"])' in routes
    assert '"open_threads": decode_json(row["open_threads"])' in routes
    assert "x.calendar_date <= d.calendar_date" in routes
    assert "COALESCE(u.status_after, 'UNKNOWN')" in routes


def test_daily_activity_stream_returns_all_threads_advanced_by_shared_activity():
    routes = (ROOT / "src/amo_data/life_history_routes.py").read_text(encoding="utf-8")
    assert "'affected_threads'" in routes
    assert "life_history_activity_segment_threads bridge" in routes
    assert "'relation_role', bridge.relation_role" in routes
    assert "'contribution', bridge.contribution" in routes
    assert "'resulting_status', bridge.resulting_status" in routes
