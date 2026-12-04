from amo_data.main import app
from amo_data.schemas import ContextRetrieveRequest


def test_app_has_core_routes():
    paths = {route.path for route in app.routes}
    assert "/health/live" in paths
    assert "/health/ready" in paths
    assert "/v1/context/retrieve" in paths
    assert "/v1/entities" in paths
    assert "/v1/facts" in paths
    assert "/v1/relationships" in paths
    assert "/v1/timeline" in paths
    assert "/v1/memories" in paths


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
