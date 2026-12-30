"""GSTR-1 prep: the month's sales invoices, sorted and checked, ready for the GST offline tool.

Every month (or quarter, under QRMP) a GST-registered business reports its sales in
GSTR-1. This builds that return from the invoices in Office's books, or a sales
register CSV, and checks it first:

  b2b    invoices to registered buyers (with a GSTIN), one row per rate
  b2cl   inter-state invoices to unregistered buyers above the B2CL limit
  b2cs   the rest of the sales to unregistered buyers, summed by place and rate
  hsn    summary by HSN code where invoices carry one
  docs   the invoice number series used, with gaps and cancelled numbers counted

Checks before anything is filed: buyer GSTINs (format, state code, check digit),
duplicate numbers, gaps in a series, tax that doesn't match the rate, and CGST+SGST on
an inter-state sale or IGST on an intra-state one. Invoices from other months are left
out and counted.

The result is a draft JSON in the offline tool's shape, for the owner (or their CA)
to look at and upload themselves. Office never files a return and never signs in to
the GST portal. Amounts are worked in paise and written in rupees, as the tool wants.
"""
from __future__ import annotations

import csv
import io
import json
import re
from datetime import date
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .accounting import RATES, AccountingError, gstin_problems, parse_amount, parse_date

# Since Aug 1 2024 an inter-state B2C invoice above ₹1,00,000 is reported one by one (B2CL).
B2CL_LIMIT = 100000_00  # paise
TOLERANCE = 100  # paise


def _pick(row: Dict[str, str], *names: str) -> str:
    low = {re.sub(r"[^a-z0-9]", "", k.lower()): v for k, v in row.items() if k}
    for n in names:
        v = low.get(re.sub(r"[^a-z0-9]", "", n.lower()))
        if v not in (None, ""):
            return str(v).strip()
    return ""


def _paise(v: Any) -> int:
    if v in (None, ""):
        return 0
    if isinstance(v, int) and not isinstance(v, bool):
        return v
    return parse_amount(v)


def _snap(rate: float) -> float:
    return min(RATES, key=lambda r: abs(r - rate))


