"""Stock planner for Office OS."""

from __future__ import annotations


def reorder(stock: dict[str, int], sales: dict[str, int], lead_days: int) -> list[dict]:
    """Draft a reorder list for SKUs that run out within lead time plus a week.

    Returns a list of dicts with keys: sku, run_out_in, suggested_order.
    """
    result: list[dict] = []
    for sku in stock:
        s = stock[sku]
        sale = sales.get(sku, 0)
        if sale == 0:
            continue
        run_out_in = s // sale
        # Consider only SKUs that will run out within lead time plus a week
        if run_out_in > lead_days + 7:
            continue
        # If stock lasts longer than lead time, no order needed now
        if run_out_in > lead_days:
            days_to_cover = lead_days + 7 - run_out_in
            suggested_order = sale * days_to_cover + 1
        else:
            suggested_order = 0
        result.append(
            {
                "sku": sku,
                "run_out_in": run_out_in,
                "suggested_order": suggested_order,
            }
        )
    result.sort(key=lambda item: item["run_out_in"])
    return result


def festival(sales_last_year: int, festival_days: int, uplift: float) -> int:
    """Plan extra stock for Diwali-style peaks.

    Returns the extra paise to stock based on last year's sales, festival length,
    and the uplift factor.
    """
    base_extra = (sales_last_year * festival_days) // 365
    return int(base_extra * uplift)
