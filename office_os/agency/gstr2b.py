"""GSTR-2B match: check the GST credit on purchase bills against what suppliers filed.

Every month the GST portal builds GSTR-2B: the purchase invoices your suppliers
reported, and whether you may take credit (ITC) for each. Credit you claim for a
bill your supplier never reported can be taken back with interest, so before
filing GSTR-3B a business checks its purchase bills against 2B. This does that
check, from the 2B JSON (or its Excel saved as CSV) that the owner downloads
from the portal, and the bills in Office's books (or a purchase register CSV).

It sorts every bill into one of these:
  matched          in 2B with the same tax (within a rupee): the credit is safe
  amount_mismatch  in 2B, but the tax differs: claim the lower, ask the supplier
  probable         same supplier and tax, invoice number written differently
  only_in_books    not in 2B: credit at risk, the supplier hasn't reported it
  only_in_2b       the supplier reported it, but it isn't in the books yet
  blocked          in 2B, but the portal says no credit (itcavl N)
  reverse_charge   in 2B under reverse charge: you pay this GST yourself

Nothing is filed and nothing is sent. Follow-ups to suppliers are drafted as
checks on the Approvals tab, and an approved one is listed for the owner to send.
Amounts are kept in paise, like the rest of the accounting piece.
"""
from __future__ import annotations

import csv
import io
import json
import re
from datetime import date
from typing import Any, Dict, Iterable, List, Optional

from . import checks
from .accounting import AccountingError, gstin_problems, parse_amount, parse_date

TOLERANCE = 100  # paise: a rupee of rounding is not a mismatch
TAXES = ("igst", "cgst", "sgst", "cess")


def norm_number(number: Any) -> str:
    """An invoice number as it's usually meant: case, separators and leading zeros don't count.
    "INV/001/24-25" and "inv-1-24-25" are the same invoice."""
    s = str(number or "").upper()
    s = re.sub(r"\d+", lambda m: str(int(m.group())), s)
    return re.sub(r"[^A-Z0-9]", "", s)


def _amt(v: Any) -> int:
    if v in (None, ""):
        return 0
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return int(round(float(v) * 100))
    return parse_amount(v)


def _row(gstin: str, supplier: str, number: str, when: Any, taxable: Any, taxes: Dict[str, Any],
         itc: Any = "Y", rev: Any = "N", kind: str = "B2B", reason: str = "", sign: int = 1) -> Dict[str, Any]:
    t = {k: sign * _amt(taxes.get(k)) for k in TAXES}
    return {"gstin": str(gstin or "").strip().upper(), "supplier": str(supplier or "").strip(),
            "number": str(number or "").strip(), "key": norm_number(number),
            "date": parse_date(when).isoformat() if when else "", "taxable": sign * _amt(taxable),
            **t, "tax": sum(t.values()), "itc": str(itc or "Y").strip().upper() not in ("N", "NO", "FALSE"),
            "reverse_charge": str(rev or "N").strip().upper() in ("Y", "YES", "TRUE"),
            "kind": kind, "reason": str(reason or "")}


def _tax_fields(d: Dict[str, Any]) -> Dict[str, Any]:
    # the portal's 2B uses igst/cgst/sgst/cess; older files and GSTR-2A use iamt/camt/samt/csamt
    return {"igst": d.get("igst", d.get("iamt")), "cgst": d.get("cgst", d.get("camt")),
            "sgst": d.get("sgst", d.get("samt")), "cess": d.get("cess", d.get("csamt"))}


def read_2b(text: str) -> List[Dict[str, Any]]:
    """Read GSTR-2B as the portal gives it: the JSON download, or its Excel saved as CSV."""
    text = (text or "").lstrip("\ufeff").strip()
    if not text:
        raise AccountingError("the GSTR-2B file is empty")
    if text[0] in "{[":
        try:
            data = json.loads(text)
        except ValueError:
            raise AccountingError("the GSTR-2B file isn't valid JSON")
        return _read_json(data)
    return _read_csv(text)


