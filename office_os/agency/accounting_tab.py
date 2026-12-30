"""What the dashboard's Accounting tab calls: thin wrappers that take file paths
and form values and return JSON-ready results. Every write goes through a check
on the Approvals tab; nothing here posts, pushes or sends on its own."""
from __future__ import annotations

import json
import os
import re
from datetime import date
from typing import Any, Dict, Optional

from . import apar, close, expenses, invoices, reports
from . import ledger as L
from .accounting import AccountingError, parse_date


def _day(text: Any) -> date:
    return parse_date(text) if text else date.today()


def capture_file(settings, path: str, kind: str = "bill") -> Dict[str, Any]:
    brain = None
    if os.environ.get("NVIDIA_API_KEY"):
        from .brain import Brain
        brain = Brain(settings)
    return invoices.capture_and_ask(settings, path, kind=kind, brain=brain)


def aging(settings, kind: str = "invoice", as_of: str = "") -> Dict[str, Any]:
    return apar.aging(settings, kind, _day(as_of))


def match_bank(settings, bank_path: str) -> Dict[str, Any]:
    from pathlib import Path
    from . import bankfile
    statement = bankfile.read_statement(bank_path)
    out = apar.match_receipts(settings, statement["lines"])
    if isinstance(out, dict):
        out["statement"] = bankfile.summary(statement)
    return out


def draft_reminders(settings, as_of: str = "", sender: str = "Good Wearr") -> Dict[str, Any]:
    made = apar.reminders(settings, _day(as_of), sender=sender)
    return {"drafted": len(made), "checks": [c["id"] for c in made],
            "note": "Each reminder waits on the Approvals tab. Nothing is sent from here."}


def report(settings, name: str, start: str = "", end: str = "", month: str = "") -> Dict[str, Any]:
    end_d = _day(end)
    start_d = _day(start) if start else date(end_d.year if end_d.month >= 4 else end_d.year - 1, 4, 1)
    if name == "trial balance":
        return reports.trial_balance(settings, end_d)
    if name == "profit and loss":
        return reports.profit_and_loss(settings, start_d, end_d)
    if name == "balance sheet":
        return reports.balance_sheet(settings, end_d)
    if name == "cash flow":
        return reports.cash_flow(settings, start_d, end_d)
    if name == "GST summary":
        return reports.gst_summary(settings, month or end_d.strftime("%Y-%m"))
    raise AccountingError(f"no report called {name!r}")


