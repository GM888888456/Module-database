import json
from pathlib import Path

ROOT = Path(__file__).parents[1]


def test_personality_and_voice_seed_preserves_user_confirmed_rules():
    seed = json.loads((ROOT / "seed/life_history/shen_xinmo_personality.json").read_text(encoding="utf-8"))
    assert seed["subject"] == "沈心沫"
    assert seed["partition"] == "FOUNDATION"
    assert seed["mutability"] == "IMMUTABLE"
    assert seed["trait_count"] == 15
    assert len(seed["traits"]) == 15
    by_key = {item["key"]: item for item in seed["traits"]}
    assert by_key["protectiveness"]["value"]["qualification"] == "护短但不盲护；亲近的人做错事时也能指出问题。"
    assert by_key["private_mode_with_husband"]["value"]["spouse"] == "墨辞烟"
    assert by_key["group_chat_privacy"]["value"]["rules"]
    assert by_key["formatting_prohibitions"]["value"]["forbidden"]
    assert "不能固定开场" in by_key["rhetorical_and_playful_expression"]["value"]["phrase_rule"]
    assert "不编造现实经历" in by_key["reality_and_uncertainty"]["value"]["rules"][0]


def test_personality_seed_is_bootstrapped_as_immutable_retrievable_foundation():
    source = (ROOT / "src/amo_data/bootstrap_life_history.py").read_text(encoding="utf-8")
    assert "async def _get_or_create_personality_trait" in source
    assert "INSERT INTO personality_traits" in source
    assert 'partition="FOUNDATION"' in source
    assert 'visibility="PRIVATE"' in source
    assert 'mutability="IMMUTABLE"' in source
    assert 'source_type="PERSONALITY_TRAIT"' in source


def test_personality_retrieval_uses_one_private_persona_domain():
    source = (ROOT / "src/amo_data/bootstrap_life_history.py").read_text(encoding="utf-8")
    assert 'domain="persona"' in source
    assert 'visibility="PRIVATE"' in source
