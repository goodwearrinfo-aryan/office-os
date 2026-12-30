"""Office agency billing: status and reminders for client invoices.

Invoices are dicts: {client, number, issued, due, amount (paise), paid (paise)}.
Nothing here sends anything, takes payment, or stores card or bank details.
"""
from __future__ import annotations

from datetime import date
from typing import Any, Dict, List

Invoice = Dict[str, Any]


def _open_paise(inv: Invoice) -> int:
    """Outstanding amount in paise, never negative."""
    return max(0, int(inv["amount"]) - int(inv.get("paid", 0)))


def _rupees(paise: int) -> str:
    """Format paise as a rupee string for a human to read."""
    return f"₹{paise // 100}.{paise % 100:02d}"


def status(invoices: List[Invoice], today: date) -> List[Dict[str, Any]]:
    """Per-client open amount, overdue amount and days overdue, worst first."""
    clients: Dict[str, Dict[str, int]] = {}
    for inv in invoices:
        client = str(inv["client"])
        open_paise = _open_paise(inv)
        due = inv["due"]
        overdue = 0
        days = 0
        if open_paise > 0 and due < today:
            overdue = open_paise
            days = (today - due).days
        entry = clients.setdefault(client, {"open": 0, "overdue": 0, "days": 0})
        entry["open"] += open_paise
        entry["overdue"] += overdue
        entry["days"] = max(entry["days"], days)
    rows = [
        {"client": c, "open_paise": d["open"], "overdue_paise": d["overdue"], "days_overdue": d["days"]}
        for c, d in clients.items()
    ]
    rows.sort(key=lambda r: (-r["overdue_paise"], -r["days_overdue"], r["client"]))
    return rows


def reminder_text(client: str, items: List[Invoice]) -> str:
    """Draft a polite reminder for the Office owner to send himself."""
    lines = [f"Hi {client},", "", "A friendly reminder about the following invoices:"]
    for inv in items:
        outstanding = _open_paise(inv)
        lines.append(
            f"  Invoice {inv['number']}: {_rupees(outstanding)} outstanding, due {inv['due'].isoformat()}"
        )
    lines.append("")
    lines.append("Please settle at your earliest convenience. Thank you.")
    return "\n".join(lines)
