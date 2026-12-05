import json
from pathlib import Path

ROOT = Path(__file__).parents[1]
LIFE = ROOT / "seed/life_history"


def test_pre_primary_capture_matrix_covers_six_years_and_108_cells():
    data = json.loads((LIFE / "stages/pre_primary_capture_matrix.json").read_text(encoding="utf-8"))
    assert data["coverage"]["period_count"] == 6
    assert data["coverage"]["domains"] == 18
    assert data["coverage"]["capture_cells"] == 108
    assert len(data["periods"]) == 6
    assert all(len(period["cells"]) == 18 for period in data["periods"])


def test_pre_primary_capture_cells_default_to_unknown_without_fake_facts():
    data = json.loads((LIFE / "stages/pre_primary_capture_matrix.json").read_text(encoding="utf-8"))
    for period in data["periods"]:
        for cell in period["cells"]:
            assert cell["status"] == "UNKNOWN"
            assert cell["facts"] == []
            assert cell["source_refs"] == []
            assert all(dimension["status"] == "UNKNOWN" for dimension in cell["dimensions"])


def test_childhood_relationship_and_reading_remain_undated():
    data = json.loads((LIFE / "stages/pre_primary_capture_matrix.json").read_text(encoding="utf-8"))
    anchors = {item["source_event_id"]: item for item in data["shared_unassigned_anchors"]}
    assert anchors["EXP-001"]["status"] == "CONFIRMED_BUT_UNDATED"
    assert anchors["EXP-002"]["status"] == "CONFIRMED_BUT_UNDATED"
    assert data["completeness"]["dated_childhood_anchors"] == 1


def test_capture_matrix_preserves_witness_and_privacy_boundaries():
    data = json.loads((LIFE / "stages/pre_primary_capture_matrix.json").read_text(encoding="utf-8"))
    roles = data["evidence_contract"]["narrator_roles"]
    assert "SELF_RECOLLECTION" in roles and "FAMILY_REPORTED" in roles
    assert any("不伪装成沈心沫自己的记忆" in rule for rule in data["evidence_contract"]["rules"])
    assert any("PRIVATE" in rule for rule in data["evidence_contract"]["rules"])
