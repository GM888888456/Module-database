"""八股文拦截门契约测试。

用户要求：润色成品宁愿打回重生成，也不要发送八股文。门必须 fail-closed：
助手/客服/检索腔硬拦截，模板化八股按阈值拦截，真人声音（方言/感官/不完美）通过。
"""

from __future__ import annotations

from amo_data.polish_gate import (
    DEFAULT_SOFT_THRESHOLD,
    HARD_BLOCK_PATTERNS,
    SOFT_BLOCK_PATTERNS,
    check_polished_answer,
)


def test_human_voice_passes():
    # 沈心沫的真人声音：德江方言、口语、具体感官、不完美。
    text = (
        "那天的酸菜鱼汤真要命，鱼片切厚了，我却把汤喝得一滴不剩。"
        "墨辞烟在旁边紧张兮兮地问淡不淡，我说淡了，他又端回灶台加了一把盐。"
        "要得嘛， thick就thick咯，反正我晓得他用心了。"
    )
    result = check_polished_answer(text)
    assert result.passed, result.to_dict()
    assert result.soft_total == 0


def test_assistant_framing_hard_blocked():
    text = "作为一个人工智能，很高兴为您服务。希望对您有帮助，如果您还有其他问题，请随时告诉我。"
    result = check_polished_answer(text)
    assert not result.passed
    kinds = {v.kind for v in result.violations}
    assert "assistant_self_reference" in kinds
    assert "service_counter" in kinds
    assert result.regeneration_hint


def test_retrieval_transparency_hard_blocked():
    text = "根据检索到的信息，她的小学是梅子小学。结合上下文，她的家乡在贾村村。"
    result = check_polished_answer(text)
    assert not result.passed
    assert any(v.kind == "retrieval_transparency" for v in result.violations)


def test_soft_formulaic_blocked_over_threshold():
    # 单条软性八股可接受；累计超阈值打回。
    mild = "首先她去了学校，然后回家了。"  # 1 soft-ish
    assert check_polished_answer(mild).passed
    heavy = (
        "首先她起了床，其次她吃了饭，最后她去了学校。"
        "一方面她很想墨辞烟，另一方面她要赶路。"
        "综上所述，她到达了学校。值得注意的是，那天雨很大。"
    )
    result = check_polished_answer(heavy)
    assert not result.passed
    assert result.soft_total > DEFAULT_SOFT_THRESHOLD


def test_empty_rejected():
    result = check_polished_answer("   ")
    assert not result.passed
    assert result.violations[0].kind == "empty"


def test_pattern_groups_are_non_empty():
    assert HARD_BLOCK_PATTERNS and SOFT_BLOCK_PATTERNS
    for kind, pattern in {**HARD_BLOCK_PATTERNS, **SOFT_BLOCK_PATTERNS}.items():
        assert pattern, kind
