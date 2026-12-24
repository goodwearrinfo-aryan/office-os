"""E-commerce and D2C: automations 22 to 30 from Office's list of 100.

Built for an Indian brand selling on its own Shopify store and on Myntra and
Meesho. Everything works from data the store already gives (order and cart
webhooks, inventory and listing exports, a courier rate card), so no
marketplace login is needed to try it.

  cod         confirm cash-on-delivery orders by message; a "no" asks to cancel (22)
  carts       abandoned-cart reminders at 1 hour and 24 hours, only to people
              who agreed to marketing, and never after they ordered (23)
  listings    one master catalogue against each marketplace's export: wrong
              price, wrong stock, missing or extra listings (24)
  stock       days of cover from recent sales, low-stock alerts, reorder amounts (25)
  prices      competitor prices you record, flagged where they undercut you (26)
  copy        product titles, bullets and descriptions by the hard NIM model,
              checked against each marketplace's length limits and banned claims (27)
  shipping    the cheapest courier that serves the pincode, with volumetric
              weight and COD fees; booking waits for a yes (28)
  rto         return-to-origin risk for COD orders, from plain signals (29)
  reorders    reminders when a customer is due to run out, and "bought together"
              suggestions from your own orders (30)

Every message, cancellation, listing change and booking is a human check.
"""
from __future__ import annotations

import csv
import io
import json
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple

from . import checks
from .brain import BrainError
from .sales import email_norm, mask, phone_e164, rupees

SOURCE = "d2c"
IST = timezone(timedelta(hours=5, minutes=30))
YES = {"1", "yes", "y", "haan", "ha", "han", "confirm", "confirmed", "ok", "okay", "ji"}
NO = {"2", "no", "n", "nahi", "nahin", "cancel", "na"}


class D2CError(ValueError):
    pass


def _paise(x: Any) -> int:
    return int(round(float(str(x).replace(",", "").replace("₹", "").strip() or 0) * 100))


