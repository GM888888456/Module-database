from amo_data.main import app
from amo_data.routes import router as read_router
from amo_data.write_routes import router as write_router
from amo_data.schemas import ContextRetrieveRequest


def test_app_has_core_routes():
    paths = set(app.openapi()["paths"])
    assert "/health/live" in paths
    assert "/health/ready" in paths
    assert "/v1/context/retrieve" in paths
    assert "/v1/entities" in paths
    assert "/v1/facts" in paths
    assert "/v1/relationships" in paths
    assert "/v1/timeline" in paths
    assert "/v1/memories" in paths
    assert "/v1/schedules" in paths
    assert "/v1/schedules/{schedule_id}" in paths
    assert "/v1/jobs" in paths
    assert "/v1/jobs/claim" in paths
    assert "/v1/jobs/{job_id}/heartbeat" in paths
    assert "/v1/jobs/{job_id}/complete" in paths
    assert "/v1/jobs/{job_id}/fail" in paths
    assert "/v1/records/{record_type}/{record_id}/verification" in paths
    assert "/v1/life-history/coverage/initialize" in paths
    assert "/v1/life-history/coverage/{owner_entity_id}" in paths
    assert "/v1/life-history/coverage" in paths
    assert "/v1/jobs/{job_id}/heartbeat" in paths


def test_context_request_rejects_invalid_time_range():
    try:
        ContextRetrieveRequest(
            query="timeline",
            time_from="2026-12-02T00:00:00Z",
            time_to="2026-12-01T00:00:00Z",
        )
    except ValueError:
        return
    raise AssertionError("invalid time range was accepted")


def test_context_request_bounds_result_limit():
    try:
        ContextRetrieveRequest(query="profile", limit=500)
    except ValueError:
        return
    raise AssertionError("oversized result limit was accepted")



def test_memory_create_route_is_registered_once_and_uses_idempotent_handler():
    routes = [
        route for router in (read_router, write_router)
        for route in router.routes
        if getattr(route, "path", None) == "/v1/memories"
        and "POST" in (getattr(route, "methods", set()) or set())
    ]
    assert len(routes) == 1
    assert routes[0].endpoint.__module__ == "amo_data.write_routes"



def test_group_context_request_requires_group_entity_anchor():
    import pytest
    from uuid import uuid4

    with pytest.raises(ValueError, match="requires scope_entity_id"):
        ContextRetrieveRequest(query="group memory", scope_type="GROUP")
    request = ContextRetrieveRequest(
        query="group memory", scope_type="GROUP", scope_entity_id=uuid4(),
        visibility=["GROUP", "PUBLIC"],
    )
    assert request.scope_type == "GROUP"
    assert request.scope_entity_id is not None


def test_context_request_accepts_life_history_filters_and_validates_age_range():
    import pytest

    request = ContextRetrieveRequest(
        query="university memories",
        life_stages=["UNIVERSITY"],
        life_tracks=["EDUCATION"],
        event_categories=["ACADEMIC_EXPERIENCE"],
        age_month_from=216,
        age_month_to=263,
    )
    assert request.life_stages == ["UNIVERSITY"]
    assert request.life_tracks == ["EDUCATION"]

    with pytest.raises(ValueError, match="age_month_to"):
        ContextRetrieveRequest(
            query="bad age window",
            age_month_from=240,
            age_month_to=220,
        )
