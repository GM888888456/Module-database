from datetime import date
from uuid import UUID
from pathlib import Path

import pytest
from pydantic import ValidationError

from amo_data.main import app
from amo_data.local_document_ingest import chunk_document, extract_document, tokenize_local_text
from amo_data.auth import Principal
from amo_data.permissions import resolve_read_visibility
from amo_data.world_routes import KnowledgeClaimCreate, KnowledgeConceptCreate, WorldProfileCreate, _LINKABLE_VISIBILITY


ROOT = Path(__file__).resolve().parents[1]


def test_world_and_knowledge_routes_are_registered():
    paths = set(app.openapi()["paths"])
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
            entity_id=UUID("00000000-0000-0000-0000-000000000001"),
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



def test_knowledge_retrieval_keeps_evidence_world_and_interpretation_layers_separate():
    source = (ROOT / "src/amo_data/world_routes.py").read_text(encoding="utf-8")
    search = source[source.index('@router.get("/knowledge/search")'):]
    for record_type in (
        "'CONCEPT' AS record_type",
        "'CLAIM' AS record_type",
        "'SOURCE' AS record_type",
        "'WORLD_PROFILE' AS record_type",
        "'INTERPRETATION' AS record_type",
        "'ACQUISITION_ROUTE' AS record_type",
    ):
        assert record_type in search
    assert "verification = ANY($3::text[])" in search
    assert "SOURCE_METADATA_UNVERIFIED" in search
    assert "evidence_claim_ids" in search


def test_acquisition_route_reads_apply_the_callers_visibility_envelope():
    source = (ROOT / "src/amo_data/world_routes.py").read_text(encoding="utf-8")
    route = source[source.index('@router.get("/knowledge/acquisition-routes")'):
                   source.index('@router.post("/knowledge/sources")')]
    assert "resolve_read_visibility" in route
    assert "visibility = ANY($2::text[])" in route


def test_group_scope_never_reads_private_or_relationship_knowledge():
    principal = Principal(
        id="00000000-0000-0000-0000-000000000001",
        code="test",
        principal_type="SERVICE",
        scopes=frozenset({
            "data:read:private",
            "data:read:relationship",
            "data:read:group",
        }),
    )
    group_visibility = set(resolve_read_visibility(principal, scope_type="GROUP"))
    private_visibility = set(resolve_read_visibility(principal, scope_type="PRIVATE"))
    assert group_visibility == {"GROUP", "PUBLIC"}
    assert "PRIVATE" in private_visibility
    assert "RELATIONSHIP" in private_visibility
    assert "GROUP" not in private_visibility


def test_learning_protocol_requires_reading_and_own_voice_teach_back():
    protocol = (ROOT / "docs/KNOWLEDGE_LEARNING_PROTOCOL.md").read_text(encoding="utf-8")
    for requirement in (
        "Read sources rather than copy them",
        "Demonstrate understanding before answering",
        "Explain simply",
        "Give an example",
        "Check a boundary",
        "Never claim",
        "UNRESOLVED",
    ):
        assert requirement in protocol



def test_observed_or_inferred_knowledge_requires_source_provenance():
    with pytest.raises(ValidationError):
        KnowledgeClaimCreate(
            domain="world.geography",
            claim_kind="FACT",
            claim_text="An unsupported claim",
            verification="INFERRED",
            source_ref="test:claim",
        )
    with pytest.raises(ValidationError):
        KnowledgeConceptCreate(
            domain="education.curriculum.physics",
            subject="physics",
            concept_key="force",
            title="Force",
            definition="A test definition",
            verification="OBSERVED",
            source_ref="test:concept",
        )


def test_public_knowledge_cannot_link_private_or_group_evidence():
    assert _LINKABLE_VISIBILITY["PUBLIC"] == {"PUBLIC"}
    assert _LINKABLE_VISIBILITY["GROUP"] == {"PUBLIC", "GROUP"}
    assert _LINKABLE_VISIBILITY["RELATIONSHIP"] == {"PUBLIC", "RELATIONSHIP"}
    assert "GROUP" not in _LINKABLE_VISIBILITY["PRIVATE"]



