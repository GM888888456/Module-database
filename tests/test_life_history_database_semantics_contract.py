from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TEMPORAL_MIGRATION = ROOT / "migrations/037_separate_temporal_event_relations.sql"
SOURCE_MIGRATION = ROOT / "migrations/038_life_history_source_identity_and_knowledge_scope.sql"\nCONCURRENCY_MIGRATION = ROOT / "migrations/039_serialize_event_graph_cycle_checks.sql"


def test_temporal_relations_are_separate_from_causal_explanations():
    temporal = TEMPORAL_MIGRATION.read_text(encoding="utf-8")
    causal_types = temporal.split("ADD CONSTRAINT life_history_event_causality_relation_type_check", 1)[1]
    causal_check = causal_types.split("CHECK (", 1)[1].split("));", 1)[0]
    assert "'PRECEDES'" not in causal_check
    assert "'DIRECT_CAUSE'" in causal_check
    assert "'RESULTS_IN'" in causal_check
    assert "CREATE TABLE life_history_event_relations" in temporal
    for relation in (
        "BEFORE", "PRECEDES", "OVERLAPS", "CONCURRENT_WITH",
        "DURING", "CONTAINS", "ALTERNATES_WITH", "INTERRUPTS", "RESUMES",
    ):
        assert f"'{relation}'" in temporal


def test_legacy_non_causal_edges_keep_their_original_provenance():
    temporal = TEMPORAL_MIGRATION.read_text(encoding="utf-8")
    assert "legacy_causality_id" in temporal
    assert "source_refs, verification, confidence, partition" in temporal
    assert "legacy_causal_strength" in temporal
    assert "DELETE FROM life_history_event_causality" in temporal
    assert "CREATE UNIQUE INDEX uq_life_history_event_relations_new_edge" in temporal
    assert "WHERE legacy_causality_id IS NULL" in temporal


def test_temporal_precedence_and_causality_have_independent_cycle_guards():
    temporal = TEMPORAL_MIGRATION.read_text(encoding="utf-8")
    assert "temporal precedence graph cannot contain a directed cycle" in temporal
    assert "causal event graph cannot contain a directed cycle" in temporal
    assert "r.relation_type IN ('BEFORE','AFTER','MEETS','PRECEDES')" in temporal
    assert "life_history_event_causality c" in temporal


def test_undirected_legacy_relations_are_normalized_without_losing_rows():
    temporal = TEMPORAL_MIGRATION.read_text(encoding="utf-8")
    assert "least(cause_event_id, effect_event_id)" in temporal
    assert "greatest(cause_event_id, effect_event_id)" in temporal
    assert "NEW.from_event_id > NEW.to_event_id" in temporal
    assert "original_from := NEW.from_event_id" in temporal
    assert "original_to := NEW.to_event_id" in temporal
    relation_check = temporal.split("CREATE TABLE life_history_event_relations", 1)[1].split(");", 1)[0]
    for relation in ("CO_OCCURS_WITH", "CONCURRENT_WITH", "OVERLAPS", "EQUALS", "CORRELATED_WITH", "CORRELATES_WITH", "CONTRADICTS"):
        assert f"'{relation}'" in relation_check
    assert "directionality = 'UNDIRECTED'" in relation_check


def test_knowledge_holder_scope_preserves_unknown_and_blocks_known_mismatch():
    source = SOURCE_MIGRATION.read_text(encoding="utf-8")
    assert "knowledge_holder = 'UNKNOWN'" in source
    assert "acquisition_context = 'UNKNOWN'" in source
    assert "knowledge_holder = 'SUBJECT' AND acquisition_context = 'SUBJECT_LEARNING'" in source
    assert "knowledge_holder = 'PROJECT' AND acquisition_context = 'PROJECT_INGESTION'" in source
    assert "knowledge_holder = 'INFORMANT' AND acquisition_context = 'INFORMANT_REPORT'" in source


def test_resolved_person_sources_and_informants_must_reference_active_person_entities():
    source = SOURCE_MIGRATION.read_text(encoding="utf-8")
    assert "source_kind = 'PERSON' AND source_entity_type <> 'PERSON'" in source
    assert "informant_entity_type IS DISTINCT FROM 'PERSON'" in source
    assert "deleted_at IS NULL" in source
    # Unresolved identities remain representable; absence of an entity ID is not fabrication.
    assert "PERSON knowledge source requires a resolved person entity" not in source


def test_event_graph_cycle_checks_are_serialized_per_owner():
    migration = CONCURRENCY_MIGRATION.read_text(encoding="utf-8")
    assert migration.count("pg_advisory_xact_lock(hashtextextended(NEW.owner_entity_id::text, 0))") == 2
    assert "validate_life_history_event_relation()" in migration
    assert "prevent_life_history_event_causal_cycle()" in migration
