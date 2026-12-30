"""E-invoice prep: an invoice in the GST e-invoice schema (INV-01, version 1.1), checked
before it goes to the Invoice Registration Portal (IRP).

Businesses above the e-invoicing turnover limit must register each B2B invoice on the
IRP, which returns an IRN and a signed QR code; an invoice without an IRN isn't valid.
The IRP refuses a file for small things: a document number with a leading zero or a
character it doesn't allow, a PIN that isn't 6 digits, a short HSN code, or totals
that don't add up. This builds the JSON from an invoice in Office's books, with the
seller's details from settings, and lists everything the IRP would refuse first.

Office never calls the IRP and never signs in to it. The JSON is a draft for the owner
to upload through the portal or their GSP; the IRN that comes back is theirs to record.
"""
from __future__ import annotations

import json
import re
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

from .accounting import RATES, AccountingError, gstin_problems

DOC_NO = re.compile(r"^[A-Za-z1-9][A-Za-z0-9/-]{0,15}$")  # 1-16 chars; no leading 0, / or -
PIN = re.compile(r"^[1-9]\d{5}$")
TOLERANCE = 100  # paise
REPORT_DAYS = 30  # businesses at or above ₹10 crore turnover must report within 30 days of the invoice


def _r(paise: int) -> float:
    return round(paise / 100, 2)


def _party(d: Dict[str, Any], who: str, need_gstin: bool, problems: List[str]) -> Dict[str, Any]:
    g = str(d.get("gstin") or "").strip().upper()
    if need_gstin and not g:
        problems.append(f"{who} GSTIN is missing (an e-invoice is for a registered buyer)")
    for p in gstin_problems(g) if g else []:
        problems.append(f"{who} GSTIN: {p}")
    name = str(d.get("name") or "").strip()
    if not (3 <= len(name) <= 100):
        problems.append(f"{who} legal name should be 3 to 100 characters")
    addr = str(d.get("address") or "").strip()
    if not (1 <= len(addr) <= 100):
        problems.append(f"{who} address line should be 1 to 100 characters")
    loc = str(d.get("place") or d.get("city") or "").strip()
    if not (3 <= len(loc) <= 50):
        problems.append(f"{who} place (city or town) should be 3 to 50 characters")
    pin = str(d.get("pin") or "").strip()
    if not PIN.match(pin):
        problems.append(f"{who} PIN code should be 6 digits")
    out = {"Gstin": g, "LglNm": name, "Addr1": addr, "Loc": loc, "Pin": int(pin) if pin.isdigit() else 0,
           "Stcd": g[:2] if g else str(d.get("state_code") or "")}
    if d.get("trade_name"):
        out["TrdNm"] = str(d["trade_name"])
    return out