def _read_json(data: Any) -> List[Dict[str, Any]]:
    if isinstance(data, dict):
        data = data.get("data", data)
        data = data.get("docdata", data) if isinstance(data, dict) else data
    if not isinstance(data, dict):
        raise AccountingError("this doesn't look like a GSTR-2B file (no b2b section)")
    rows: List[Dict[str, Any]] = []
    for sup in data.get("b2b") or []:
        for inv in sup.get("inv") or []:
            rows.append(_row(sup.get("ctin"), sup.get("trdnm"), inv.get("inum"), inv.get("dt"),
                             inv.get("txval"), _tax_fields(inv), inv.get("itcavl"), inv.get("rev"),
                             "B2B", inv.get("rsn", "")))
    for sup in data.get("cdnr") or []:
        for nt in sup.get("nt") or []:
            sign = -1 if str(nt.get("typ", "C")).upper() == "C" else 1  # a credit note lowers the credit
            rows.append(_row(sup.get("ctin"), sup.get("trdnm"), nt.get("ntnum"), nt.get("dt"),
                             nt.get("txval"), _tax_fields(nt), nt.get("itcavl"), nt.get("rev"),
                             "credit note" if sign < 0 else "debit note", nt.get("rsn", ""), sign))
    if not rows and "b2b" not in data and "cdnr" not in data:
        raise AccountingError("this doesn't look like a GSTR-2B file (no b2b section)")
    return rows


def _pick(row: Dict[str, str], *names: str) -> str:
    low = {re.sub(r"[^a-z0-9]", "", k.lower()): v for k, v in row.items() if k}
    for n in names:
        v = low.get(re.sub(r"[^a-z0-9]", "", n.lower()))
        if v not in (None, ""):
            return str(v).strip()
    return ""


def _read_csv(text: str) -> List[Dict[str, Any]]:
    rows = []
    for r in csv.DictReader(io.StringIO(text)):
        gstin = _pick(r, "gstin of supplier", "supplier gstin", "gstin", "ctin")
        number = _pick(r, "invoice number", "invoice no", "inum", "number", "note number")
        if not gstin and not number:
            continue
        rows.append(_row(gstin, _pick(r, "trade/legal name", "trade name", "supplier", "name"), number,
                         _pick(r, "invoice date", "date", "dt"), _pick(r, "taxable value", "taxable", "txval"),
                         {"igst": _pick(r, "integrated tax", "igst"), "cgst": _pick(r, "central tax", "cgst"),
                          "sgst": _pick(r, "state/ut tax", "state tax", "sgst"), "cess": _pick(r, "cess")},
                         _pick(r, "itc availability", "itc available", "itcavl") or "Y",
                         _pick(r, "supply attract reverse charge", "reverse charge", "rev") or "N",
                         _pick(r, "invoice type", "type") or "B2B", _pick(r, "reason")))
    if not rows:
        raise AccountingError("no invoices found in the GSTR-2B file")
    return rows


def read_register(text: str) -> List[Dict[str, Any]]:
    """A purchase register CSV: supplier GSTIN, invoice number, date, taxable value and the taxes."""
    rows = []
    for r in csv.DictReader(io.StringIO((text or "").lstrip("\ufeff"))):
        number = _pick(r, "invoice number", "bill number", "invoice", "bill", "number")
        if not number:
            continue
        taxes = {"igst": _pick(r, "igst"), "cgst": _pick(r, "cgst"), "sgst": _pick(r, "sgst"), "cess": _pick(r, "cess")}
        row = _row(_pick(r, "supplier gstin", "gstin"), _pick(r, "supplier", "party", "vendor", "name"), number,
                   _pick(r, "invoice date", "bill date", "date"), _pick(r, "taxable value", "taxable"), taxes)
        if not row["tax"]:
            row["tax"] = _amt(_pick(r, "tax", "gst", "total tax"))
        rows.append(row)
    return rows


