"""E-way bill prep: the bulk-upload JSON for moving goods, built from a sales invoice and checked.

Goods worth more than ₹50,000 (some states set their own limit within the state) need an
e-way bill before the truck leaves. The e-way bill portal's bulk upload takes a JSON file;
this builds it from an invoice in Office's books, the seller's and buyer's addresses and
the trip (distance, and a vehicle number or a transporter ID), and lists what the portal
would refuse or what the owner should know first:

  - no e-way bill needed below the limit (it says so, and still builds one if asked)
  - GSTINs, PINs, HSN codes, invoice number, totals against the invoice
  - distance between 1 and 4,000 km, and a vehicle number like MH12AB1234 for road trips
    unless a transporter ID is given (then the transporter adds the vehicle)
  - documents more than 180 days old, which the portal no longer takes
  - how long the bill will be valid: a day per 200 km for ordinary cargo

Office never calls the e-way bill portal or signs in to it. The file is a draft for the
owner (or their transporter) to upload; the e-way bill number that comes back is theirs.
"""
from __future__ import annotations

import json
import math
import re
from datetime import date, timedelta
from typing import Any, Dict, List, Optional

from .accounting import RATES, AccountingError, gstin_problems

DOC_NO = re.compile(r"^[A-Za-z1-9][A-Za-z0-9/-]{0,15}$")  # 1-16 chars; no leading 0, / or -
PIN = re.compile(r"^[1-9]\d{5}$")
VERSION = "1.0.0621"
LIMIT = 50000_00  # paise; consignments above this need an e-way bill
KM_PER_DAY = 200  # ordinary cargo; over-dimensional cargo gets 20 km a day
MAX_KM = 4000
MAX_DOC_AGE = 180  # days
VEHICLE = re.compile(r"^[A-Z]{2}\d{1,2}[A-Z]{0,3}\d{4}$|^TM[A-Z0-9]{6}$")  # state, RTO, series, number; or temporary
TRANSPORTER = re.compile(r"^\d{2}[A-Z0-9]{13}$")  # a GSTIN or a 15-character transporter ID
MODES = {"road": "1", "rail": "2", "air": "3", "ship": "4"}


def _r(paise: int) -> float:
    return round(paise / 100, 2)


def _place(d: Dict[str, Any], who: str, problems: List[str], registered: bool) -> Dict[str, Any]:
    g = str(d.get("gstin") or "").strip().upper()
    if registered and not g:
        problems.append(f"{who} GSTIN is missing")
    if g and g != "URP":
        problems += [f"{who} GSTIN: {p}" for p in gstin_problems(g)]
    name = str(d.get("name") or "").strip()
    if not name:
        problems.append(f"{who} name is missing")
    addr, place, pin = (str(d.get(k) or "").strip() for k in ("address", "place", "pin"))
    if not addr:
        problems.append(f"{who} address is missing")
    if len(place) < 3:
        problems.append(f"{who} place (city or town) is missing")
    if not PIN.match(pin):
        problems.append(f"{who} PIN code should be 6 digits")
    state = g[:2] if g and g != "URP" else str(d.get("state_code") or "").strip().zfill(2) if d.get("state_code") else ""
    if not state:
        problems.append(f"{who} state code is missing (give a GSTIN or a 2-digit state code)")
    return {"gstin": g or "URP", "name": name, "addr": addr, "place": place,
            "pin": int(pin) if pin.isdigit() else 0, "state": int(state) if state.isdigit() else 0}


def validity(distance_km: int, start: date, odc: bool = False) -> date:
    """The last day the bill is valid, counting the day it's made as day one (it runs to midnight)."""
    per_day = 20 if odc else KM_PER_DAY
    days = max(1, math.ceil(distance_km / per_day))
    return start + timedelta(days=days - 1)


