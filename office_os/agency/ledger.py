"""Office's own small ledger: the shapes every accounting piece shares.

Everything is kept in paise (integers), so sums are exact. A `Voucher` is one
double-entry journal: its legs must add to zero (debits positive, credits
negative). Invoices (money owed to us), bills (money we owe) and expense
claims are `Document`s; each can become a voucher once a person says yes.

The ledger lives in <state>/agency/ledger.json. Nothing is posted to it, or
pushed to an outside app, without an approved human check (see `post`), and a
locked month refuses new vouchers dated inside it.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any, Dict, Iterable, List, Optional

from . import checks
from .accounting import AccountingError, parse_amount, parse_date
from .store import Store, agency_root

# Account kinds decide where an account lands in the reports.
ASSET, LIABILITY, EQUITY, INCOME, EXPENSE = "asset", "liability", "equity", "income", "expense"
KINDS = (ASSET, LIABILITY, EQUITY, INCOME, EXPENSE)

# A small Indian SME chart of accounts. Owners can add their own with `add_account`.
DEFAULT_ACCOUNTS: Dict[str, str] = {
    "Bank": ASSET, "Cash": ASSET, "Accounts receivable": ASSET, "GST input": ASSET,
    "GST input on bank charges": ASSET, "TDS receivable": ASSET, "Inventory": ASSET,
    "Fixed assets": ASSET,
    "Accounts payable": LIABILITY, "GST output": LIABILITY, "TDS payable": LIABILITY,
    "Employee reimbursements": LIABILITY, "Accrued expenses": LIABILITY,
    "Capital": EQUITY, "Retained earnings": EQUITY,
    "Sales": INCOME, "Interest received": INCOME, "Other income": INCOME,
    "Purchases": EXPENSE, "Bank charges": EXPENSE, "Interest paid": EXPENSE, "Rent": EXPENSE,
    "Salaries": EXPENSE, "Travel": EXPENSE, "Meals": EXPENSE, "Software": EXPENSE,
    "Marketing": EXPENSE, "Shipping": EXPENSE, "Office supplies": EXPENSE,
    "Depreciation": EXPENSE, "Other expenses": EXPENSE,
}


@dataclass
class Leg:
    account: str
    amount: int  # paise; debit positive, credit negative


@dataclass
class Voucher:
    when: date
    narration: str
    legs: List[Leg]
    kind: str = "journal"     # journal, sales, purchase, receipt, payment, expense
    ref: str = ""             # invoice or bill number, UTR
    party: str = ""

    def problems(self) -> List[str]:
        out = []
        if len(self.legs) < 2:
            out.append("a voucher needs at least two legs")
        if sum(l.amount for l in self.legs) != 0:
            out.append(f"debits and credits differ by ₹{sum(l.amount for l in self.legs) / 100:,.2f}")
        if any(l.amount == 0 for l in self.legs):
            out.append("a leg can't be zero")
        return out

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["when"] = self.when.isoformat()
        return d

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "Voucher":
        return cls(parse_date(d["when"]), d.get("narration", ""),
                   [Leg(l["account"], int(l["amount"])) for l in d["legs"]],
                   d.get("kind", "journal"), d.get("ref", ""), d.get("party", ""))


@dataclass
class Document:
    """An invoice we raised (`kind="invoice"`), a bill we got (`"bill"`) or an expense claim (`"expense"`)."""
    kind: str
    number: str
    party: str
    issued: date
    due: date
    taxable: int
    tax: int = 0
    total: int = 0
    paid: int = 0
    gstin: str = ""
    category: str = ""
    lines: List[Dict[str, Any]] = field(default_factory=list)
    extra: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.kind not in ("invoice", "bill", "expense"):
            raise AccountingError("a document is an invoice, a bill or an expense")
        if not self.total:
            self.total = self.taxable + self.tax

    @property
    def open_amount(self) -> int:
        return self.total - self.paid

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["issued"], d["due"] = self.issued.isoformat(), self.due.isoformat()
        return d

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "Document":
        def amt(k):
            v = d.get(k, 0)
            return v if isinstance(v, int) else parse_amount(v)
        return cls(d["kind"], str(d.get("number", "")), str(d.get("party", "")),
                   parse_date(d["issued"]), parse_date(d.get("due") or d["issued"]),
                   amt("taxable"), amt("tax"), amt("total"), amt("paid"), str(d.get("gstin", "")),
                   str(d.get("category", "")), list(d.get("lines") or []), dict(d.get("extra") or {}))

    def voucher(self) -> Voucher:
        """The double entry this document books, before any payment."""
        if self.kind == "invoice":
            legs = [Leg("Accounts receivable", self.total), Leg("Sales", -self.taxable)]
            if self.tax:
                legs.append(Leg("GST output", -self.tax))
            return Voucher(self.issued, f"Invoice {self.number} to {self.party}", legs, "sales",
                           self.number, self.party)
        account = self.category or ("Purchases" if self.kind == "bill" else "Other expenses")
        payable = "Accounts payable" if self.kind == "bill" else "Employee reimbursements"
        legs = [Leg(account, self.taxable), Leg(payable, -self.total)]
        if self.tax:
            legs.append(Leg("GST input", self.tax))
        return Voucher(self.issued, f"{self.kind.title()} {self.number} from {self.party}", legs,
                       "purchase" if self.kind == "bill" else "expense", self.number, self.party)


class Ledger:
    """Posted vouchers, documents, extra accounts and locked months, in one store."""

    def __init__(self, settings):
        self.settings = settings
        self.vouchers = Store(agency_root(settings), "ledger_vouchers")
        self.docs = Store(agency_root(settings), "ledger_documents")
        self.meta = Store(agency_root(settings), "ledger_meta")

    # accounts
    def accounts(self) -> Dict[str, str]:
        out = dict(DEFAULT_ACCOUNTS)
        for m in self.meta.find(type="account"):
            out[m["name"]] = m["kind"]
        return out

    def add_account(self, name: str, kind: str) -> None:
        if kind not in KINDS:
            raise AccountingError(f"kind must be one of {', '.join(KINDS)}")
        if name not in self.accounts():
            self.meta.add({"type": "account", "name": name, "kind": kind})

    # locked months
    def locked(self) -> List[str]:
        """Months closed here or by books.py's period lock: one lock, whichever closed it."""
        months = {m["month"] for m in self.meta.find(type="lock")}
        months |= {p["period"][:7] for p in Store(agency_root(self.settings), "closed_periods").all()
                   if p.get("closed") and p.get("period")}
        return sorted(months)

    def is_locked(self, when: date) -> bool:
        return when.strftime("%Y-%m") in self.locked()

    def lock_month(self, month: str) -> None:
        if month not in [m["month"] for m in self.meta.find(type="lock")]:
            self.meta.add({"type": "lock", "month": month})

    # vouchers
    def _check(self, v: Voucher) -> None:
        probs = v.problems()
        unknown = sorted({l.account for l in v.legs} - set(self.accounts()))
        if unknown:
            probs.append(f"unknown account(s): {', '.join(unknown)}")
        if self.is_locked(v.when):
            probs.append(f"{v.when:%B %Y} is closed and locked")
        if probs:
            raise AccountingError("; ".join(probs))

    def record(self, v: Voucher, check_id: Any) -> Dict[str, Any]:
        """Write a voucher. Only `post` calls this, with the approved check that allows it."""
        self._check(v)
        return self.vouchers.add(dict(v.to_dict(), check=check_id))

    def all_vouchers(self, upto: Optional[date] = None, since: Optional[date] = None) -> List[Voucher]:
        out = []
        for d in self.vouchers.all():
            v = Voucher.from_dict(d)
            if (upto is None or v.when <= upto) and (since is None or v.when >= since):
                out.append(v)
        return sorted(out, key=lambda v: v.when)

    # documents
    def add_document(self, doc: Document) -> Dict[str, Any]:
        for d in self.docs.find(kind=doc.kind, number=doc.number, party=doc.party):
            return d  # same document twice: keep the first
        return self.docs.add(doc.to_dict())

    def documents(self, kind: Optional[str] = None) -> List[Document]:
        return [Document.from_dict(d) for d in self.docs.all() if kind is None or d["kind"] == kind]

    def apply_payment(self, kind: str, number: str, amount: int, on: Optional[date] = None) -> Document:
        """Mark a document paid by `amount`. With `on`, the day is kept too, so the cash forecast
        can learn how late each customer usually pays."""
        for d in self.docs.find(kind=kind, number=number):
            def change(x):
                x["paid"] = int(x.get("paid", 0)) + amount
                if on is not None:
                    extra = dict(x.get("extra") or {})
                    extra["payments"] = list(extra.get("payments") or []) + [{"on": on.isoformat(), "amount": amount}]
                    x["extra"] = extra
                return x
            return Document.from_dict(self.docs.update(d["id"], change))
        raise AccountingError(f"no {kind} numbered {number}")


