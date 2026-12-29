"""Office order profit and courier comparison — standard library only."""

from __future__ import annotations

COST_KEYS = ("goods", "fees", "shipping", "packaging", "returns")


def profit(order: dict, costs: dict, *, gst_bps: int = 0) -> int:
    """Return profit in paise after all costs and GST.

    Args:
        order: mapping with ``sale_price`` key.
        costs: mapping of cost keys.
        gst_bps: GST rate in basis points (1% = 100).
    """
    sale_price = order.get("sale_price", 0)
    total_costs = sum(costs.get(k, 0) for k in COST_KEYS)
    gst = (sale_price * gst_bps) // 10000
    return sale_price - total_costs - gst


def couriers(rates: list[dict], parcel: dict) -> list[dict]:
    """Return courier quotes sorted by price then days.

    Each result entry has the original rate data plus a ``parcel`` key
    pointing to a copy of the parcel dict; the input rates and parcel
    are never mutated.
    """
    result = []
    for rate in rates:
        entry = dict(rate)
        entry["parcel"] = dict(parcel)
        result.append(entry)
    result.sort(key=lambda q: (q["price"], q["days"]))
    return result
