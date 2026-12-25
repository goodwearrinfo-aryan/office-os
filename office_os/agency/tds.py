"""TDS on what the business pays: which bills need tax deducted, how much, and what's owed when.

Indian businesses must deduct income tax at source (TDS) from many payments to residents:
contractors, commission, rent, professional and technical fees, and large purchases of goods.
Missing it costs the expense deduction and adds interest, so it's one of the things a CA
checks first. This reads the purchase and expense register (or Office's own books) and says,
bill by bill, what should have been deducted under section 393(1) of the Income-tax Act,
2025 (the table that replaced sections 194C, 194H, 194I, 194J and 194Q from 1 April 2026):

  contract       6(i)    1% to an individual or HUF, 2% to others; over ₹30,000 a bill or ₹1,00,000 a year
  commission     1(ii)   2%, over ₹20,000 a year
  rent_plant     2(ii)   2% for machinery, plant or equipment, over ₹50,000 a month
  rent_building  2(ii)   10% for land, building or furniture, over ₹50,000 a month
  professional   6(iii)a 10%, over ₹50,000 a year
  technical      6(iii)b 2%, over ₹50,000 a year
  goods          8(ii)   0.1% on what's bought from one seller beyond ₹50 lakh in the year

An individual or HUF that isn't a "specified person" deducts only under 2(i) (rent, 2%) and
6(ii) (2% once contract, commission and professional payments to one payee pass ₹50 lakh).

When a yearly limit is crossed, TDS is due on the whole year's payments to that payee, so
the bill that crosses it carries a catch-up for the earlier ones. A payee with no valid PAN
gets the higher rate (by default 20%, or twice the normal rate if that's more, and 5% for
goods; set `no_pan_rate` if your CA says otherwise). TDS is worked out on the amount before
GST when the bill shows GST separately.

It also compares what the books show as deducted with what was due, and lists what to
deposit each month (by the 7th of the next month; for March, by 30 April) and the
quarter's return lines. It's a worksheet for the owner or the CA: Office doesn't file the
return, deposit tax or sign in to the income-tax portal. Amounts are paise inside and rupees
in what it returns.
"""
from __future__ import annotations

import csv
import io
import re
from datetime import date
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .accounting import AccountingError, parse_amount, parse_date

SOURCE = "Income-tax Act, 2025, section 393(1) table (incometaxindia.gov.in), read 25 Dec 2026"
PAN_RE = re.compile(r"^[A-Z]{5}\d{4}[A-Z]$")
TOLERANCE = 100  # paise

# nature: (label, table entry, rate in basis points for (individual/HUF, others), kind, limit in paise)
# kind: "bill_or_year" (a bill limit and a yearly limit), "year", "month", "beyond_year"
NATURES: Dict[str, Tuple[str, str, Tuple[int, int], str, Tuple[int, ...]]] = {
    "contract": ("Payment to a contractor", "6(i)", (100, 200), "bill_or_year", (30_000_00, 1_00_000_00)),
    "commission": ("Commission or brokerage", "1(ii)", (200, 200), "year", (20_000_00,)),
    "rent_plant": ("Rent for machinery, plant or equipment", "2(ii)", (200, 200), "month", (50_000_00,)),
    "rent_building": ("Rent for land, building or furniture", "2(ii)", (1000, 1000), "month", (50_000_00,)),
    "professional": ("Fees for professional services", "6(iii)(a)", (1000, 1000), "year", (50_000_00,)),
    "technical": ("Fees for technical services", "6(iii)(b)", (200, 200), "year", (50_000_00,)),
    "goods": ("Purchase of goods", "8(ii)", (10, 10), "beyond_year", (50_00_000_00,)),
}
# an individual or HUF payer that isn't a specified person
SMALL_PAYER = {
    "rent_plant": ("2(i)", 200, "month", (50_000_00,)),
    "rent_building": ("2(i)", 200, "month", (50_000_00,)),
    "contract": ("6(ii)", 200, "pooled_year", (50_00_000_00,)),
    "commission": ("6(ii)", 200, "pooled_year", (50_00_000_00,)),
    "professional": ("6(ii)", 200, "pooled_year", (50_00_000_00,)),
}
WORDS = [
    ("rent_plant", ("machine", "plant", "equipment", "generator", "vehicle hire", "crane")),
    ("rent_building", ("rent", "lease", "office space", "warehouse", "godown")),
    ("commission", ("commission", "brokerage", "agent fee")),
    ("technical", ("technical", "software support", "maintenance service", "it support")),
    ("professional", ("professional", "legal", "lawyer", "audit", "ca fee", "consult", "doctor", "architect",
                      "design fee", "advisory")),
    ("contract", ("contract", "job work", "labour", "labor", "transport", "freight", "courier", "printing",
                  "catering", "advertis", "manpower", "security service", "housekeeping")),
    ("goods", ("goods", "purchase", "material", "raw", "stock", "fabric", "inventory")),
]