def ewaybill_prep(settings, number: str, distance_km: Any, vehicle: str = "", transporter_id: str = "",
                  buyer_address: str = "", buyer_place: str = "", buyer_pin: str = "", buyer_state: str = "",
                  env: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Build and check the e-way bill upload file for one sales invoice in the books. Saved for the
    owner or their transporter to upload; never sent."""
    from pathlib import Path
    from . import ewaybill
    from .store import agency_root
    e = dict(os.environ if env is None else env)
    raw = e.get("OFFICE_SELLER", "").strip()
    try:
        seller = json.loads(raw) if raw else {"gstin": e.get("OFFICE_GSTIN", "")}
    except ValueError:
        return {"error": "OFFICE_SELLER isn't valid JSON"}
    if not seller.get("gstin"):
        return {"error": "set OFFICE_SELLER (your GSTIN, name, address, place and PIN) in the Space's secrets first"}
    docs = [d for d in L.Ledger(settings).documents("invoice") if d.number == str(number).strip()]
    if not docs:
        return {"error": f"no sales invoice {number!r} in the books"}
    doc = docs[0]
    x = doc.extra or {}
    buyer = {"address": buyer_address or x.get("buyer_address", ""), "place": buyer_place or x.get("buyer_place", ""),
             "pin": buyer_pin or x.get("buyer_pin", ""), "state_code": buyer_state or x.get("buyer_state", "")}
    out = ewaybill.build(doc, seller, buyer, distance_km, vehicle, transporter_id)
    safe = re.sub(r"[^A-Za-z0-9-]", "_", doc.number)
    path = Path(agency_root(settings)) / "gst" / f"ewaybill-{safe}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(ewaybill.to_json(out))
    return {"ready": out["ready"], "needed": out["needed"], "problems": out["problems"], "notes": out["notes"],
            "file": str(path), "note": out["note"]}


def einvoice_prep(settings, number: str, address: str = "", place: str = "", pin: str = "",
                  big_business: bool = False, env: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Build and check the e-invoice JSON for one sales invoice in the books. The buyer's address,
    place and PIN fill what the books don't hold. Saved for the owner to upload; never sent."""
    from pathlib import Path
    from . import einvoice
    from .store import agency_root
    e = dict(os.environ if env is None else env)
    seller = einvoice.seller_from_env(e)
    if not seller.get("gstin"):
        return {"error": "set OFFICE_SELLER (or at least OFFICE_GSTIN) in the Space's secrets first"}
    docs = [d for d in L.Ledger(settings).documents("invoice") if d.number == str(number).strip()]
    if not docs:
        return {"error": f"no sales invoice {number!r} in the books"}
    doc = docs[0]
    x = doc.extra or {}
    buyer = {"address": address or x.get("buyer_address", ""), "place": place or x.get("buyer_place", ""),
             "pin": pin or x.get("buyer_pin", "")}
    out = einvoice.build(doc, seller, buyer, big_business=big_business)
    safe = re.sub(r"[^A-Za-z0-9-]", "_", doc.number)
    path = Path(agency_root(settings)) / "gst" / f"einvoice-{safe}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps([out["draft"]], indent=2))
    return {"ready": out["ready"], "problems": out["problems"], "file": str(path), "note": out["note"]}
def gstr1_prep(settings, month: str, our_gstin: str = "", register_path: str = "") -> Dict[str, Any]:
    """Build and check the month's GSTR-1 draft from the books (or a sales register CSV).
    The draft JSON is saved next to Office's state for the owner to download; nothing is filed."""
    from pathlib import Path
    from . import gstr1
    from .store import agency_root
    g = (our_gstin or os.environ.get("OFFICE_GSTIN", "")).strip().upper()
    if not g:
        return {"error": "add your GSTIN (or set OFFICE_GSTIN in the Space's secrets)"}
    if not re.match(r"^\d{4}-\d{2}$", month or ""):
        return {"error": "month should look like 2026-11"}
    sales = (gstr1.read_register(Path(register_path).read_text(encoding="utf-8", errors="replace"), g[:2])
             if register_path else gstr1.from_ledger(settings, g[:2]))
    out = gstr1.build(sales, g, month)
    path = Path(agency_root(settings)) / "gst" / f"GSTR1-{g}-{month}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(gstr1.to_json(out))
    return {"summary": out["summary"], "problems": out["problems"], "file": str(path), "note": out["note"]}
def gstr2b_match(settings, two_b_path: str, register_path: str = "", ask: bool = False,
                 sender: str = "Good Wearr") -> Dict[str, Any]:
    """Match purchase bills (Office's books, or a purchase register CSV) against GSTR-2B.
    With `ask`, draft a follow-up for each supplier with credit at risk, as checks."""
    from pathlib import Path
    from . import gstr2b
    portal = gstr2b.read_2b(Path(two_b_path).read_text(encoding="utf-8", errors="replace"))
    books = (gstr2b.read_register(Path(register_path).read_text(encoding="utf-8", errors="replace"))
             if register_path else gstr2b.books_from_ledger(settings))
    result = gstr2b.match(portal, books)
    out = gstr2b.readable(result)
    if ask:
        made = gstr2b.ask_followups(settings, result, gstr2b.period_of(portal), sender=sender)
        out["follow_ups"] = {"drafted": len(made), "checks": [c["id"] for c in made],
                             "note": "Each note waits on the Approvals tab. Nothing is sent from here."}
    return out


def gstr3b_prep(settings, month: str, our_gstin: str = "", sales_path: str = "", two_b_path: str = "",
                purchases_path: str = "") -> Dict[str, Any]:
    """The month's GSTR-3B worksheet: sales from the books (or a sales register), credit from GSTR-2B
    matched against the bills in the books (or a purchase register). Nothing is filed or paid."""
    from pathlib import Path
    from . import gstr1, gstr2b, gstr3b
    g = (our_gstin or os.environ.get("OFFICE_GSTIN", "")).strip().upper()
    if not g:
        return {"error": "add your GSTIN (or set OFFICE_GSTIN in the Space's secrets)"}
    if not re.match(r"^\d{4}-\d{2}$", month or ""):
        return {"error": "month should look like 2026-11"}
    read = lambda p: Path(p).read_text(encoding="utf-8", errors="replace")  # noqa: E731
    sales = gstr1.read_register(read(sales_path), g[:2]) if sales_path else gstr1.from_ledger(settings, g[:2])
    portal = match = None
    if two_b_path:
        portal = gstr2b.read_2b(read(two_b_path))
        books = gstr2b.read_register(read(purchases_path)) if purchases_path else gstr2b.books_from_ledger(settings)
        match = gstr2b.match(portal, books)
    return gstr3b.worksheet(sales, month, portal, match)


def tds_check(settings, register_path: str = "", payer: str = "business", quarter: str = "") -> Dict[str, Any]:
    """TDS due on each bill (section 393(1), Income-tax Act 2025) from a register CSV or the books,
    with what to deposit each month and the quarter's return lines. Nothing is deposited or filed."""
    from pathlib import Path
    from . import tds
    rows = (tds.read_register(Path(register_path).read_text(encoding="utf-8", errors="replace"))
            if register_path else tds.from_ledger(settings))
    if not rows:
        return {"error": "no bills found: add a register CSV (date, vendor, PAN, category, amount, TDS)"}
    out = tds.readable(tds.check(rows, payer=payer))
    q = (quarter or "").strip()
    if q:
        out["returns"] = {k: v for k, v in out["returns"].items() if k.endswith(q) or k == q}
    return out


def tds_credit_match(settings, as26_path: str, fy: str, ask: bool = False, sender: str = "Good Wearr") -> Dict[str, Any]:
    """TDS customers kept back, against a Form 26AS or AIS export, for one financial year (2026-27).
    With `ask`, a note to each customer whose TDS is missing goes on the Approvals tab as a draft."""
    from pathlib import Path
    from . import tds_credit
    if not re.match(r"^\d{4}-\d{2}$", fy or ""):
        return {"error": "the financial year should look like 2026-27"}
    credits = tds_credit.read_26as(Path(as26_path).read_text(encoding="utf-8", errors="replace"))
    r = tds_credit.match(credits, tds_credit.invoices_from_ledger(settings, fy), fy)
    out = tds_credit.readable(r)
    if ask:
        out["drafted"] = [c["id"] for c in tds_credit.ask_customers(settings, r, sender=sender)]
    return out


def cash_forecast(settings, opening: str, floor: str = "", weeks: Any = 13, repeats: str = "",
                  as_of: str = "") -> Dict[str, Any]:
    """13 weeks of cash from open invoices and bills. `repeats` is one line each, like
    "Salaries, -2,50,000, day 1" or "Rent, -60000, every 30 days"."""
    from . import cashflow
    from .accounting import parse_amount
    items = []
    for line in (repeats or "").splitlines():
        parts = [p.strip() for p in line.split(",") if p.strip()]
        if not parts:
            continue
        m = re.match(r"^(?:day\s*(\d{1,2})|every\s*(\d+)\s*days?)$", parts[-1].lower()) if len(parts) >= 3 else None
        if not m:
            return {"error": f"I couldn't read the repeat \"{line.strip()}\"; write it like: Rent, -60000, day 5"}
        amount = parse_amount(",".join(parts[1:-1]).replace(" ", "")) if len(parts) > 3 else parse_amount(parts[1])
        items.append({"name": parts[0], "amount": amount,
                      **({"day_of_month": int(m.group(1))} if m.group(1) else {"every_days": int(m.group(2))})})
    try:
        n = max(1, min(int(weeks or 13), 26))
    except (TypeError, ValueError):
        return {"error": "weeks should be a number from 1 to 26"}
    return cashflow.readable(cashflow.forecast(settings, parse_amount(opening or "0"),
                                               as_of=_day(as_of) if as_of else None, weeks=n,
                                               floor=parse_amount(floor or "0"), repeats=items))


def msme_check(settings, suppliers_path: str = "", as_of: str = "") -> Dict[str, Any]:
    """Bills to micro and small suppliers against the 15 or 45 day limit, from Office's books.
    The supplier register (CSV) says who is micro, small or medium, and who trades."""
    from pathlib import Path
    from . import msme
    sup = msme.read_suppliers(Path(suppliers_path).read_text(encoding="utf-8", errors="replace")) \
        if suppliers_path else {}
    return msme.readable(msme.check(msme.from_ledger(settings), sup, as_of=_day(as_of)))


REPORTS = ("trial balance", "profit and loss", "balance sheet", "cash flow", "GST summary")


def month_close(settings, month: str, ask_entries: bool = False) -> Dict[str, Any]:
    res = close.checklist(settings, month)
    out = {k: v for k, v in res.items() if k != "suggested"}
    if ask_entries:
        out["checks"] = [c["id"] for c in close.ask_suggested(settings, res)]
    return out


def submit_expense(settings, employee: str, day: str, amount: str, category: str, description: str,
                   receipt: Optional[str] = None) -> Dict[str, Any]:
    category = category or expenses.categorize(description) or ""
    return expenses.submit(settings, {"employee": employee, "date": day, "amount": amount, "category": category,
                                      "description": description, "receipt": receipt or ""})


def connectors_status(env: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """Which apps have their settings filled in. Names of missing variables only, never values."""
    from .connectors import CONNECTORS, make
    from .connectors.base import ConnectorError
    env = dict(os.environ if env is None else env)
    out = {}
    for name in CONNECTORS:
        try:
            make(name, env)
            out[name] = "ready"
        except ConnectorError as exc:
            out[name] = str(exc)
        except ValueError as exc:
            out[name] = str(exc)
    return out


def ledger_summary(settings) -> Dict[str, Any]:
    led = L.Ledger(settings)
    return {"vouchers": len(led.vouchers.all()), "invoices": len(led.documents("invoice")),
            "bills": len(led.documents("bill")), "expense_claims": len(led.documents("expense")),
            "locked_months": led.locked()}


def carry_out(settings) -> Dict[str, Any]:
    """Do every approved accounting step once (booking, locking, pushing to an app)."""
    from .accounting_runner import carry_out as run
    return run(settings)


def push_to_app(settings, connector: str, voucher_id: Any) -> Dict[str, Any]:
    """Ask to send one booked voucher into an app. It goes only after a yes on Approvals."""
    from .connectors import ask_push
    row = L.Ledger(settings).vouchers.get(int(voucher_id))
    if not row:
        raise AccountingError(f"no booked voucher #{voucher_id}")
    return ask_push(settings, connector, L.Voucher.from_dict(row))
