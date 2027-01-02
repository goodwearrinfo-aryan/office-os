"""Return risk scoring for small sellers.

All signals come from the seller's own past orders. No external calls.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Any, Dict, List, Tuple


class ReturnsRiskError(RuntimeError):
    """Raised when return risk data is invalid."""


@dataclass
class ScoreResult:
    score: int
    reasons: List[str]


def _customer_return_rate(history: List[Dict[str, Any]], customer_id: str) -> float:
    """Return rate for a customer: returned orders / total orders."""
    customer_orders = [o for o in history if o.get("customer_id") == customer_id]
    if not customer_orders:
        return 0.0
    returned = sum(1 for o in customer_orders if o.get("returned"))
    return returned / len(customer_orders)


def _cod_signal(order: Dict[str, Any]) -> int:
    """Cash on delivery adds risk."""
    return 15 if order.get("payment_method") == "cod" else 0


def _size_return_rate(history: List[Dict[str, Any]], sku: str, size: str) -> float:
    """Return rate for a specific SKU+size combination."""
    relevant = [
        o for o in history
        if any(
            i.get("sku") == sku and i.get("size") == size
            for i in o.get("items", [])
        )
    ]
    if not relevant:
        return 0.0
    returned = sum(1 for o in relevant if o.get("returned"))
    return returned / len(relevant)


def _multi_size_signal(order: Dict[str, Any]) -> int:
    """Multiple sizes of same SKU in one order adds risk."""
    sku_sizes: Dict[str, set] = {}
    for item in order.get("items", []):
        sku = item.get("sku")
        size = item.get("size")
        if sku and size:
            sku_sizes.setdefault(sku, set()).add(size)
    for sizes in sku_sizes.values():
        if len(sizes) > 1:
            return 10
    return 0


def _pin_return_rate(history: List[Dict[str, Any]], pin_code: str) -> float:
    """Return rate for a pin code."""
    pin_orders = [o for o in history if o.get("pin_code") == pin_code]
    if not pin_orders:
        return 0.0
    returned = sum(1 for o in pin_orders if o.get("returned"))
    return returned / len(pin_orders)


def score(order: Dict[str, Any], history: List[Dict[str, Any]]) -> ScoreResult:
    """Score an order 0-100 from plain signals in the seller's own past orders.

    Signals:
    - Customer's past return rate (0-30)
    - Cash on delivery (0 or 15)
    - Size bought often returned for that SKU (0-25)
    - Several sizes of one item in one order (0 or 10)
    - Pin code with many past returns (0-20)

    Returns ScoreResult with score and list of reason strings.
    """
    reasons: List[str] = []
    total = 0

    customer_id = order.get("customer_id", "")
    if customer_id:
        rate = _customer_return_rate(history, customer_id)
        points = int(rate * 30)
        if points:
            total += points
            reasons.append(f"customer return rate {rate:.0%} (+{points})")

    cod_points = _cod_signal(order)
    if cod_points:
        total += cod_points
        reasons.append("cash on delivery (+15)")

    # Size return rate: check each item, take max
    max_size_points = 0
    max_size_reason = ""
    for item in order.get("items", []):
        sku = item.get("sku", "")
        size = item.get("size", "")
        if sku and size:
            rate = _size_return_rate(history, sku, size)
            points = int(rate * 25)
            if points > max_size_points:
                max_size_points = points
                max_size_reason = f"size {size} of {sku} return rate {rate:.0%} (+{points})"
    if max_size_points:
        total += max_size_points
        reasons.append(max_size_reason)

    multi_points = _multi_size_signal(order)
    if multi_points:
        total += multi_points
        reasons.append("multiple sizes of same item (+10)")

    pin_code = order.get("pin_code", "")
    if pin_code:
        rate = _pin_return_rate(history, pin_code)
        points = int(rate * 20)
        if points:
            total += points
            reasons.append(f"pin {pin_code} return rate {rate:.0%} (+{points})")

    return ScoreResult(score=min(total, 100), reasons=reasons)


def flag(
    orders: List[Dict[str, Any]],
    history: List[Dict[str, Any]],
    limit: int = 60,
) -> List[Tuple[Dict[str, Any], ScoreResult]]:
    """List orders with score >= limit, highest score first.

    Does not contact customers or change orders.
    """
    scored = [(o, score(o, history)) for o in orders]
    flagged = [(o, s) for o, s in scored if s.score >= limit]
    flagged.sort(key=lambda t: -t[1].score)
    return flagged


def rto_by_pin(
    history: List[Dict[str, Any]],
    warn_threshold: float = 0.3,
) -> Tuple[Dict[str, float], List[str]]:
    """Return-to-origin rates by pin code and warnings for high-rate pins.

    Returns (rates, warnings) where rates maps pin_code -> return rate,
    and warnings lists pin codes with rate > warn_threshold.
    """
    pin_orders: Dict[str, List[Dict[str, Any]]] = {}
    for o in history:
        pin = o.get("pin_code")
        if pin:
            pin_orders.setdefault(pin, []).append(o)

    rates: Dict[str, float] = {}
    warnings: List[str] = []
    for pin, orders in pin_orders.items():
        returned = sum(1 for o in orders if o.get("returned"))
        rate = returned / len(orders) if orders else 0.0
        rates[pin] = rate
        if rate > warn_threshold:
            warnings.append(f"pin {pin} has {rate:.0%} return rate, above {warn_threshold:.0%} threshold")

    return rates, warnings


def return_reasons(returns: List[Dict[str, Any]]) -> List[Tuple[str, int]]:
    """Summarise why things came back, most common reason first.

    Each return dict should have a 'reason' key.
    Returns list of (reason, count) sorted by count descending, then reason for stability.
    """
    counter = Counter(r.get("reason", "unknown") for r in returns)
    # Sort by count desc, then reason asc for stable ordering
    return sorted(counter.items(), key=lambda x: (-x[1], x[0]))