def nature_of(text: str) -> str:
    """The TDS nature a bill's description or category points to, or "" if none fits."""
    t = (text or "").strip().lower().replace("-", "_")
    if t in NATURES:
        return t
    for key, words in WORDS:
        if any(w in t for w in words):
            if key == "rent_plant" and "rent" not in t and "hire" not in t:
                continue  # "machine" alone is a purchase, not rent
            return key
    return ""


def payee_kind(pan: str) -> str:
    """individual, huf or other, from the PAN's fourth letter; "" for a missing or invalid PAN."""
    p = (pan or "").strip().upper()
    if not PAN_RE.match(p):
        return ""
    return {"P": "individual", "H": "huf"}.get(p[3], "other")


def fy_of(d: date) -> str:
    start = d.year if d.month >= 4 else d.year - 1
    return f"{start}-{(start + 1) % 100:02d}"


def quarter_of(d: date) -> str:
    return {4: "Q1", 5: "Q1", 6: "Q1", 7: "Q2", 8: "Q2", 9: "Q2", 10: "Q3", 11: "Q3", 12: "Q3",
            1: "Q4", 2: "Q4", 3: "Q4"}[d.month]


def deposit_by(d: date) -> date:
    """Tax deducted in a month is deposited by the 7th of the next month; March's by 30 April."""
    if d.month == 3:
        return date(d.year, 4, 30)
    return date(d.year + (d.month == 12), d.month % 12 + 1, 7)


def _pick(row: Dict[str, str], *names: str) -> str:
    low = {(k or "").strip().lower(): v for k, v in row.items()}
    for n in names:
        if str(low.get(n, "") or "").strip():
            return str(low[n]).strip()
    return ""


def read_register(text: str) -> List[Dict[str, Any]]:
    """Bills from a CSV: date, party (or vendor), pan, nature (or category / description),
    amount (before GST; or taxable), and optionally number and tds (what was deducted)."""
    out = []
    for i, r in enumerate(csv.DictReader(io.StringIO((text or "").lstrip("\ufeff"))), start=2):
        if not any((v or "").strip() for v in r.values()):
            continue
        when = _pick(r, "date", "bill date", "invoice date")
        try:
            d = parse_date(when)
        except AccountingError:
            raise AccountingError(f"row {i}: can't read the date {when!r}")
        base = _pick(r, "taxable", "taxable value", "amount before gst", "amount", "value")
        out.append({"row": i, "date": d, "party": _pick(r, "party", "vendor", "supplier", "payee", "name"),
                    "pan": _pick(r, "pan", "pan no", "payee pan").upper(),
                    "nature_text": _pick(r, "nature", "section", "category", "head", "description", "narration"),
                    "amount": parse_amount(base), "number": _pick(r, "number", "bill", "bill no", "invoice"),
                    "deducted": parse_amount(_pick(r, "tds", "tds deducted", "deducted")),
                    "has_deducted": bool(_pick(r, "tds", "tds deducted", "deducted"))})
    return out


def from_ledger(settings) -> List[Dict[str, Any]]:
    """The purchase bills in Office's own books, read as TDS lines (party PAN from the bill's extra fields)."""
    from . import ledger as L
    out = []
    for d in L.Ledger(settings).documents("bill"):
        x = d.extra or {}
        out.append({"row": d.number, "date": d.issued, "party": d.party, "pan": str(x.get("pan", "")).upper(),
                    "nature_text": str(x.get("nature") or d.category or x.get("category") or x.get("description") or ""),
                    "amount": d.taxable, "number": d.number, "deducted": int(x.get("tds", 0) or 0),
                    "has_deducted": "tds" in x})
    return out


