import json
from pathlib import Path

ROOT = Path(__file__).parents[1]


def test_ecosystem_seed_keeps_company_facts_separate_from_architecture_requirements():
    ecosystem = json.loads((ROOT / "seed/ecosystem/amo_knowledge_center_architecture.json").read_text(encoding="utf-8"))
    assert ecosystem["organization"]["canonical_name"] == "智慧幻方科技集团"
    assert ecosystem["organization"]["model_brand"]["name"] == "AiopAmo"
    assert ecosystem["organization"]["product"]["name"] == "读不舍手"
    reference = ecosystem["organization"]["architecture_reference"]
    assert reference["organization"] == "幻方量化"
    assert reference["person"] == "梁文锋"
    assert reference["is_affiliation_or_partnership"] is False


def test_healthcare_and_banking_are_integrated_domains_not_invented_entities():
    ecosystem = json.loads((ROOT / "seed/ecosystem/amo_knowledge_center_architecture.json").read_text(encoding="utf-8"))
    domains = {item["domain"]: item for item in ecosystem["integrated_domains"]}
    assert {"company", "healthcare", "banking", "knowledge.general"} <= set(domains)
    assert "具体医院" in ecosystem["exclusions"][0] or "医院" in ecosystem["exclusions"][0]
    assert "具体银行" in ecosystem["exclusions"][0] or "银行" in ecosystem["exclusions"][0]
    assert ecosystem["single_source_of_truth"]["total_capacity_mb"] == 1000
    assert ecosystem["single_source_of_truth"]["partitions"][0]["capacity_mb"] == 300
    assert ecosystem["single_source_of_truth"]["partitions"][1]["capacity_mb"] == 700


def test_profile_and_bootstrap_include_the_confirmed_model_brand():
    profile = json.loads((ROOT / "seed/life_history/shen_xinmo.json").read_text(encoding="utf-8"))
    assert profile["organization_and_product"]["ai_model_brand"]["name"] == "AiopAmo"
    assert profile["organization_and_product"]["architecture_reference"]["reference_person"] == "梁文锋"
    bootstrap = (ROOT / "src/amo_data/bootstrap_life_history.py").read_text(encoding="utf-8")
    assert 'entity_type="AI_MODEL_BRAND"' in bootstrap
    assert 'relation_type="BRAND_OF"' in bootstrap
    assert 'predicate="architecture_reference"' in bootstrap
