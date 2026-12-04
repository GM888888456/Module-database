import json
from pathlib import Path

from amo_data.seed_import import ROOT, _load_seed, split_markdown_sections


def test_reader_faq_is_split_into_manifest_sections():
    manifest_path = ROOT / "seed" / "manifests" / "reader_app_faq.json"
    manifest, markdown, _ = _load_seed(manifest_path)
    chunks = split_markdown_sections(markdown)

    expected = [section["heading"] for section in manifest["sections"]]
    assert [heading for heading, _ in chunks] == expected
    assert len(chunks) == 8
    assert all(body.strip() for _, body in chunks)


def test_reader_faq_seed_preserves_source_hash_and_review_states():
    manifest_path = ROOT / "seed" / "manifests" / "reader_app_faq.json"
    manifest, markdown, digest = _load_seed(manifest_path)

    assert digest
    assert manifest["source"]["source_date"] == "2023-12-26T08:34:00+08:00"
    assert manifest["source"]["freshness"] == "NEEDS_REVIEW"
    assert manifest["retrieval"]["domain"] == "public_product_knowledge"
    assert manifest["retrieval"]["entity_key"] == "product:reader_dushoubu"
    assert manifest["retrieval"]["default_answer_scope"] == "GLOBAL"
    assert len(markdown) > 1000


def test_reader_faq_manifest_keeps_company_product_canon_separate_from_source():
    manifest = json.loads(
        (ROOT / "seed" / "manifests" / "reader_app_faq.json").read_text(encoding="utf-8")
    )

    assert manifest["fictional_context"]["organization"] == "智慧幻方科技集团"
    assert manifest["fictional_context"]["product"] == "读不舍手"
    assert manifest["fictional_context"]["reality_mode"] == "FICTIONAL_CANON"
    assert manifest["source"]["reality_mode"] == "USER_ASSERTED"
