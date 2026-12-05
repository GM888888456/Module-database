import json
from pathlib import Path

ROOT = Path(__file__).parents[1]


def test_monthly_memory_grid_has_312_relative_age_months():
    seed = json.loads((ROOT / "seed/life_history/shen_xinmo_timeline_0_25.json").read_text(encoding="utf-8"))
    months = seed["monthly_slots"]
    assert len(months) == 312
    assert seed["monthly_period_slots"] == 312
    assert len({month["slot_id"] for month in months}) == 312
    assert months[0]["period"] == {
        "age_year": 0, "month_in_age": 1, "age_month_index": 0, "label": "0岁第1个月"
    }
    assert months[-1]["period"] == {
        "age_year": 25, "month_in_age": 12, "age_month_index": 311, "label": "25岁第12个月"
    }
    assert all(month["status"] == "UNKNOWN" for month in months)
    assert all(month["calendar_date_status"] == "UNKNOWN" for month in months)


def test_monthly_grid_has_5616_retrieval_points_from_18_dimensions():
    seed = json.loads((ROOT / "seed/life_history/shen_xinmo_timeline_0_25.json").read_text(encoding="utf-8"))
    assert len(seed["retrieval_dimensions"]) == 18
    assert seed["total_retrieval_points"] == 5616
    assert seed["monthly_period_slots"] * len(seed["retrieval_dimensions"]) == 5616
    assert len({item["dimension"] for item in seed["retrieval_dimensions"]}) == 18
    assert all(item["prompt"] for item in seed["retrieval_dimensions"])


def test_monthly_scaffold_does_not_infer_calendar_dates_or_school_enrollment():
    seed = json.loads((ROOT / "seed/life_history/shen_xinmo_timeline_0_25.json").read_text(encoding="utf-8"))
    assert all(month["institution"] is None for month in seed["monthly_slots"])
    assert all(month["school_term_ref"] is None for month in seed["monthly_slots"])
    assert all(month["status"] == "UNKNOWN" for month in seed["monthly_slots"])
    assert "不绑定年龄月" in seed["granularity_model"]["school_axis"]


def test_monthly_grid_is_additive_and_bootstrapped():
    migration = (ROOT / "migrations/017_life_history_monthly_retrieval_grid.sql").read_text(encoding="utf-8")
    bootstrap = (ROOT / "src/amo_data/bootstrap_life_history.py").read_text(encoding="utf-8")
    assert "CREATE TABLE life_history_monthly_periods" in migration
    assert "CREATE TABLE life_history_retrieval_points" in migration
    assert "account_knowledge_storage_life_history_monthly_periods" in migration
    assert "account_knowledge_storage_life_history_retrieval_points" in migration
    assert "_bootstrap_monthly_retrieval_grid" in bootstrap
    assert "len(months) != 312" in bootstrap
    assert "len(dimensions) != 18" in bootstrap
    assert "retrieval_points" in bootstrap