def _rate(nature: str, kind: str, payer: str) -> Tuple[str, int, str, Tuple[int, ...]]:
    if payer == "individual":
        if nature not in SMALL_PAYER:
            return "", 0, "none", ()
        return SMALL_PAYER[nature]
    label, entry, (ind, other), how, limits = NATURES[nature]
    return entry, ind if kind in ("individual", "huf") else other, how, limits


def check(bills: Iterable[Dict[str, Any]], payer: str = "business", no_pan_rate: int = 2000,
          goods_buyer_liable: Optional[bool] = None) -> Dict[str, Any]:
    """Work out the TDS due on each bill. `payer` is "business" (a specified person: a company, a
    firm, or an individual whose accounts are audited) or "individual". `no_pan_rate` is in basis
    points (2000 = 20%). Returns the lines, the flags, what to deposit by month and the return lines."""
    if payer not in ("business", "individual"):
        raise AccountingError("payer should be business or individual")
    bills = sorted(bills, key=lambda b: (b["date"], str(b.get("number", ""))))
    lines: List[Dict[str, Any]] = []
    flags: List[Dict[str, Any]] = []
    year_paid: Dict[Tuple[str, str, str], int] = {}     # (fy, payee, nature) -> paid so far
    year_taxed: Dict[Tuple[str, str, str], int] = {}    # paid on which TDS was already worked out
    month_paid: Dict[Tuple[str, str, str], int] = {}
    pooled: Dict[Tuple[str, str], int] = {}
    pooled_taxed: Dict[Tuple[str, str], int] = {}
    for b in bills:
        nature = nature_of(b.get("nature_text", ""))
        who = (b.get("pan") or b.get("party") or "").upper()
        line = {"row": b["row"], "date": b["date"].isoformat(), "party": b["party"], "pan": b.get("pan", ""),
                "number": b.get("number", ""), "nature": nature, "amount": b["amount"], "entry": "",
                "rate_bp": 0, "base": 0, "due": 0, "catch_up": 0, "deducted": b.get("deducted", 0),
                "why": ""}
        if not nature:
            line["why"] = "no TDS nature matched; check the category"
            if b["amount"] >= 30_000_00:
                flags.append({"row": b["row"], "party": b["party"], "flag": "unknown_nature",
                              "why": f"can't tell what this {b['amount'] / 100:,.0f}-rupee bill was for"})
            lines.append(line)
            continue
        kind = payee_kind(b.get("pan", ""))
        entry, rate, how, limits = _rate(nature, kind, payer)
        fy = fy_of(b["date"])
        key = (fy, who, nature)
        prev = year_paid.get(key, 0)
        year_paid[key] = prev + b["amount"]
        base = 0
        if how == "bill_or_year":
            if year_paid[key] > limits[1]:
                base = year_paid[key] - year_taxed.get(key, 0)  # this bill and any earlier ones not yet taxed
            elif b["amount"] > limits[0]:
                base = b["amount"]
        elif how == "year":
            if year_paid[key] > limits[0]:
                base = year_paid[key] - year_taxed.get(key, 0)
        elif how == "month":
            mk = (b["date"].strftime("%Y-%m"), who, nature)
            month_paid[mk] = month_paid.get(mk, 0) + b["amount"]
            if month_paid[mk] > limits[0]:
                before = month_paid[mk] - b["amount"]
                base = b["amount"] if before > limits[0] else month_paid[mk]  # the month's rent once it crosses
        elif how == "beyond_year":
            if year_paid[key] > limits[0]:
                base = year_paid[key] - max(prev, limits[0])
            if base and goods_buyer_liable is None:
                flags.append({"row": b["row"], "party": b["party"], "flag": "goods_condition",
                              "why": "TDS on goods applies only to a buyer whose turnover makes it liable; "
                                     "confirm with your CA"})
            if goods_buyer_liable is False:
                base = 0
        elif how == "pooled_year":
            pk = (fy, who)
            pooled[pk] = pooled.get(pk, 0) + b["amount"]
            if pooled[pk] > limits[0]:
                base = pooled[pk] - pooled_taxed.get(pk, 0)
                pooled_taxed[pk] = pooled[pk]
        if base and how in ("bill_or_year", "year"):
            year_taxed[key] = year_paid[key]
        if base and not kind:
            normal = rate
            rate = 500 if nature == "goods" else max(no_pan_rate, 2 * rate)
            flags.append({"row": b["row"], "party": b["party"], "flag": "no_pan",
                          "why": f"no valid PAN, so the higher rate of {rate / 100:g}% applies instead of "
                                 f"{normal / 100:g}%; get the PAN, and confirm the rate with your CA"})
        due = round(base * rate / 10000)
        line.update(entry=entry, rate_bp=rate, base=base, due=due,
                    catch_up=max(base - b["amount"], 0),
                    why=_why(nature, entry, base, b["amount"], how, payer) if entry else
                    "an individual payer that isn't a specified person deducts none on this")
        if line["catch_up"]:
            flags.append({"row": b["row"], "party": b["party"], "flag": "limit_crossed",
                          "why": f"this bill takes the year's payments past the limit, so TDS is also due on "
                                 f"₹{line['catch_up'] / 100:,.2f} paid earlier"})
        if b.get("has_deducted"):
            gap = due - b.get("deducted", 0)
            if gap > TOLERANCE:
                flags.append({"row": b["row"], "party": b["party"], "flag": "short",
                              "why": f"₹{gap / 100:,.2f} less TDS deducted than due"})
            elif gap < -TOLERANCE:
                flags.append({"row": b["row"], "party": b["party"], "flag": "excess",
                              "why": f"₹{-gap / 100:,.2f} more TDS deducted than due"})
        lines.append(line)
    return {"lines": lines, "flags": flags, "deposits": _deposits(lines), "returns": _returns(lines),
            "source": SOURCE, "payer": payer}


