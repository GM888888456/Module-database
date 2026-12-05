import json
from pathlib import Path

ROOT = Path(__file__).parents[1]
LIFE = ROOT / "seed/life_history"


def test_family_network_separates_kinship_care_residence_and_contact():
    data = json.loads((LIFE / "shen_xinmo_family_network.json").read_text(encoding="utf-8"))
    edges = data["relationship_edge_contract"]
    types = set(edges["relation_types"])
    assert {"BIOLOGICAL_PARENT", "CAREGIVER_OF", "CO_RESIDENT_WITH",
            "REGULAR_CONTACT_WITH", "OCCASIONAL_CONTACT_WITH"} <= types
    assert {"valid_time", "recorded_time", "frequency", "contact_context"} <= set(edges["required"])


def test_family_network_never_infers_early_care_or_co_residence():
    data = json.loads((LIFE / "shen_xinmo_family_network.json").read_text(encoding="utf-8"))
    dims = {item["dimension"]: item for item in data["pre_primary_family_capture"]["relationship_dimensions"]}
    assert dims["biological_kinship"]["status"] == "PARTIAL"
    for key in ("caregiving", "co_residence", "contact_frequency",
                "emotional_closeness", "village_social_ties"):
        assert dims[key]["status"] == "UNKNOWN"
        assert dims[key]["fact_refs"] == []


def test_family_entity_identity_and_evidence_channels_are_auditable():
    data = json.loads((LIFE / "shen_xinmo_family_network.json").read_text(encoding="utf-8"))
    entity = data["entity_contract"]
    assert {"knowledge_holder", "acquisition_channel", "informant_or_source"} <= set(entity["required_provenance"])
    assert {"FRIEND_TOLD", "FAMILY_TOLD", "WEB_SEARCH", "READING", "INFERENCE"} <= set(entity["acquisition_channels"])
    assert any("不创建可被误认为真实人物的实体" in rule for rule in entity["identity_resolution"])
