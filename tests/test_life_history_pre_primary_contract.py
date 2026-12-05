import json
from pathlib import Path

ROOT = Path(__file__).parents[1]
LIFE = ROOT / "seed/life_history"


def test_pre_primary_has_six_anniversary_bounded_age_years():
    data = json.loads((LIFE / "stages/pre_primary.json").read_text(encoding="utf-8"))
    assert len(data["periods"]) == 6
    assert [(p["time"]["start"], p["time"]["end"]) for p in data["periods"]] == [
        ("2001-05-20", "2002-05-19"), ("2002-05-20", "2003-05-19"),
        ("2003-05-20", "2004-05-19"), ("2004-05-20", "2005-05-19"),
        ("2005-05-20", "2006-05-19"), ("2006-05-20", "2007-05-19")]
    assert [p["age_year"] for p in data["periods"]] == list(range(6))


def test_pre_primary_only_places_birth_event_on_supported_date():
    data = json.loads((LIFE / "stages/pre_primary.json").read_text(encoding="utf-8"))
    assert data["periods"][0]["known_event_refs"] == ["FACT-EXP-010"]
    assert all(not p["known_event_refs"] for p in data["periods"][1:])
    assert data["confirmed_context_anchors"][1]["period_assignment"] == "UNPERIODIZED_CONTEXT_ONLY"


def test_pre_primary_unknown_tracks_are_not_claimed_as_memories():
    data = json.loads((LIFE / "stages/pre_primary.json").read_text(encoding="utf-8"))
    assert len(data["periods"]) * 9 == 54
    assert all(track["status"] == "UNKNOWN" and track["facts"] == []
               for period in data["periods"] for track in period["tracks"])
    assert data["completeness"]["personal_scene_memories"] == 0

def test_intake_channels_normalize_to_canonical_evidence_provenance():
    protocol = json.loads((LIFE / "pre_primary_memory_intake_protocol.json").read_text(encoding="utf-8"))
    evidence = json.loads((LIFE / "multi_source_evidence_fusion.json").read_text(encoding="utf-8"))
    normalization = protocol["intake_channel_normalization"]
    mapping = normalization["mapping"]
    evidence_model = evidence["evidence_record_model"]
    claim_model = evidence["claim_model"]

    assert set(mapping) == set(protocol["intake_channels"])
    for item in mapping.values():
        assert set(item["source_types"]) <= set(evidence_model["source_types"])
        assert item["claim_origin"] == "PRESERVE_ORIGINAL_PROVENANCE" or item["claim_origin"] in claim_model["claim_origin"]
        assert item["subject_witness_role"] == "PRESERVE_ORIGINAL_PROVENANCE" or item["subject_witness_role"] in evidence_model["witness_roles"]
        for channel in item["acquisition_channels"]:
            assert channel == "PRESERVE_ORIGINAL_PROVENANCE" or channel in evidence_model["acquisition_channels"]

    sentinels = set(normalization["sentinel_values_are_not_persistable"])
    assert sentinels == {
        "UNRESOLVED_BY_INTAKE_CHANNEL",
        "REVIEWER_MUST_BE_IDENTIFIED",
        "PRESERVE_ORIGINAL_PROVENANCE",
    }
    for item in mapping.values():
        assert item["default_knowledge_holder"] in evidence_model["knowledge_holder"] or item["default_knowledge_holder"] in sentinels
        assert item["default_knowledge_holder"] not in evidence_model["knowledge_holder"] or item["default_knowledge_holder"] in {"SUBJECT", "PROJECT"}

    assert mapping["USER_CURRENT_CHAT"]["default_knowledge_holder"] == "PROJECT"
    assert mapping["USER_CURRENT_CHAT"]["acquisition_channels"] == ["USER_SUPPLIED_ACCOUNT"]
    assert mapping["PROJECT_EXISTING_RECORD"]["acquisition_channels"] == ["PRESERVE_ORIGINAL_PROVENANCE"]
    assert mapping["SUBJECT_SELF_RECOLLECTION"]["default_knowledge_holder"] == "SUBJECT"
    assert mapping["FAMILY_TOLD"]["default_knowledge_holder"] == "UNRESOLVED_BY_INTAKE_CHANNEL"

