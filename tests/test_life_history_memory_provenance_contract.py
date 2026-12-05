from pathlib import Path

ROOT = Path(__file__).parents[1]


def test_event_model_keeps_people_time_and_causal_edges_structured():
    sql = (ROOT / "migrations/032_life_history_event_people_causality_dependencies.sql").read_text(encoding="utf-8")
    assert "CREATE TABLE life_history_event_time_bounds" in sql
    assert "CREATE TABLE life_history_event_people" in sql
    assert "CREATE TABLE life_history_event_causality" in sql
    assert "'INITIATOR'" in sql and "'WITNESS'" in sql and "'AFFECTED_PERSON'" in sql
    assert "'DIRECT_CAUSE'" in sql and "'CONTRIBUTING_CAUSE'" in sql
    assert "causal or temporal event graph cannot contain a directed cycle" in sql
    assert "do not fabricate" in sql


def test_memory_supports_firsthand_secondhand_and_public_research():
    sql = (ROOT / "migrations/033_life_history_multi_perspective_memory.sql").read_text(encoding="utf-8")
    assert "CREATE TABLE life_history_knowledge_sources" in sql
    assert "CREATE TABLE life_history_memory_acquisitions" in sql
    assert "CREATE TABLE life_history_event_source_links" in sql
    assert "CREATE TABLE life_history_fact_source_links" in sql
    for channel in (
        "PERSONAL_EXPERIENCE", "TOLD_BY_PERSON", "WEB_SEARCH", "READING",
        "NEWS_MEDIA", "OFFICIAL_DOCUMENT", "CHAT_MESSAGE", "CROSS_SOURCE_SYNTHESIS",
    ):
        assert f"'{channel}'" in sql
    for perspective in ("FIRST_PERSON", "SECOND_HAND", "THIRD_PARTY_REPORT", "PUBLIC_INFORMATION", "DOCUMENTARY", "INFERRED"):
        assert f"'{perspective}'" in sql
    assert "memory acquisition and knowledge source owner mismatch" in sql
    assert "event source links must share owner" in sql


def test_daily_event_retrieval_exposes_people_and_memory_provenance():
    route = (ROOT / "src/amo_data/life_history_routes.py").read_text(encoding="utf-8")
    assert "'people', COALESCE((" in route
    assert "'memory_sources', COALESCE((" in route
    assert "'causal_links', COALESCE((" in route
    assert "life_history_event_source_links" in route
    assert "life_history_memory_acquisitions" in route


def test_event_cycle_insert_guard_is_safe_and_versioned():
    migration = (ROOT / "migrations/034_safe_event_causal_cycle_trigger.sql").read_text(encoding="utf-8")
    assert "IF TG_OP = 'UPDATE' THEN" in migration
    assert "old_link_id := OLD.id;" in migration
    assert "(old_link_id IS NULL OR c.id <> old_link_id)" in migration


def test_event_memory_sources_distinguish_informant_from_source_contributor():
    route = (ROOT / "src/amo_data/life_history_routes.py").read_text(encoding="utf-8")
    assert "'informant_id', ma.informant_entity_id" in route
    assert "'source_contributor_id', ks.source_entity_id" in route
    assert "'source_contributor_name', source_author.canonical_name" in route
    assert "LEFT JOIN entities source_author ON source_author.id = ks.source_entity_id" in route


def test_project_knowledge_scope_is_part_of_acquisition_schema():
    migration = (ROOT / "migrations/035_memory_knowledge_holder_scope.sql").read_text(encoding="utf-8")
    assert "ADD COLUMN knowledge_holder" in migration
    assert "ADD COLUMN acquisition_context" in migration
    assert "PROJECT_INGESTION" in migration


def test_memory_source_projection_preserves_retrieval_method_and_limitations():
    route = (ROOT / "src/amo_data/life_history_routes.py").read_text(encoding="utf-8")
    assert "'source_metadata', ks.source_metadata" in route
    assert "'source_date', ks.source_date" in route
    assert "'accessed_at', ks.accessed_at" in route
    assert "'content_hash', ks.content_hash" in route


def test_daily_event_route_exposes_anchor_and_compound_record_identity():
    route = (ROOT / "src/amo_data/life_history_routes.py").read_text(encoding="utf-8")
    assert "'confirmed_anchor_ids', COALESCE(e.details->'confirmed_anchor_ids'" in route
    assert "'event_kind', e.details->>'event_kind'" in route
    assert "'component_event_ids', COALESCE(e.details->'component_event_ids'" in route


def test_route_keeps_unmapped_undirected_or_unordered_seed_relations():
    route = (ROOT / "src/amo_data/life_history_routes.py").read_text(encoding="utf-8")
    assert "'seed_relation_edges', COALESCE(e.details->'event_relation_edges'" in route
