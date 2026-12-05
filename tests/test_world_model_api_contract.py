from datetime import date
from pathlib import Path

import pytest
from pydantic import ValidationError

from amo_data.main import app
from amo_data.world_routes import KnowledgeClaimCreate, WorldProfileCreate


ROOT = Path(__file__).resolve().parents[1]


def test_world_and_knowledge_routes_are_registered():
    paths = {route.path for route in app.routes}
    assert "/v1/world/profiles" in paths
    assert "/v1/knowledge/acquisition-routes" in paths
    assert "/v1/knowledge/sources" in paths
    assert "/v1/knowledge/concepts" in paths
    assert "/v1/knowledge/claims" in paths
    assert "/v1/knowledge/interpretations" in paths
    assert "/v1/knowledge/learning-logs" in paths
    assert "/v1/knowledge/search" in paths


def test_world_profile_rejects_invalid_coordinates_and_time_ranges():
    with pytest.raises(ValidationError):
        WorldProfileCreate(
            entity_id="00000000-0000-0000-0000-000000000001",
            entity_kind="CITY",
            latitude=91,
            longitude=0,
            source_ref="test:world-profile",
        )
    with pytest.raises(ValidationError):
        WorldProfileCreate(
            entity_id="00000000-0000-0000-0000-000000000001",
            entity_kind="CITY",
            latitude=35,
            longitude=139,
            valid_from=date(2026, 1, 1),
            valid_to=date(2025, 1, 1),
            source_ref="test:world-profile",
        )


def test_claim_schema_keeps_source_and_temporal_applicability_explicit():
    claim = KnowledgeClaimCreate(
        domain="world.geography",
        claim_kind="FACT",
        claim_text="Example source-backed claim",
        source_ids=["00000000-0000-0000-0000-000000000002"],
        valid_from=date(2020, 1, 1),
        verification="UNCONFIRMED",
        source_ref="test:claim",
    )
    assert claim.source_ids
    assert claim.valid_from == date(2020, 1, 1)


def test_knowledge_search_enforces_visibility_and_excludes_unverified_candidates():
    source = (ROOT / "src/amo_data/world_routes.py").read_text(encoding="utf-8")
    search = source[source.index('@router.get("/knowledge/search")'):]
    assert "resolve_read_visibility" in source
    assert "visibility = ANY($2::text[])" in search
    assert "verification = ANY($3::text[])" in search
    assert "'WORLD_PROFILE' AS record_type" in search
    assert "'INTERPRETATION' AS record_type" in search
    assert "'ACQUISITION_ROUTE' AS record_type" in search
    assert "resolve_read_visibility" in search


def test_world_model_migrations_are_ordered_and_budgeted():
    migrations = sorted((ROOT / "migrations").glob("0[12]*_*.sql"))
    names = [path.name for path in migrations]
    assert "018_world_model_knowledge_cognition.sql" in names
    assert "019_world_knowledge_foundation_and_search.sql" in names
    assert "020_knowledge_acquisition_routes_expansion.sql" in names
    assert "021_learning_log_storage_reconciliation.sql" in names
    assert "022_everyday_life_knowledge_routes.sql" in names
    assert "023_curriculum_subject_acquisition_routes.sql" in names
    migration = (ROOT / "migrations/018_world_model_knowledge_cognition.sql").read_text(encoding="utf-8")
    assert "account_knowledge_storage" in migration
    assert "partition text NOT NULL DEFAULT 'GROWTH'" in migration