def build(doc, seller: Dict[str, Any], buyer: Dict[str, Any], distance_km: Any, vehicle: str = "",
          transporter_id: str = "", transporter_name: str = "", mode: str = "road",
          today: Optional[date] = None, odc: bool = False) -> Dict[str, Any]:
    """One outward e-way bill for a sales invoice (a ledger Document of kind "invoice")."""
    if doc.kind != "invoice":
        raise AccountingError("an outward e-way bill is made from a sales invoice")
    today = today or date.today()
    problems: List[str] = []
    notes: List[str] = []
    if not DOC_NO.match(doc.number or ""):
        problems.append(f"invoice number {doc.number!r}: up to 16 characters, letters, digits, / and -, "
                        "and it can't start with 0, / or -")
    age = (today - doc.issued).days
    if doc.issued > today:
        problems.append("the invoice date is in the future")
    elif age > MAX_DOC_AGE:
        problems.append(f"the invoice is {age} days old; the portal takes documents up to {MAX_DOC_AGE} days old")
    s = _place(seller, "your", problems, registered=True)
    b = _place(dict(buyer, gstin=buyer.get("gstin") or doc.gstin or "URP", name=buyer.get("name") or doc.party),
               "the buyer's", problems, registered=False)
    try:
        km = int(float(distance_km))
    except (TypeError, ValueError):
        km = 0
    if not 1 <= km <= MAX_KM:
        problems.append(f"distance should be 1 to {MAX_KM:,} km (it's the road distance between the two PINs)")
    mode_code = MODES.get(str(mode).lower(), "")
    if not mode_code:
        problems.append("mode should be road, rail, air or ship")
    veh = re.sub(r"[\s-]", "", vehicle or "").upper()
    tid = (transporter_id or "").strip().upper()
    if tid and not TRANSPORTER.match(tid):
        problems.append("transporter ID should be 15 characters (a GSTIN or the ID the portal gave them)")
    if mode_code == "1" and not veh and not tid:
        problems.append("a road trip needs the vehicle number, or a transporter ID so the transporter can add it")
    if veh and not VEHICLE.match(veh):
        problems.append(f"vehicle number {vehicle!r} doesn't look like MH12AB1234")
    inter = b["state"] != s["state"]
    rate = float((doc.extra or {}).get("rate") or 0) or (
        min(RATES, key=lambda r: abs(r - doc.tax * 100 / doc.taxable)) if doc.taxable else 0)
    hsn_default = str((doc.extra or {}).get("hsn") or "")
    items = []
    for i, ln in enumerate(doc.lines or [{"description": "Goods", "qty": 1, "amount": doc.taxable}], 1):
        amt = ln.get("amount", 0)
        amt = amt if isinstance(amt, int) else int(round(float(amt or 0) * 100))
        hsn = re.sub(r"\D", "", str(ln.get("hsn") or hsn_default))
        if len(hsn) not in (4, 6, 8):
            problems.append(f"line {i}: HSN code should be 4, 6 or 8 digits")
        if hsn.startswith("99"):
            problems.append(f"line {i}: HSN {hsn} is a service code; an e-way bill is for goods")
        try:
            qty = float(ln.get("qty") or 1)
        except (TypeError, ValueError):
            qty = 1.0
        r = float(ln.get("rate") or rate)
        items.append({"itemNo": i, "productName": str(ln.get("description") or "Goods")[:100],
                      "productDesc": str(ln.get("description") or "")[:100], "hsnCode": int(hsn) if hsn else 0,
                      "quantity": qty, "qtyUnit": str(ln.get("unit") or "NOS"), "taxableAmount": _r(amt),
                      "igstRate": r if inter else 0, "cgstRate": 0 if inter else r / 2,
                      "sgstRate": 0 if inter else r / 2, "cessRate": 0})
    total = doc.taxable + doc.tax
    if abs(doc.total - total) > 100:
        problems.append(f"the invoice total ₹{doc.total / 100:,.2f} doesn't equal taxable plus GST")
    igst = doc.tax if inter else 0
    cgst = 0 if inter else doc.tax // 2
    sgst = 0 if inter else doc.tax - cgst
    needed = doc.total > LIMIT
    if not needed:
        notes.append(f"₹{doc.total / 100:,.2f} is within ₹{LIMIT / 100:,.0f}, so an e-way bill isn't usually "
                     "needed (some states set a different limit for trips inside the state)")
    if km:
        last = validity(km, today, odc)
        notes.append(f"made today, it would be valid until midnight on {last:%d %b %Y} for {km:,} km")
    bill = {"userGstin": s["gstin"], "supplyType": "O", "subSupplyType": 1, "subSupplyDesc": "",
            "docType": "INV", "docNo": doc.number, "docDate": doc.issued.strftime("%d/%m/%Y"),
            "fromGstin": s["gstin"], "fromTrdName": s["name"], "fromAddr1": s["addr"], "fromAddr2": "",
            "fromPlace": s["place"], "fromPincode": s["pin"], "fromStateCode": s["state"],
            "actFromStateCode": s["state"],
            "toGstin": b["gstin"], "toTrdName": b["name"], "toAddr1": b["addr"], "toAddr2": "",
            "toPlace": b["place"], "toPincode": b["pin"], "toStateCode": b["state"], "actToStateCode": b["state"],
            "transactionType": 1, "totalValue": _r(doc.taxable), "cgstValue": _r(cgst), "sgstValue": _r(sgst),
            "igstValue": _r(igst), "cessValue": 0, "cessNonAdvolValue": 0, "otherValue": 0,
            "totInvValue": _r(doc.total), "transMode": mode_code, "transDistance": str(km),
            "transporterId": tid, "transporterName": transporter_name, "transDocNo": "", "transDocDate": "",
            "vehicleNo": veh, "vehicleType": "R" if veh else "", "itemList": items}
    return {"draft": {"version": VERSION, "billLists": [bill]}, "problems": problems, "notes": notes,
            "needed": needed, "ready": not problems,
            "note": "A draft for you or your transporter to upload on the e-way bill portal. Office never "
                    "calls the portal or signs in to it."}


def to_json(result: Dict[str, Any]) -> str:
    return json.dumps(result["draft"], indent=2)
