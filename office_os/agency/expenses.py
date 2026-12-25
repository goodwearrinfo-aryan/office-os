"""Expense claims: policy checks, a person's yes, and reimbursements.

A claim is checked against a `Policy` (per-category limits, receipts above a
threshold, how old a claim may be, optional no-weekend-meals). Hard problems
(an unreadable amount, a future date, a missing receipt, a duplicate...) send
the claim back without storing it. Otherwise it is stored as a ledger Document
of kind "expense" and its voucher goes on the Approvals tab: risk "low" inside
the limit, "medium" and marked "over limit" above it. Nothing is booked or paid
here; `reimburse` only asks for the payment voucher too.

Policy file (env OFFICE_EXPENSE_POLICY), amounts in rupees:
  {"limits": {"Meals": 1500, "Travel": 10000}, "receipt_over": 500,
   "no_weekend_meals": false, "max_age_days": 60, "categories": ["Meals", ...]}
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Dict, List, Optional

from . import checks
from . import ledger as L
from .accounting import AccountingError, gstin_problems, parse_amount, parse_date
from .brain import BrainError

DEFAULT_LIMITS: Dict[str, int] = {"Meals": 150000, "Travel": 1000000, "Software": 2000000,
                                  "Office supplies": 500000}

RULES = (  # first match wins: ads before software (google ads vs google workspace)
    (r"meta\s+ads|facebook\s+ads|instagram\s+ads|google\s+ads|adwords|linkedin\s+ads", "Marketing"),
    (r"delhivery|shiprocket|courier|blue\s*dart|dtdc|xpressbees|ecom\s+express|india\s+post", "Shipping"),
    (r"uber|ola|rapido|flight|airline|indigo|air\s+india|vistara|irctc|train|hotel|oyo|makemytrip|"
     r"cab|taxi|metro|toll|fuel|petrol", "Travel"),
    (r"swiggy|zomato|restaurant|cafe|caf\u00e9|lunch|dinner|breakfast|meal|food", "Meals"),
    (r"aws|amazon\s+web\s+services|google\s+workspace|g\s*suite|github|notion|subscription|saas|slack|"
     r"zoom|figma|domain|hosting|software|licen[cs]e", "Software"),
    (r"stationery|printer|toner|paper|pens?|office\s+supplies", "Office supplies"),
)

APPROVED_STATES = (checks.APPROVED, checks.RUNNING, checks.DONE)


@dataclass
class Policy:
    limits: Dict[str, int] = field(default_factory=lambda: dict(DEFAULT_LIMITS))  # paise per claim
    receipt_over: int = 50000      # paise; a receipt is required above this
    no_weekend_meals: bool = False
    max_age_days: int = 60
    categories: Optional[List[str]] = None  # None: every expense account in the ledger

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "Policy":
        p = cls()
        if "limits" in d:
            p.limits = {str(k): parse_amount(v) for k, v in dict(d["limits"]).items()}
        if "receipt_over" in d:
            p.receipt_over = parse_amount(d["receipt_over"])
        p.no_weekend_meals = bool(d.get("no_weekend_meals", p.no_weekend_meals))
        p.max_age_days = int(d.get("max_age_days", p.max_age_days))
        if d.get("categories"):
            p.categories = [str(c) for c in d["categories"]]
        return p

    def allowed(self, settings) -> List[str]:
        accounts = L.Ledger(settings).accounts()
        expense = [a for a, k in accounts.items() if k == L.EXPENSE]
        if self.categories is None:
            return sorted(expense)
        return [c for c in self.categories if c in expense]


def load_policy(path: Optional[str] = None, env: Optional[Dict[str, str]] = None) -> Policy:
    env = os.environ if env is None else env
    path = path or env.get("OFFICE_EXPENSE_POLICY", "")
    if not path:
        return Policy()
    try:
        with open(path) as fh:
            return Policy.from_dict(json.load(fh))
    except (OSError, ValueError, TypeError) as exc:
        raise AccountingError(f"can't read the expense policy {path}: {exc}")


def categorize(description: str, brain=None, categories: Optional[List[str]] = None) -> Optional[str]:
    """A category for a description: keyword rules first, then the brain if one is given."""
    text = str(description or "").lower()
    for rx, cat in RULES:
        if re.search(r"\b(?:" + rx + r")\b", text):
            return cat
    if brain is None or not text.strip():
        return None
    allowed = categories or sorted(a for a, k in L.DEFAULT_ACCOUNTS.items() if k == L.EXPENSE)
    try:
        ans = brain.chat_json([{"role": "system", "content":
                                "Pick the expense category for this description. Answer JSON "
                                '{"category": "..."} using exactly one of: ' + ", ".join(allowed)},
                               {"role": "user", "content": text[:500]}], tier="fast", purpose="categorize expense",
                              max_tokens=60)
    except BrainError:
        return None
    lower = {c.lower(): c for c in allowed}
    return lower.get(str(ans.get("category", "")).strip().lower())


def _slug(s: str) -> str:
    return "-".join(re.findall(r"[a-z0-9]+", s.lower()))[:24] or "x"


def _rs(paise: int) -> str:
    return f"₹{paise / 100:,.2f}"


def _expense_docs(settings) -> List[Dict[str, Any]]:
    return [d for d in L.Ledger(settings).docs.all() if d.get("kind") == "expense"]


def submit(settings, claim: Dict[str, Any], policy: Optional[Policy] = None, today: Optional[date] = None,
           brain=None) -> Dict[str, Any]:
    """Check one claim; store it and ask for a yes when nothing is wrong. Returns
    {claim, problems, warnings, check, document}."""
    policy = policy or load_policy()
    today = today or date.today()
    probs: List[str] = []
    warns: List[str] = []
    employee = " ".join(str(claim.get("employee") or "").split())
    description = " ".join(str(claim.get("description") or "").split())
    receipt = str(claim.get("receipt") or "").strip()
    if not employee:
        probs.append("who is claiming? (employee is empty)")

    amount = 0
    try:
        amount = parse_amount(claim.get("amount"))
    except AccountingError as exc:
        probs.append(str(exc))
    if amount <= 0 and not any("amount" in p for p in probs):
        probs.append("the amount must be more than zero")

    when: Optional[date] = None
    try:
        when = claim["date"] if isinstance(claim.get("date"), date) else parse_date(claim.get("date", ""))
    except AccountingError as exc:
        probs.append(str(exc))
    if when:
        if when > today:
            probs.append(f"the date {when} is in the future")
        elif (today - when).days > policy.max_age_days:
            probs.append(f"the claim is {(today - when).days} days old; policy allows {policy.max_age_days}")

    allowed = policy.allowed(settings)
    lower = {c.lower(): c for c in allowed}
    given = str(claim.get("category") or "").strip()
    if given:
        category = lower.get(given.lower(), "")
        if not category:
            probs.append(f"{given!r} isn't an allowed category ({', '.join(allowed)})")
    else:
        guess = categorize(description, brain, allowed)
        category = guess if guess in allowed else ""
        if category:
            warns.append(f"category guessed as {category} from the description")
        else:
            probs.append("pick a category; none could be guessed from the description")

    if amount > policy.receipt_over and not receipt:
        probs.append(f"a receipt is needed above {_rs(policy.receipt_over)}")
    elif receipt and not re.match(r"^[a-z]+://", receipt) and not os.path.exists(receipt):
        warns.append("the receipt file wasn't found where it was given")

    tax = 0
    if claim.get("tax"):
        try:
            tax = parse_amount(claim.get("tax"))
        except AccountingError as exc:
            probs.append(f"tax: {exc}")
        gstin = str(claim.get("gstin") or "").strip().upper()
        bad = gstin_problems(gstin) if gstin else ["no GSTIN"]
        if tax >= amount > 0:
            probs.append("the tax is not less than the amount")
        elif tax and bad:
            warns.append(f"GST input not claimed ({bad[0]}); the full amount is the expense")
            tax = 0

    if employee and when and amount > 0:
        for d in _expense_docs(settings):
            if (d.get("party", "").lower() == employee.lower() and int(d.get("total", 0)) == amount
                    and d.get("issued") == when.isoformat()):
                probs.append(f"possible duplicate of claim {d.get('number')} ({_rs(amount)} on {when})")
                break

    over = False
    limit = policy.limits.get(category) if category else None
    if limit is not None and amount > limit:
        over = True
        warns.append(f"over limit: {_rs(amount)} is {_rs(amount - limit)} above the {category} limit of {_rs(limit)}")
    if policy.no_weekend_meals and category == "Meals" and when and when.weekday() >= 5:
        over = True
        warns.append("a weekend meal; the policy doesn't cover weekend meals")

    shown = {"employee": employee, "date": when.isoformat() if when else claim.get("date"), "amount": amount,
             "category": category, "description": description, "receipt": receipt}
    if probs:
        return {"claim": shown, "problems": probs, "warnings": warns, "check": None, "document": None}

    assert when is not None
    same_day = [d for d in _expense_docs(settings) if d.get("party", "").lower() == employee.lower()
                and d.get("issued") == when.isoformat()]
    number = str(claim.get("number") or f"EXP-{when:%Y%m%d}-{_slug(employee)}-{len(same_day) + 1}")
    doc = L.Document("expense", number, employee, when, when, amount - tax, tax, amount,
                     gstin=str(claim.get("gstin") or "").upper() if tax else "", category=category,
                     lines=[{"description": description, "qty": 1, "amount": amount - tax}],
                     extra={"employee": employee, "receipt": receipt, "over_limit": over,
                            "warnings": warns})
    voucher = doc.voucher()
    if description:
        voucher.narration = f"{voucher.narration}: {description}"
    if over:
        voucher.narration = f"[over limit] {voucher.narration}"
    try:
        L.Ledger(settings)._check(voucher)
    except AccountingError as exc:
        return {"claim": shown, "problems": [str(exc)], "warnings": warns, "check": None, "document": None}
    row = L.Ledger(settings).add_document(doc)
    check = L.ask(settings, voucher, source="expenses", risk="medium" if over else "low")

    def link(x):
        x.setdefault("extra", {})["check"] = check["id"]
        return x
    row = L.Ledger(settings).docs.update(row["id"], link)
    return {"claim": shown, "problems": [], "warnings": warns, "check": check, "document": row}


def _status(settings, doc: Dict[str, Any]) -> str:
    n = (doc.get("extra") or {}).get("check")
    c = checks.get(settings, n) if n is not None else None
    return c["status"] if c else "unknown"


def owed(settings) -> Dict[str, int]:
    """Approved claims not yet paid back, per employee (paise), as of now."""
    out: Dict[str, int] = {}
    for d in _expense_docs(settings):
        if _status(settings, d) in APPROVED_STATES:
            emp = d.get("party", "")
            out[emp] = out.get(emp, 0) + int(d.get("total", 0)) - int(d.get("paid", 0))
    for v in L.Ledger(settings).all_vouchers():
        if v.kind == "payment":
            paid = sum(l.amount for l in v.legs if l.account == "Employee reimbursements" and l.amount > 0)
            if paid and v.party in out:
                out[v.party] -= paid
    return {k: v for k, v in out.items() if v > 0}


def _asked(settings, employee: str) -> int:
    """Reimbursements already waiting on the Approvals tab for this employee."""
    total = 0
    for c in checks.listing(settings):
        if c["action"] == "ledger.post" and c["status"] in (checks.PENDING, checks.APPROVED, checks.RUNNING):
            a = c["args"]
            if a.get("kind") == "payment" and a.get("party") == employee:
                total += sum(int(l["amount"]) for l in a["legs"]
                             if l["account"] == "Employee reimbursements" and int(l["amount"]) > 0)
    return total


def summary(settings, month: str) -> Dict[str, Any]:
    """Claims dated in `month` (YYYY-MM): totals by employee and category, check counts, and
    what is owed now."""
    if not re.match(r"^\d{4}-\d{2}$", month or ""):
        raise AccountingError("month must look like 2026-12")
    by_emp: Dict[str, int] = {}
    by_cat: Dict[str, int] = {}
    counts = {"pending": 0, "approved": 0, "declined": 0, "expired": 0, "other": 0}
    over = 0
    total = 0
    for d in _expense_docs(settings):
        if not str(d.get("issued", "")).startswith(month):
            continue
        amt = int(d.get("total", 0))
        total += amt
        by_emp[d.get("party", "")] = by_emp.get(d.get("party", ""), 0) + amt
        cat = d.get("category") or "Other expenses"
        by_cat[cat] = by_cat.get(cat, 0) + amt
        st = _status(settings, d)
        if st == checks.PENDING:
            counts["pending"] += 1
        elif st in APPROVED_STATES:
            counts["approved"] += 1
        elif st in (checks.DECLINED, checks.EXPIRED):
            counts["declined" if st == checks.DECLINED else "expired"] += 1
        else:
            counts["other"] += 1
        over += bool((d.get("extra") or {}).get("over_limit"))
    return {"month": month, "total": total, "by_employee": by_emp, "by_category": by_cat,
            "claims": counts, "over_limit": over, "owed": owed(settings)}


def reimburse(settings, employee: str, amount: Any, when: Any) -> Dict[str, Any]:
    """Ask to pay an employee back: Employee reimbursements debit, Bank credit. Never posted here."""
    employee = " ".join(str(employee or "").split())
    paise = amount if isinstance(amount, int) else parse_amount(amount)
    day = when if isinstance(when, date) else parse_date(when)
    if paise <= 0:
        raise AccountingError("the amount must be more than zero")
    due = owed(settings).get(employee, 0) - _asked(settings, employee)
    if paise > due:
        raise AccountingError(f"{employee} is owed {_rs(max(due, 0))} in approved claims not yet paid or asked")
    v = L.Voucher(day, f"Reimburse {employee} for approved expense claims",
                  [L.Leg("Employee reimbursements", paise), L.Leg("Bank", -paise)],
                  kind="payment", ref=f"reimb-{_slug(employee)}-{day:%Y%m%d}", party=employee)
    check = L.ask(settings, v, source="expenses", risk="medium")
    return {"voucher": v.to_dict(), "check": check}
