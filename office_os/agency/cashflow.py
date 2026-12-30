"""A 13-week cash forecast from the books: when money comes in and goes out, week by week.

* Money in:  each open invoice, on its due date plus the number of days that customer
             has usually paid late before (the median of their paid invoices). A customer
             with no history gets the median of everyone's, or 0 days. An invoice already
             more than DOUBTFUL_AFTER days late is left out of the weeks and listed as
             doubtful, so the forecast doesn't lean on money that may never come.
* Money out: each open bill on its due date. Overdue bills fall in the first week.
* Repeats:   salary, rent and the like that the owner lists, monthly on a day of the
             month or every N days.

It shows each week's money in, money out and closing balance, the lowest point, and the
first week the balance drops under the floor the owner gives, with the bills due that week,
so they can see what to move before it happens. It only reads; nothing is paid or sent.
"""
from __future__ import annotations

import calendar
from datetime import date, timedelta
from statistics import median
from typing import Any, Dict, List, Optional, Sequence

from . import ledger as L

WEEKS = 13
DOUBTFUL_AFTER = 90   # days past due


def _paid_on(d: L.Document) -> Optional[date]:
    """The day an invoice was fully paid, if its payments were dated."""
    if d.open_amount > 0:
        return None
    days = [L.parse_date(p["on"]) for p in (d.extra or {}).get("payments") or [] if p.get("on")]
    return max(days) if days else None


def payment_habits(docs: Sequence[L.Document]) -> Dict[str, Any]:
    """How many days late each customer usually pays, from their fully paid, dated invoices."""
    late: Dict[str, List[int]] = {}
    for d in docs:
        on = _paid_on(d)
        if on is not None:
            late.setdefault(d.party, []).append(max((on - d.due).days, 0))
    every = [x for xs in late.values() for x in xs]
    return {"parties": {p: {"days_late": int(median(xs)), "paid_invoices": len(xs)} for p, xs in late.items()},
            "default": int(median(every)) if every else 0}


def _monthly(day: int, start: date, end: date) -> List[date]:
    out, y, m = [], start.year, start.month
    while date(y, m, 1) <= end:
        d = date(y, m, min(day, calendar.monthrange(y, m)[1]))
        if start <= d <= end:
            out.append(d)
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def _repeat_days(item: Dict[str, Any], start: date, end: date) -> List[date]:
    if item.get("day_of_month"):
        return _monthly(int(item["day_of_month"]), start, end)
    every = int(item.get("every_days") or 0)
    if every <= 0:
        raise ValueError(f"{item.get('name', 'a repeat')}: give day_of_month or every_days")
    d = L.parse_date(item["first"]) if item.get("first") else start
    out = []
    while d <= end:
        if d >= start:
            out.append(d)
        d += timedelta(days=every)
    return out


