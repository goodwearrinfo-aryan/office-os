"""Tests for office_os.agency.costmeter."""
from datetime import date, datetime

from office_os.agency.costmeter import _day, read, line, warn


def _call(model="m", at="2024-05-10T09:00:00", paid=False, ok=True):
    return {"model": model, "ok": ok, "tokens_in": 10, "tokens_out": 5, "at": at, "paid": paid}


def test_day_parses_datetime_date_string_and_bad():
    assert _day(datetime(2024, 5, 10, 9, 0)) == date(2024, 5, 10)
    assert _day(date(2024, 5, 10)) == date(2024, 5, 10)
    assert _day("2024-05-10T09:00:00") == date(2024, 5, 10)
    assert _day("2024-05-10") == date(2024, 5, 10)
    assert _day("not-a-date") is None
    assert _day(None) is None


def test_read_counts_today_and_week(office):
    calls = [
        _call("a", "2024-05-10T08:00:00"),
        _call("a", "2024-05-10T10:00:00"),
        _call("b", "2024-05-08T12:00:00"),
        _call("b", "2024-05-01T12:00:00"),
    ]
    summary = read(calls, office, today=date(2024, 5, 10), week_start=date(2024, 5, 4))
    assert summary["today"] == {"a": 2}
    assert summary["week"] == {"a": 2, "b": 1}
    assert summary["calls_used"] == 2
    assert summary["paid"] == 0
    assert summary["spent_paise"] == 0


def test_read_paid_money_uses_settings_price(office):
    object.__setattr__(office, "paid_call_price_paise", 150)
    calls = [_call("a", "2024-05-10T08:00:00", paid=True), _call("a", "2024-05-10T09:00:00")]
    summary = read(calls, office, today=date(2024, 5, 10), week_start=date(2024, 5, 4))
    assert summary["paid"] == 1
    assert summary["spent_paise"] == 150


def test_read_zero_spent_when_unpaid(office):
    calls = [_call("a", "2024-05-10T08:00:00")]
    summary = read(calls, office, today=date(2024, 5, 10), week_start=date(2024, 5, 4))
    assert summary["spent_paise"] == 0


def test_line_formats_rupees():
    assert line({"calls_used": 142, "daily_cap": 200, "paid": 0, "spent_paise": 0}) == \
        "Today: 142 of 200 free calls, 0 paid, Rs 0 spent"
    assert line({"calls_used": 1, "daily_cap": 200, "paid": 1, "spent_paise": 150}) == \
        "Today: 1 of 200 free calls, 1 paid, Rs 1.50 spent"


def test_warn_paid_call_wins():
    assert warn({"paid": 2, "calls_used": 10, "daily_cap": 200}) == \
        "Warning: 2 paid call(s) this period"


def test_warn_near_cap():
    assert warn({"paid": 0, "calls_used": 195, "daily_cap": 200}) == \
        "Warning: daily cap nearly reached (195 of 200)"


def test_warn_none_when_ok():
    assert warn({"paid": 0, "calls_used": 100, "daily_cap": 200}) is None
