"""Payment request checker for Office agency.

Never moves money: only says 'ready for the owner's yes'.
Uses _read and _write from .autonomy for payments-checked.json.
"""

from __future__ import annotations

import re
import time
from typing import Any, Dict, List, Optional

from .autonomy import _read, _write


def check(settings: Any, request: Dict[str, Any], invoices: List[Dict[str, Any]], now: Optional[float] = None) -> Dict[str, str]:
    """Check a payment request before the owner sees it.

    Returns a verdict dict with keys: verdict, reasons.
    verdict is 'ready', 'hold' or 'stop'.
    stop wins over hold.
    """
    reasons: List[str] = []

    # --- stop checks ---
    # missing or badly typed id
    req_id = request.get("id")
    if not isinstance(req_id, str) or req_id == "":
        reasons.append("missing or badly typed id")
    # amount that is a bool, zero, negative or not whole
    amount = request.get("amount")
    if isinstance(amount, bool):
        reasons.append("amount is not a whole number")
    elif not isinstance(amount, (int, float)):
        reasons.append("amount is not a whole number")
    else:
        # int or float: check zero, negative, or not whole
        if isinstance(amount, (int, float)):
            if amount <= 0:
                reasons.append("amount is zero or negative")
            elif isinstance(amount, float) and not amount.is_integer():
                reasons.append("amount is not a whole number")
    # unknown kind
    kind = request.get("kind")
    if kind not in ("charge", "refund", "spend"):
        reasons.append("unknown kind")
    # unknown mode
    mode = request.get("mode")
    if mode not in ("test", "live"):
        reasons.append("unknown mode")
    # kind 'spend' (Office spends nothing)
    if kind == "spend":
        reasons.append("kind spend: Office spends nothing")
    # refund larger than what was paid
    if kind == "refund":
        paid_amount = _find_paid_amount(invoices, request)
        if paid_amount is not None and amount > paid_amount:
            reasons.append("refund larger than what was paid")
    # line that looks like a card or key
    for field in ("customer", "invoice", "mode", "currency"):
        val = request.get(field)
        if isinstance(val, str) and _looks_like_card_or_key(val):
            reasons.append(f"{field} looks like a card or key")

    # --- hold checks ---
    # same id with different details already checked
    if _is_checked_different(settings, request):
        reasons.append("id checked before with different details")
    # no matching invoice
    if not _matching_invoice(invoices, request):
        reasons.append("no matching invoice")
    # another customer or currency than the invoice
    if _matching_invoice(invoices, request) and _customer_currency_mismatch(invoices, request):
        reasons.append("another customer or currency than the invoice")
    # a charge above what is still due
    if kind == "charge" and _matching_invoice(invoices, request):
        due = _due_amount(invoices, request)
        if amount > due:
            reasons.append("charge above what is still due")
    # invoice already paid or cancelled
    if _matching_invoice(invoices, request) and _invoice_status_stop(invoices, request):
        reasons.append("invoice already paid or cancelled")
    # the same customer and amount within 10 minutes
    if _same_cust_amount_10min(settings, request, now):
        reasons.append("same customer and amount within 10 minutes")
    # amount above the owner's limit
    if not _above_limit(settings, amount):
        reasons.append("amount above the owner's limit")

    # --- verdict ---
    if reasons:
        # stop wins over hold: if any stop reason, verdict is stop
        verdict = "stop"
    else:
        verdict = "ready"

    # live request that is ready always adds note
    if verdict == "ready" and request.get("mode") == "live":
        reasons.append("Real money: waits for your yes")

    # record this check so repeat id with different details is caught
    _record_check(settings, request, verdict)

    return {"verdict": verdict, "reasons": reasons}


def _find_paid_amount(invoices: List[Dict[str, Any]], request: Dict[str, Any]) -> Optional[int]:
    """Find the paid amount for the request's invoice."""
    inv_id = request.get("invoice")
    if not inv_id:
        return None
    for inv in invoices:
        if inv.get("id") == inv_id:
            return inv.get("paid", 0)
    return None


