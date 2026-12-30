"""Receivables and payables: who owes what, how late, and what to do next.

* `aging`        open invoices (receivables) or bills (payables) in 0-30, 31-60,
                 61-90 and 90+ day buckets, per party, as of a date.
* `match_receipts` bank lines (from accounting.read_lines) matched to open
                 invoices or bills: by the invoice number in the narration
                 first, then by an exact open amount from that party. Each
                 match becomes a receipt or payment voucher waiting for a yes.
* `reminders`    a polite payment reminder per overdue customer, drafted only:
                 each one is a human check, nothing is sent from here.
* `pay_plan`     bills due in the next N days, oldest first, against the cash
                 the owner says is free, so they see what fits.
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any, Dict, Iterable, List, Optional, Sequence

from . import checks
from . import ledger as L
from .accounting import Line

BUCKETS = (("current", None, 0), ("1-30", 1, 30), ("31-60", 31, 60), ("61-90", 61, 90), ("90+", 91, None))


def _bucket(days_late: int) -> str:
    for name, lo, hi in BUCKETS:
        if (lo is None or days_late >= lo) and (hi is None or days_late <= hi):
            return name
    return "90+"


def aging(settings, kind: str = "invoice", as_of: Optional[date] = None) -> Dict[str, Any]:
    if kind not in ("invoice", "bill"):
        raise ValueError("aging is for invoices (receivables) or bills (payables)")
    as_of = as_of or date.today()
    names = [b[0] for b in BUCKETS]
    parties: Dict[str, Dict[str, int]] = {}
    rows = []
    for d in L.Ledger(settings).documents(kind):
        if d.open_amount <= 0 or d.issued > as_of:
            continue
        late = (as_of - d.due).days
        b = _bucket(late)
        p = parties.setdefault(d.party, {n: 0 for n in names})
        p[b] += d.open_amount
        rows.append({"number": d.number, "party": d.party, "due": d.due.isoformat(),
                     "days_late": max(late, 0), "bucket": b, "open": L.rupees(d.open_amount)})
    totals = {n: sum(p[n] for p in parties.values()) for n in names}
    return {"kind": "receivables" if kind == "invoice" else "payables", "as_of": as_of.isoformat(),
            "buckets": {n: L.rupees(v) for n, v in totals.items()},
            "total": L.rupees(sum(totals.values())),
            "parties": {k: {n: L.rupees(v) for n, v in p.items()} for k, p in sorted(parties.items())},
            "documents": sorted(rows, key=lambda r: -r["days_late"])}


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def match_receipts(settings, bank: Sequence[Line], ask: bool = True) -> Dict[str, Any]:
    """Money in settles invoices; money out settles bills. Unclear lines are left for a person."""
    led = L.Ledger(settings)
    open_docs = {k: [d for d in led.documents(k) if d.open_amount > 0] for k in ("invoice", "bill")}
    matched, left = [], []
    for line in bank:
        kind = "invoice" if line.amount > 0 else "bill"
        amt = abs(line.amount)
        text = _norm(line.text + " " + line.ref)
        pool = open_docs[kind]
        by_number = [d for d in pool if len(_norm(d.number)) >= 3 and _norm(d.number) in text]
        hit = by_number[0] if len(by_number) == 1 else None
        how = "number"
        if hit is None:
            by_amount = [d for d in pool if d.open_amount == amt and _norm(d.party)[:6] in text]
            if len(by_amount) == 1:
                hit, how = by_amount[0], "amount and party"
        if hit is None or amt > hit.open_amount:
            left.append(line.show())
            continue
        pool.remove(hit)
        if kind == "invoice":
            legs = [L.Leg("Bank", amt), L.Leg("Accounts receivable", -amt)]
            v = L.Voucher(line.when, f"Receipt from {hit.party} for {hit.number}", legs, "receipt",
                          hit.number, hit.party)
        else:
            legs = [L.Leg("Accounts payable", amt), L.Leg("Bank", -amt)]
            v = L.Voucher(line.when, f"Payment to {hit.party} for {hit.number}", legs, "payment",
                          hit.number, hit.party)
        item = {"bank": line.show(), "document": hit.number, "party": hit.party, "how": how,
                "amount": L.rupees(amt), "part_payment": amt < hit.open_amount}
        if ask:
            item["check"] = L.ask(settings, v, source="accounting.apar")["id"]
        matched.append(item)
    return {"matched": matched, "unmatched": left}


def settle(settings, kind: str, number: str, amount: int, on: Optional[date] = None) -> L.Document:
    """After a receipt or payment voucher is posted, mark the document paid by that much (and on which day)."""
    return L.Ledger(settings).apply_payment(kind, number, amount, on=on)


def reminders(settings, as_of: Optional[date] = None, min_days_late: int = 1,
              sender: str = "Good Wearr") -> List[Dict[str, Any]]:
    """Draft one reminder per overdue customer. Each waits as a check; nothing is sent here."""
    as_of = as_of or date.today()
    per: Dict[str, List[L.Document]] = {}
    for d in L.Ledger(settings).documents("invoice"):
        if d.open_amount > 0 and (as_of - d.due).days >= min_days_late:
            per.setdefault(d.party, []).append(d)
    out = []
    for party, docs in sorted(per.items()):
        docs.sort(key=lambda d: d.due)
        total = sum(d.open_amount for d in docs)
        listing = "\n".join(f"- {d.number}, due {d.due:%d %b %Y}: ₹{d.open_amount / 100:,.2f}" for d in docs)
        late = (as_of - docs[0].due).days
        tone = "a gentle reminder" if late <= 30 else "a reminder"
        text = (f"Hi,\n\nThis is {tone} that the following invoices from {sender} are open:\n{listing}\n\n"
                f"Total: ₹{total / 100:,.2f}. If you've already paid, please share the UTR so we can match it. "
                f"Thank you.\n\n{sender}")
        out.append(checks.ask(settings, "accounting.apar", "reminder.send",
                              {"party": party, "text": text, "invoices": [d.number for d in docs]},
                              f"Send {party} a reminder for ₹{total / 100:,.2f} ({len(docs)} invoice(s), "
                              f"oldest {late} days late)", risk="medium",
                              ref=f"reminder:{party}:{as_of}"))
    return out


def pay_plan(settings, cash_free: int, days: int = 14, as_of: Optional[date] = None) -> Dict[str, Any]:
    as_of = as_of or date.today()
    horizon = as_of + timedelta(days=days)
    due = sorted((d for d in L.Ledger(settings).documents("bill")
                  if d.open_amount > 0 and d.due <= horizon), key=lambda d: (d.due, -d.open_amount))
    left, fits, waits = cash_free, [], []
    for d in due:
        row = {"number": d.number, "party": d.party, "due": d.due.isoformat(), "amount": L.rupees(d.open_amount),
               "overdue": d.due < as_of}
        if d.open_amount <= left:
            left -= d.open_amount
            fits.append(row)
        else:
            waits.append(row)
    return {"cash_free": L.rupees(cash_free), "pay": fits, "wait": waits, "left_after": L.rupees(left)}
