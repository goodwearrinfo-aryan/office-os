"""WhatsApp orders: a customer's "2 black leggings size M" becomes a priced order, then an invoice.

The model only says which catalogue items and how many; every price, GST rate and total
comes from the owner's catalogue, worked out here, so a model can't quote a wrong price.
An item that isn't in the catalogue, or is out of stock, stops the order and the chat
goes to a person. Each order waits as a check on the Approvals tab. Once the owner says
yes it is booked as a sales invoice in Office's books (and stock goes down), and only
then does the confirmation to the customer go out, itself after its own yes.

The catalogue is a CSV the owner keeps: sku, name, price (₹, before GST), gst (rate %),
hsn, stock (blank for no limit) and aliases (other names customers use, separated by |).
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import date
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import checks
from .accounting import AccountingError, parse_amount
from .store import Store, agency_root

MAX_QTY = 500  # one line; more than this goes to a person


@dataclass
class Item:
    sku: str
    name: str
    price: int  # paise, before GST
    gst: float
    hsn: str = ""
    stock: Optional[int] = None
    aliases: List[str] = field(default_factory=list)


def _words(text: str) -> List[str]:
    return re.sub(r"[^a-z0-9 ]", " ", str(text).lower()).split()


class Catalog:
    def __init__(self, items: List[Item], path: Optional[Path] = None):
        self.items = {i.sku: i for i in items}
        self.path = path  # where it's kept, so stock changes are saved

    def to_csv(self) -> str:
        out = io.StringIO()
        w = csv.writer(out)
        w.writerow(["sku", "name", "price", "gst", "hsn", "stock", "aliases"])
        for it in self.items.values():
            w.writerow([it.sku, it.name, f"{it.price / 100:.2f}", f"{it.gst:g}", it.hsn,
                        "" if it.stock is None else it.stock, "|".join(it.aliases)])
        return out.getvalue()

    def save(self) -> None:
        if self.path is not None:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(self.to_csv())
            tmp.replace(self.path)

    @classmethod
    def from_csv(cls, text: str) -> "Catalog":
        items = []
        for r in csv.DictReader(io.StringIO((text or "").lstrip("\ufeff"))):
            low = {k.strip().lower(): (v or "").strip() for k, v in r.items() if k}
            if not low.get("sku") or not low.get("name"):
                continue
            stock = low.get("stock", "")
            items.append(Item(low["sku"], low["name"], parse_amount(low.get("price", "0")),
                              float(low.get("gst") or 0), low.get("hsn", ""),
                              int(float(stock)) if stock else None,
                              [a.strip() for a in low.get("aliases", "").split("|") if a.strip()]))
        if not items:
            raise AccountingError("the catalogue has no items (it needs sku, name and price columns)")
        return cls(items)

    def find(self, said: str) -> Optional[Item]:
        """The one item a customer's words point to, or None if none or more than one fit well."""
        s = str(said or "").strip()
        if s in self.items:
            return self.items[s]
        want = set(_words(s))
        if not want:
            return None
        scored = []
        for it in self.items.values():
            best = 0.0
            for name in [it.name, it.sku] + it.aliases:
                have = set(_words(name))
                if not have:
                    continue
                overlap = len(want & have) / len(have)  # all of the item's words were said: 1.0
                ratio = SequenceMatcher(None, " ".join(sorted(want)), " ".join(sorted(have))).ratio()
                best = max(best, overlap if overlap >= 0.99 else max(overlap, ratio) * 0.9)
            scored.append((best, it))
        scored.sort(key=lambda t: -t[0])
        if not scored or scored[0][0] < 0.75:
            return None
        if len(scored) > 1 and scored[1][0] >= scored[0][0] - 0.05:
            return None  # two items fit equally well: a person should ask which
        return scored[0][1]


def price(catalog: Catalog, wanted: List[Dict[str, Any]], inter_state: bool = False) -> Dict[str, Any]:
    """Price the items a customer asked for from the catalogue. Returns lines and totals in paise,
    and `problems` for anything a person should sort out (unknown item, no stock, odd quantity)."""
    lines, problems = [], []
    for w in wanted or []:
        said = str(w.get("item") or w.get("name") or "").strip()
        try:
            raw = w.get("qty", 1)
            qty = int(float(1 if raw in (None, "") else raw))
        except (TypeError, ValueError):
            qty = 0
        it = catalog.find(said)
        if it is None:
            problems.append(f"no single catalogue item matches {said!r}")
            continue
        if not 1 <= qty <= MAX_QTY:
            problems.append(f"{it.name}: a quantity of {w.get('qty')!r} needs a person")
            continue
        if it.stock is not None and qty > it.stock:
            problems.append(f"{it.name}: {qty} asked, {it.stock} in stock")
            continue
        taxable = it.price * qty
        tax = round(taxable * it.gst / 100)
        lines.append({"sku": it.sku, "description": it.name, "qty": qty, "unit_price": it.price,
                      "amount": taxable, "rate": it.gst, "tax": tax, "hsn": it.hsn})
    if not wanted:
        problems.append("the order names no items")
    taxable = sum(l["amount"] for l in lines)
    tax = sum(l["tax"] for l in lines)
    return {"lines": lines, "taxable": taxable, "tax": tax, "total": taxable + tax,
            "inter_state": inter_state, "problems": problems}


def rupees(paise: int) -> str:
    return f"₹{paise / 100:,.2f}"


def summary_text(order: Dict[str, Any]) -> str:
    items = ", ".join(f"{l['qty']} × {l['description']}" for l in order["lines"])
    return f"{items}: {rupees(order['taxable'])} + GST {rupees(order['tax'])} = {rupees(order['total'])}"