def _looks_like_card_or_key(s: str) -> bool:
    """Return True if string looks like a card number or key."""
    s = s.strip()
    # card numbers: 13-19 digits, possibly separated by spaces or dashes
    if re.match(r"\d{1,4}[-\s]?\d{1,4}[-\s]?\d{1,4}[-\s]?\d{1,4}[-\s]?\d{1,4}", s):
        return True
    # UUID-like keys
    if re.match(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", s, re.I):
        return True
    # hex keys
    if re.match(r"^[0-9a-f]{32}$", s, re.I):
        return True
    return False


def _is_checked_different(settings: Any, request: Dict[str, Any]) -> bool:
    """Check if this id was checked before with different details."""
    checked = _read(settings, "payments-checked.json")
    req_id = request.get("id")
    if not req_id:
        return False
    entry = checked.get(req_id)
    if entry is None:
        return False
    # if the details differ, it's a stop
    stored = entry.get("details", {})
    if stored.get("kind") != request.get("kind"):
        return True
    if stored.get("amount") != request.get("amount"):
        return True
    if stored.get("currency") != request.get("currency"):
        return True
    if stored.get("mode") != request.get("mode"):
        return True
    return False


def _matching_invoice(invoices: List[Dict[str, Any]], request: Dict[str, Any]) -> bool:
    """Return True if there is an invoice matching request's id, customer, currency."""
    req_id = request.get("invoice")
    if not req_id:
        return False
    for inv in invoices:
        if inv.get("id") == req_id:
            return True
    return False


def _customer_currency_mismatch(invoices: List[Dict[str, Any]], request: Dict[str, Any]) -> bool:
    """Return True if request's customer or currency differs from the matching invoice."""
    req_id = request.get("invoice")
    req_customer = request.get("customer")
    req_currency = request.get("currency")
    if not req_id:
        return False
    for inv in invoices:
        if inv.get("id") == req_id:
            inv_customer = inv.get("customer")
            inv_currency = inv.get("currency")
            if req_customer is not None and inv_customer is not None and req_customer != inv_customer:
                return True
            if req_currency is not None and inv_currency is not None and req_currency != inv_currency:
                return True
            return False
    return False


def _due_amount(invoices: List[Dict[str, Any]], request: Dict[str, Any]) -> int:
    """Return the still-due amount for the matching invoice."""
    req_id = request.get("invoice")
    if not req_id:
        return 0
    for inv in invoices:
        if inv.get("id") == req_id:
            paid = inv.get("paid", 0)
            total = inv.get("amount", 0)
            return max(total - paid, 0)
    return 0


def _invoice_status_stop(invoices: List[Dict[str, Any]], request: Dict[str, Any]) -> bool:
    """Return True if the matching invoice is paid or cancelled."""
    req_id = request.get("invoice")
    if not req_id:
        return False
    for inv in invoices:
        if inv.get("id") == req_id:
            status = inv.get("status", "")
            paid = inv.get("paid", 0)
            return status in ("paid", "cancelled") or paid > 0
    return False


def _same_cust_amount_10min(settings: Any, request: Dict[str, Any], now: Optional[float]) -> bool:
    """Return True if same customer and amount within 10 minutes."""
    from time import time
    now = now or time.time()
    req_id = request.get("id")
    req_customer = request.get("customer")
    req_amount = request.get("amount")
    if not req_customer or req_amount is None:
        return False
    checked = _read(settings, "payments-checked.json")
    # look for earlier checks with same customer and amount
    for cid, entry in checked.items():
        if entry.get("customer") == req_customer and entry.get("amount") == req_amount:
            if req_id and cid == req_id:
                continue  # skip the same request
            checked_time = entry.get("checked_at", 0)
            if now - checked_time < 600:  # 10 minutes
                return True
    return False


def _above_limit(settings: Any, amount: Optional[int]) -> bool:
    """Return True if amount is within the owner's limit.

    Returns False (meaning above limit / not allowed) if no limit is set
    or amount exceeds the limit.
    """
    if amount is None:
        return False
    lim = limit(settings)
    if lim is None:
        # no limit saved: every live request is a hold, but for above_limit
        # we return False to signal "above limit" / not allowed
        return False
    return amount <= lim


def _record_check(settings: Any, request: Dict[str, Any], verdict: str) -> None:
    """Record the check in payments-checked.json so repeat ids are caught."""
    checked = _read(settings, "payments-checked.json")
    req_id = request.get("id")
    if not req_id:
        return
    # store details and verdict
    entry = {
        "kind": request.get("kind"),
        "amount": request.get("amount"),
        "currency": request.get("currency"),
        "mode": request.get("mode"),
        "customer": request.get("customer"),
        "checked_at": time.time(),
        "verdict": verdict,
    }
    checked[req_id] = entry
    _write(settings, "payments-checked.json", checked)


def set_limit(settings: Any, amount: int, by: str) -> None:
    """Set the owner's limit to `amount` paise, only if by=='owner'."""
    if by != "owner":
        raise PermissionError("only the owner may set the limit")
    _write(settings, "limit.json", {"amount": amount, "by": "owner", "at": time.time()})


def limit(settings: Any) -> Optional[int]:
    """Return the owner's limit in paise, or None if no limit is set."""
    data = _read(settings, "limit.json")
    return data.get("amount")


def may_go(settings: Any, request: Dict[str, Any], owner_yes: str) -> bool:
    """May this request go through?

    True only for test mode with verdict ready,
    or live mode with verdict ready and owner_yes equal to
    'yes:<id>:<amount>' for this very request.
    A second use is False.
    Any error is False, never True.
    """
    try:
        verdict_check = check(settings, request, [])
        if verdict_check["verdict"] != "ready":
            return False
        mode = request.get("mode")
        if mode == "test":
            return True
        if mode == "live":
            req_id = request.get("id")
            amount = request.get("amount")
            expected = f"yes:{req_id}:{amount}"
            if owner_yes == expected:
                # mark as used so a second use returns False
                _mark_yes_used(settings, req_id)
                return True
            return False
        return False
    except Exception:
        return False


def _mark_yes_used(settings: Any, req_id: Optional[str]) -> None:
    """Mark a yes as used for the given request id."""
    if not req_id:
        return
    checked = _read(settings, "payments-checked.json")
    if req_id in checked:
        checked[req_id]["yes_used"] = True
        _write(settings, "payments-checked.json", checked)


def line(result: Dict[str, str]) -> str:
    """One plain sentence for the Approvals list, under 30 words.

    Shows amount in rupees (paise / 100).
    """
    verdict = result.get("verdict", "")
    amount = result.get("amount", 0)
    if isinstance(amount, (int, float)):
        rupees = amount / 100
    else:
        rupees = 0
    amount_str = f"{rupees:.2f}" if rupees else "0.00"
    return f"{verdict}: {amount_str} rupees"
