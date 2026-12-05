from pathlib import Path

ROOT = Path(__file__).parents[1]


def test_confirmed_skill_and_company_product_anchors_are_stored_without_invented_dates():
    source = (ROOT / "src/amo_data/bootstrap_life_history.py").read_text(encoding="utf-8")
    for key in (
        "shen-xinmo:skill:japanese-fluent",
        "shen-xinmo:career:founder-wisdom-hypercube",
        "shen-xinmo:product:read-unwilling-to-put-down",
        "shen-xinmo:education:academic-performance",
    ):
        assert key in source
    assert 'event_precision="UNKNOWN", life_stage="UNKNOWN"' in source
    assert '"unknowns": ["创立日期", "创立地点", "早期团队与发展过程"]' in source
    assert '"unknowns": ["立项与上线日期", "产品功能细节", "沈心沫个人参与的具体环节"]' in source
    assert '"unknowns": ["具体分数和排名", "各学校、各学期的成绩差异", "是否获得过奖项或荣誉"]' in source


def test_life_history_retrieval_is_topic_routed_and_keeps_unknown_distinct():
    docs = (ROOT / "docs/PLUGIN_INTEGRATION.md").read_text(encoding="utf-8")
    assert "Life-history memory growth and retrieval" in docs
    assert "Unknown means" in docs
    assert "summaries are retrieval views, not replacements" in docs