def _sale(number: str, issued: date, buyer: str, gstin: str, pos: str, taxable: int, igst: int, cgst: int,
          sgst: int, cess: int = 0, rate: Optional[float] = None, hsn: str = "", status: str = "",
          lines: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    return {"number": str(number).strip(), "date": issued, "buyer": buyer.strip(), "gstin": gstin.strip().upper(),
            "pos": pos, "taxable": taxable, "igst": igst, "cgst": cgst, "sgst": sgst, "cess": cess,
            "rate": rate, "hsn": hsn, "cancelled": status.strip().lower() in ("cancelled", "canceled", "void"),
            "lines": lines or []}


def read_register(text: str, our_state: str) -> List[Dict[str, Any]]:
    """A sales register CSV: invoice number, date, buyer, buyer GSTIN, place of supply, taxable
    value, rate, IGST/CGST/SGST, and optionally HSN and status (cancelled)."""
    out = []
    for r in csv.DictReader(io.StringIO((text or "").lstrip("\ufeff"))):
        number = _pick(r, "invoice number", "invoice no", "invoice", "number")
        if not number:
            continue
        gstin = _pick(r, "buyer gstin", "customer gstin", "gstin")
        pos = _pick(r, "place of supply", "pos", "state code")[:2] or (gstin[:2] if gstin else our_state)
        rate = _pick(r, "rate", "gst rate")
        out.append(_sale(number, parse_date(_pick(r, "invoice date", "date")),
                         _pick(r, "buyer", "customer", "party", "name"), gstin, pos,
                         _paise(_pick(r, "taxable value", "taxable")), _paise(_pick(r, "igst")),
                         _paise(_pick(r, "cgst")), _paise(_pick(r, "sgst")), _paise(_pick(r, "cess")),
                         float(rate.rstrip("%")) if rate else None, _pick(r, "hsn", "hsn code", "sac"),
                         _pick(r, "status")))
    return out


def from_ledger(settings, our_state: str) -> List[Dict[str, Any]]:
    """The sales invoices in Office's books."""
    from . import ledger as L
    out = []
    for d in L.Ledger(settings).documents("invoice"):
        x = d.extra or {}
        gstin = d.gstin or ""
        pos = (str(x.get("place_of_supply") or "")[:2] if str(x.get("place_of_supply") or "")[:2].isdigit()
               else (gstin[:2] if gstin else our_state))
        igst, cgst, sgst = (_paise(x.get(k)) for k in ("igst", "cgst", "sgst"))
        if not (igst or cgst or sgst) and d.tax:
            if pos == our_state:
                cgst = d.tax // 2
                sgst = d.tax - cgst
            else:
                igst = d.tax
        out.append(_sale(d.number, d.issued, d.party, gstin, pos, d.taxable, igst, cgst, sgst,
                         hsn=str(x.get("hsn") or ""), status=str(x.get("status") or ""), lines=d.lines))
    return out


def _rate_of(s: Dict[str, Any]) -> float:
    if s["rate"] is not None:
        return float(s["rate"])
    tax = s["igst"] + s["cgst"] + s["sgst"]
    return _snap(tax * 100 / s["taxable"]) if s["taxable"] else 0.0


def _series(number: str) -> Tuple[str, Optional[int], int]:
    m = re.match(r"^(.*?)(\d+)(\D*)$", number)
    if not m:
        return number, None, 0
    return m.group(1) + "#" + m.group(3), int(m.group(2)), len(m.group(2))


def check(sales: List[Dict[str, Any]], our_state: str) -> List[str]:
    """Problems to fix before the return is filed. Each names the invoice."""
    probs, seen = [], {}
    for s in sales:
        n = s["number"]
        if n in seen:
            probs.append(f"invoice {n} appears twice")
        seen[n] = s
        if s["cancelled"]:
            continue
        if s["gstin"]:
            for p in gstin_problems(s["gstin"]):
                probs.append(f"invoice {n} to {s['buyer'] or s['gstin']}: buyer GSTIN {p}")
        inter = s["pos"] != our_state
        if inter and (s["cgst"] or s["sgst"]):
            probs.append(f"invoice {n} is inter-state (place of supply {s['pos']}) but charges CGST and SGST; "
                         "it should be IGST")
        if not inter and s["igst"]:
            probs.append(f"invoice {n} is within your state but charges IGST; it should be CGST and SGST")
        if s["cgst"] != s["sgst"] and not inter:
            probs.append(f"invoice {n}: CGST and SGST should be equal")
        rate = _rate_of(s)
        want = round(s["taxable"] * rate / 100)
        got = s["igst"] + s["cgst"] + s["sgst"]
        if abs(want - got) > TOLERANCE:
            probs.append(f"invoice {n}: tax is ₹{got / 100:,.2f} but {rate:g}% of ₹{s['taxable'] / 100:,.2f} "
                         f"is ₹{want / 100:,.2f}")
    return probs


def _r(paise: int) -> float:
    return round(paise / 100, 2)


def build(sales: List[Dict[str, Any]], our_gstin: str, month: str,
          b2cl_limit: int = B2CL_LIMIT) -> Dict[str, Any]:
    """The GSTR-1 draft for one month (YYYY-MM), in the offline tool's JSON shape, plus a summary
    and the problems found. Cancelled invoices are only counted in the document series."""
    g = str(our_gstin or "").strip().upper()
    if gstin_problems(g):
        raise AccountingError("your own GSTIN isn't valid: " + "; ".join(gstin_problems(g)))
    our_state = g[:2]
    live = [s for s in sales if not s["cancelled"] and s["date"].strftime("%Y-%m") == month]
    b2b: Dict[str, List[Dict[str, Any]]] = {}
    b2cl: Dict[str, List[Dict[str, Any]]] = {}
    b2cs: Dict[Tuple[str, str, float], Dict[str, Any]] = {}
    hsn: Dict[Tuple[str, float], Dict[str, Any]] = {}
    for s in live:
        rate = _rate_of(s)
        total = s["taxable"] + s["igst"] + s["cgst"] + s["sgst"] + s["cess"]
        inter = s["pos"] != our_state
        item = {"num": 1, "itm_det": {"txval": _r(s["taxable"]), "rt": rate, "iamt": _r(s["igst"]),
                                      "camt": _r(s["cgst"]), "samt": _r(s["sgst"]), "csamt": _r(s["cess"])}}
        inv = {"inum": s["number"], "idt": s["date"].strftime("%d-%m-%Y"), "val": _r(total), "pos": s["pos"],
               "itms": [item]}
        if s["gstin"]:
            b2b.setdefault(s["gstin"], []).append(dict(inv, rchrg="N", inv_typ="R"))
        elif inter and total > b2cl_limit:
            b2cl.setdefault(s["pos"], []).append(inv)
        else:
            k = ("INTER" if inter else "INTRA", s["pos"], rate)
            row = b2cs.setdefault(k, {"sply_ty": k[0], "pos": k[1], "typ": "OE", "rt": rate,
                                      "txval": 0, "iamt": 0, "camt": 0, "samt": 0, "csamt": 0})
            for f, src in (("txval", "taxable"), ("iamt", "igst"), ("camt", "cgst"), ("samt", "sgst"),
                           ("csamt", "cess")):
                row[f] += s[src]
        if s["hsn"]:
            h = hsn.setdefault((s["hsn"], rate), {"hsn_sc": s["hsn"], "rt": rate, "qty": 0, "txval": 0,
                                                  "iamt": 0, "camt": 0, "samt": 0, "csamt": 0})
            for f, src in (("txval", "taxable"), ("iamt", "igst"), ("camt", "cgst"), ("samt", "sgst"),
                           ("csamt", "cess")):
                h[f] += s[src]
    for row in list(b2cs.values()) + list(hsn.values()):
        for f in ("txval", "iamt", "camt", "samt", "csamt"):
            row[f] = _r(row[f])
    docs = _doc_series([s for s in sales if s["date"].strftime("%Y-%m") == month])
    y, m = month.split("-")
    draft = {"gstin": g, "fp": f"{m}{y}",
             "b2b": [{"ctin": k, "inv": v} for k, v in sorted(b2b.items())],
             "b2cl": [{"pos": k, "inv": v} for k, v in sorted(b2cl.items())],
             "b2cs": sorted(b2cs.values(), key=lambda r: (r["sply_ty"], r["pos"], r["rt"])),
             "hsn": {"data": [dict(h, num=i + 1) for i, h in enumerate(sorted(hsn.values(),
                                                                              key=lambda h: (h["hsn_sc"], h["rt"])))]},
             "doc_issue": {"doc_det": [{"doc_num": 1, "docs": docs["series"]}]}}
    tax = sum(s["igst"] + s["cgst"] + s["sgst"] + s["cess"] for s in live)
    summary = {"month": month, "invoices": len(live), "to_registered_buyers": sum(len(v) for v in b2b.values()),
               "large_interstate_b2c": sum(len(v) for v in b2cl.values()), "small_b2c_rows": len(b2cs),
               "taxable": _r(sum(s["taxable"] for s in live)), "tax": _r(tax),
               "cancelled": docs["cancelled"], "missing_numbers": docs["missing"],
               "left_out_other_months": len(sales) - len([s for s in sales if s["date"].strftime("%Y-%m") == month])}
    this_month = [s for s in sales if s["date"].strftime("%Y-%m") == month]
    probs = check(this_month, our_state)
    probs += [f"invoice number {n} is skipped in the series: say whether it was cancelled" for n in docs["missing"]]
    return {"draft": draft, "summary": summary, "problems": probs,
            "note": "A draft for you or your CA to check and upload to the GST offline tool. "
                    "Office doesn't file returns or sign in to the GST portal."}


def _doc_series(sales: List[Dict[str, Any]]) -> Dict[str, Any]:
    """The invoice number series used this month. Cancelled invoices count as cancelled; numbers
    skipped in a series are listed to explain (the return needs each one as issued or cancelled)."""
    groups: Dict[str, List[Tuple[int, int, Dict[str, Any]]]] = {}
    for s in sales:
        prefix, n, width = _series(s["number"])
        if n is not None:
            groups.setdefault(prefix, []).append((n, width, s))
    series, missing, cancelled = [], [], 0
    for i, (prefix, items) in enumerate(sorted(groups.items())):
        items.sort(key=lambda t: t[0])
        nums = {n for n, _, _ in items}
        lo, hi, width = items[0][0], items[-1][0], items[0][1]
        missing += [prefix.replace("#", str(n).zfill(width)) for n in range(lo, hi + 1) if n not in nums]
        cancel = sum(1 for _, _, s in items if s["cancelled"])
        cancelled += cancel
        series.append({"num": i + 1, "from": items[0][2]["number"], "to": items[-1][2]["number"],
                       "totnum": hi - lo + 1, "cancel": cancel, "net_issue": hi - lo + 1 - cancel})
    return {"series": series, "missing": missing, "cancelled": cancelled}


def to_json(result: Dict[str, Any]) -> str:
    return json.dumps(result["draft"], indent=2)