def confirmation(order: Dict[str, Any], business: str) -> str:
    """The message the customer gets once the order is booked. Written here, from the priced order."""
    rows = "\n".join(f"- {l['qty']} × {l['description']}: {rupees(l['amount'] + l['tax'])}" for l in order["lines"])
    return (f"Thank you! Your order with {business} is confirmed:\n{rows}\n"
            f"Total {rupees(order['total'])}, GST included. We'll let you know when it ships.")


def ask_to_book(settings, to: str, name: str, order: Dict[str, Any], ref: str) -> Dict[str, Any]:
    who = name or to[-4:].rjust(len(to), "•")
    return checks.ask(settings, "whatsapp", "order.book",
                      {"to": to, "name": name, "order": order},
                      f"Book {who}'s order: {summary_text(order)}", risk="medium", ref=f"order:{ref}")


def _numbers(settings) -> Store:
    return Store(agency_root(settings), "order_numbers")


def next_number(settings, prefix: str = "WA") -> str:
    store = _numbers(settings)
    n = len(store.all()) + 1
    store.add({"n": n})
    return f"{prefix}/{date.today():%y%m}/{n:04d}"


def book(settings, args: Dict[str, Any], catalog: Optional[Catalog] = None, prefix: str = "WA",
         today: Optional[date] = None) -> Dict[str, Any]:
    """Book an approved order: a sales invoice in the ledger, and stock down in the catalogue file
    if one is kept by Office. Returns the invoice number and total."""
    from . import ledger as L
    order = args["order"]
    if order.get("problems"):
        raise AccountingError("this order has problems a person must sort out first")
    if catalog is not None:  # stock may have moved since the order was priced
        for l in order["lines"]:
            it = catalog.items.get(l["sku"])
            if it and it.stock is not None and l["qty"] > it.stock:
                raise AccountingError(f"{it.name}: only {it.stock} left now")
    today = today or date.today()
    number = next_number(settings, prefix)
    doc = L.Document("invoice", number, args.get("name") or args["to"], today, today, order["taxable"],
                     order["tax"], lines=[{"description": l["description"], "qty": l["qty"], "amount": l["amount"],
                                           "hsn": l["hsn"], "rate": l["rate"]} for l in order["lines"]],
                     extra={"source": "whatsapp", "phone": args["to"]})
    L.Ledger(settings).add_document(doc)
    if catalog is not None:
        for l in order["lines"]:
            it = catalog.items.get(l["sku"])
            if it and it.stock is not None:
                it.stock -= l["qty"]
        catalog.save()
    return {"invoice": number, "total": order["total"]}


# --- the catalogue Office keeps ---
def catalog_path(settings) -> Path:
    return Path(agency_root(settings)) / "catalog.csv"


def load_catalog(settings, env: Optional[Dict[str, str]] = None) -> Optional[Catalog]:
    """The owner's catalogue: OFFICE_CATALOG (a file path) if set, else the one uploaded on the
    dashboard, else None (then WhatsApp orders go to a person as before)."""
    import os
    e = os.environ if env is None else env
    path = Path(e["OFFICE_CATALOG"]) if e.get("OFFICE_CATALOG") else catalog_path(settings)
    if not path.exists():
        return None
    cat = Catalog.from_csv(path.read_text(encoding="utf-8", errors="replace"))
    cat.path = path
    return cat


def save_catalog(settings, text: str) -> Dict[str, Any]:
    """Check an uploaded catalogue and keep it. Returns what was found, so the owner can check it."""
    cat = Catalog.from_csv(text)
    problems = []
    for it in cat.items.values():
        if it.price <= 0:
            problems.append(f"{it.sku}: no price")
        if it.gst not in (0, 0.25, 3, 5, 12, 18, 28, 40):
            problems.append(f"{it.sku}: GST {it.gst:g}% isn't a GST rate")
        if it.hsn and len(re.sub(r"\D", "", it.hsn)) not in (4, 6, 8):
            problems.append(f"{it.sku}: HSN {it.hsn} should be 4, 6 or 8 digits")
    path = catalog_path(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    cat.path = path
    cat.save()
    return {"items": len(cat.items), "out_of_stock": [i.name for i in cat.items.values() if i.stock == 0],
            "problems": problems}


def read_order_text(text: str) -> List[Dict[str, Any]]:
    """A typed order, for trying the catalogue out: "2 black leggings M, 1 navy bra S"."""
    wanted = []
    for part in re.split(r",|\n|;|\band\b", text or ""):
        part = part.strip()
        if not part:
            continue
        m = re.match(r"^(\d+)\s*(?:x|×|pcs|pc|nos)?\s+(.+)$", part, re.I) or \
            re.match(r"^(.+?)\s*(?:x|×)\s*(\d+)$", part, re.I)
        if m and m.group(1).isdigit():
            wanted.append({"item": m.group(2).strip(), "qty": int(m.group(1))})
        elif m:
            wanted.append({"item": m.group(1).strip(), "qty": int(m.group(2))})
        else:
            wanted.append({"item": part, "qty": 1})
    return wanted


def try_order(settings, text: str) -> Dict[str, Any]:
    """Price a typed order against the kept catalogue. Nothing is booked or sent."""
    cat = load_catalog(settings)
    if cat is None:
        return {"error": "upload a catalogue first"}
    p = price(cat, read_order_text(text))
    return {"lines": [f"{l['qty']} × {l['description']}: {rupees(l['amount'])} + GST {l['rate']:g}%"
                      for l in p["lines"]],
            "total": rupees(p["total"]), "needs_a_person": p["problems"],
            "note": "Only a preview: nothing is booked or sent from here."}
