"""Accounting automations: bank reconciliation and Indian GST invoice checks.

Reconciliation matches a bank statement against the books (any CSV export:
Tally, Zoho Books, QuickBooks, a spreadsheet) in four passes, strictest first:

  1. reference  the same UTR, cheque or invoice number on both sides, same amount
  2. amount     the same amount within a few days, best description match first
  3. split      one bank line equal to two or three book lines in the window
                (a batched settlement, such as a marketplace payout)
  4. leftovers  everything unmatched, with a suggested journal entry for
                common bank-only lines (charges, interest, GST on charges)

Suggested entries are never posted. Each becomes a human check; approved ones
can be exported as a CSV that the owner imports into their books.

GST: GSTIN format and check digit, the right tax split (CGST + SGST inside a
state, IGST across states), the rate, the arithmetic, and duplicate invoice
numbers.
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from difflib import SequenceMatcher
from itertools import combinations
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from . import checks

DATE_FORMATS = ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%d.%m.%Y", "%d/%m/%y", "%d-%m-%y",
                "%d-%b-%Y", "%d %b %Y", "%d-%b-%y", "%Y/%m/%d")
REF_RE = re.compile(r"\b(?:UTR|REF|CHQ|CHEQUE|INV|NEFT|RTGS|IMPS|UPI)[\s:/#-]*([A-Z0-9]{6,22})\b", re.I)
BARE_REF_RE = re.compile(r"\b(?=[A-Z0-9]*\d)(?=[A-Z0-9]*[A-Z])[A-Z0-9]{10,22}\b")
PAISE = 1  # amounts are kept in paise, so 0.01 differences are exact


class AccountingError(ValueError):
    pass


def parse_date(text: str) -> date:
    text = str(text).strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise AccountingError(f"can't read the date {text!r}")


def parse_amount(text: Any) -> int:
    """'1,23,456.70', '(500)', '500 Dr', '-500' -> paise as an int (credits positive)."""
    s = str(text or "").strip().replace(",", "").replace("₹", "").replace("INR", "").strip()
    if not s:
        return 0
    neg = False
    if s.startswith("(") and s.endswith(")"):
        neg, s = True, s[1:-1]
    m = re.match(r"^(-?[\d.]+)\s*(dr|cr)?$", s, re.I)
    if not m:
        raise AccountingError(f"can't read the amount {text!r}")
    value = round(float(m.group(1)) * 100)
    if m.group(2) and m.group(2).lower() == "dr":
        neg = True
    return -abs(value) if neg else value


@dataclass
class Line:
    side: str
    row: int
    when: date
    amount: int          # paise; money in is positive, money out negative
    text: str
    ref: str = ""
    raw: Dict[str, str] = field(default_factory=dict)

    def refs(self) -> set:
        found = {m.group(1).upper() for m in REF_RE.finditer(self.text)}
        found |= {m.group(0).upper() for m in BARE_REF_RE.finditer(self.text.upper())}
        if self.ref:
            found.add(self.ref.upper())
        return found

    def show(self) -> Dict[str, Any]:
        return {"side": self.side, "row": self.row, "date": self.when.isoformat(),
                "amount": self.amount / 100, "text": self.text, "ref": self.ref}


def _pick(row: Dict[str, str], *names: str) -> str:
    low = {k.strip().lower(): v for k, v in row.items() if k}
    for n in names:
        if n in low and str(low[n]).strip():
            return str(low[n])
    return ""


def read_lines(text: str, side: str) -> List[Line]:
    """Read a CSV with a date column and either one amount column or debit/credit columns."""
    rows = list(csv.DictReader(io.StringIO(text.lstrip("\ufeff"))))
    if not rows:
        raise AccountingError(f"the {side} file has no rows")
    out = []
    for i, row in enumerate(rows, start=2):
        when = _pick(row, "date", "txn date", "transaction date", "value date", "voucher date")
        if not when:
            continue  # totals and blank lines
        amount_text = _pick(row, "amount", "net", "value")
        if amount_text:
            amount = parse_amount(amount_text)
        else:
            credit = parse_amount(_pick(row, "credit", "deposit", "deposits", "cr", "receipt"))
            debit = parse_amount(_pick(row, "debit", "withdrawal", "withdrawals", "dr", "payment"))
            amount = abs(credit) - abs(debit)
        out.append(Line(side, i, parse_date(when), amount,
                        _pick(row, "description", "narration", "particulars", "details", "memo"),
                        _pick(row, "reference", "ref", "ref no", "utr", "cheque no", "chq no", "voucher no"),
                        {k: v for k, v in row.items() if k}))
    return out


def _similar(a: str, b: str) -> float:
    norm = lambda s: " ".join(re.findall(r"[a-z0-9]+", s.lower()))
    return SequenceMatcher(None, norm(a), norm(b)).ratio()


SUGGEST = (  # first match wins, so GST on charges comes before plain charges
    (re.compile(r"\bgst\b.*\b(chg|charges?)\b|\bigst\b|\bcgst\b|\bsgst\b", re.I), "GST input on bank charges"),
    (re.compile(r"\b(sms|chg|charges?|fee|commission|annual|amc)\b", re.I), "Bank charges"),
    (re.compile(r"\b(int\.?|interest)\b.*\b(cr|credit|paid)?\b", re.I), "Interest received"),
    (re.compile(r"\btds\b", re.I), "TDS receivable"),
)


def suggest_account(line: Line) -> Optional[str]:
    for rx, account in SUGGEST:
        if rx.search(line.text):
            if account == "Interest received" and line.amount < 0:
                return "Interest paid"
            return account
    return None


def reconcile(bank: Sequence[Line], books: Sequence[Line], window_days: int = 3,
              max_split: int = 3) -> Dict[str, Any]:
    left_bank = list(bank)
    left_books = list(books)
    matches: List[Dict[str, Any]] = []

    def take(b: Line, bks: List[Line], method: str, score: float) -> None:
        left_bank.remove(b)
        for k in bks:
            left_books.remove(k)
        matches.append({"method": method, "score": round(score, 2), "bank": b.show(),
                        "books": [k.show() for k in bks]})

    # 1. reference
    for b in list(left_bank):
        refs = b.refs()
        if not refs:
            continue
        for k in left_books:
            if k.amount == b.amount and refs & k.refs():
                take(b, [k], "reference", 1.0)
                break
    # 2. amount + date window, best description first
    for b in sorted(left_bank, key=lambda x: x.when):
        cands = [k for k in left_books if k.amount == b.amount and abs((k.when - b.when).days) <= window_days]
        if cands:
            best = max(cands, key=lambda k: (_similar(b.text, k.text), -abs((k.when - b.when).days)))
            take(b, [best], "amount", 0.7 + 0.3 * _similar(b.text, best.text))
    # 3. one bank line = 2..max_split book lines
    for b in list(left_bank):
        pool = [k for k in left_books if abs((k.when - b.when).days) <= window_days
                and (k.amount > 0) == (b.amount > 0)]
        pool = sorted(pool, key=lambda k: abs((k.when - b.when).days))[:12]
        done = False
        for size in range(2, max_split + 1):
            for combo in combinations(pool, size):
                if sum(k.amount for k in combo) == b.amount:
                    take(b, list(combo), "split", 0.6)
                    done = True
                    break
            if done:
                break
    # 4. leftovers
    suggestions = []
    for b in left_bank:
        acct = suggest_account(b)
        if acct:
            suggestions.append({"bank": b.show(), "account": acct,
                                "entry": {"date": b.when.isoformat(), "amount": b.amount / 100,
                                          "debit": acct if b.amount < 0 else "Bank",
                                          "credit": "Bank" if b.amount < 0 else acct,
                                          "narration": b.text}})
    bank_total = sum(x.amount for x in bank)
    books_total = sum(x.amount for x in books)
    return {
        "matched": matches,
        "unmatched_bank": [x.show() for x in left_bank],
        "unmatched_books": [x.show() for x in left_books],
        "suggested_entries": suggestions,
        "summary": {"bank_lines": len(bank), "book_lines": len(books), "matched": len(matches),
                    "bank_total": bank_total / 100, "books_total": books_total / 100,
                    "difference": (bank_total - books_total) / 100,
                    "by_method": {m: sum(1 for x in matches if x["method"] == m)
                                  for m in ("reference", "amount", "split")}},
    }


def ask_to_post(settings, result: Dict[str, Any], source: str = "accounting") -> List[Dict[str, Any]]:
    """Turn suggested entries into human checks. Nothing is posted to the books."""
    out = []
    for s in result.get("suggested_entries", []):
        e = s["entry"]
        ref = f"je:{e['date']}:{e['amount']}:{e['narration'][:40]}"
        out.append(checks.ask(settings, source, "accounting.journal", e,
                              f"Book ₹{abs(e['amount']):,.2f} on {e['date']} to {s['account']} "
                              f"({e['narration'][:60]})", risk="medium", ref=ref))
    return out


def export_approved(settings) -> str:
    """Approved journal checks as a CSV to import into the books (date, debit, credit, amount, narration)."""
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["date", "debit", "credit", "amount", "narration", "check"])
    for c in checks.listing(settings, checks.APPROVED):
        if c["action"] == "accounting.journal":
            a = c["args"]
            w.writerow([a["date"], a["debit"], a["credit"], f"{abs(a['amount']):.2f}", a["narration"], c["id"]])
    return buf.getvalue()


# --- GST ---
GSTIN_RE = re.compile(r"^(\d{2})([A-Z]{5}\d{4}[A-Z])([1-9A-Z])Z([0-9A-Z])$")
CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
STATE_CODES = {f"{n:02d}" for n in range(1, 39)} | {"97", "99"}
RATES = (0, 0.1, 0.25, 1.5, 3, 5, 12, 18, 28, 40)
ROUNDING = 100  # ₹1, in paise


def gstin_check_digit(first14: str) -> str:
    total = 0
    for i, ch in enumerate(first14):
        v = CHARS.index(ch) * (2 if i % 2 else 1)
        total += v // 36 + v % 36
    return CHARS[(36 - total % 36) % 36]


def gstin_problems(gstin: str) -> List[str]:
    g = str(gstin or "").strip().upper()
    if not GSTIN_RE.match(g):
        return ["GSTIN must be 15 characters: 2-digit state, PAN, entity number, Z, check digit"]
    out = []
    if g[:2] not in STATE_CODES:
        out.append(f"state code {g[:2]} isn't a GST state code")
    if gstin_check_digit(g[:14]) != g[14]:
        out.append("check digit is wrong (a typo in the GSTIN)")
    return out


def check_invoice(inv: Dict[str, Any]) -> List[str]:
    """Problems with one invoice: {number, seller_gstin, buyer_gstin or place_of_supply,
    taxable, rate, cgst, sgst, igst, total}."""
    probs: List[str] = []
    seller = str(inv.get("seller_gstin", "")).upper()
    probs += [f"seller {p}" for p in gstin_problems(seller)]
    buyer = str(inv.get("buyer_gstin", "") or "").upper()
    if buyer:
        probs += [f"buyer {p}" for p in gstin_problems(buyer)]
    pos = str(inv.get("place_of_supply", "") or (buyer[:2] if buyer else "")).zfill(2)
    try:
        taxable = parse_amount(inv.get("taxable"))
        cgst, sgst, igst = (parse_amount(inv.get(k, 0)) for k in ("cgst", "sgst", "igst"))
        total = parse_amount(inv.get("total"))
        rate = float(inv.get("rate"))
    except (AccountingError, TypeError, ValueError) as exc:
        return probs + [f"can't read the amounts: {exc}"]
    if rate not in RATES:
        probs.append(f"{rate:g}% isn't a GST rate")
    tax = round(taxable * rate / 100)
    if pos and seller[:2] == pos:
        if igst:
            probs.append("seller and place of supply are in the same state, so it should be CGST + SGST, not IGST")
        if abs(cgst - tax / 2) > ROUNDING or abs(sgst - tax / 2) > ROUNDING:
            probs.append(f"CGST and SGST should each be about ₹{tax / 200:,.2f}")
    elif pos:
        if cgst or sgst:
            probs.append("seller and place of supply are in different states, so it should be IGST, not CGST + SGST")
        if abs(igst - tax) > ROUNDING:
            probs.append(f"IGST should be about ₹{tax / 100:,.2f}")
    else:
        probs.append("no buyer GSTIN or place of supply, so the tax split can't be checked")
    if abs(total - (taxable + cgst + sgst + igst)) > ROUNDING:
        probs.append(f"total should be ₹{(taxable + cgst + sgst + igst) / 100:,.2f}")
    return probs


def check_invoices(invoices: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    seen: Dict[Tuple[str, str], int] = {}
    report = []
    for i, inv in enumerate(invoices, start=1):
        probs = check_invoice(inv)
        key = (str(inv.get("seller_gstin", "")).upper(), str(inv.get("number", "")).strip().upper())
        if key[1] and key in seen:
            probs.append(f"invoice number {inv.get('number')} is used again (first on line {seen[key]})")
        seen.setdefault(key, i)
        report.append({"line": i, "number": inv.get("number"), "ok": not probs, "problems": probs})
    return {"invoices": report, "ok": sum(r["ok"] for r in report),
            "with_problems": sum(not r["ok"] for r in report)}
