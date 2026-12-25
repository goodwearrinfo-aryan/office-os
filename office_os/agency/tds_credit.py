"""TDS that customers deducted from what they paid you: matched against Form 26AS, customer by customer.

When a customer deducts TDS, they pay the invoice short and the tax shows as a credit in
your Form 26AS (or the AIS) once they file their return. The credit only counts toward your
own tax if it really is there, so a CA checks three things before the year's return:

  missing credit     a customer paid short, but nothing from them shows in 26AS yet
                     (they may not have filed, or used a wrong PAN): ask them for it
  credit gap         26AS shows a different amount of TDS from them than they kept back
  not in the books   26AS shows TDS from someone who isn't a customer in the books, or
                     on more than you invoiced them: an income line may be missing

This reads a 26AS or AIS export as a CSV (deductor name, TAN, section, date, amount paid
or credited, tax deducted) and the invoices in Office's books. It never signs in to TRACES
or the income-tax portal, and asking a customer for anything goes on the Approvals tab as
a draft for the owner. Amounts are paise inside and rupees in what it returns.
"""
from __future__ import annotations

import csv
import io
import re
from datetime import date
from typing import Any, Dict, Iterable, List, Optional

from . import checks
from .accounting import AccountingError, parse_amount, parse_date
from .tds import fy_of

TAN_RE = re.compile(r"^[A-Z]{4}\d{5}[A-Z]$")
TOLERANCE = 100_00  # ₹100: rounding and small bank charges aren't a gap
SHORT_MAX = 0.12    # a short payment over 12% of the taxable value is more than TDS, so it isn't counted
NOISE = {"pvt", "private", "ltd", "limited", "llp", "the", "and", "co", "company", "india", "inc", "opc", "m/s", "ms"}


def norm_name(name: str) -> str:
    words = re.sub(r"[^a-z0-9 ]", " ", (name or "").lower()).split()
    return " ".join(w for w in words if w not in NOISE)


def same_party(a: str, b: str) -> bool:
    x, y = set(norm_name(a).split()), set(norm_name(b).split())
    if not x or not y:
        return False
    return x == y or (len(x & y) >= max(1, min(len(x), len(y))) and len(x & y) / max(len(x), len(y)) >= 0.5)


def _pick(row: Dict[str, str], *names: str) -> str:
    low = {re.sub(r"[^a-z0-9]", "", (k or "").lower()): v for k, v in row.items()}
    for n in names:
        v = low.get(re.sub(r"[^a-z0-9]", "", n.lower()))
        if v and str(v).strip():
            return str(v).strip()
    return ""


def read_26as(text: str) -> List[Dict[str, Any]]:
    """Lines from a 26AS (Part I) or AIS TDS export saved as CSV. Rows above the header are skipped."""
    rows = list(csv.reader(io.StringIO((text or "").lstrip("\ufeff"))))
    at = next((i for i, r in enumerate(rows[:60])
               if any("deductor" in (c or "").lower() for c in r)
               and any("deducted" in (c or "").lower() or "tds" in (c or "").lower() for c in r)), None)
    if at is None:
        raise AccountingError("couldn't find the 26AS header (a deductor column and a tax deducted column)")
    head = rows[at]
    out = []
    for i, r in enumerate(rows[at + 1:], start=at + 2):
        row = {head[j]: (r[j] if j < len(r) else "") for j in range(len(head))}
        name = _pick(row, "name of deductor", "deductor name", "deductor")
        when = _pick(row, "transaction date", "date of payment/credit", "date of payment", "date")
        if not name or not when:
            continue
        try:
            d = parse_date(when)
        except AccountingError:
            continue  # a total or legend line
        tan = _pick(row, "tan of deductor", "deductor tan", "tan").upper()
        out.append({"row": i, "deductor": name, "tan": tan if TAN_RE.match(tan) else "",
                    "section": _pick(row, "section", "section code", "information code"), "date": d,
                    "paid": abs(parse_amount(_pick(row, "amount paid/credited", "amount paid", "amount credited",
                                                    "amount", "transaction amount"))),
                    "tds": abs(parse_amount(_pick(row, "tax deducted", "tds deducted", "tds", "tax deducted at source"))),
                    "booked": _pick(row, "status of booking", "booking status").upper()[:1]})
    if not out:
        raise AccountingError("the 26AS file has a header but no TDS lines under it")
    return out


def invoices_from_ledger(settings, fy: str) -> List[Dict[str, Any]]:
    from . import ledger as L
    out = []
    for d in L.Ledger(settings).documents("invoice"):
        if fy_of(d.issued) != fy:
            continue
        x = d.extra or {}
        out.append({"number": d.number, "party": d.party, "tan": str(x.get("tan", "")).upper(), "date": d.issued,
                    "taxable": d.taxable, "total": d.total, "paid": d.paid})
    return out


