"""Bills from micro and small suppliers, against the MSME payment deadline.

Under section 15 of the MSMED Act 2006, a buyer pays a micro or small enterprise by the
day agreed in writing, and never more than 45 days after accepting the goods or service.
With no written agreement, the limit is 15 days. Late payment carries compound interest
under section 16 (monthly rests, three times the bank rate the RBI notifies), and the
income-tax rule that grew out of it lets the buyer claim the expense only in the year it
is paid, when it was paid late. Medium enterprises and traders are not covered.

Office takes the bill's date as the day of acceptance unless the bill says otherwise
(extra field "accepted"), and lists for each covered bill its last day to pay, whether it
was paid on time, and what to pay first. At the end of a financial year it lists the bills
whose expense moves to the year they are paid. It only reads; nothing is paid or sent,
and the numbers are for checking with a CA.
"""
from __future__ import annotations

import csv
import io
import re
from datetime import date, timedelta
from typing import Any, Dict, Iterable, List, Optional

from . import ledger as L
from .accounting import AccountingError, parse_date

NO_AGREEMENT_DAYS = 15
MAX_DAYS = 45
SOON_DAYS = 7
UDYAM = re.compile(r"^UDYAM-[A-Z]{2}-\d{2}-\d{7}$")
COVERED = ("micro", "small")


def _norm(name: str) -> str:
    s = re.sub(r"\b(pvt|private|ltd|limited|llp|co|company|and|the|m/s|ms)\b", " ", (name or "").lower())
    return re.sub(r"[^a-z0-9]", "", s)


def _pick(row: Dict[str, Any], *names: str) -> str:
    low = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
    for n in names:
        if low.get(n):
            return low[n]
    return ""


def _supplier(category: str, activity: str, udyam: str, agreed: Any, row: Any = "") -> Dict[str, Any]:
    cat = (category or "").strip().lower()
    for word in ("micro", "small", "medium"):
        if word in cat:
            cat = word
            break
    else:
        cat = "" if not cat or cat in ("no", "none", "-", "not msme", "na", "n/a") else cat
    act = (activity or "").strip().lower()
    act = "trading" if act.startswith(("trad", "retail", "whole")) else ("services" if act.startswith("serv")
                                                                      else ("manufacturing" if act.startswith("manu") else act))
    udyam = (udyam or "").strip().upper()
    try:
        days = int(str(agreed).strip()) if str(agreed or "").strip() else None
    except ValueError:
        raise AccountingError(f"row {row}: agreed days should be a number, not {agreed!r}")
    return {"category": cat, "activity": act, "udyam": udyam, "agreed_days": days,
            "udyam_ok": bool(UDYAM.match(udyam)) if udyam else None}


def read_suppliers(text: str) -> Dict[str, Dict[str, Any]]:
    """A supplier register as CSV: supplier (or party / name), category (micro, small, medium),
    activity (manufacturing, services, trading), udyam, and optionally agreed days."""
    out: Dict[str, Dict[str, Any]] = {}
    for i, r in enumerate(csv.DictReader(io.StringIO((text or "").lstrip("\ufeff"))), start=2):
        name = _pick(r, "supplier", "party", "vendor", "name")
        if not name:
            continue
        s = _supplier(_pick(r, "category", "msme", "msme category", "enterprise type", "type"),
                      _pick(r, "activity", "major activity", "nature"),
                      _pick(r, "udyam", "udyam number", "udyam registration", "urn"),
                      _pick(r, "agreed days", "agreed_days", "credit days", "payment terms"), row=i)
        out[_norm(name)] = dict(s, name=name)
    return out


def _from_bill(d: L.Document) -> Optional[Dict[str, Any]]:
    x = d.extra or {}
    if not any(x.get(k) for k in ("msme", "msme_category", "udyam")):
        return None
    return _supplier(str(x.get("msme_category") or x.get("msme") or ""), str(x.get("msme_activity") or ""),
                     str(x.get("udyam") or ""), x.get("agreed_days"), row=d.number)


def _paid_on(d: L.Document) -> Optional[date]:
    if d.open_amount > 0:
        return None
    days = [parse_date(p["on"]) for p in (d.extra or {}).get("payments") or [] if p.get("on")]
    return max(days) if days else None


def _fy_end(day: date) -> date:
    return date(day.year if day.month <= 3 else day.year + 1, 3, 31)


