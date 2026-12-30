"""More accounting: invoice capture, receivables and payables aging, reports,
expense claims, month-end close, and exports to Tally and Zoho Books.

Like accounting.py, nothing here writes to the books by itself. Captured
invoices, expense claims and period locks are human checks; exports are
files (or a Zoho Books call) made only from approved checks.
"""
from __future__ import annotations

import csv
import io
import json
import urllib.request
from datetime import date
from typing import Any, Callable, Dict, Iterable, List, Optional
from xml.sax.saxutils import escape

from . import accounting as acc
from . import checks
from .store import Store, agency_root

# --- invoice capture ---
CAPTURE_PROMPT = (
    "Read this invoice and answer only with JSON: {\"number\", \"date\" (YYYY-MM-DD), \"seller_name\", "
    "\"seller_gstin\", \"buyer_gstin\", \"place_of_supply\" (2-digit state code), \"taxable\", \"rate\", "
    "\"cgst\", \"sgst\", \"igst\", \"total\"}. Use null for anything not on the invoice. Invoice:\n")


def capture_invoice(settings, brain, text: str, source: str = "upload") -> Dict[str, Any]:
    """Pull an invoice's fields out of its text, check its GST, and ask before booking it."""
    fields = brain.chat_json([{"role": "user", "content": CAPTURE_PROMPT + text[:12000]}],
                             tier="fast", purpose="invoice capture")
    fields = {k: v for k, v in fields.items() if v is not None}
    problems = acc.check_invoice(fields)
    summary = (f"Book invoice {fields.get('number', '?')} from {fields.get('seller_name', 'a supplier')} "
               f"for ₹{fields.get('total', '?')}" + (f" ({len(problems)} problem(s) found)" if problems else ""))
    c = checks.ask(settings, f"accounting:{source}", "accounting.purchase_invoice",
                   dict(fields, problems=problems), summary, risk="high" if problems else "medium",
                   ref=f"inv:{fields.get('seller_gstin', '')}:{fields.get('number', '')}")
    return {"fields": fields, "problems": problems, "check": c["id"]}


# --- aging ---
BUCKETS = (("current", None, 0), ("1-30", 1, 30), ("31-60", 31, 60), ("61-90", 61, 90), ("90+", 91, None))


def aging(rows: Iterable[Dict[str, str]], today: date) -> Dict[str, Any]:
    """Open items (party, invoice, due date, amount, paid) by how overdue they are."""
    parties: Dict[str, Dict[str, float]] = {}
    items = []
    for r in rows:
        party = acc._pick(r, "party", "customer", "supplier", "name")
        due = acc.parse_date(acc._pick(r, "due date", "due", "date"))
        open_amt = (acc.parse_amount(acc._pick(r, "amount", "total")) -
                    acc.parse_amount(acc._pick(r, "paid", "received") or "0")) / 100
        if open_amt <= 0:
            continue
        late = (today - due).days
        bucket = next(b for b, lo, hi in BUCKETS
                      if (lo is None and late <= 0) or (lo is not None and late >= lo and (hi is None or late <= hi)))
        p = parties.setdefault(party, {b: 0.0 for b, _, _ in BUCKETS})
        p[bucket] = round(p[bucket] + open_amt, 2)
        items.append({"party": party, "invoice": acc._pick(r, "invoice", "number", "bill"),
                      "due": due.isoformat(), "days_late": max(late, 0), "open": open_amt, "bucket": bucket})
    totals = {b: round(sum(p[b] for p in parties.values()), 2) for b, _, _ in BUCKETS}
    return {"parties": parties, "totals": totals, "items": sorted(items, key=lambda i: -i["days_late"])}


def ask_reminders(settings, report: Dict[str, Any], min_days: int = 1) -> List[Dict[str, Any]]:
    """Draft a payment reminder for each overdue receivable, as a check. Nothing is sent."""
    out = []
    for i in report["items"]:
        if i["days_late"] < min_days:
            continue
        text = (f"Hi, a friendly reminder that invoice {i['invoice']} for ₹{i['open']:,.2f} was due on "
                f"{i['due']}. Could you let us know when to expect payment? Thank you.")
        out.append(checks.ask(settings, "accounting:aging", "reminder.draft",
                              {"party": i["party"], "invoice": i["invoice"], "text": text},
                              f"Remind {i['party']} about invoice {i['invoice']} (₹{i['open']:,.2f}, "
                              f"{i['days_late']} days late)", risk="medium", ref=f"remind:{i['invoice']}"))
    return out


