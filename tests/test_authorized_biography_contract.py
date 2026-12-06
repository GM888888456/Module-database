"""授权虚构人生经历数据集的契约测试（无需数据库）。

覆盖：
- 数据集结构、ID 唯一性、引用闭合（load_bundle + validate_bundle）；
- 距离衰减模型单调性、地点距离带合法性、中心点一致性；
- 事件/记忆的 reality_mode 与来源授权标记；
- 与既有 canon seed 不冲突（人物/学校/公司名称、出生日期）；
- 量级目标与覆盖分布；
- fail-loud：重复 ID、悬空引用、非法 reality_mode 必须抛错。
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from amo_data.bootstrap_authorized_biography import (
    AGE_BANDS,
    BUNDLE_DIR,
    BundleError,
    age_band_for,
    age_months_for,
    load_bundle,
    validate_bundle,
)
from amo_data.bootstrap_authorized_biography import _parse_datetime as parse_datetime


ROOT = Path(__file__).parents[1]
LIFE = ROOT / "seed" / "life_history"
BUNDLE = LIFE / "authorized_biography"


@pytest.fixture(scope="module")
def bundle():
    return load_bundle(BUNDLE)


def test_dataset_files_exist_and_authorization_is_explicit(bundle):
    manifest = bundle["manifest"]
    assert manifest["record_kind"] == "AUTHORIZED_FICTIONAL_BIOGRAPHY_DATASET"
    authorization = manifest["authorization"]
    assert "授权" in authorization["scope"]
    assert authorization["authorized_by"].startswith("墨辞烟")
    assert manifest["subject"]["name"] == "沈心沫"
    assert manifest["subject"]["birth_date"] == "2001-05-20"
    for name in manifest["files"]:
        assert (BUNDLE / name).is_file(), f"missing dataset shard: {name}"
    assert (BUNDLE / "SCHEMA.md").is_file()
    assert (BUNDLE / "memory_decay_model.json").is_file()


def test_bundle_validates_and_ids_are_unique(bundle):
    validate_bundle(bundle)
    assert len({person["person_id"] for person in bundle["people"]}) == len(bundle["people"])
    assert len({event["event_id"] for event in bundle["events"]}) == len(bundle["events"])
    assert len({memory["memory_id"] for memory in bundle["memories"]}) == len(bundle["memories"])


def test_volume_meets_human_memory_targets(bundle):
    # 目标：人类记忆式密度，而不是少量摘要记录
    assert 80 <= len(bundle["people"]) <= 160
    assert len(bundle["places"]) >= 70
    assert 300 <= len(bundle["events"]) <= 2000
    assert 220 <= len(bundle["memories"]) <= 1000
    assert len(bundle["edges"]) >= 200
    assert len(bundle["facts"]) >= 150
    assert len(bundle["documents"]) >= 10
    assert len(bundle["routines"]) >= 20
    total_doc_chars = sum(len(document["body"]) for document in bundle["documents"])
    assert total_doc_chars >= 15000


def test_events_have_time_and_memory_quality_fields(bundle):
    for event in bundle["events"]:
        assert event.get("title")
        assert event.get("summary")
        assert event.get("domain")
        assert event.get("time", {}).get("precision") in {
            "YEAR", "TERM", "MONTH", "DAY", "DATETIME", "RANGE", "UNKNOWN"
        }
        assert 0 <= float(event.get("salience", 0.5)) <= 1
        assert 0 <= int(event.get("importance", 50)) <= 100
        assert event.get("reality_mode") in {"FICTIONAL_CANON", "USER_ASSERTED"}


def test_memories_are_first_person_and_linked(bundle):
    events = {event["event_id"] for event in bundle["events"]}
    for memory in bundle["memories"]:
        assert memory["event_id"] in events
        assert memory["content"] and len(memory["content"]) >= 40
        assert memory.get("reality_mode") in {"FICTIONAL_CANON", "USER_ASSERTED"}


def test_decay_model_is_monotonic_and_places_match_bands(bundle):
    decay = bundle["decay_model"]
    bands = decay["distance_bands"]
    retentions = [band["retention"] for band in bands]
    assert retentions == sorted(retentions, reverse=True), "距离越远保留率必须单调不升"
    band_names = {band["band"] for band in bands}
    center = decay["memory_center"]
    place_ids = {place["place_id"] for place in bundle["places"]}
    assert center["center_place_id"] in place_ids
    home = next(place for place in bundle["places"] if place["place_id"] == center["center_place_id"])
    lat = float(home["center"]["lat"])
    lon = float(home["center"]["lon"])
    assert abs(lat - float(center["center_coordinates"]["lat"])) < 0.5, "decay model 原点必须与 places 中心一致"
    assert abs(lon - float(center["center_coordinates"]["lon"])) < 0.5, "decay model 原点必须与 places 中心一致"
    for place in bundle["places"]:
        assert place["distance_band"] in band_names, place["place_id"]
        assert place["center"]["radius_km"] > 0
        assert 0 <= float(place["memory_salience"]) <= 1
    # 近处地点应显著多于远处
    near = sum(1 for place in bundle["places"] if place["distance_band"] in {"0-1KM", "1-3KM"})
    far = sum(1 for place in bundle["places"] if place["distance_band"] in {"150-3000KM", "3000KM+"})
    assert near > far


def test_place_coordinates_are_fuzzy_and_near_hometown(bundle):
    for place in bundle["places"]:
        center = place["center"]
        assert center["radius_km"] >= 1, "个人地点坐标必须模糊化"
        # 允许旅行/海外地点；家乡圈内地点应落在贵州德江附近
        if place["distance_band"] in {"0-1KM", "1-3KM", "3-10KM", "10-40KM"}:
            assert 27.5 <= float(center["lat"]) <= 29.5, place["place_id"]
            assert 107.0 <= float(center["lon"]) <= 109.5, place["place_id"]


def test_canon_facts_are_preserved(bundle):
    people_names = {person["name"] for person in bundle["people"]}
    assert "沈心沫" in people_names
    assert "墨辞烟" in people_names
    subject = next(person for person in bundle["people"] if person["name"] == "沈心沫")
    assert subject.get("existing_canonical") is True
    partner = next(person for person in bundle["people"] if person["name"] == "墨辞烟")
    assert partner.get("existing_canonical") is True
    # 不发生与既有 canon 的明显冲突
    assert subject.get("birth_date") == "2001-05-20"
    school_names = {"梅子小学", "复兴中学", "铜仁一中", "御茶水女子大学"}
    company_documents = "\n".join(document["body"] for document in bundle["documents"])
    assert "智慧幻方" in company_documents
    assert any(name in company_documents for name in school_names)


def test_age_band_distribution_covers_most_life_stages(bundle):
    bands = set()
    for event in bundle["events"]:
        temporal = event.get("time", {})
        start = parse_datetime(temporal.get("start"))
        months = age_months_for(start)
        band = age_band_for(months)
        if band:
            bands.add(band)
    assert len(bands) >= 5, f"覆盖年龄带过少: {bands}"
    assert all(band in {item[2] for item in AGE_BANDS} for band in bands)


def test_validate_bundle_fails_loud(bundle):
    broken = copy.deepcopy(bundle)
    broken["events"].append(copy.deepcopy(broken["events"][0]))
    with pytest.raises(BundleError):
        validate_bundle(broken)

    broken = copy.deepcopy(bundle)
    broken["events"][0]["participants"] = ["BIO-PER-DOES-NOT-EXIST"]
    with pytest.raises(BundleError):
        validate_bundle(broken)

    broken = copy.deepcopy(bundle)
    broken["memories"][0]["event_id"] = "BIO-EVT-MISSING"
    with pytest.raises(BundleError):
        validate_bundle(broken)

    broken = copy.deepcopy(bundle)
    broken["events"][0]["reality_mode"] = "REAL_WORLD_SOURCE"
    with pytest.raises(BundleError):
        validate_bundle(broken)