def test_intake_channels_map_to_persistable_database_provenance():
    protocol = json.loads((LIFE / "pre_primary_memory_intake_protocol.json").read_text(encoding="utf-8"))
    mapping = protocol["database_persistence_mapping"]["mapping"]
    migration = (ROOT / "migrations/043_align_memory_acquisition_channels_with_intake_contract.sql").read_text(encoding="utf-8")
    perspective_migration = (ROOT / "migrations/033_life_history_multi_perspective_memory.sql").read_text(encoding="utf-8")
    holder_migration = (ROOT / "migrations/035_memory_knowledge_holder_scope.sql").read_text(encoding="utf-8")

    assert set(mapping) == set(protocol["intake_channels"])
    for item in mapping.values():
        source_kind = item["source_kind"]
        acquisition_channel = item["acquisition_channel"]
        perspective = item["perspective"]
        if not source_kind.startswith("RESOLVE_") and source_kind != "PRESERVE_ORIGINAL_PROVENANCE":
            assert f"'{source_kind}'" in migration
        if not acquisition_channel.startswith("RESOLVE_") and acquisition_channel != "PRESERVE_ORIGINAL_PROVENANCE":
            assert f"'{acquisition_channel}'" in migration
        if not perspective.startswith("RESOLVE_") and perspective != "PRESERVE_ORIGINAL_PROVENANCE":
            assert f"'{perspective}'" in perspective_migration

    for pair in protocol["database_persistence_mapping"]["recipient_resolution"]["allowed_pairs"]:
        assert f"'{pair['knowledge_holder']}'" in holder_migration
        assert f"'{pair['acquisition_context']}'" in holder_migration

    assert "informant_entity_id IS NOT NULL" in migration
    assert "FAMILY_TOLD','FRIEND_TOLD','OTHER_PERSON_TOLD" in migration
    assert "legacy_compatibility" in protocol["database_persistence_mapping"]
    assert "PRESERVE_ORIGINAL_PROVENANCE" in protocol["database_persistence_mapping"]["non_persistable_placeholders"]

def test_database_provenance_persists_informant_witness_and_source_independence_separately():
    protocol = json.loads((LIFE / "pre_primary_memory_intake_protocol.json").read_text(encoding="utf-8"))
    storage = protocol["database_persistence_mapping"]["witness_and_independence_storage"]
    migration = (ROOT / "migrations/044_persist_witness_and_source_independence_provenance.sql").read_text(encoding="utf-8")

    for field in (
        "informant_entity_id", "informant_label", "original_witness_entity_id",
        "original_witness_label", "original_witness_status",
        "subject_witness_role", "source_independence", "source_lineage_note",
    ):
        assert field in storage["fields"]
        assert field in migration

    assert "original witness must reference an active PERSON entity" in migration
    assert "original_witness_status = 'RESOLVED'" in migration
    assert "original_witness_status = 'UNRESOLVED'" in migration
    assert "original_witness_entity_id IS NOT NULL" in migration
    assert "informant_entity_id" in migration and "original_witness_entity_id" in migration
    assert "SAME_WITNESS_REPEAT" in migration
    assert "INDIRECTLY_INFORMED" in migration
    assert storage["defaults"]["source_independence"] == "UNKNOWN"
    assert storage["defaults"]["subject_witness_role"] == "UNKNOWN"

def test_source_lineage_graph_preserves_dependency_and_privacy_contracts():
    protocol = json.loads((LIFE / "pre_primary_memory_intake_protocol.json").read_text(encoding="utf-8"))
    lineage = protocol["database_persistence_mapping"]["source_lineage_graph_storage"]
    migration = (ROOT / "migrations/045_create_source_lineage_graph.sql").read_text(encoding="utf-8")

    assert lineage["table"] == "life_history_source_lineage_edges"
    for relation in lineage["relation_types"]:
        assert f"'{relation}'" in migration
    for assessment in lineage["independence_assessments"]:
        assert f"'{assessment}'" in migration
    assert "source lineage endpoints must share the declared owner" in migration
    assert "source lineage endpoints must share a storage partition" in migration
    assert "source lineage visibility cannot exceed either endpoint visibility" in migration
    assert "uq_life_history_source_lineage_symmetric" in migration
    assert "account_knowledge_storage_life_history_source_lineage_edges" in migration
    assert "protect_foundation_life_history_source_lineage_edges" in migration