# --- reports ---
def reports(ledger: Iterable[Dict[str, str]]) -> Dict[str, Any]:
    """Trial balance and profit and loss from ledger lines (account, type, debit, credit)."""
    tb: Dict[str, Dict[str, Any]] = {}
    for r in ledger:
        account = acc._pick(r, "account", "ledger", "head")
        kind = (acc._pick(r, "type", "group", "class") or "").lower()
        dr = abs(acc.parse_amount(acc._pick(r, "debit", "dr") or "0"))
        cr = abs(acc.parse_amount(acc._pick(r, "credit", "cr") or "0"))
        row = tb.setdefault(account, {"type": kind, "debit": 0, "credit": 0})
        row["debit"] += dr
        row["credit"] += cr
    income = sum(v["credit"] - v["debit"] for v in tb.values() if v["type"] in ("income", "revenue"))
    expense = sum(v["debit"] - v["credit"] for v in tb.values() if v["type"] in ("expense", "cost"))
    dr_total = sum(v["debit"] for v in tb.values())
    cr_total = sum(v["credit"] for v in tb.values())
    return {"trial_balance": {k: {"type": v["type"], "debit": v["debit"] / 100, "credit": v["credit"] / 100}
                              for k, v in sorted(tb.items())},
            "balanced": dr_total == cr_total, "difference": (dr_total - cr_total) / 100,
            "profit_and_loss": {"income": income / 100, "expenses": expense / 100,
                                "profit": (income - expense) / 100}}


def gst_summary(invoices: Iterable[Dict[str, Any]], kind: str) -> Dict[str, float]:
    """Total tax on sales (output) or purchases (input), for the GST return."""
    t = {"taxable": 0, "cgst": 0, "sgst": 0, "igst": 0}
    for inv in invoices:
        for k in t:
            t[k] += acc.parse_amount(inv.get(k, 0) or 0)
    out = {k: v / 100 for k, v in t.items()}
    out["kind"] = kind
    out["tax"] = round(out["cgst"] + out["sgst"] + out["igst"], 2)
    return out


# --- expense claims ---
def claim_expense(settings, who: str, when: str, amount: Any, category: str, note: str,
                  limits: Dict[str, float]) -> Dict[str, Any]:
    paise = abs(acc.parse_amount(amount))
    d = acc.parse_date(when)
    limit = limits.get(category.lower())
    over = limit is not None and paise > round(limit * 100)
    summary = (f"Pay back {who} ₹{paise / 100:,.2f} for {category} on {d.isoformat()}"
               + (f", over the ₹{limit:,.0f} limit" if over else ""))
    entry = {"date": d.isoformat(), "amount": -paise / 100, "debit": f"{category.title()} expense",
             "credit": f"Payable to {who}", "narration": note[:120], "over_limit": over}
    return checks.ask(settings, "accounting:expenses", "accounting.journal", entry, summary,
                      risk="high" if over else "low", ref=f"exp:{who}:{d}:{paise}:{category}")


# --- month-end close ---
def _closed(settings) -> Store:
    return Store(agency_root(settings), "closed_periods")


def closed_periods(settings) -> List[str]:
    """Closed here or locked in Office's ledger (close.py): the same lock either way."""
    closed = {p["period"] for p in _closed(settings).all() if p.get("closed")}
    closed |= {m["month"] for m in Store(agency_root(settings), "ledger_meta").find(type="lock")}
    return sorted(closed)


def close_checklist(settings, period: str, recon: Optional[Dict[str, Any]] = None,
                    gst: Optional[Dict[str, Any]] = None, aging_report: Optional[Dict[str, Any]] = None
                    ) -> Dict[str, Any]:
    """What still stands between this month and a clean close."""
    pending_journals = [c for c in checks.listing(settings, checks.PENDING) if c["action"] == "accounting.journal"
                        and str(c["args"].get("date", "")).startswith(period)]
    items = [
        {"step": "Bank matched to books",
         "ok": bool(recon) and not recon["unmatched_bank"] and not recon["unmatched_books"],
         "detail": "not run" if not recon else
         f"{len(recon['unmatched_bank'])} bank and {len(recon['unmatched_books'])} book lines unmatched"},
        {"step": "Journal entries decided", "ok": not pending_journals,
         "detail": f"{len(pending_journals)} waiting for a yes"},
        {"step": "GST invoices clean", "ok": bool(gst) and gst["with_problems"] == 0,
         "detail": "not run" if not gst else f"{gst['with_problems']} with problems"},
        {"step": "Overdue receivables chased", "ok": bool(aging_report) and not any(
            i["days_late"] > 30 for i in aging_report["items"]),
         "detail": "not run" if not aging_report else
         f"{sum(1 for i in aging_report['items'] if i['days_late'] > 30)} more than 30 days late"},
    ]
    return {"period": period, "ready": all(i["ok"] for i in items), "items": items,
            "closed": period in closed_periods(settings)}


def ask_to_lock(settings, period: str, checklist: Dict[str, Any]) -> Dict[str, Any]:
    open_items = [i["step"] for i in checklist["items"] if not i["ok"]]
    summary = f"Close {period} so no more entries can be dated in it" + (
        f" (still open: {', '.join(open_items)})" if open_items else "")
    return checks.ask(settings, "accounting:close", "accounting.lock_period", {"period": period}, summary,
                      risk="high" if open_items else "medium", ref=f"lock:{period}")


