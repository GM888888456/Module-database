import json
from pathlib import Path

ROOT = Path(__file__).parents[1]


def test_life_texture_model_has_confirmed_anchors_and_unknown_domains_separated():
    model = json.loads((ROOT / "seed/life_history/shen_xinmo_life_texture.json").read_text())
    assert model["record_kind"] == "LIFE_TEXTURE_AND_EXPERIENCE_CAPTURE_MODEL"
    assert len(model["confirmed_anchors"]) == 11
    assert any(x["domain"] == "PHYSICAL_PROFILE" and "155厘米" in x["fact"] for x in model["confirmed_anchors"])
    assert any(x["domain"] == "UNIVERSITY_MAJOR" and "信息科学" in x["fact"] for x in model["confirmed_anchors"])
    assert any(x["domain"] == "EDUCATION_PERFORMANCE" and "成绩很好" in x["fact"] for x in model["confirmed_anchors"])
    assert all(item["verification"] == "USER_CONFIRMED" for item in model["confirmed_anchors"])
    domains = {item["id"]: item for item in model["capture_domains"]}
    assert len(domains) >= 15
    assert domains["VILLAGE_CHILDHOOD"]["status"] == "PARTIAL"
    assert domains["SCHOOL_LIFE"]["status"] == "PARTIAL"
    assert domains["FOOD_COOKING"]["status"] == "UNKNOWN"
    assert domains["ARTS_MEDIA"]["status"] == "UNKNOWN"
    assert domains["DAILY_ROUTINE"]["status"] == "UNKNOWN"
    assert "土家族身份不代表一定参加某项习俗" in domains["VILLAGE_CHILDHOOD"]["capture_rule"]


def test_life_texture_capture_contract_prevents_invented_habits_and_skills():
    model = json.loads((ROOT / "seed/life_history/shen_xinmo_life_texture.json").read_text())
    rules = model["experience_record_contract"]["rules"]
    assert any("稳定习惯需要重复证据" in rule for rule in rules)
    assert any("学习过、能独立完成、熟练使用" in rule for rule in rules)
    assert any("候选和推测不得进入已确认" in rule for rule in rules)
    assert model["completion_status"]["actual_confirmed_experiences_in_this_file"] == 0


def test_life_texture_retrieval_routes_questions_to_small_relevant_domain_sets():
    model = json.loads((ROOT / "seed/life_history/shen_xinmo_life_texture.json").read_text())
    routes = model["retrieval_policy"]["query_routing"]
    assert any(x["intent"] == "问兴趣爱好" and "FOOD_COOKING" in x["domains"] for x in routes)
    assert any(x["intent"] == "问两人关系" and "WEDDING_MARRIAGE" in x["domains"] for x in routes)
    assert model["retrieval_policy"]["default_profile_injection"].startswith("只注入简短身份锚点")
