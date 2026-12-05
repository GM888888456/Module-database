from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_world_model_migration_has_temporal_and_provenance_fields():
    sql = (ROOT / "migrations/018_world_model_knowledge_cognition.sql").read_text(encoding="utf-8")
    for table in (
        "world_entity_profiles",
        "knowledge_source_routes",
        "knowledge_source_registry",
        "knowledge_concepts",
        "knowledge_claims",
        "knowledge_interpretations",
        "knowledge_learning_logs",
    ):
        assert f"CREATE TABLE {table}" in sql
    assert "source_ref text NOT NULL" in sql
    assert "valid_from date" in sql
    assert "valid_to date" in sql
    assert "supersedes_id uuid UNIQUE" in sql
    assert "reject_knowledge_append_only_mutation" in sql
    assert "account_knowledge_storage" in sql


def test_acquisition_routes_cover_core_source_classes_and_jurisdictions():
    sql = (ROOT / "migrations/018_world_model_knowledge_cognition.sql").read_text(encoding="utf-8")
    for route in (
        "world.geography",
        "world.history",
        "education.curriculum",
        "science.general",
        "law.current",
        "economics.statistics",
        "culture.language",
    ):
        assert route in sql
    assert "'CN;JP'" in sql
    assert "'GLOBAL'" in sql


def test_own_voice_contract_separates_evidence_from_interpretation():
    doc = (ROOT / "docs/WORLD_MODEL_AND_COGNITION.md").read_text(encoding="utf-8")
    assert "Sources supply evidence; they do not supply the final conversational voice." in doc
    assert "A first-person interpretation is not a personal memory." in doc
    assert "Never inject the full world graph or textbook corpus into every turn." in doc
    assert "verified fact, inference, personal interpretation and speculation" in doc


def test_seed_readme_does_not_claim_personal_experience():
    doc = (ROOT / "seed/world_model/README.md").read_text(encoding="utf-8")
    assert "not evidence that 沈心沫 has personally visited it" in doc