def check(bills: Iterable[L.Document], suppliers: Optional[Dict[str, Dict[str, Any]]] = None,
          as_of: Optional[date] = None) -> Dict[str, Any]:
    as_of = as_of or date.today()
    suppliers = suppliers or {}
    rows, not_covered, unknown = [], [], {}
    for d in bills:
        s = _from_bill(d) or suppliers.get(_norm(d.party))
        if s is None:
            if d.open_amount > 0:
                unknown.setdefault(d.party, 0)
                unknown[d.party] += d.open_amount
            continue
        if s["category"] not in COVERED or s["activity"] == "trading":
            not_covered.append({"number": d.number, "party": d.party,
                                "why": "a trader" if s["activity"] == "trading" and s["category"] in COVERED
                                else (f"{s['category']} enterprise" if s["category"] else "not an MSME")})
            continue
        accepted = parse_date((d.extra or {})["accepted"]) if (d.extra or {}).get("accepted") else d.issued
        agreed = s["agreed_days"]
        limit = min(agreed, MAX_DAYS) if agreed else NO_AGREEMENT_DAYS
        last_day = accepted + timedelta(days=limit)
        paid_on = _paid_on(d)
        if paid_on:
            state = "paid on time" if paid_on <= last_day else "paid late"
        elif as_of > last_day:
            state = "late"
        elif (last_day - as_of).days <= SOON_DAYS:
            state = "due soon"
        else:
            state = "not due yet"
        notes = []
        if agreed and agreed > MAX_DAYS:
            notes.append(f"the {agreed} agreed days are cut to {MAX_DAYS}")
        if s["udyam_ok"] is False:
            notes.append("the Udyam number doesn't look right")
        elif not s["udyam"]:
            notes.append("no Udyam number on file")
        rows.append({"number": d.number, "party": d.party, "category": s["category"], "accepted": accepted.isoformat(),
                     "limit_days": limit, "last_day": last_day.isoformat(), "open": L.rupees(d.open_amount),
                     "total": L.rupees(d.total), "paid_on": paid_on.isoformat() if paid_on else "",
                     "state": state, "days_late": max(((paid_on or as_of) - last_day).days, 0)
                     if state in ("late", "paid late") else 0, "notes": notes, "_d": d, "_last": last_day,
                     "_paid": paid_on})
    pay_first = [{k: r[k] for k in ("number", "party", "last_day", "open", "state")}
                 for r in sorted((r for r in rows if r["state"] in ("late", "due soon", "not due yet")),
                                 key=lambda r: r["_last"])]
    years: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        d, end = r["_d"], _fy_end(r["_d"].issued)
        moved = (r["_paid"] and r["_paid"] > r["_last"] and r["_paid"] > end) or \
                (not r["_paid"] and as_of > r["_last"] and as_of > end)
        keep = not r["_paid"] and as_of <= r["_last"] and r["_last"] > end
        if moved or keep:
            fy = f"{end.year - 1}-{str(end.year)[2:]}"
            y = years.setdefault(fy, {"moves_to_year_paid": [], "pay_by_last_day_to_keep": []})
            (y["moves_to_year_paid"] if moved else y["pay_by_last_day_to_keep"]).append(
                {"number": d.number, "party": d.party, "taxable": L.rupees(d.taxable), "last_day": r["last_day"]})
    for r in rows:
        for k in ("_d", "_last", "_paid"):
            r.pop(k)
    late = [r for r in rows if r["state"] == "late"]
    return {"as_of": as_of.isoformat(), "bills": rows, "pay_first": pay_first,
            "late_open": L.rupees(sum(int(round(r["open"] * 100)) for r in late)),
            "counts": {s: sum(1 for r in rows if r["state"] == s)
                       for s in ("late", "due soon", "not due yet", "paid late", "paid on time")},
            "years": years, "not_covered": not_covered,
            "ask_status": [{"party": p, "open": L.rupees(v)} for p, v in sorted(unknown.items())]}


def from_ledger(settings) -> List[L.Document]:
    return L.Ledger(settings).documents("bill")


def readable(r: Dict[str, Any]) -> Dict[str, Any]:
    c, lines = r["counts"], []
    if c["late"]:
        lines.append(f"{c['late']} bill(s) to micro or small suppliers are past the last day to pay: "
                     f"₹{r['late_open']:,.2f} open. Interest runs on these, and the expense counts only when paid.")
    if c["due soon"]:
        lines.append(f"{c['due soon']} more fall due within {SOON_DAYS} days.")
    if c["paid late"]:
        lines.append(f"{c['paid late']} were paid late before.")
    for fy, y in sorted(r["years"].items()):
        if y["moves_to_year_paid"]:
            lines.append(f"For {fy}, {len(y['moves_to_year_paid'])} bill(s) move to the year they're paid.")
        if y["pay_by_last_day_to_keep"]:
            lines.append(f"For {fy}, pay {len(y['pay_by_last_day_to_keep'])} bill(s) by their last day to keep the "
                         "expense in that year.")
    if r["ask_status"]:
        lines.append(f"{len(r['ask_status'])} supplier(s) with open bills have no MSME status on file.")
    if not lines:
        lines.append("No bill to a micro or small supplier is late.")
    return dict(r, summary=lines)
