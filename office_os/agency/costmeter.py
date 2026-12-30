"""Agency cost meter: counts model calls and paid money."""
from datetime import date, datetime, timedelta


def _day(value):
    """Return a date for a datetime, date, or ISO string, else None."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value).date()
        except ValueError:
            try:
                return date.fromisoformat(value)
            except ValueError:
                return None
    return None


def read(calls, settings, today=None, week_start=None):
    """Summarize model calls: today/week counts, cap usage, paid money."""
    today = today or date.today()
    week_start = week_start or (today - timedelta(days=6))
    price = getattr(settings, "paid_call_price_paise", 0) or 0
    cap = getattr(settings, "daily_call_cap", 200) or 200
    today_counts = {}
    week_counts = {}
    paid = 0
    for call in calls:
        d = _day(call.get("at"))
        if d is None:
            continue
        model = call.get("model")
        if d == today:
            today_counts[model] = today_counts.get(model, 0) + 1
        if week_start <= d <= today:
            week_counts[model] = week_counts.get(model, 0) + 1
        if call.get("paid"):
            paid += 1
    calls_used = sum(today_counts.values())
    return {
        "today": today_counts,
        "week": week_counts,
        "calls_used": calls_used,
        "daily_cap": cap,
        "paid": paid,
        "spent_paise": paid * price,
    }


def line(summary):
    """One plain line for a summary."""
    paise = summary.get("spent_paise", 0)
    if paise % 100 == 0:
        rupees = "Rs {}".format(paise // 100)
    else:
        rupees = "Rs {:.2f}".format(paise / 100)
    return "Today: {} of {} free calls, {} paid, {} spent".format(
        summary.get("calls_used", 0),
        summary.get("daily_cap", 0),
        summary.get("paid", 0),
        rupees,
    )


def warn(summary):
    """Warning text if paid calls exist or the cap is near, else None."""
    paid = summary.get("paid", 0)
    if paid:
        return "Warning: {} paid call(s) this period".format(paid)
    calls_used = summary.get("calls_used", 0)
    cap = summary.get("daily_cap", 0)
    if cap and cap - calls_used <= 10:
        return "Warning: daily cap nearly reached ({} of {})".format(calls_used, cap)
    return None