def books_from_ledger(settings) -> List[Dict[str, Any]]:
    """The purchase bills already in Office's books, in the same shape as 2B rows."""
    from . import ledger as L
    out = []
    for d in L.Ledger(settings).documents("bill"):
        x = d.extra or {}
        taxes = {k: x.get(k) for k in TAXES if x.get(k) not in (None, "")}
        row = _row(d.gstin, d.party, d.number, d.issued.isoformat(), d.taxable / 100,
                   {k: (v / 100 if isinstance(v, int) else v) for k, v in taxes.items()})
        if not taxes:
            row["tax"] = d.tax
        out.append(row)
    return out


def _similar_number(a: str, b: str) -> bool:
    if not a or not b:
        return False
    if a in b or b in a:
        return True
    da, db = re.sub(r"\D", "", a), re.sub(r"\D", "", b)
    return bool(da) and da == db


def match(two_b: Iterable[Dict[str, Any]], books: Iterable[Dict[str, Any]],
          tolerance: int = TOLERANCE) -> Dict[str, Any]:
    """Sort every bill and every 2B line into the groups above, with what each means for credit."""
    portal, ours = list(two_b), list(books)
    by_key = {(r["gstin"], r["key"]): r for r in portal}
    used: set = set()
    out: Dict[str, List[Dict[str, Any]]] = {k: [] for k in (
        "matched", "amount_mismatch", "probable", "only_in_books", "only_in_2b", "blocked", "reverse_charge")}
    problems = []
    for b in ours:
        for p in gstin_problems(b["gstin"]) if b["gstin"] else ["no supplier GSTIN on the bill"]:
            problems.append(f"bill {b['number']} from {b['supplier'] or b['gstin']}: {p}")
    left = []
    for b in ours:
        p = by_key.get((b["gstin"], b["key"]))
        if p is None:
            left.append(b)
            continue
        used.add(id(p))
        _place(out, b, p, tolerance)
    for b in left:  # a second look: same supplier and tax, number written differently
        cands = [p for p in portal if id(p) not in used and p["gstin"] == b["gstin"]
                 and abs(p["tax"] - b["tax"]) <= tolerance and _similar_number(p["key"], b["key"])]
        if len(cands) == 1:
            used.add(id(cands[0]))
            out["probable"].append(_pair(b, cands[0], "same supplier and tax; the invoice number is written "
                                                       f"{cands[0]['number']!r} on the portal"))
        else:
            out["only_in_books"].append(_one(b, "your supplier hasn't reported this bill, so its credit is at risk"))
    for p in portal:
        if id(p) not in used:
            if not p["itc"]:
                out["blocked"].append(_one(p, "on the portal, but marked as no credit" +
                                           (f" ({p['reason']})" if p["reason"] else "")))
            elif p["reverse_charge"]:
                out["reverse_charge"].append(_one(p, "reverse charge: you pay this GST yourself"))
            elif p["kind"] == "credit note":
                out["only_in_2b"].append(_one(p, "a credit note from the supplier: it lowers your credit, "
                                                 "and it isn't in your books yet"))
            else:
                out["only_in_2b"].append(_one(p, "reported by the supplier, but not in your books yet"))
    return {**out, "summary": _summary(portal, out), "problems": problems}


def _one(r: Dict[str, Any], why: str) -> Dict[str, Any]:
    return {"gstin": r["gstin"], "supplier": r["supplier"], "number": r["number"], "date": r["date"],
            "tax": r["tax"], "kind": r.get("kind", "B2B"), "why": why}


def _pair(b: Dict[str, Any], p: Dict[str, Any], why: str) -> Dict[str, Any]:
    return {**_one(b, why), "portal_number": p["number"], "portal_tax": p["tax"], "difference": b["tax"] - p["tax"],
            "claimable": min(b["tax"], p["tax"])}


def _place(out: Dict[str, List[Dict[str, Any]]], b: Dict[str, Any], p: Dict[str, Any], tolerance: int) -> None:
    if not p["itc"]:
        out["blocked"].append(_pair(b, p, "the portal says no credit for this bill" +
                                    (f" ({p['reason']})" if p["reason"] else "")))
    elif p["reverse_charge"]:
        out["reverse_charge"].append(_pair(b, p, "reverse charge: you pay this GST yourself"))
    elif abs(b["tax"] - p["tax"]) <= tolerance:
        out["matched"].append(_pair(b, p, "matches what the supplier reported"))
    else:
        out["amount_mismatch"].append(_pair(b, p, "the tax on your bill differs from the supplier's filing; "
                                                  "the lower one is safe to claim"))


