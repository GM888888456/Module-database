from datetime import datetime, timedelta, timezone

import pytest

from amo_data.scheduler import next_schedule_time


def test_daily_schedule_uses_database_timezone_and_returns_utc():
    result = next_schedule_time(
        {
            "kind": "rrule",
            "rule": "FREQ=DAILY;BYHOUR=9;BYMINUTE=0",
            "dtstart": "2026-12-04T09:00:00+09:00",
        },
        "Asia/Tokyo",
        now=datetime(2026, 12, 4, 8, 0, tzinfo=timezone(timedelta(hours=9))),
    )
    assert result == datetime(2026, 12, 4, 0, 0, tzinfo=timezone.utc)


def test_schedule_exceptions_skip_matching_local_date():
    result = next_schedule_time(
        {
            "kind": "rrule",
            "rule": "FREQ=DAILY;BYHOUR=9;BYMINUTE=0",
            "dtstart": "2026-12-04T09:00:00+09:00",
        },
        "Asia/Tokyo",
        now=datetime(2026, 12, 4, 8, 0, tzinfo=timezone(timedelta(hours=9))),
        exceptions=["2026-12-04"],
    )
    assert result == datetime(2026, 12, 5, 0, 0, tzinfo=timezone.utc)


def test_once_schedule_keeps_requested_instant():
    result = next_schedule_time(
        {"kind": "once", "run_at": "2026-12-05T12:30:00+08:00"},
        "Asia/Shanghai",
    )
    assert result == datetime(2026, 12, 5, 4, 30, tzinfo=timezone.utc)


def test_invalid_timezone_is_rejected():
    with pytest.raises(ValueError):
        next_schedule_time(
            {"kind": "once", "run_at": "2026-12-05T12:30:00+08:00"},
            "Not/A_Real_Zone",
        )


def test_catch_up_anchor_advances_past_current_occurrence():
    due = datetime(2026, 12, 4, 9, 0, tzinfo=timezone(timedelta(hours=9)))
    result = next_schedule_time(
        {
            "kind": "rrule",
            "rule": "FREQ=DAILY;BYHOUR=9;BYMINUTE=0",
            "dtstart": "2026-12-04T09:00:00+09:00",
        },
        "Asia/Tokyo",
        now=due + timedelta(microseconds=1),
    )
    assert result == datetime(2026, 12, 5, 0, 0, tzinfo=timezone.utc)
