"""Office agency order profit calculations.

Functions:
- Order: simple container for revenue.
- Costs: container for cost components measured in paise.
- profit(order, costs): revenue minus sum of costs.
- couriers(rates, parcel): select best courier quote.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Tuple, Dict


@dataclass(frozen=True)
class Order:
    """Revenue for a single order, in paise."""
    revenue: int


@dataclass(frozen=True)
class Costs:
    """Cost components for an order, in paise."""
    goods: int
    marketplace_fee: int
    shipping: int
    packaging: int
    returns: int
    gst: int


def profit(order: Order, costs: Costs) -> int:
    """Return profit per order, in paise.

    Profit is revenue minus the sum of all cost components.
    """
    total_cost = (
        costs.goods
        + costs.marketplace_fee
        + costs.shipping
        + costs.packaging
        + costs.returns
        + costs.gst
    )
    return order.revenue - total_cost


def couriers(rates: List[Tuple[int, int]], parcel: int) -> Dict[str, int]:
    """Select the best courier quote.

    Args:
        rates: List of (price_in_paise, days) tuples.
        parcel: Parcel identifier (not used in calculation, kept for API compatibility).

    Returns:
        Dictionary with keys ``best_price`` and ``best_days``.
        If ``rates`` is empty, both values are zero.
    """
    if not rates:
        return {"best_price": 0, "best_days": 0}

    # Choose the tuple with the smallest price; on a tie, smallest days.
    best_price, best_days = min(rates, key=lambda r: (r[0], r[1]))
    return {"best_price": best_price, "best_days": best_days}
