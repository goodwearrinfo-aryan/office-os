"""Pure payment request rules for Office."""
import hashlib
import json
import re
from typing import Any, Dict, List, Optional


def fingerprint(request: Dict[str, Any]) -> str:
    """SHA256 hex of request's id, kind, amount, currency, customer, invoice, mode."""
    fields = {
        "id": request["id"],
        "kind": request["kind"],
        "amount": request["amount"],
        "currency": request["currency"],
        "customer": request["customer"],
        "invoice": request["invoice"],
        "mode": request["mode"],
    }
    data = json.dumps(fields, sort_keys=True).encode()
    return hashlib.sha256(data).hexdigest()


def tag(text: str) -> str:
    """First 12 hex chars of SHA256 of text."""
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def _has_card_number(text: str) -> bool:
    """True if text contains 13-19 digits (spaces allowed)."""
    digits = re.sub(r"\s+", "", text)
    return digits.isdigit() and 13 <= len(digits) <= 19


def _has_key(text: str) -> bool:
    """True if text starts with a known key prefix."""
    prefixes = ("sk-", "rzp_live_", "AIza", "ghp_")
    return any(text.startswith(p) for p in prefixes)


def check(
    request: Dict[str, Any],
    invoices: List[Dict[str, Any]],
    history: List[Dict[str, Any]],
    limit: Optional[int],
    now: float,
) -> Dict[str, Any]:
    """Check a payment request, return verdict with reasons."""
    stop_reasons: List[str] = []
    hold_reasons: List[str] = []

    # 1. Required fields and types
    required_fields = ["id", "kind", "amount", "currency", "customer", "invoice", "mode", "at"]
    for field in required_fields:
        if field not in request:
            stop_reasons.append(f"missing field: {field}")
        else:
            if field == "amount":
                if not isinstance(request[field], int) or isinstance(request[field], bool):
                    stop_reasons.append("amount not int")
                elif request[field] <= 0:
                    stop_reasons.append("amount zero or negative")
            elif field == "at":
                if not isinstance(request[field], (int, float)):
                    stop_reasons.append(f"missing field: {field}")
            else:
                if not isinstance(request[field], str):
                    stop_reasons.append(f"missing field: {field}")

    if stop_reasons:
        return {"verdict": "stop", "reasons": stop_reasons}

    # 2. Known kind
    kind = request["kind"]
    if kind not in ("charge", "refund", "spend"):
        stop_reasons.append(f"unknown kind: {kind}")

    # 3. Known mode
    mode = request["mode"]
    if mode not in ("test", "live"):
        stop_reasons.append(f"unknown mode: {mode}")

    # 4. Spend not allowed
    if kind == "spend":
        stop_reasons.append("kind spend")

    # 5. Card/key in any string field
    for field, value in request.items():
        if isinstance(value, str):
            if _has_card_number(value):
                stop_reasons.append("looks like a card")
            if _has_key(value):
                stop_reasons.append("looks like a key")

    # 6. Fingerprint
    fp = fingerprint(request)

    # 7. Duplicate id with different fingerprint
    for h in history:
        if h["id"] == request["id"] and h["fingerprint"] != fp:
            stop_reasons.append("duplicate id with different fingerprint")
            break

    # 8. Same id and fingerprint in history -> repeat verdict
    for h in history:
        if h["id"] == request["id"] and h["fingerprint"] == fp:
            return {"verdict": h["verdict"], "reasons": []}

    # If any stop reasons so far, return stop
    if stop_reasons:
        return {"verdict": "stop", "reasons": stop_reasons}

    # 9. Find invoice
    inv = next((i for i in invoices if i["id"] == request["invoice"]), None)
    if not inv:
        hold_reasons.append(f"no invoice with {request['invoice']}")
    else:
        # 10. Customer match
        if request["customer"] != inv["customer"]:
            hold_reasons.append("customer does not match invoice")
        # 11. Currency match
        if request["currency"] != inv["currency"]:
            hold_reasons.append("currency does not match invoice")
        # 12. Invoice status
        if inv["status"] in ("paid", "cancelled"):
            hold_reasons.append("invoice status is paid or cancelled")

        if kind == "refund":
            # 13. Refund above paid
            if request["amount"] > inv["paid"]:
                stop_reasons.append("refund above paid")
        elif kind == "charge":
            # 14. Charge above remaining
            remaining = inv["amount"] - inv["paid"]
            if request["amount"] > remaining:
                hold_reasons.append("charge amount exceeds remaining amount")

    # 15. Duplicate customer+amount within 600s
    cust_tag = tag(request["customer"])
    for h in history:
        if h["customer"] == cust_tag and h["amount"] == request["amount"] and abs(h["at"] - now) <= 600:
            hold_reasons.append("same customer and amount within 600 seconds")
            break

    # 16. Live request limit
    if mode == "live":
        if limit is None:
            hold_reasons.append("any live request when limit is None")
        elif request["amount"] > limit:
            hold_reasons.append("live request above limit")

    # Determine verdict
    if stop_reasons:
        return {"verdict": "stop", "reasons": stop_reasons}
    if hold_reasons:
        return {"verdict": "hold", "reasons": hold_reasons}

    # Ready
    reasons = []
    if mode == "live":
        reasons.append("Real money: waits for your yes")
    return {"verdict": "ready", "reasons": reasons}


def entry(request: Dict[str, Any], result: Dict[str, Any], now: float) -> Dict[str, Any]:
    """History entry to keep."""
    return {
        "id": request["id"],
        "fingerprint": fingerprint(request),
        "customer": tag(request["customer"]),
        "amount": request["amount"],
        "at": now,
        "verdict": result["verdict"],
    }


def line(request: Dict[str, Any], result: Dict[str, Any]) -> str:
    """One plain sentence under 30 words with amount in rupees."""
    amount_rupees = f"₹{request['amount'] / 100:,.2f}"
    kind = request["kind"].capitalize()
    verdict = result["verdict"]
    if verdict == "ready":
        return f"{kind} {amount_rupees} ready"
    return f"{kind} {amount_rupees} {verdict}"