def test_source_search_uses_consistent_sql_parameter_positions():
    source = (ROOT / "src/amo_data/world_routes.py").read_text(encoding="utf-8")
    start = source.index("sources = await conn.fetch(")
    end = source.index("world_profiles = await conn.fetch(", start)
    query = source[start:end]
    assert "plainto_tsquery('simple',$3)" in query
    assert "title ILIKE $4 OR coalesce(publisher,'') ILIKE $4" in query
    assert "LIMIT $5" in query
    assert "publisher,'') ILIKE $5" not in query



def test_local_document_import_and_search_routes_are_registered():
    paths = {route.path for route in app.routes}
    assert "/v1/knowledge/local-documents" in paths
    assert "/v1/knowledge/local-search" in paths
    assert "/v1/knowledge/local-terms" in paths
    assert "/v1/knowledge/local-documents/{document_id}" in paths
    assert "/v1/knowledge/local-documents/{document_id}/chunks" in paths
    assert "/v1/knowledge/local-documents/{document_id}/download" in paths


def test_local_document_ingestion_is_deterministic_and_does_not_need_an_llm():
    raw = "重庆位于中国西南地区。长江和嘉陵江在重庆主城区交汇。".encode("utf-8")
    extracted = extract_document("geography.txt", raw)
    chunks = chunk_document(extracted)
    assert extracted.sha256
    assert extracted.byte_size == len(raw)
    assert extracted.parser_name == "python-stdlib-text"
    assert len(chunks) == 1
    assert "长江和嘉陵江" in chunks[0]["content"]
    assert "search_text" in chunks[0]
    assert "重庆" in chunks[0]["search_text"]
    assert "中国" in chunks[0]["search_text"]


def test_local_document_parser_rejects_unsupported_and_oversized_inputs():
    with pytest.raises(ValueError, match="unsupported_document_type"):
        extract_document("file.exe", b"not supported")
    with pytest.raises(ValueError, match="document_exceeds_25_mib_limit"):
        extract_document("large.txt", b"x" * (25 * 1024 * 1024 + 1))


def test_local_corpus_migration_has_originals_chunks_and_local_indexes():
    migration = (ROOT / "migrations/024_local_knowledge_corpus.sql").read_text(encoding="utf-8")
    assert "original_bytes bytea NOT NULL" in migration
    assert "knowledge_document_chunks" in migration
    assert "search_text text NOT NULL" in migration
    assert "search_vector" in migration
    assert "USING gin(search_vector)" in migration
    assert "gin_trgm_ops" in migration
    assert "account_knowledge_storage()" in migration
    assert "reject_knowledge_append_only_mutation()" in migration



def test_local_search_expands_terms_using_only_the_local_lexicon():
    source = (ROOT / "src/amo_data/local_knowledge_routes.py").read_text(encoding="utf-8")
    search = source[source.index('@router.get("/local-search")'):
                    source.index('@router.get("/local-documents/{document_id}")')]
    assert "knowledge_local_terms" in search
    assert "lower(alias_term) = ANY($3::text[])" in search
    assert "lower(canonical_term) = ANY($3::text[])" in search
    assert "ILIKE ANY($4::text[])" in search
    assert '"llm_calls": 0' in search
    assert '"remote_fetches": 0' in search
    assert "httpx" not in search
    assert "openai" not in search.lower()


def test_local_document_chunk_endpoint_preserves_source_locators_and_visibility():
    source = (ROOT / "src/amo_data/local_knowledge_routes.py").read_text(encoding="utf-8")
    assert '@router.get("/local-documents/{document_id}/chunks")' in source
    endpoint = source[source.index('@router.get("/local-documents/{document_id}/chunks")'):]
    assert "page_start" in endpoint
    assert "page_end" in endpoint
    assert "section_title" in endpoint
    assert "resolve_read_visibility" in endpoint
    assert "require_domain_scope" in endpoint


