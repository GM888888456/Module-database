import json
from pathlib import Path

ROOT = Path(__file__).parents[1]
SEED_DIR = ROOT / "seed" / "life_history"


def test_all_life_history_seed_files_use_shen_xinmo_as_canonical_subject():
    for path in SEED_DIR.glob("*.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        if "subject" in data and isinstance(data["subject"], str):
            assert data["subject"] == "沈心沫", path.name
        if "canonical_name" in data:
            assert data["canonical_name"] == "沈心沫", path.name
        if "participants" in data:
            for participant in data["participants"]:
                if participant.get("role") == "WIFE":
                    assert participant["canonical_name"] == "沈心沫", path.name


def test_superseded_names_are_not_current_canonical_identity():
    profile = json.loads((SEED_DIR / "shen_xinmo.json").read_text(encoding="utf-8"))
    assert profile["subject"]["canonical_name"] == "沈心沫"
    assert "沈晓沫" not in profile["subject"]["aliases"]
    assert "谢含沫" not in profile["subject"]["aliases"]
