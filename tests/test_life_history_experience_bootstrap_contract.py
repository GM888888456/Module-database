from pathlib import Path

ROOT = Path(__file__).parents[1]


def test_experience_ledger_is_loaded_into_timeline_and_provenance_tables():
    bootstrap = (ROOT / "src/amo_data/bootstrap_life_history.py").read_text(encoding="utf-8")
    assert "shen_xinmo_experience_ledger.json" in bootstrap
    assert "async def _bootstrap_experience_ledger" in bootstrap
    for table in (
        "timeline_events",
        "life_history_event_time_bounds",
        "life_history_event_people",
        "life_history_event_causality",
        "life_history_knowledge_sources",
        "life_history_memory_acquisitions",
        "life_history_event_source_links",
    ):
        assert table in bootstrap
    assert "acquisition_cache[f\"{event_key}|{source_ref}\"]" in bootstrap
    assert "original_event_time_known" in bootstrap
    assert "USER_SUPPLIED_CANON" in bootstrap
    assert '"PROJECT"' in bootstrap
    assert '"PROJECT_INGESTION"' in bootstrap


def test_event_cycle_trigger_does_not_dereference_old_on_insert():
    migration = (ROOT / "migrations/034_safe_event_causal_cycle_trigger.sql").read_text(encoding="utf-8")
    assert "IF TG_OP = 'UPDATE' THEN" in migration
    assert "old_link_id := OLD.id;" in migration
    assert "(old_link_id IS NULL OR c.id <> old_link_id)" in migration
    assert "OLD.id" not in migration.split("IF TG_OP = 'UPDATE' THEN", 1)[1].split("END IF;", 1)[1]


def test_project_ingestion_is_not_misrepresented_as_subject_learning():
    migration = (ROOT / "migrations/035_memory_knowledge_holder_scope.sql").read_text(encoding="utf-8")
    bootstrap = (ROOT / "src/amo_data/bootstrap_life_history.py").read_text(encoding="utf-8")
    route = (ROOT / "src/amo_data/life_history_routes.py").read_text(encoding="utf-8")
    assert "knowledge_holder" in migration
    assert "'SUBJECT','PROJECT','INFORMANT','UNKNOWN'" in migration
    assert "'PROJECT_INGESTION'" in migration
    assert '"PROJECT", "PROJECT_INGESTION"' in bootstrap
    assert "'knowledge_holder', ma.knowledge_holder" in route
    assert "'acquisition_context', ma.acquisition_context" in route
