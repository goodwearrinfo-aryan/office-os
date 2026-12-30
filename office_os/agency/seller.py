"""Back office for small Indian sellers: a daily view of orders, late shipments, returns and low stock.

Reads the same CSV columns as omni.py when that file exists; otherwise reads the CSV itself.
No network, no sending, no changes to anything.
"""
from __future__ import annotations

import csv
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

try:  # use omni.py when it is present
    from .omni import read_orders as _omni_read_orders, stock_view as _omni_stock_view
except ImportError:  # otherwise read the same columns ourselves
    _omni_read_orders = None
    _omni_stock_view = None

CHANNELS = ("shopify", "myntra", "meesho")


def sample_seller() -> Dict[str, Any]:
    """An invented brand and invented SKUs; no real names, addresses, phones or prices."""
    return {"name": "Seller One",
            "channels": list(CHANNELS),
            "skus": ["SO-BLK-M", "SO-WHT-L", "SO-NAV-S"]}


def _parse_date(value: Any) -> Optional[date]:
    if isinstance(value, date):
        return value
    text = str(value or "").strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return date.fromisoformat(text) if fmt == "%Y-%m-%d" else __import__("datetime").datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def read_orders(path) -> List[Dict[str, Any]]:
    """Read orders from a CSV: order_id, channel, sku, qty, status, created_date, shipped_date."""
    if _omni_read_orders is not None:
        return _omni_read_orders(path)
    rows = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            low = {k.strip().lower(): (v or "").strip() for k, v in r.items() if k}
            if not low.get("order_id"):
                continue
            try:
                qty = int(float(low.get("qty") or 1))
            except ValueError:
                qty = 1
            rows.append({"order_id": low["order_id"], "channel": low.get("channel", "").lower(),
                         "sku": low.get("sku", ""), "qty": qty,
                         "status": low.get("status", "").lower(),
                         "created": _parse_date(low.get("created_date")),
                         "shipped": _parse_date(low.get("shipped_date"))})
    return rows


def stock_view(path) -> Dict[str, int]:
    """Read stock from a CSV: sku, stock."""
    if _omni_stock_view is not None:
        return _omni_stock_view(path)
    out = {}
    with open(path, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            low = {k.strip().lower(): (v or "").strip() for k, v in r.items() if k}
            if not low.get("sku"):
                continue
            try:
                out[low["sku"]] = int(float(low.get("stock") or 0))
            except ValueError:
                out[low["sku"]] = 0
    return out


def _new_orders_lines(seller, orders, today):
    counts = {c: 0 for c in seller.get("channels", CHANNELS)}
    for o in orders:
        if o.get("created") == today and o.get("status") != "returned":
            ch = o.get("channel", "")
            if ch in counts:
                counts[ch] += 1
    return [f"{ch}: {n} new order{'s' if n != 1 else ''}" for ch, n in counts.items()]


def _late_lines(orders, today):
    cutoff = today - timedelta(days=2)
    late = [o for o in orders
            if o.get("created") and o["created"] <= cutoff
            and o.get("status") not in ("shipped", "returned")]
    if not late:
        return ["late: 0 orders not shipped after 2 days"]
    ids = ", ".join(o["order_id"] for o in late)
    return [f"late: {len(late)} order{'s' if len(late) != 1 else ''} not shipped after 2 days ({ids})"]


def _return_lines(orders):
    ret = [o for o in orders if o.get("status") == "returned"]
    if not ret:
        return ["returns: 0"]
    ids = ", ".join(o["order_id"] for o in ret)
    return [f"returns: {len(ret)} ({ids})"]


def _low_stock_lines(seller, orders, stock, today):
    window_start = today - timedelta(days=7)
    lines = []
    for sku in seller.get("skus", []):
        sold = sum(o.get("qty", 0) for o in orders
                   if o.get("sku") == sku and o.get("created") and o["created"] >= window_start
                   and o.get("status") != "returned")
        daily = sold / 7.0
        have = stock.get(sku, 0)
        coverage = float("inf") if daily <= 0 else have / daily
        if coverage < 7:
            lines.append((coverage, sku, have, daily))
    lines.sort(key=lambda t: t[0])
    out = []
    for coverage, sku, have, daily in lines:
        days = "0" if coverage == float("inf") else f"{coverage:.1f}"
        out.append(f"low stock: {sku} covers {days} days (stock {have}, {daily:.1f}/day)")
    if not out:
        out.append("low stock: none")
    return out


def day_view(seller, orders, stock, today) -> List[str]:
    """Plain lines for the seller's day: new orders per channel, late orders, returns, low stock."""
    if isinstance(today, str):
        today = _parse_date(today)
    lines = _new_orders_lines(seller, orders, today)
    lines.extend(_late_lines(orders, today))
    lines.extend(_return_lines(orders))
    lines.extend(_low_stock_lines(seller, orders, stock, today))
    return lines
