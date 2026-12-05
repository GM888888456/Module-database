import json
from pathlib import Path

ROOT = Path(__file__).parents[1]


def test_monthly_memory_grid_covers_only_307_months_through_cutoff():
    seed = json.loads((ROOT / "seed/life_history/shen_xinmo_timeline_0_25.json").read_text(encoding="utf-8"))
    months = seed["monthly_slots"]
    assert len(months) == 307
    assert seed["monthly_period_slots"] == 307
    assert len({month["slot_id"] for month in months}) == 307
    assert months[0]["period"] == {
        "age_year": 0, "month_in_age": 1, "age_month_index": 0, "label": "0岁第1个月"
    }
    assert months[-1]["period"] == {
        "age_year": 25, "month_in_age": 7, "age_month_index": 306, "label": "25岁第7个月"
    }
    assert seed["monthly_scope_policy"]["cutoff_date"] == "2026-12-01"
    assert seed["monthly_scope_policy"]["partial_final_month"] is True
    assert seed["monthly_scope_policy"]["future_months_excluded"] == 5
    assert all(month["status"] == "UNKNOWN" for month in months)
    assert all(month["calendar_date_status"] == "UNKNOWN" for month in months)


def test_monthly_grid_has_more_than_5000_retrieval_points_from_18_dimensions():
    seed = json.loads((ROOT / "seed/life_history/shen_xinmo_timeline_0_25.json").read_text(encoding="utf-8"))
    assert len(seed["retrieval_dimensions"]) == 18
    assert seed["total_retrieval_points"] == 5526
    assert seed["monthly_period_slots"] * len(seed["retrieval_dimensions"]) == 5526
    assert len({item["dimension"] for item in seed["retrieval_dimensions"]}) == 18
    assert all(item["prompt"] for item in seed["retrieval_dimensions"])


def test_monthly_scaffold_does_not_infer_calendar_dates_or_school_enrollment():
    seed = json.loads((ROOT / "seed/life_history/shen_xinmo_timeline_0_25.json").read_text(encoding="utf-8"))
    assert all(month["institution"] is None for month in seed["monthly_slots"])
    assert all(month["school_term_ref"] is None for month in seed["monthly_slots"])
    assert all(month["status"] == "UNKNOWN" for month in seed["monthly_slots"])
    assert "不绑定年龄月" in seed["granularity_model"]["school_axis"]


def test_monthly_grid_is_additive_and_bootstrapped():
    migration = (ROOT / "migrations/027_life_history_monthly_retrieval_grid.sql").read_text(encoding="utf-8")
    bootstrap = (ROOT / "src/amo_data/bootstrap_life_history.py").read_text(encoding="utf-8")
    assert "CREATE TABLE life_history_monthly_periods" in migration
    assert "CREATE TABLE life_history_retrieval_points" in migration
    assert "account_knowledge_storage_life_history_monthly_periods" in migration
    assert "account_knowledge_storage_life_history_retrieval_points" in migration
    assert "_bootstrap_monthly_retrieval_grid" in bootstrap
    assert 'expected_months = timeline_seed.get("monthly_period_slots")' in bootstrap
    assert 'expected_points = timeline_seed.get("total_retrieval_points")' in bootstrap
    assert "len(dimensions) != 18" in bootstrap
    assert "retrieval_points" in bootstrap


def test_daily_calendar_covers_every_date_from_birth_through_age_25():
    from datetime import date, timedelta

    seed = json.loads((ROOT / "seed/life_history/shen_xinmo_timeline_0_25.json").read_text(encoding="utf-8"))
    calendar = seed["daily_calendar"]
    start = date.fromisoformat(calendar["coverage_start"])
    end = date.fromisoformat(calendar["coverage_end"])
    assert start == date(2001, 5, 20)
    assert end == date(2026, 12, 31)
    assert (end - start).days + 1 == 9357
    assert calendar["day_slots"] == 9357
    assert calendar["memory_cutoff_date"] == "2026-12-31"
    assert "首尾均包含" in calendar["coverage_rule"]
    assert "不延伸至26周岁生日" in calendar["coverage_rule"]
    assert len(calendar["daily_capture_channels"]) >= 10
    assert any("节日" in rule or "假期" in rule for rule in calendar["rules"])


def test_daily_calendar_separates_calendar_facts_from_personal_participation():
    migration = (ROOT / "migrations/028_life_history_daily_calendar.sql").read_text(encoding="utf-8")
    bootstrap = (ROOT / "src/amo_data/bootstrap_life_history.py").read_text(encoding="utf-8")
    assert "CREATE TABLE life_history_calendar_days" in migration
    assert "CREATE TABLE life_history_day_event_links" in migration
    assert "CREATE TABLE life_history_calendar_periods" in migration
    assert "CREATE TABLE life_history_calendar_day_periods" in migration
    assert "participation_status" in migration
    assert "OFFICIAL_SOURCE" in migration
    assert "validate_life_history_day_event_link" in migration
    assert "calendar day, event and link must have the same owner" in migration
    assert "cardinality(evidence_refs) > 0" in migration
    assert "_bootstrap_daily_calendar" in bootstrap
    assert "date.fromisoformat(birth)" in bootstrap
    assert 'calendar_config.get("coverage_end")' in bootstrap
    assert "expected_days = (end_date - birth_date).days + 1" in bootstrap
    assert "ON CONFLICT(owner_entity_id, calendar_date) DO NOTHING" in bootstrap
    assert "(current.year - birth_date.year) * 12 + current.month - birth_date.month" in bootstrap
    assert '"birthday_anniversary": (current.month, current.day) == (birth_date.month, birth_date.day)' in bootstrap


def test_calendar_source_catalog_is_bootstrapped_without_fabricating_holiday_dates():
    seed = json.loads((ROOT / "seed/life_history/shen_xinmo_calendar_sources.json").read_text(encoding="utf-8"))
    migration = (ROOT / "migrations/028_life_history_daily_calendar.sql").read_text(encoding="utf-8")
    bootstrap = (ROOT / "src/amo_data/bootstrap_life_history.py").read_text(encoding="utf-8")
    codes = {item["calendar_code"] for item in seed["calendars"]}
    assert {
        "CN_MAINLAND_STATUTORY_HOLIDAYS",
        "JP_NATIONAL_HOLIDAYS",
        "CN_GUIZHOU_SCHOOL_CALENDAR",
        "JP_OCHANOMIZU_ACADEMIC_CALENDAR",
        "CN_LUNAR_TRADITIONAL_FESTIVALS",
    } <= codes
    assert "CREATE TABLE life_history_calendar_sources" in migration
    assert "REFERENCES life_history_calendar_sources(calendar_code)" in migration
    assert "_bootstrap_calendar_sources" in bootstrap
    assert "shen_xinmo_calendar_sources.json" in bootstrap
    assert all(item["import_status"] != "IMPORTED" for item in seed["calendars"])