def apply_lock(settings, n: int) -> Dict[str, Any]:
    c = checks.claim(settings, n)
    if c["action"] != "accounting.lock_period":
        return checks.finish(settings, n, False, "not a period lock")
    _closed(settings).add({"period": c["args"]["period"], "closed": True, "by": c["decided_by"]})
    return checks.finish(settings, n, True, f"{c['args']['period']} closed")


def approved_journals(settings) -> List[Dict[str, Any]]:
    closed = closed_periods(settings)
    out = []
    for c in checks.listing(settings, checks.APPROVED):
        if c["action"] == "accounting.journal":
            e = dict(c["args"], check=c["id"])
            e["refused"] = "its month is closed" if any(e["date"].startswith(p) for p in closed) else ""
            out.append(e)
    return out


# --- exports ---
def tally_xml(entries: Iterable[Dict[str, Any]], company: str) -> str:
    """Approved journal entries as a Tally import file (Gateway of Tally > Import > Vouchers)."""
    vouchers = []
    for e in entries:
        if e.get("refused"):
            continue
        amt = f"{abs(float(e['amount'])):.2f}"
        when = e["date"].replace("-", "")
        vouchers.append(
            "<TALLYMESSAGE xmlns:UDF=\"TallyUDF\"><VOUCHER VCHTYPE=\"Journal\" ACTION=\"Create\">"
            f"<DATE>{when}</DATE><VOUCHERTYPENAME>Journal</VOUCHERTYPENAME>"
            f"<NARRATION>{escape(str(e.get('narration', '')))}</NARRATION>"
            f"<ALLLEDGERENTRIES.LIST><LEDGERNAME>{escape(e['debit'])}</LEDGERNAME>"
            f"<ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE><AMOUNT>-{amt}</AMOUNT></ALLLEDGERENTRIES.LIST>"
            f"<ALLLEDGERENTRIES.LIST><LEDGERNAME>{escape(e['credit'])}</LEDGERNAME>"
            f"<ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE><AMOUNT>{amt}</AMOUNT></ALLLEDGERENTRIES.LIST>"
            "</VOUCHER></TALLYMESSAGE>")
    return ("<ENVELOPE><HEADER><TALLYREQUEST>Import Data</TALLYREQUEST></HEADER><BODY><IMPORTDATA>"
            "<REQUESTDESC><REPORTNAME>Vouchers</REPORTNAME><STATICVARIABLES>"
            f"<SVCURRENTCOMPANY>{escape(company)}</SVCURRENTCOMPANY></STATICVARIABLES></REQUESTDESC>"
            f"<REQUESTDATA>{''.join(vouchers)}</REQUESTDATA></IMPORTDATA></BODY></ENVELOPE>")


def journal_csv(entries: Iterable[Dict[str, Any]]) -> str:
    """A plain journal CSV that QuickBooks, Xero and most other apps can import."""
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Date", "Account", "Debit", "Credit", "Description"])
    for e in entries:
        if e.get("refused"):
            continue
        amt = f"{abs(float(e['amount'])):.2f}"
        w.writerow([e["date"], e["debit"], amt, "", e.get("narration", "")])
        w.writerow([e["date"], e["credit"], "", amt, e.get("narration", "")])
    return buf.getvalue()


class ZohoBooks:
    """Posts approved journal entries to Zoho Books (India data centre by default)."""

    def __init__(self, token: str, org_id: str, accounts: Dict[str, str],
                 base: str = "https://www.zohoapis.in/books/v3", transport: Optional[Callable] = None):
        if not token or not org_id:
            raise ValueError("set ZOHO_BOOKS_TOKEN and ZOHO_BOOKS_ORG_ID")
        self.token, self.org, self.accounts, self.base = token, org_id, accounts, base
        self.transport = transport

    def post(self, e: Dict[str, Any]) -> Dict[str, Any]:
        if e.get("refused"):
            raise ValueError(f"entry #{e.get('check')} is refused: {e['refused']}")
        try:
            dr, cr = self.accounts[e["debit"]], self.accounts[e["credit"]]
        except KeyError as exc:
            raise ValueError(f"no Zoho Books account id for {exc.args[0]!r}")
        amt = abs(float(e["amount"]))
        body = {"journal_date": e["date"], "notes": e.get("narration", ""), "line_items": [
            {"account_id": dr, "debit_or_credit": "debit", "amount": amt},
            {"account_id": cr, "debit_or_credit": "credit", "amount": amt}]}
        url = f"{self.base}/journals?organization_id={self.org}"
        headers = {"Authorization": f"Zoho-oauthtoken {self.token}", "Content-Type": "application/json"}
        if self.transport:
            return self.transport(url, headers, body)
        req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode())