def ask(settings, voucher: Voucher, source: str = "accounting", risk: str = "medium") -> Dict[str, Any]:
    """Put a voucher on the Approvals tab. Problems are caught now, not after the yes."""
    Ledger(settings)._check(voucher)
    total = sum(l.amount for l in voucher.legs if l.amount > 0)
    ref = f"voucher:{voucher.when}:{voucher.kind}:{voucher.ref or voucher.narration[:40]}:{total}"
    return checks.ask(settings, source, "ledger.post", voucher.to_dict(),
                      f"Book {voucher.kind} ₹{total / 100:,.2f} on {voucher.when}: {voucher.narration[:70]}",
                      risk=risk, ref=ref)


def post(settings, check_id: Any) -> Dict[str, Any]:
    """Carry out one approved `ledger.post` check, once."""
    c = checks.claim(settings, check_id)
    if c["action"] != "ledger.post":
        checks.finish(settings, check_id, False, "not a ledger check")
        raise AccountingError(f"check #{check_id} isn't a ledger posting")
    try:
        row = Ledger(settings).record(Voucher.from_dict(c["args"]), c["id"])
    except AccountingError as exc:
        checks.finish(settings, check_id, False, str(exc))
        raise
    _settle(settings, Voucher.from_dict(c["args"]))
    checks.finish(settings, check_id, True, {"voucher": row["id"]})
    return row


def _settle(settings, v: Voucher) -> None:
    """A posted receipt or bill payment marks its invoice or bill paid by that much."""
    side = {"receipt": ("invoice", "Accounts receivable", -1), "payment": ("bill", "Accounts payable", 1)}.get(v.kind)
    if not side or not v.ref:
        return
    kind, account, sign = side
    amount = sum(l.amount * sign for l in v.legs if l.account == account)
    led = Ledger(settings)
    if amount > 0 and any(d.number == v.ref and (not v.party or d.party == v.party) for d in led.documents(kind)):
        led.apply_payment(kind, v.ref, amount, on=v.when)


def balances(vouchers: Iterable[Voucher]) -> Dict[str, int]:
    out: Dict[str, int] = {}
    for v in vouchers:
        for l in v.legs:
            out[l.account] = out.get(l.account, 0) + l.amount
    return out


def rupees(paise: int) -> float:
    return round(paise / 100, 2)