def forecast(settings, opening: int, as_of: Optional[date] = None, weeks: int = WEEKS, floor: int = 0,
             repeats: Sequence[Dict[str, Any]] = ()) -> Dict[str, Any]:
    """`opening` and `floor` are in paise. Each repeat is {"name", "amount" (paise, minus for money out),
    and "day_of_month" or "every_days" with an optional "first" day}."""
    as_of = as_of or date.today()
    end = as_of + timedelta(days=7 * weeks - 1)
    led = L.Ledger(settings)
    invoices = led.documents("invoice")
    habits = payment_habits(invoices)
    moves: List[Dict[str, Any]] = []
    doubtful, later = [], []

    for d in invoices:
        if d.open_amount <= 0 or d.issued > as_of:
            continue
        overdue = (as_of - d.due).days
        if overdue > DOUBTFUL_AFTER:
            doubtful.append({"number": d.number, "party": d.party, "due": d.due.isoformat(),
                             "days_late": overdue, "open": L.rupees(d.open_amount)})
            continue
        habit = habits["parties"].get(d.party, {}).get("days_late", habits["default"])
        when = max(d.due + timedelta(days=habit), as_of)
        row = {"day": when, "amount": d.open_amount, "what": f"invoice {d.number}", "party": d.party,
               "why": f"due {d.due.isoformat()}" + (f", usually paid {habit} days late" if habit else "")}
        (moves if when <= end else later).append(row)

    for d in led.documents("bill"):
        if d.open_amount <= 0 or d.issued > as_of:
            continue
        when = max(d.due, as_of)
        row = {"day": when, "amount": -d.open_amount, "what": f"bill {d.number}", "party": d.party,
               "why": f"due {d.due.isoformat()}" + (" (overdue)" if d.due < as_of else "")}
        (moves if when <= end else later).append(row)

    for r in repeats:
        for day in _repeat_days(r, as_of, end):
            moves.append({"day": day, "amount": int(r["amount"]), "what": str(r.get("name", "repeat")),
                          "party": "", "why": "repeats"})

    rows, balance = [], opening
    low = {"week": 0, "balance": opening}
    below = None
    for k in range(weeks):
        start, stop = as_of + timedelta(days=7 * k), as_of + timedelta(days=7 * k + 6)
        these = sorted((m for m in moves if start <= m["day"] <= stop), key=lambda m: (m["day"], m["amount"]))
        inn = sum(m["amount"] for m in these if m["amount"] > 0)
        out = -sum(m["amount"] for m in these if m["amount"] < 0)
        balance += inn - out
        rows.append({"week": k + 1, "from": start.isoformat(), "to": stop.isoformat(), "in": L.rupees(inn),
                     "out": L.rupees(out), "closing": L.rupees(balance),
                     "items": [{"day": m["day"].isoformat(), "what": m["what"], "party": m["party"],
                                "amount": L.rupees(m["amount"]), "why": m["why"]} for m in these]})
        if balance < low["balance"]:
            low = {"week": k + 1, "balance": balance}
        if below is None and balance < floor:
            below = {"week": k + 1, "from": start.isoformat(), "balance": L.rupees(balance),
                     "short_by": L.rupees(floor - balance),
                     "bills_that_week": [i for i in rows[-1]["items"] if i["amount"] < 0]}
    return {"as_of": as_of.isoformat(), "opening": L.rupees(opening), "floor": L.rupees(floor),
            "weeks": rows, "closing": L.rupees(balance),
            "lowest": {"week": low["week"], "balance": L.rupees(low["balance"])},
            "below_floor": below,
            "doubtful": sorted(doubtful, key=lambda r: -r["days_late"]),
            "after_horizon": [{"day": m["day"].isoformat(), "what": m["what"], "party": m["party"],
                               "amount": L.rupees(m["amount"])} for m in sorted(later, key=lambda m: m["day"])],
            "habits": {p: h["days_late"] for p, h in sorted(habits["parties"].items())},
            "habit_default": habits["default"]}


def readable(r: Dict[str, Any]) -> Dict[str, Any]:
    """The forecast with a few plain lines on top."""
    lines = [f"Cash now ₹{r['opening']:,.2f}; in {len(r['weeks'])} weeks ₹{r['closing']:,.2f}."]
    low = r["lowest"]
    if low["week"]:
        lines.append(f"Lowest point: ₹{low['balance']:,.2f} in week {low['week']}.")
    b = r["below_floor"]
    if b:
        lines.append(f"Week {b['week']} (from {b['from']}) drops ₹{b['short_by']:,.2f} under your floor"
                     + (f"; {len(b['bills_that_week'])} bill(s) fall due that week." if b["bills_that_week"] else "."))
    if r["doubtful"]:
        lines.append(f"{len(r['doubtful'])} invoice(s) more than {DOUBTFUL_AFTER} days late are left out as doubtful: "
                     f"₹{sum(d['open'] for d in r['doubtful']):,.2f}.")
    return dict(r, summary=lines)
