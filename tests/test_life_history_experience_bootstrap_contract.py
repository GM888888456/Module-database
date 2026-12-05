import json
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
        "life_history_event_relations",
        "life_history_knowledge_sources",
        "life_history_memory_acquisitions",
        "life_history_event_source_links",
        "life_history_day_event_links",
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


def test_daily_calendar_is_bootstrapped_before_exact_date_event_links():
    bootstrap = (ROOT / "src/amo_data/bootstrap_life_history.py").read_text(encoding="utf-8")
    calendar_pos = bootstrap.index('created["daily_calendar_days"] = await _bootstrap_daily_calendar')
    ledger_pos = bootstrap.index("event_counts = await _bootstrap_experience_ledger")
    assert calendar_pos < ledger_pos
    assert "if precision == \"DAY\" and start_at is not None:" in bootstrap
    assert "Age-only or stage-only records must never be assigned a guessed calendar day." in bootstrap


def test_public_web_research_is_project_knowledge_not_subject_learning():
    bootstrap = (ROOT / "src/amo_data/bootstrap_life_history.py").read_text(encoding="utf-8")
    assert "'PROJECT','PROJECT_INGESTION',$9" in bootstrap
    assert "项目通过网页检索并打开页面获得公开信息；不表示沈心沫本人曾搜索、阅读或知道该信息。" in bootstrap


def test_bootstrap_persists_confirmed_timeline_anchor_links():
    bootstrap = (ROOT / "src/amo_data/bootstrap_life_history.py").read_text(encoding="utf-8")
    assert "anchor_ids_by_event" in bootstrap
    assert "confirmed_anchor_ids" in bootstrap
    assert "every confirmed experience must map to a confirmed timeline anchor" in bootstrap


def test_event_bootstrap_uses_user_stated_time_source_and_location_precision():
    bootstrap = (ROOT / "src/amo_data/bootstrap_life_history.py").read_text(encoding="utf-8")
    assert '"time_source": "USER_STATEMENT"' in bootstrap
    assert '"location_label": event.get("location")' in bootstrap
    assert '"location_precision": event.get("location_precision", "UNKNOWN")' in bootstrap
    assert "'USER_STATEMENT'" in bootstrap


def test_pre_primary_capture_matrix_has_complete_unknown_evidence_grid():
    matrix = json.loads((ROOT / "seed/life_history/stages/pre_primary_capture_matrix.json").read_text(encoding="utf-8"))
    cells = [cell for period in matrix["periods"] for cell in period["cells"]]
    assert len(matrix["periods"]) == 6
    assert len(matrix["domain_catalog"]) == 19
    assert len(cells) == matrix["coverage"]["capture_cells"] == 114
    assert sum(len(cell["dimensions"]) for cell in cells) == 720
    assert matrix["completeness"]["unknown_cells"] == 114
    assert all(cell["status"] == "UNKNOWN" and not cell["facts"] and not cell["source_refs"] for cell in cells)


def test_pre_primary_capture_matrix_is_loaded_as_prompts_not_personal_facts():
    bootstrap = (ROOT / "src/amo_data/bootstrap_life_history.py").read_text(encoding="utf-8")
    assert "async def _bootstrap_pre_primary_capture_matrix" in bootstrap
    assert "PERSONAL_MEMORY_CAPTURE_PROMPT_NOT_A_FACT" in bootstrap
    assert "CAPTURE_ROUTING_INDEX_NOT_A_PERSONAL_FACT" in bootstrap
    assert '"pre_primary_capture_documents": 0' in bootstrap


def test_reference_indexes_preserve_canonical_facts_dedup_and_capture_contracts():
    bootstrap = (ROOT / "src/amo_data/bootstrap_life_history.py").read_text(encoding="utf-8")
    assert "async def _bootstrap_life_history_reference_indexes" in bootstrap
    for name in (
        "canonical_fact_registry.json",
        "event_dedup_map.json",
        "shen_xinmo_family_network.json",
        "shen_xinmo_interests.json",
        "shen_xinmo_life_texture.json",
        "shen_xinmo_school_network.json",
    ):
        assert name in bootstrap
    assert "canonical registry must contain twenty-three event facts and three context-only facts" in bootstrap
    assert "event dedup map references an unknown event" in bootstrap
    assert "event dedup map must retain five reviewed relation groups" in bootstrap
    assert "life_history_reference_indexes" in bootstrap

def test_experience_bootstrap_uses_normalized_user_account_channel_with_legacy_reuse():
    bootstrap = (ROOT / "src/amo_data/bootstrap_life_history.py").read_text(encoding="utf-8")
    assert "acquisition_channel IN ('CHAT_MESSAGE','USER_SUPPLIED_ACCOUNT')" in bootstrap
    assert "VALUES ($1,$2,$3,'USER_SUPPLIED_ACCOUNT','SECOND_HAND',$4,'DAY'" in bootstrap
    protocol = json.loads((ROOT / "seed/life_history/pre_primary_memory_intake_protocol.json").read_text(encoding="utf-8"))
    current_chat = protocol["database_persistence_mapping"]["mapping"]["USER_CURRENT_CHAT"]
    assert current_chat["source_kind"] == "CHAT"
    assert current_chat["acquisition_channel"] == "USER_SUPPLIED_ACCOUNT"
    assert current_chat["knowledge_holder"] == "PROJECT"
    assert current_chat["acquisition_context"] == "PROJECT_INGESTION"

def test_canonical_fact_registry_has_stable_database_targets_and_context_source_links():
    migration = (ROOT / "migrations/046_canonical_fact_registry_identity_map.sql").read_text(encoding="utf-8")
    bootstrap = (ROOT / "src/amo_data/bootstrap_life_history.py").read_text(encoding="utf-8")
    assert "CREATE TABLE life_history_canonical_fact_registry" in migration
    assert "UNIQUE(owner_entity_id, canonical_fact_ref)" in migration
    assert "timeline_event_id uuid REFERENCES timeline_events(id)" in migration
    assert "fact_id uuid REFERENCES facts(id)" in migration
    assert "canonical fact registry is append-only" in migration
    assert "async def _bootstrap_canonical_fact_registry" in bootstrap
    assert "details->>'seed_event_id'=$2" in bootstrap
    assert "canonical_context_fact" in bootstrap
    assert "life_history_fact_source_links" in bootstrap
    assert "canonical_fact_registry_rows" in bootstrap
    assert "canonical_fact_source_links" in bootstrap


def test_evidence_intake_resolves_canonical_fact_refs_before_linking():
    route = (ROOT / "src/amo_data/life_history_evidence_routes.py").read_text(encoding="utf-8")
    assert "canonical_fact_ref: str | None" in route
    assert "life_history_canonical_fact_registry" in route
    assert "canonical_fact_ref_not_found" in route
    assert "exactly_one_event_fact_or_canonical_fact_ref_required" in route

def test_composite_summary_fact_cannot_receive_independent_evidence_links():
    route = (ROOT / "src/amo_data/life_history_evidence_routes.py").read_text(encoding="utf-8")
    assert 'canonical_payload.get("canonicality") == "NON_CANONICAL_COMPOSITE"' in route
    assert "composite_summary_cannot_receive_independent_evidence_link_components_must_be_linked" in route