def test_local_lexicon_migration_is_append_only_and_budgeted():
    migration = (ROOT / "migrations/025_local_knowledge_lexicon.sql").read_text(encoding="utf-8")
    assert "CREATE TABLE knowledge_local_terms" in migration
    assert "account_knowledge_storage()" in migration
    assert "reject_knowledge_append_only_mutation()" in migration
    assert "protect_world_knowledge_foundation()" in migration



def test_local_term_management_is_source_backed_and_does_not_call_models():
    source = (ROOT / "src/amo_data/local_knowledge_routes.py").read_text(encoding="utf-8")
    endpoint = source[source.index('@router.post("/local-terms"'):]
    assert 'require_scope("data:write:knowledge")' in endpoint
    assert "require_domain_scope" in endpoint
    assert "check_write_labels" in endpoint
    assert "request.source_ref" in endpoint
    assert "'GROWTH'" in endpoint
    assert '"llm_calls": 0' in endpoint
    assert '"remote_fetches": 0' in endpoint



def test_local_import_has_archive_and_pdf_expansion_guards():
    source = (ROOT / "src/amo_data/local_document_ingest.py").read_text(encoding="utf-8")
    assert "MAX_ARCHIVE_EXPANDED_BYTES = 100 * 1024 * 1024" in source
    assert "MAX_ARCHIVE_ENTRIES = 5000" in source
    assert "MAX_PDF_PAGES = 10000" in source
    assert "_safe_archive_infos(archive)" in source
    assert "pdf_contains_too_many_pages" in source


def test_local_corpus_migrations_include_synonym_lexicon():
    migration = (ROOT / "migrations/025_local_knowledge_lexicon.sql").read_text(encoding="utf-8")
    assert "CREATE TABLE knowledge_local_terms" in migration
    assert "lower(alias_term)" in migration
    assert "lower(canonical_term)" in migration
    assert "UNIQUE(domain, canonical_term, alias_term, visibility)" in migration



def test_chinese_query_segmentation_runs_locally_without_model_services():
    terms = tokenize_local_text("重庆的长江和嘉陵江")
    assert "重庆" in terms
    assert "长江" in terms
    assert "嘉陵江" in terms
    parser = (ROOT / "src/amo_data/local_document_ingest.py").read_text(encoding="utf-8")
    assert "jieba.cut_for_search" in parser
    assert "HMM=False" in parser
    assert "httpx" not in parser



def test_original_document_download_enforces_visibility_and_domain():
    source = (ROOT / "src/amo_data/local_knowledge_routes.py").read_text(encoding="utf-8")
    endpoint = source[source.index('@router.get("/local-documents/{document_id}/download")'):]
    assert "original_bytes" in endpoint
    assert "resolve_read_visibility" in endpoint
    assert "require_domain_scope" in endpoint
    assert "Content-Disposition" in endpoint



def test_local_semantic_routes_are_registered_and_explicitly_local():
    paths = {route.path for route in app.routes}
    assert "/v1/knowledge/local-semantic-index" in paths
    assert "/v1/knowledge/local-semantic-search" in paths
    source = (ROOT / "src/amo_data/local_semantic.py").read_text(encoding="utf-8")
    assert "local_files_only=True" in source
    assert 'device="cpu"' in source
    assert "trust_remote_code=False" in source
    assert "AMO_DATA_LOCAL_EMBEDDING_MODEL_PATH" in source


def test_semantic_vectors_are_separate_from_immutable_source_chunks():
    migration = (ROOT / "migrations/026_local_semantic_embeddings.sql").read_text(encoding="utf-8")
    assert "CREATE TABLE knowledge_chunk_embeddings" in migration
    assert "vector(512)" in migration
    assert "reject_knowledge_append_only_mutation()" in migration
    assert "knowledge_document_chunks" in migration
    assert "ALTER TABLE knowledge_document_chunks" not in migration
