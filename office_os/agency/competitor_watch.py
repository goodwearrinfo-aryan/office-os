"""Compare rival listing snapshots and summarize changes.

Snapshots are plain dicts with keys: brand, product, channel, price (paise),
discount, in_stock, rating. No network access is performed here.
"""

THRESHOLD = 5.0


def _key(item):
    """Return the identity tuple for a listing."""
    return (item.get("brand"), item.get("product"), item.get("channel"))


def _index(items):
    """Map identity key to listing for a snapshot."""
    return {_key(i): i for i in items}


def _pct_change(old_price, new_price):
    """Return percent change from old price to new price."""
    if not old_price:
        return 0.0
    return (new_price - old_price) / old_price * 100.0


def compare(old, new):
    """Compare two snapshots; return changes grouped by brand."""
    old_idx = _index(old)
    new_idx = _index(new)
    changes = {}

    def add(brand, change):
        changes.setdefault(brand, []).append(change)

    for key, old_item in old_idx.items():
        new_item = new_idx.get(key)
        brand = old_item.get("brand")
        if new_item is None:
            add(brand, {"type": "removed", "item": old_item})
            continue
        pct = _pct_change(old_item.get("price", 0), new_item.get("price", 0))
        if pct <= -THRESHOLD:
            add(brand, {"type": "price_drop", "item": new_item, "pct": pct})
        elif pct >= THRESHOLD:
            add(brand, {"type": "price_rise", "item": new_item, "pct": pct})
        if old_item.get("in_stock") and not new_item.get("in_stock"):
            add(brand, {"type": "stock_out", "item": new_item})

    for key, new_item in new_idx.items():
        if key not in old_idx:
            add(new_item.get("brand"), {"type": "new", "item": new_item})

    return changes


def line(changes):
    """Return a short summary line for a compare() result."""
    if not changes:
        return "No competitor changes."
    drops = rises = stock_outs = new_n = removed = 0
    for items in changes.values():
        for c in items:
            if c["type"] == "price_drop":
                drops += 1
            elif c["type"] == "price_rise":
                rises += 1
            elif c["type"] == "stock_out":
                stock_outs += 1
            elif c["type"] == "new":
                new_n += 1
            elif c["type"] == "removed":
                removed += 1
    return (
        "{d} price drop(s), {r} price rise(s), {s} stock-out(s), "
        "{n} new, {m} removed, {b} brand(s)".format(
            d=drops, r=rises, s=stock_outs, n=new_n, m=removed,
            b=len(changes))
    )
