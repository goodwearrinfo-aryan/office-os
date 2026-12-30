"""Month-end close: a checklist that runs itself, then a lock that waits for a yes.

`checklist(month)` runs each step and says what's left:

  1. bank reconciled      the month's bank statement matched, nothing unexplained
                          (pass the reconcile() result in; Office can't see your bank)
  2. vouchers waiting     no ledger, receipt or expense postings still pending a yes
  3. trial balance        debits equal credits
  4. receivables chased   overdue invoices older than 30 days have a reminder waiting or sent
  5. bills captured       every bill dated in the month has been booked
  6. accruals             recurring expenses booked last month but missing this month
                          (rent, salaries, software) become suggested accrual entries
  7. depreciation         a straight-line entry for fixed assets, if a yearly rate is set
  8. GST summary          output, input and payable for the month
  9. TDS                  the month's bills checked under section 393(1): no bill short of
                          TDS or missing a PAN, and the amount to deposit and by when

A bank statement read through bankfile.py that doesn't add up (its running balance
breaks) keeps step 1 open, since a missing line can't be reconciled.

`ask_to_close(month)` puts the close on the Approvals tab only once every step is
done or explained. `close(check_id)` locks the month after the yes: from then on
the ledger refuses vouchers dated inside it.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Dict, List, Optional

from . import checks
from . import ledger as L
from . import reports

RECURRING = ("Rent", "Salaries", "Software")


def _bounds(month: str):
    y, m = (int(x) for x in month.split("-"))
    start = date(y, m, 1)
    nxt = date(y + (m == 12), m % 12 + 1, 1)
    return start, nxt - timedelta(days=1)


def _prev(month: str) -> str:
    start, _ = _bounds(month)
    return (start - timedelta(days=1)).strftime("%Y-%m")


def checklist(settings, month: str, reconciliation: Optional[Dict[str, Any]] = None,
              depreciation_rate: float = 0.0) -> Dict[str, Any]:
    start, end = _bounds(month)
    led = L.Ledger(settings)
    steps: List[Dict[str, Any]] = []

    def step(name: str, done: bool, note: str, todo: Optional[List[Any]] = None) -> None:
        steps.append({"step": name, "done": done, "note": note, "todo": todo or []})

    if reconciliation is None:
        step("bank reconciled", False, "add this month's bank statement and books on the Accounting tab")
    else:
        left = reconciliation.get("unmatched_bank", []) + reconciliation.get("unmatched_books", [])
        breaks = ((reconciliation.get("statement") or {}).get("balance") or {}).get("breaks") or []
        if breaks:
            step("bank reconciled", False, f"the statement's running balance breaks {len(breaks)} time(s), so a "
                 "line may be missing; download it again for those dates", breaks[:20])
        else:
            step("bank reconciled", not left,
                 f"{len(left)} line(s) still unexplained" if left else "all lines matched", left[:20])

    waiting = [c for c in checks.listing(settings, checks.PENDING)
               if c["action"] in ("ledger.post", "accounting.journal", "accounting.purchase_invoice")
               and start.isoformat() <= str(c["args"].get("when") or c["args"].get("date") or "")[:10] <= end.isoformat()]
    step("vouchers waiting", not waiting,
         f"{len(waiting)} posting(s) wait on the Approvals tab" if waiting else "nothing waiting",
         [{"check": c["id"], "summary": c["summary"]} for c in waiting])

    tb = reports.trial_balance(settings, end)
    step("trial balance", tb["balanced"], f"debits ₹{tb['debit']:,.2f}, credits ₹{tb['credit']:,.2f}")

    asked = {p for c in checks.listing(settings) if c["action"] in ("reminder.send", "reminder.draft")
             and c["status"] in (checks.PENDING, checks.APPROVED, checks.RUNNING, checks.DONE)
             for p in [c["args"].get("party")]}
    stale = sorted({d.party for d in led.documents("invoice")
                    if d.open_amount > 0 and (end - d.due).days > 30 and d.party not in asked})
    step("receivables chased", not stale,
         f"{len(stale)} customer(s) over 30 days late with no reminder" if stale else "all chased", stale)

    booked = {(v.ref, v.party) for v in led.all_vouchers(since=start, upto=end) if v.kind == "purchase"}
    unbooked = [d.number for d in led.documents("bill")
                if start <= d.issued <= end and (d.number, d.party) not in booked]
    step("bills captured", not unbooked, f"{len(unbooked)} bill(s) not booked" if unbooked else "all booked",
         unbooked)

    ps, pe = _bounds(_prev(month))
    last = L.balances(v for v in led.all_vouchers(since=ps, upto=pe))
    this = L.balances(v for v in led.all_vouchers(since=start, upto=end))
    accruals = []
    for acct in RECURRING:
        if last.get(acct, 0) > 0 and this.get(acct, 0) == 0:
            amt = last[acct]
            accruals.append(L.Voucher(end, f"Accrued {acct.lower()} for {start:%B %Y} (same as last month)",
                                      [L.Leg(acct, amt), L.Leg("Accrued expenses", -amt)], "journal",
                                      f"accrual:{month}:{acct}"))
    step("accruals", not accruals,
         f"{len(accruals)} recurring cost(s) missing this month; accruals suggested" if accruals else "none missing",
         [v.to_dict() for v in accruals])

    dep = None
    fa = L.balances(led.all_vouchers(upto=end)).get("Fixed assets", 0)
    if depreciation_rate and fa > 0:
        amt = round(fa * depreciation_rate / 12)
        already = any(v.ref == f"dep:{month}" for v in led.all_vouchers(since=start, upto=end))
        if not already and amt:
            dep = L.Voucher(end, f"Depreciation for {start:%B %Y} at {depreciation_rate:.0%} a year",
                            [L.Leg("Depreciation", amt), L.Leg("Fixed assets", -amt)], "journal", f"dep:{month}")
    step("depreciation", dep is None, "suggested" if dep else "nothing to book", [dep.to_dict()] if dep else [])

    gst = reports.gst_summary(settings, month)
    step("GST summary", True, f"payable ₹{gst['payable']:,.2f}", [gst])

    step(*_tds_step(settings, start, end))

    left = [s["step"] for s in steps if not s["done"]]
    return {"month": month, "locked": month in led.locked(), "ready": not left, "left": left, "steps": steps,
            "suggested": [v for v in accruals] + ([dep] if dep else [])}


def _tds_step(settings, start: date, end: date):
    """TDS on the year's bills so far (limits count from 1 April), judged for the month's bills."""
    from . import tds
    fy_start = date(start.year if start.month >= 4 else start.year - 1, 4, 1)
    bills = [b for b in tds.from_ledger(settings) if fy_start <= b["date"] <= end]
    for n, b in enumerate(bills):  # bills from two suppliers can share a number: give each its own row
        b["row"] = f"{b['party']}/{b['number']}#{n}"
    if not bills:
        return "TDS", True, "no bills this year", []
    r = tds.check(bills)
    inside = {l["row"] for l in r["lines"] if start.isoformat() <= l["date"] <= end.isoformat()}
    problems = [f for f in r["flags"] if f["row"] in inside and f["flag"] in ("short", "no_pan", "unknown_nature")]
    due = sum(l["due"] for l in r["lines"] if l["row"] in inside)
    by = tds.deposit_by(end).isoformat()
    note = (f"₹{due / 100:,.2f} TDS to deposit by {by}" if due else "no TDS due this month")
    if problems:
        note += f"; {len(problems)} bill(s) to sort out first"
    return "TDS", not problems, note, problems


def ask_suggested(settings, result: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Put the checklist's accrual and depreciation entries on the Approvals tab."""
    return [L.ask(settings, v, source="accounting.close") for v in result.get("suggested", [])]


def ask_to_close(settings, month: str, result: Dict[str, Any], explained: str = "") -> Dict[str, Any]:
    """Ask to lock the month. Unfinished steps need the owner's reason in `explained`."""
    if result["left"] and len(explained.strip()) < 5:
        raise L.AccountingError(f"still open: {', '.join(result['left'])}; finish them or say why it's fine")
    return checks.ask(settings, "accounting.close", "close.lock", {"month": month, "left": result["left"],
                                                                    "explained": explained.strip()},
                      f"Close and lock {month}" + (f" with {len(result['left'])} step(s) explained" if result["left"] else ""),
                      risk="high", ref=f"close:{month}")


def close(settings, check_id: Any) -> Dict[str, Any]:
    c = checks.claim(settings, check_id)
    if c["action"] != "close.lock":
        checks.finish(settings, check_id, False, "not a close check")
        raise L.AccountingError(f"check #{check_id} isn't a month close")
    L.Ledger(settings).lock_month(c["args"]["month"])
    checks.finish(settings, check_id, True, {"locked": c["args"]["month"]})
    return {"locked": c["args"]["month"]}