def _items(doc, hsn_default: str, inter: bool, rate: float, problems: List[str]) -> Tuple[List[Dict[str, Any]], int]:
    lines = doc.lines or [{"description": "Goods", "qty": 1, "amount": doc.taxable}]
    items, ass_total = [], 0
    for i, ln in enumerate(lines, 1):
        amt = ln.get("amount", 0)
        amt = amt if isinstance(amt, int) else int(round(float(amt or 0) * 100))
        hsn = re.sub(r"\D", "", str(ln.get("hsn") or hsn_default or ""))
        if len(hsn) not in (4, 6, 8):
            problems.append(f"line {i}: HSN code should be 4, 6 or 8 digits (6 or more above ₹5 crore turnover)")
        try:
            qty = float(ln.get("qty") or 1)
        except (TypeError, ValueError):
            qty = 1.0
        r = float(ln.get("rate") or rate)
        tax = round(amt * r / 100)
        igst, cgst = (tax, 0) if inter else (0, tax // 2)
        sgst = 0 if inter else tax - cgst
        ass_total += amt
        items.append({"SlNo": str(i), "PrdDesc": str(ln.get("description") or "")[:300],
                      "IsServc": "Y" if hsn.startswith("99") else "N", "HsnCd": hsn,
                      "Qty": qty, "Unit": str(ln.get("unit") or "NOS"),
                      "UnitPrice": round(amt / 100 / qty, 3) if qty else 0, "TotAmt": _r(amt), "AssAmt": _r(amt),
                      "GstRt": r, "IgstAmt": _r(igst), "CgstAmt": _r(cgst), "SgstAmt": _r(sgst),
                      "TotItemVal": _r(amt + igst + cgst + sgst)})
    return items, ass_total


def build(doc, seller: Dict[str, Any], buyer: Dict[str, Any], today: Optional[date] = None,
          big_business: bool = False) -> Dict[str, Any]:
    """One invoice (a ledger Document of kind "invoice") as e-invoice JSON, with the problems the
    IRP would refuse it for. `buyer` adds the address and PIN the books don't hold."""
    if doc.kind != "invoice":
        raise AccountingError("only sales invoices are e-invoiced")
    problems: List[str] = []
    if not DOC_NO.match(doc.number or ""):
        problems.append(f"invoice number {doc.number!r}: up to 16 characters, letters, digits, / and -, "
                        "and it can't start with 0, / or -")
    s = _party(seller, "your", True, problems)
    b = _party(dict(buyer, gstin=buyer.get("gstin") or doc.gstin, name=buyer.get("name") or doc.party),
               "the buyer's", True, problems)
    pos = str((doc.extra or {}).get("place_of_supply") or "")[:2] or b["Stcd"]
    b["Pos"] = pos
    inter = pos != s["Stcd"]
    rate = float((doc.extra or {}).get("rate") or 0) or (
        min(RATES, key=lambda r: abs(r - doc.tax * 100 / doc.taxable)) if doc.taxable else 0)
    items, ass = _items(doc, str((doc.extra or {}).get("hsn") or ""), inter, rate, problems)
    igst = sum(round(i["IgstAmt"] * 100) for i in items)
    cgst = sum(round(i["CgstAmt"] * 100) for i in items)
    sgst = sum(round(i["SgstAmt"] * 100) for i in items)
    if abs(ass - doc.taxable) > TOLERANCE:
        problems.append(f"the lines add to ₹{ass / 100:,.2f}, not the invoice's taxable ₹{doc.taxable / 100:,.2f}")
    if abs((igst + cgst + sgst) - doc.tax) > TOLERANCE:
        problems.append(f"GST at {rate:g}% comes to ₹{(igst + cgst + sgst) / 100:,.2f}, but the invoice shows "
                        f"₹{doc.tax / 100:,.2f}")
    total = ass + igst + cgst + sgst
    round_off = doc.total - total if abs(doc.total - total) <= TOLERANCE else 0
    if abs(doc.total - total) > TOLERANCE:
        problems.append(f"the invoice total ₹{doc.total / 100:,.2f} doesn't equal taxable plus GST "
                        f"(₹{total / 100:,.2f})")
    today = today or date.today()
    age = (today - doc.issued).days
    if doc.issued > today:
        problems.append("the invoice date is in the future")
    elif big_business and age > REPORT_DAYS:
        problems.append(f"the invoice is {age} days old: at ₹10 crore turnover or more the IRP takes it only "
                        f"within {REPORT_DAYS} days")
    draft = {"Version": "1.1",
             "TranDtls": {"TaxSch": "GST", "SupTyp": "B2B", "RegRev": "N", "IgstOnIntra": "N"},
             "DocDtls": {"Typ": "INV", "No": doc.number, "Dt": doc.issued.strftime("%d/%m/%Y")},
             "SellerDtls": s, "BuyerDtls": b, "ItemList": items,
             "ValDtls": {"AssVal": _r(ass), "CgstVal": _r(cgst), "SgstVal": _r(sgst), "IgstVal": _r(igst),
                         "RndOffAmt": _r(round_off), "TotInvVal": _r(total + round_off)}}
    return {"draft": draft, "problems": problems, "ready": not problems,
            "note": "A draft for you to upload on the e-invoice portal or through your GSP. Office never "
                    "calls the IRP or signs in to it, and the IRN that comes back is yours to record."}


def seller_from_env(env: Dict[str, str]) -> Dict[str, Any]:
    """Your business's details, from OFFICE_SELLER (JSON with gstin, name, address, place, pin) or
    OFFICE_GSTIN alone."""
    raw = env.get("OFFICE_SELLER", "").strip()
    if raw:
        try:
            d = json.loads(raw)
        except ValueError:
            raise AccountingError("OFFICE_SELLER isn't valid JSON")
        if isinstance(d, dict):
            return d
    return {"gstin": env.get("OFFICE_GSTIN", "")}
