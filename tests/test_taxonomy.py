from amo_data.enums import (
    EntityType,
    FreshnessStatus,
    KnowledgeDomain,
    MemoryType,
    RealityMode,
    RelationshipType,
    SourceAuthority,
    canonical_domain,
    is_registered_domain,
)


def test_core_domains_are_registered_and_documented():
    from pathlib import Path

    catalogue = (Path(__file__).parents[1] / "docs" / "DOMAIN_CATALOG.md").read_text()
    for domain in KnowledgeDomain:
        assert domain.value in catalogue
        assert is_registered_domain(domain.value)


def test_module_domains_are_namespaced_and_unknown_domains_are_not_registered():
    assert is_registered_domain("module_terminal")
    assert is_registered_domain("module_relationship")
    assert is_registered_domain("custom_external_reference")
    assert not is_registered_domain("made_up_domain")


def test_sensitive_domain_aliases_canonicalize():
    assert canonical_domain("medical") == "healthcare"
    assert canonical_domain("clinical") == "healthcare"
    assert canonical_domain("banking") == "finance"


def test_entity_and_relationship_catalogues_match_domain_document():
    from pathlib import Path

    catalogue = (Path(__file__).parents[1] / "docs" / "DOMAIN_CATALOG.md").read_text()
    for entity_type in EntityType:
        assert entity_type.value in catalogue
    for relation_type in RelationshipType:
        assert relation_type.value in catalogue


def test_lifecycle_catalogues_have_explicit_values():
    assert {item.value for item in RealityMode} == {
        "REAL_WORLD_SOURCE",
        "FICTIONAL_CANON",
        "FICTIONAL_PROPOSAL",
        "USER_ASSERTED",
        "TOOL_OBSERVED",
    }
    assert "NEEDS_VERIFICATION" in {item.value for item in FreshnessStatus}
    assert "EPISODIC" in {item.value for item in MemoryType}
    assert "MODEL_INFERENCE" in {item.value for item in SourceAuthority}
