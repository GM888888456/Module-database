import json

from amo_data.seed_graph_import import ROOT, load_manifest, stable_entity_id, stable_relationship_id


def test_wisdom_huantu_canon_manifest_has_only_confirmed_core_entities():
    path = ROOT / "seed" / "canon" / "wisdom_huantu_core.json"
    manifest, _, digest = load_manifest(path)
    keys = {item["key"] for item in manifest["entities"]}

    assert len(keys) == 5
    assert manifest["reality_mode"] == "FICTIONAL_CANON"
    assert manifest["verification"] == "CONFIRMED_BY_USER"
    assert "organization:wisdom_huantu" in keys
    assert "product:aiopamo" in keys
    assert "product:reader_dushoubu" in keys
    assert digest


def test_canon_relationships_reference_existing_entities_and_have_deterministic_ids():
    path = ROOT / "seed" / "canon" / "wisdom_huantu_core.json"
    manifest, _, _ = load_manifest(path)
    keys = {item["key"] for item in manifest["entities"]}

    for relationship in manifest["relationships"]:
        assert relationship["from_key"] in keys
        assert relationship["to_key"] in keys
        assert stable_relationship_id(manifest["source_key"], relationship["key"]) != stable_relationship_id(
            manifest["source_key"], relationship["key"] + ":different"
        )

    assert stable_entity_id("product:reader_dushoubu") != stable_entity_id("product:aiopamo")


def test_reader_faq_is_linked_to_the_company_product_entity():
    canon = json.loads(
        (ROOT / "seed" / "canon" / "wisdom_huantu_core.json").read_text(encoding="utf-8")
    )
    faq = json.loads(
        (ROOT / "seed" / "manifests" / "reader_app_faq.json").read_text(encoding="utf-8")
    )
    assert faq["retrieval"]["entity_key"] == "product:reader_dushoubu"
    assert faq["retrieval"]["entity_key"] in {item["key"] for item in canon["entities"]}


def test_hospital_and_bank_entities_are_not_fabricated_before_approval():
    manifest, _, _ = load_manifest(ROOT / "seed" / "canon" / "wisdom_huantu_core.json")
    names = {item["canonical_name"] for item in manifest["entities"]}
    assert not any("医院" in name or "银行" in name for name in names)
    assert any("hospital names" in item for item in manifest["not_yet_confirmed"])
    assert any("bank names" in item for item in manifest["not_yet_confirmed"])