def match(credits: Iterable[Dict[str, Any]], invoices: Iterable[Dict[str, Any]], fy: str) -> Dict[str, Any]:
    """Customer by customer for one financial year (e.g. "2026-27")."""
    credits = [c for c in credits if fy_of(c["date"]) == fy]
    invoices = list(invoices)
    parties: Dict[str, Dict[str, Any]] = {}
    for inv in invoices:
        p = parties.setdefault(inv["party"], {"party": inv["party"], "tans": set(), "invoiced": 0, "kept_back": 0,
                                              "short_invoices": [], "credits": [], "in_26as": 0, "tds_26as": 0})
        if inv.get("tan"):
            p["tans"].add(inv["tan"])
        p["invoiced"] += inv["taxable"]
        short = inv["total"] - inv["paid"]
        if inv["paid"] and 0 < short <= SHORT_MAX * inv["taxable"]:
            p["kept_back"] += short
            p["short_invoices"].append(inv["number"])
    strangers: List[Dict[str, Any]] = []
    for c in credits:
        home = next((p for p in parties.values() if c["tan"] and c["tan"] in p["tans"]), None) or \
            next((p for p in parties.values() if same_party(p["party"], c["deductor"])), None)
        if home is None:
            strangers.append(c)
            continue
        home["credits"].append(c["row"])
        home["in_26as"] += c["paid"]
        home["tds_26as"] += c["tds"]
    rows, flags = [], []
    for p in parties.values():
        if not p["kept_back"] and not p["credits"]:
            continue
        status = "matched"
        if p["kept_back"] and not p["credits"]:
            status = "missing_credit"
            flags.append({"party": p["party"], "flag": "missing_credit",
                          "why": f"paid ₹{p['kept_back'] / 100:,.2f} short on {len(p['short_invoices'])} invoice(s), "
                                 f"but no TDS from them shows in 26AS yet"})
        elif abs(p["tds_26as"] - p["kept_back"]) > TOLERANCE:
            status = "credit_gap"
            flags.append({"party": p["party"], "flag": "credit_gap",
                          "why": f"26AS shows ₹{p['tds_26as'] / 100:,.2f} TDS from them; they kept back "
                                 f"₹{p['kept_back'] / 100:,.2f}"})
        if p["in_26as"] > p["invoiced"] + TOLERANCE:
            flags.append({"party": p["party"], "flag": "more_than_invoiced",
                          "why": f"26AS shows ₹{p['in_26as'] / 100:,.2f} paid to you; the books invoiced them "
                                 f"₹{p['invoiced'] / 100:,.2f}"})
        rows.append({"party": p["party"], "status": status, "invoiced": p["invoiced"], "kept_back": p["kept_back"],
                     "tds_in_26as": p["tds_26as"], "paid_in_26as": p["in_26as"], "short_invoices": p["short_invoices"]})
    for c in strangers:
        flags.append({"party": c["deductor"], "flag": "not_in_books",
                      "why": f"26AS shows ₹{c['tds'] / 100:,.2f} TDS on ₹{c['paid'] / 100:,.2f} from someone who "
                             f"isn't a customer in the books"})
    return {"fy": fy, "rows": rows, "flags": flags, "credit_total": sum(c["tds"] for c in credits),
            "kept_back_total": sum(p["kept_back"] for p in parties.values())}


def readable(result: Dict[str, Any]) -> Dict[str, Any]:
    r = lambda p: round(p / 100, 2)  # noqa: E731
    return {"fy": result["fy"], "tds_in_26as": r(result["credit_total"]), "kept_back_by_customers": r(result["kept_back_total"]),
            "flags": result["flags"],
            "customers": [dict(x, invoiced=r(x["invoiced"]), kept_back=r(x["kept_back"]), tds_in_26as=r(x["tds_in_26as"]),
                               paid_in_26as=r(x["paid_in_26as"])) for x in result["rows"]],
            "note": "Check with your CA before the year's return. Office doesn't sign in to TRACES or the "
                    "income-tax portal, and nothing goes to a customer without your yes."}


def ask_customers(settings, result: Dict[str, Any], sender: str = "Good Wearr") -> List[Dict[str, Any]]:
    """A drafted note to each customer whose TDS is missing from 26AS, as a check. Nothing is sent."""
    out = []
    for f in result["flags"]:
        if f["flag"] != "missing_credit":
            continue
        row = next(x for x in result["rows"] if x["party"] == f["party"])
        text = (f"Hi, our Form 26AS doesn't show the TDS you deducted on invoice(s) "
                f"{', '.join(row['short_invoices'][:5])} (₹{row['kept_back'] / 100:,.2f} in all) for "
                f"{result['fy']}. Could you check that it's filed under our PAN and share the TDS certificate? "
                f"Thank you, {sender}")
        out.append(checks.ask(settings, "accounting:26as", "reminder.draft",
                              {"party": f["party"], "invoice": ", ".join(row["short_invoices"][:5]), "text": text},
                              f"Ask {f['party']} about TDS missing from 26AS (₹{row['kept_back'] / 100:,.2f})",
                              risk="medium", ref=f"26as:{result['fy']}:{f['party']}"))
    return out