def _why(nature: str, entry: str, base: int, amount: int, how: str, payer: str) -> str:
    label = NATURES[nature][0]
    if not base:
        return f"{label}: under the limit so far, so no TDS yet ({entry})"
    return f"{label}: TDS under entry {entry} of section 393(1)"


def _deposits(lines: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    by: Dict[str, Dict[str, Any]] = {}
    for l in lines:
        if not l["due"]:
            continue
        d = date.fromisoformat(l["date"])
        m = d.strftime("%Y-%m")
        row = by.setdefault(m, {"month": m, "deposit_by": deposit_by(d).isoformat(), "due": 0, "bills": 0})
        row["due"] += l["due"]
        row["bills"] += 1
    return [by[k] for k in sorted(by)]


def _returns(lines: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    """The quarter's return lines: one per bill with TDS, as the CA would key them in."""
    out: Dict[str, List[Dict[str, Any]]] = {}
    for l in lines:
        if not l["due"]:
            continue
        d = date.fromisoformat(l["date"])
        q = f"{fy_of(d)} {quarter_of(d)}"
        out.setdefault(q, []).append({"pan": l["pan"] or "PANNOTAVBL", "name": l["party"], "entry": l["entry"],
                                      "date": l["date"], "paid": l["base"], "rate": l["rate_bp"] / 100,
                                      "tds": l["due"]})
    return out


def readable(result: Dict[str, Any]) -> Dict[str, Any]:
    """The same result in rupees, for the dashboard."""
    r = lambda p: round(p / 100, 2)  # noqa: E731
    lines = [dict(l, amount=r(l["amount"]), base=r(l["base"]), due=r(l["due"]), catch_up=r(l["catch_up"]),
                  deducted=r(l["deducted"]), rate=f"{l['rate_bp'] / 100:g}%") for l in result["lines"]]
    for l in lines:
        l.pop("rate_bp", None)
    return {"total_due": r(sum(l["due"] for l in result["lines"])),
            "bills_with_tds": sum(1 for l in result["lines"] if l["due"]),
            "flags": result["flags"],
            "deposits": [dict(d, due=r(d["due"])) for d in result["deposits"]],
            "returns": {q: [dict(x, paid=r(x["paid"]), tds=r(x["tds"])) for x in rows]
                        for q, rows in result["returns"].items()},
            "lines": lines, "source": result["source"],
            "note": "A worksheet to check with your CA. Office doesn't deposit tax or file the return."}