def _ts(x: Any) -> float:
    if isinstance(x, (int, float)):
        return float(x)
    try:
        return datetime.fromisoformat(str(x).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def _first(name: str) -> str:
    return (name or "there").split()[0]


# --- 22. COD confirmation ---
def is_cod(order: Dict[str, Any]) -> bool:
    gw = " ".join(order.get("payment_gateway_names") or [order.get("gateway", "")]).lower()
    return "cod" in gw or "cash on delivery" in gw or order.get("financial_status") == "pending" and "manual" in gw


def ask_cod_confirm(settings, order: Dict[str, Any], brand: str) -> Optional[Dict[str, Any]]:
    if not is_cod(order):
        return None
    phone = phone_e164((order.get("shipping_address") or {}).get("phone") or order.get("phone"))
    if not phone:
        return None
    name = _first((order.get("shipping_address") or {}).get("first_name") or order.get("customer_name", ""))
    total = rupees(_paise(order.get("total_price", 0)))
    text = (f"Hi {name}, thanks for your {brand} order {order.get('name', '')} of {total}, cash on delivery. "
            "Reply 1 to confirm or 2 to cancel.")
    return checks.ask(settings, SOURCE, "send_message", {"channel": "whatsapp", "to": phone, "text": text,
                                                         "kind": "cod_confirm", "order": order.get("id")},
                      f"Ask {mask(phone)} to confirm COD order {order.get('name', '')} ({total})", risk="low",
                      ref=f"d2c:cod:{order.get('id')}")


def cod_answer(settings, order: Dict[str, Any], reply: str) -> Dict[str, Any]:
    word = re.sub(r"[^a-z0-9 ]", "", (reply or "").lower()).strip()
    first = word.split()[0] if word else ""
    if first in YES or word in YES:
        return {"order": order.get("id"), "answer": "confirmed"}
    if first in NO or word in NO:
        c = checks.ask(settings, SOURCE, "cancel_order", {"order": order.get("id"), "reason": "customer said no to COD"},
                       f"Cancel order {order.get('name', '')}: the customer replied no to the COD check",
                       risk="medium", ref=f"d2c:cancel:{order.get('id')}")
        return {"order": order.get("id"), "answer": "declined", "check": c["id"]}
    return {"order": order.get("id"), "answer": "unclear", "note": "a person should read this reply"}


# --- 23. abandoned carts ---
CART_STEPS = ((1, "Hi {name}, you left {items} in your cart at {brand}. It's saved for you: {url}"),
              (24, "Hi {name}, still thinking about {items}? Your cart is here when you're ready: {url}"))


def due_carts(settings, checkouts: Iterable[Dict[str, Any]], orders: Iterable[Dict[str, Any]], brand: str,
              now: Optional[float] = None) -> List[Dict[str, Any]]:
    now = time.time() if now is None else now
    bought = set()
    for o in orders:
        for v in (o.get("email"), (o.get("customer") or {}).get("email"), o.get("phone")):
            if v:
                bought.add(email_norm(v) or phone_e164(v))
    asked = []
    for c in checkouts:
        if c.get("completed_at"):
            continue
        cust = c.get("customer") or {}
        if not (c.get("buyer_accepts_marketing") or cust.get("accepts_marketing")):
            continue  # no consent, no reminder
        email, phone = email_norm(c.get("email") or cust.get("email")), phone_e164(c.get("phone") or cust.get("phone"))
        if (email and email in bought) or (phone and phone in bought):
            continue
        age = (now - _ts(c.get("updated_at") or c.get("created_at"))) / 3600
        items = ", ".join(str(li.get("title")) for li in (c.get("line_items") or [])[:2]) or "your items"
        for i, (hours, tmpl) in enumerate(CART_STEPS):
            nxt = CART_STEPS[i + 1][0] if i + 1 < len(CART_STEPS) else 72
            if hours <= age < nxt:
                text = tmpl.format(name=_first(cust.get("first_name", "")), items=items, brand=brand,
                                   url=c.get("abandoned_checkout_url", ""))
                to, channel = (phone, "whatsapp") if phone else (email, "email")
                if not to:
                    break
                asked.append(checks.ask(settings, SOURCE, "send_message",
                                        {"channel": channel, "to": to, "text": text, "kind": "cart", "cart": c.get("id")},
                                        f"Cart reminder {i + 1} to {mask(to) if channel == 'whatsapp' else to}: {items}",
                                        risk="low", ref=f"d2c:cart:{c.get('id')}:{i}"))
                break
    return asked


# --- 24. listing sync ---
def read_rows(text: str) -> List[Dict[str, str]]:
    return [{(k or "").strip().lower(): (v or "").strip() for k, v in r.items()} for r in csv.DictReader(io.StringIO(text))]


def _row(r: Dict[str, str]) -> Dict[str, Any]:
    sku = r.get("sku") or r.get("seller sku") or r.get("variant sku") or r.get("style code") or ""
    price = r.get("price") or r.get("selling price") or r.get("mrp") or "0"
    stock = r.get("stock") or r.get("inventory") or r.get("quantity") or r.get("inventory quantity") or "0"
    return {"sku": sku.upper(), "title": r.get("title") or r.get("product name") or "",
            "price": _paise(price), "stock": int(float(stock or 0))}


def compare_listings(master_rows: List[Dict[str, str]], market_rows: List[Dict[str, str]], market: str,
                     price_tolerance: int = 100) -> Dict[str, Any]:
    master = {r["sku"]: r for r in map(_row, master_rows) if r["sku"]}
    theirs = {r["sku"]: r for r in map(_row, market_rows) if r["sku"]}
    out: Dict[str, Any] = {"market": market, "price": [], "stock": [], "missing": [], "extra": []}
    for sku, m in master.items():
        t = theirs.get(sku)
        if t is None:
            if m["stock"] > 0:
                out["missing"].append({"sku": sku, "title": m["title"]})
            continue
        if abs(t["price"] - m["price"]) > price_tolerance:
            out["price"].append({"sku": sku, "ours": m["price"], "theirs": t["price"]})
        if (t["stock"] > 0) != (m["stock"] > 0) or abs(t["stock"] - m["stock"]) > max(2, m["stock"] // 5):
            out["stock"].append({"sku": sku, "ours": m["stock"], "theirs": t["stock"],
                                 "oversell_risk": t["stock"] > m["stock"]})
    out["extra"] = [{"sku": s, "title": t["title"]} for s, t in theirs.items() if s not in master]
    out["problems"] = sum(len(out[k]) for k in ("price", "stock", "missing", "extra"))
    return out


def ask_listing_fixes(settings, diff: Dict[str, Any]) -> List[Dict[str, Any]]:
    asked = []
    for s in diff["stock"]:
        asked.append(checks.ask(settings, SOURCE, "update_listing",
                                {"market": diff["market"], "sku": s["sku"], "stock": s["ours"]},
                                f"Set {s['sku']} stock on {diff['market']} to {s['ours']} (shows {s['theirs']})"
                                + (": it could oversell" if s["oversell_risk"] else ""),
                                risk="medium", ref=f"d2c:stock:{diff['market']}:{s['sku']}:{s['ours']}"))
    for p in diff["price"]:
        asked.append(checks.ask(settings, SOURCE, "update_listing",
                                {"market": diff["market"], "sku": p["sku"], "price": p["ours"]},
                                f"Set {p['sku']} price on {diff['market']} to {rupees(p['ours'])} (shows {rupees(p['theirs'])})",
                                risk="medium", ref=f"d2c:price:{diff['market']}:{p['sku']}:{p['ours']}"))
    return asked


# --- 25. low stock ---
def stock_cover(inventory: List[Dict[str, str]], sales: List[Dict[str, str]], days: int = 30,
                alert_days: int = 14, lead_days: int = 10, target_days: int = 45) -> List[Dict[str, Any]]:
    sold: Dict[str, int] = {}
    for r in sales:
        sku = (r.get("sku") or "").upper()
        sold[sku] = sold.get(sku, 0) + int(float(r.get("qty") or r.get("quantity") or 0))
    out = []
    for r in map(_row, inventory):
        per_day = sold.get(r["sku"], 0) / days
        cover = (r["stock"] / per_day) if per_day else None
        if cover is not None and cover <= alert_days:
            need = max(0, int(round(per_day * (target_days + lead_days))) - r["stock"])
            out.append({"sku": r["sku"], "title": r["title"], "stock": r["stock"], "per_day": round(per_day, 2),
                        "days_left": round(cover, 1), "reorder": need,
                        "urgent": cover <= lead_days})
    return sorted(out, key=lambda x: x["days_left"])


# --- 26. competitor prices ---
def price_watch(ours: List[Dict[str, str]], seen: List[Dict[str, str]], gap_percent: float = 5.0) -> List[Dict[str, Any]]:
    """`seen` holds prices you (or a browser run) recorded: sku, competitor, price, url."""
    mine = {r["sku"]: r for r in map(_row, ours) if r["sku"]}
    out = []
    for s in seen:
        sku = (s.get("sku") or "").upper()
        if sku not in mine:
            continue
        theirs, our = _paise(s.get("price", 0)), mine[sku]["price"]
        if our and theirs < our * (1 - gap_percent / 100):
            out.append({"sku": sku, "competitor": s.get("competitor", ""), "ours": our, "theirs": theirs,
                        "cheaper_by_percent": round(100 * (our - theirs) / our, 1)})
    return sorted(out, key=lambda x: -x["cheaper_by_percent"])


# --- 27. product copy ---
LIMITS = {"shopify": {"title": 70, "bullets": 6, "bullet": 120, "description": 2000},
          "myntra": {"title": 60, "bullets": 5, "bullet": 100, "description": 1500},
          "meesho": {"title": 100, "bullets": 5, "bullet": 150, "description": 1000}}
BANNED = ("cure", "cures", "guaranteed", "100% safe", "best in india", "no.1", "number one", "fda approved",
          "clinically proven", "weight loss", "fat burn", "miracle")


def copy_problems(copy: Dict[str, Any], market: str) -> List[str]:
    lim = LIMITS[market]
    bad = []
    if not copy.get("title") or len(copy["title"]) > lim["title"]:
        bad.append(f"title must be 1 to {lim['title']} characters")
    bullets = copy.get("bullets") or []
    if len(bullets) > lim["bullets"]:
        bad.append(f"at most {lim['bullets']} bullets")
    if any(len(b) > lim["bullet"] for b in bullets):
        bad.append(f"each bullet at most {lim['bullet']} characters")
    if len(copy.get("description") or "") > lim["description"]:
        bad.append(f"description at most {lim['description']} characters")
    text = " ".join([copy.get("title", ""), *bullets, copy.get("description", "")]).lower()
    hits = [w for w in BANNED if re.search(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", text)]
    if hits:
        bad.append("claims the marketplace may reject: " + ", ".join(hits))
    return bad


def write_copy(brain, product: Dict[str, Any], market: str = "shopify", tries: int = 2) -> Dict[str, Any]:
    if market not in LIMITS:
        raise D2CError(f"market must be one of {', '.join(LIMITS)}")
    lim = LIMITS[market]
    msgs = [{"role": "system", "content":
             f"Write {market} product copy for an Indian brand. Only use facts given. Reply only with JSON "
             f"{{\"title\": <= {lim['title']} chars, \"bullets\": up to {lim['bullets']} items <= {lim['bullet']} chars, "
             f"\"description\": <= {lim['description']} chars}}. No health claims, no superlatives like 'best'."},
            {"role": "user", "content": json.dumps(product)}]
    last: Dict[str, Any] = {}
    for _ in range(tries):
        out = brain.chat_json(msgs, tier="hard", purpose=f"copy: {product.get('sku', '')}", max_tokens=700)
        last = {"title": str(out.get("title", "")).strip(), "bullets": [str(b).strip() for b in out.get("bullets") or []],
                "description": str(out.get("description", "")).strip()}
        bad = copy_problems(last, market)
        if not bad:
            return dict(last, market=market, ok=True, problems=[])
        msgs = msgs + [{"role": "assistant", "content": json.dumps(last)},
                       {"role": "user", "content": "Fix these and answer again: " + "; ".join(bad)}]
    return dict(last, market=market, ok=False, problems=copy_problems(last, market))


# --- 28. shipping ---
def volumetric_kg(l_cm: float, w_cm: float, h_cm: float, divisor: int = 5000) -> float:
    return round(l_cm * w_cm * h_cm / divisor, 2)


def pick_courier(rate_card: List[Dict[str, Any]], pincode: str, weight_kg: float, dims_cm: Tuple[float, float, float],
                 cod: bool, order_value: int) -> Dict[str, Any]:
    """rate_card rows: courier, base (paise for first 0.5 kg), per_half_kg, cod_fee, cod_percent, pincodes (set or '*')."""
    if not re.fullmatch(r"[1-9]\d{5}", str(pincode)):
        raise D2CError("pincode must be 6 digits")
    billed = max(weight_kg, volumetric_kg(*dims_cm))
    halves = max(1, -(-int(round(billed * 1000)) // 500))
    options = []
    for r in rate_card:
        pins = r.get("pincodes", "*")
        if pins != "*" and str(pincode) not in pins:
            continue
        if cod and not r.get("cod", True):
            continue
        cost = int(r["base"]) + int(r["per_half_kg"]) * (halves - 1)
        if cod:
            cost += max(int(r.get("cod_fee", 0)), int(round(order_value * float(r.get("cod_percent", 0)) / 100)))
        options.append({"courier": r["courier"], "cost": cost, "days": r.get("days")})
    if not options:
        raise D2CError(f"no courier on the rate card serves {pincode}" + (" for COD" if cod else ""))
    options.sort(key=lambda o: (o["cost"], o.get("days") or 99))
    return {"billed_kg": billed, "best": options[0], "others": options[1:]}


def ask_booking(settings, order: Dict[str, Any], choice: Dict[str, Any]) -> Dict[str, Any]:
    b = choice["best"]
    return checks.ask(settings, SOURCE, "book_shipment", {"order": order.get("id"), "courier": b["courier"],
                                                          "billed_kg": choice["billed_kg"], "cost": b["cost"]},
                      f"Book {b['courier']} for order {order.get('name', '')}: {choice['billed_kg']} kg, {rupees(b['cost'])}",
                      risk="medium", ref=f"d2c:ship:{order.get('id')}")


# --- 29. RTO risk ---
def rto_risk(order: Dict[str, Any], history: Optional[Dict[str, Any]] = None,
             risky_pincodes: Iterable[str] = ()) -> Dict[str, Any]:
    history = history or {}
    addr = order.get("shipping_address") or {}
    pts, why = 0, []

    def add(n: int, reason: str) -> None:
        nonlocal pts
        pts += n
        why.append(reason)

    if is_cod(order):
        add(2, "cash on delivery")
    if not phone_e164(addr.get("phone") or order.get("phone")):
        add(3, "no valid phone")
    line = " ".join(str(addr.get(k) or "") for k in ("address1", "address2"))
    if len(line.strip()) < 15 or not re.search(r"\d", line):
        add(2, "short address with no house number")
    if str(addr.get("zip", "")) in set(risky_pincodes):
        add(2, "pincode with many past returns")
    if history.get("orders", 0) == 0:
        add(1, "first order")
    if history.get("rto", 0):
        add(3 * min(2, history["rto"]), f"{history['rto']} earlier order(s) came back")
    if history.get("orders_today", 0) >= 3:
        add(2, "several orders from this number today")
    if _paise(order.get("total_price", 0)) >= 300000:
        add(1, "order of ₹3,000 or more")
    hour = datetime.fromtimestamp(_ts(order.get("created_at")) or time.time(), IST).hour
    if 0 <= hour < 5:
        add(1, "placed between midnight and 5 AM")
    level = "high" if pts >= 7 else ("medium" if pts >= 4 else "low")
    advice = {"high": "confirm by call or ask for prepaid before shipping",
              "medium": "send the COD confirmation and wait for a yes",
              "low": "ship as usual"}[level]
    return {"order": order.get("id"), "points": pts, "level": level, "why": why, "advice": advice}


# --- 30. reorders and upsells ---
def reorder_due(orders: List[Dict[str, Any]], intervals: Dict[str, int], now: Optional[float] = None,
                window_days: int = 3) -> List[Dict[str, Any]]:
    """intervals: sku -> days a pack lasts. Due when the last purchase is that old, give or take the window."""
    now = time.time() if now is None else now
    last: Dict[Tuple[str, str], float] = {}
    for o in orders:
        who = phone_e164(o.get("phone")) or email_norm(o.get("email"))
        for li in o.get("line_items") or []:
            sku = str(li.get("sku", "")).upper()
            if who and sku in intervals:
                last[(who, sku)] = max(last.get((who, sku), 0.0), _ts(o.get("created_at")))
    out = []
    for (who, sku), at in last.items():
        age = (now - at) / 86400
        if abs(age - intervals[sku]) <= window_days:
            out.append({"customer": who, "sku": sku, "days_since": int(age)})
    return sorted(out, key=lambda x: (x["sku"], x["customer"]))


def bought_together(orders: List[Dict[str, Any]], min_count: int = 2) -> Dict[str, List[Tuple[str, int]]]:
    pairs: Dict[Tuple[str, str], int] = {}
    for o in orders:
        skus = sorted({str(li.get("sku", "")).upper() for li in o.get("line_items") or [] if li.get("sku")})
        for i, a in enumerate(skus):
            for b in skus[i + 1:]:
                pairs[(a, b)] = pairs.get((a, b), 0) + 1
    out: Dict[str, List[Tuple[str, int]]] = {}
    for (a, b), n in pairs.items():
        if n >= min_count:
            out.setdefault(a, []).append((b, n))
            out.setdefault(b, []).append((a, n))
    return {k: sorted(v, key=lambda x: (-x[1], x[0]))[:3] for k, v in out.items()}


def ask_reorder_reminders(settings, due: List[Dict[str, Any]], titles: Dict[str, str], brand: str,
                          opted_in: Iterable[str]) -> List[Dict[str, Any]]:
    ok = set(opted_in)
    asked = []
    for d in due:
        if d["customer"] not in ok:
            continue
        title = titles.get(d["sku"], d["sku"])
        text = f"Hi, it's been about {d['days_since']} days since your {title} from {brand}. Want us to send another?"
        channel = "whatsapp" if d["customer"].startswith("+") else "email"
        asked.append(checks.ask(settings, SOURCE, "send_message",
                                {"channel": channel, "to": d["customer"], "text": text, "kind": "reorder", "sku": d["sku"]},
                                f"Reorder reminder for {title} to {mask(d['customer']) if channel == 'whatsapp' else d['customer']}",
                                risk="low", ref=f"d2c:reorder:{d['customer']}:{d['sku']}:{d['days_since'] // 7}"))
    return asked
