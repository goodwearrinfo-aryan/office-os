"""Day naming, grouping, and last-passed-day summary for Office."""
from __future__ import annotations
from datetime import datetime, timedelta, timezone
from typing import Any

_WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _to_dt(ts: float | None, tz: timezone) -> datetime | None:
    """Convert timestamp to datetime in tz, or None."""
    return datetime.fromtimestamp(ts, tz) if ts is not None else None


def _date_key(dt: datetime) -> tuple[int, int, int]:
    """Return (year, month, day) for grouping."""
    return dt.year, dt.month, dt.day


def _format_time(dt: datetime) -> str:
    """Format as '3:31 PM' with no leading zero on hour."""
    h = dt.hour
    m = dt.minute
    if h == 0:
        h12, ap = 12, "AM"
    elif h < 12:
        h12, ap = h, "AM"
    elif h == 12:
        h12, ap = 12, "PM"
    else:
        h12, ap = h - 12, "PM"
    return f"{h12}:{m:02d} {ap}"


def name(ts: float | None, now: float, tz: timezone) -> str:
    """Return 'Today', 'Yesterday', 'Weekday, Mon DD', or 'Earlier'."""
    if ts is None or ts == 0:
        return "Earlier"
    dt = datetime.fromtimestamp(ts, tz)
    now_dt = datetime.fromtimestamp(now, tz)
    if _date_key(dt) == _date_key(now_dt):
        return "Today"
    if _date_key(dt) == _date_key(now_dt - timedelta(days=1)):
        return "Yesterday"
    return f"{_WEEKDAYS[dt.weekday()]}, {_MONTHS[dt.month - 1]} {dt.day}"


def group(rows: list[dict[str, Any]], now: float, tz: timezone) -> list[dict[str, Any]]:
    """Group rows by day (newest day first), rows newest first; rows without time go last under 'Earlier'."""
    if not rows:
        return []
    now_dt = datetime.fromtimestamp(now, tz)
    now_date = _date_key(now_dt)
    yesterday_date = _date_key(now_dt - timedelta(days=1))

    groups: dict[tuple[int, int, int] | str, list[dict[str, Any]]] = {}
    for row in rows:
        at = row.get("at")
        dt = _to_dt(at, tz) if at is not None else None
        if dt is None:
            key = "Earlier"
        else:
            key = _date_key(dt)
        new_row = {**row, "when": _format_time(dt) if dt else ""}
        groups.setdefault(key, []).append(new_row)

    def sort_key(item: tuple[tuple[int, int, int] | str, list[dict[str, Any]]]) -> tuple[int, tuple[int, int, int]]:
        k, _ = item
        if k == "Earlier":
            return (3, (0, 0, 0))
        if k == now_date:
            return (0, k)
        if k == yesterday_date:
            return (1, k)
        return (2, tuple(-x for x in k))  # older dates: larger negative -> newer first

    sorted_groups = sorted(groups.items(), key=sort_key)
    result = []
    for key, grp in sorted_groups:
        day_name = "Earlier" if key == "Earlier" else name(datetime(*key, tzinfo=tz).timestamp(), now, tz)
        grp.sort(key=lambda r: r["at"] if r["at"] is not None else -1, reverse=True)
        result.append({"day": day_name, "rows": grp})
    return result


def last(passed: list[float], failed: list[float], now: float, tz: timezone) -> dict[str, Any] | None:
    """Return summary for newest day with a passed timestamp, or None if passed is empty."""
    if not passed:
        return None
    now_dt = datetime.fromtimestamp(now, tz)
    now_date = _date_key(now_dt)

    def get_date(ts: float) -> tuple[int, int, int]:
        return _date_key(datetime.fromtimestamp(ts, tz))

    passed_dates = [get_date(ts) for ts in passed]
    newest_date = max(passed_dates)
    passed_count = sum(1 for d in passed_dates if d == newest_date)
    failed_count = sum(1 for ts in failed if get_date(ts) == newest_date)
    # pick any passed ts from that day to compute day name
    sample_ts = next(ts for ts in passed if get_date(ts) == newest_date)
    day_name = name(sample_ts, now, tz)
    return {
        "day": day_name,
        "passed": passed_count,
        "failed": failed_count,
        "today": newest_date == now_date,
    }
