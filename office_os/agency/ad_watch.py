"""Office, never crew."""

import csv


def _to_int(value):
    """Parse a cell value as int; blank or None becomes 0."""
    if value is None:
        return 0
    s = str(value).strip()
    if not s:
        return 0
    return int(s)


def read(csv_text: str) -> list:
    """Read Meta Ads CSV text; return list of ad dicts with spend and purchases."""
    ads = []
    for row in csv.DictReader(csv_text.splitlines()):
        ads.append({
            "ad_id": (row.get("ad_id") or "").strip(),
            "spend": _to_int(row.get("spend")),
            "purchases": _to_int(row.get("purchases")),
        })
    return ads


def _cost_per_purchase(ad: dict):
    """Return spend per purchase, or None when there are no purchases."""
    purchases = ad.get("purchases", 0)
    if purchases <= 0:
        return None
    return ad["spend"] / purchases


def flag(ads: list, min_spend: int, cpc_limit: int) -> list:
    """Flag ads spent over min_spend with no purchases or cost per purchase over the limit, worst first."""
    flagged = []
    for a in ads:
        if a["spend"] > min_spend:
            cpp = _cost_per_purchase(a)
            if cpp is None or cpp > cpc_limit:
                flagged.append(a)
    flagged.sort(key=lambda x: x["spend"], reverse=True)
    return flagged
