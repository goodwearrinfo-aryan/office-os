"""Acceptance test, written before the module. It is skipped until office_os/app_days.py exists."""
from datetime import datetime, timedelta, timezone

import pytest

days = pytest.importorskip("office_os.app_days")
IST = timezone(timedelta(hours=5, minutes=30))


def ts(day, hour, minute=0):
    return datetime(2027, 1, day, hour, minute, tzinfo=IST).timestamp()


NOW = ts(2, 15, 35)


def test_the_name_of_a_day():
    assert days.name(ts(2, 0, 5), NOW, IST) == "Today"
    assert days.name(ts(1, 23, 55), NOW, IST) == "Yesterday"
    assert days.name(datetime(2026, 12, 31, 12, tzinfo=IST).timestamp(), NOW, IST) == "Thursday, Dec 31"
    assert days.name(ts(2, 0, 5), ts(2, 0, 10), timezone.utc) == "Today", "the day is counted in the given time zone"
    assert days.name(0, NOW, IST) == "Earlier" and days.name(None, NOW, IST) == "Earlier"


def test_rows_come_in_days_newest_first():
    rows = [{"ref": "a", "at": ts(1, 17, 8)}, {"ref": "b", "at": ts(2, 15, 31)}, {"ref": "c", "at": ts(1, 16, 59)}, {"ref": "d", "at": None}]
    got = days.group(rows, NOW, IST)
    assert [(g["day"], [r["ref"] for r in g["rows"]]) for g in got] == [("Today", ["b"]), ("Yesterday", ["a", "c"]), ("Earlier", ["d"])]
    assert got[0]["rows"][0]["when"] == "3:31 PM" and got[1]["rows"][1]["when"] == "4:59 PM" and got[2]["rows"][0]["when"] == ""
    assert "when" not in rows[0], "the given rows stay as they were"
    assert days.group([], NOW, IST) == []


def test_the_last_day_something_passed():
    passed = [ts(1, 17), ts(1, 16), datetime(2026, 12, 31, 9, tzinfo=IST).timestamp()]
    failed = [ts(1, 10), ts(1, 11), ts(1, 12), ts(2, 3)]
    assert days.last(passed, failed, NOW, IST) == {"day": "Yesterday", "passed": 2, "failed": 3, "today": False}
    assert days.last(passed + [ts(2, 9)], failed, NOW, IST) == {"day": "Today", "passed": 1, "failed": 1, "today": True}
    assert days.last([], failed, NOW, IST) is None
