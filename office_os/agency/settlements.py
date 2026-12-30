"""Settlements: read payout CSVs, match payouts to orders, GST draft."""

from datetime import datetime


def read(channel, text):
    """Read payout export CSV text from Meesho or Myntra.

    Returns list of dicts with keys: order id, payout amount, fee, order date.
    Column names are tolerant of case and spaces.
    """
    lines = text.strip().splitlines()
    if not lines:
        return []
    header = [h.strip().lower() for h in lines[0].split(",")]
    col_map = {}
    for i, h in enumerate(header):
        if h:
            col_map[h] = i
    rows = []
    for line in lines[1:]:
        parts = line.split(",")
        row = {}
        for key, idx in col_map.items():
            if idx < len(parts):
                row[key] = parts[idx].strip()
            else:
                row[key] = ""
        rows.append(row)
    return rows


def _to_int(s):
    """Convert a string like '5000' or '5 000' to int paise."""
    s = s.replace(" ", "")
    try:
        return int(s)
    except ValueError:
        return 0


def _parse_date(s):
    """Parse YYYY-MM-DD string to datetime."""
    s = s.strip()
    return datetime.strptime(s, "%Y-%m-%d")


def match(payouts, orders, now=None):
    """Match payouts to orders.

    Returns dict with keys:
      short_paid  – orders where payout < order total
      unpaid      – orders not paid after 15 days
      overcharged – orders where fee > 6.5% of order total
    """
    if now is None:
        now = datetime.now()
    order_by_id = {}
    for o in orders:
        oid = o.get("order id", "")
        order_by_id[oid] = o

    short_paid = []
    unpaid = []
    overcharged = []

    paid_ids = set()

    for p in payouts:
        oid = p.get("order id", "").strip()
        paid_ids.add(oid)

        try:
            payout_amount = _to_int(p.get("payout amount", "0"))
            fee = _to_int(p.get("fee", "0"))
        except Exception:
            continue

        order = order_by_id.get(oid)
        if order is None:
            continue

        try:
            order_total = _to_int(order.get("order total", "0"))
        except Exception:
            order_total = 0

        if payout_amount < order_total:
            shortfall = order_total - payout_amount
            short_paid.append({
                "order id": oid,
                "shortfall": shortfall,
            })

        order_date_str = order.get("order date", "")
        if order_date_str:
            try:
                od = _parse_date(order_date_str)
                delta = (now - od).days
                if delta > 15:
                    unpaid.append({
                        "order id": oid,
                        "order date": order_date_str,
                    })
            except Exception:
                pass

        if order_total > 0:
            max_fee = order_total * 65 // 1000
            if fee > max_fee:
                overcharged.append({
                    "order id": oid,
                    "fee": fee,
                })

    for o in orders:
        oid = o.get("order id", "").strip()
        if oid not in paid_ids:
            order_date_str = o.get("order date", "")
            if order_date_str:
                try:
                    od = _parse_date(order_date_str)
                    delta = (now - od).days
                    if delta > 15:
                        unpaid.append({
                            "order id": oid,
                            "order date": order_date_str,
                        })
                except Exception:
                    pass

    result = {}
    if short_paid:
        result["short_paid"] = short_paid
    if unpaid:
        result["unpaid"] = unpaid
    if overcharged:
        result["overcharged"] = overcharged
    return result


def gst_draft(payouts):
    """Total taxable value and TCS per month from payout rows.

    Returns dict: {"YYYY-MM": [taxable_value_paise, tcs_paise], ...}
    """
    monthly = {}
    for p in payouts:
        try:
            date_str = p.get("order date", "")
            taxable = _to_int(p.get("taxable value", "0"))
            tcs = _to_int(p.get("tcs", "0"))
        except Exception:
            continue
        if not date_str:
            continue
        try:
            dt = _parse_date(date_str)
            key = dt.strftime("%Y-%m")
        except Exception:
            continue
        if key not in monthly:
            monthly[key] = [0, 0]
        monthly[key][0] += taxable
        monthly[key][1] += tcs
    return monthly