def _summary(portal: List[Dict[str, Any]], out: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
    def total(group: str, field: str = "tax") -> int:
        return sum(r.get(field, 0) for r in out[group])
    safe = total("matched", "claimable") + total("amount_mismatch", "claimable") + total("probable", "claimable")
    return {"credit_on_portal": sum(r["tax"] for r in portal if r["itc"] and not r["reverse_charge"]),
            "credit_safe_to_claim": safe,
            "credit_at_risk": total("only_in_books") + sum(max(r["difference"], 0) for r in out["amount_mismatch"]),
            "credit_blocked": total("blocked"),
            "bills_to_record": len(out["only_in_2b"]),
            "suppliers_to_follow_up": len({r["gstin"] for r in out["only_in_books"] + out["amount_mismatch"]}),
            "counts": {k: len(v) for k, v in out.items()}}


def rupees(paise: int) -> str:
    return f"₹{paise / 100:,.2f}"


def readable(result: Dict[str, Any]) -> Dict[str, Any]:
    """The same result with amounts in rupees, for the dashboard."""
    def conv(v: Any, k: str = "") -> Any:
        if isinstance(v, dict):
            return {kk: conv(vv, kk) for kk, vv in v.items()}
        if isinstance(v, list):
            return [conv(x) for x in v]
        if isinstance(v, int) and not isinstance(v, bool) and k in (
                "tax", "portal_tax", "difference", "claimable", "credit_on_portal", "credit_safe_to_claim",
                "credit_at_risk", "credit_blocked"):
            return rupees(v)
        return v
    return conv(result)


def ask_followups(settings, result: Dict[str, Any], period: str, sender: str = "Good Wearr") -> List[Dict[str, Any]]:
    """Draft one note per supplier whose bills are missing from 2B or differ. Each waits as a check;
    an approved one is listed for the owner to send. Nothing is sent from here."""
    per: Dict[str, List[Dict[str, Any]]] = {}
    for r in result["only_in_books"] + result["amount_mismatch"]:
        per.setdefault(r["gstin"], []).append(r)
    made = []
    for gstin, rows in sorted(per.items()):
        name = rows[0]["supplier"] or gstin
        lines = []
        for r in rows:
            if "portal_tax" in r:
                lines.append(f"- {r['number']} ({r['date']}): our bill shows GST {rupees(r['tax'])}, "
                             f"your filing shows {rupees(r['portal_tax'])}")
            else:
                lines.append(f"- {r['number']} ({r['date']}): GST {rupees(r['tax'])}, not in our GSTR-2B")
        text = (f"Hi,\n\nWhile checking our GSTR-2B for {period}, we found these invoices from you that "
                f"need a look:\n" + "\n".join(lines) + "\n\nCould you please report or correct them in your "
                f"GSTR-1 so we can take the input tax credit? Thank you.\n\n{sender}")
        at_risk = sum(r["tax"] if "portal_tax" not in r else max(r["difference"], 0) for r in rows)
        made.append(checks.ask(settings, "accounting.gstr2b", "reminder.send",
                               {"party": name, "gstin": gstin, "text": text, "invoices": [r["number"] for r in rows]},
                               f"Ask {name} to report {len(rows)} invoice(s) in GSTR-1 "
                               f"({rupees(at_risk)} of credit at risk, {period})", risk="medium",
                               ref=f"gstr2b:{gstin}:{period}"))
    return made


def period_of(rows: Iterable[Dict[str, Any]], fallback: Optional[date] = None) -> str:
    days = sorted(r["date"] for r in rows if r.get("date"))
    if days:
        return days[-1][:7]
    return (fallback or date.today()).strftime("%Y-%m")
