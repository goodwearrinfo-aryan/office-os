"""Read bank statements the way Indian banks export them, and check that none is missing a line.

Bank downloads are rarely a clean table. They start with a few lines about the account
(name, number, branch, period), put the real header somewhere below, name the same columns
in many ways ("Withdrawal Amt.", "Debit", "DR", "Withdrawal Amount (INR )"), sometimes give
one amount with a separate Dr/Cr column, end with totals and a legend, and come as CSV, a
tab- or semicolon-separated file, or an Excel workbook. This reads all of those with the
standard library only, and gives back the same lines the reconciliation already uses.

It also does what a careful accountant does first: where the statement has a running
balance, it checks that each line's balance is the one before plus or minus that line. A
break means a line is missing, doubled or edited, and it says between which rows. Lines that
come in twice across overlapping downloads are kept once. UPI, NEFT, IMPS and RTGS
narrations give up the reference and the other party's name, which helps the matching.

Nothing is sent anywhere: the file is read where it is.
"""
from __future__ import annotations

import csv
import io
import re
import zipfile
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple
from xml.etree import ElementTree as ET

from .accounting import AccountingError, Line, parse_amount, parse_date

# a header word, with punctuation and spaces taken out, to the column it means
COLUMNS = {
    "date": ("date", "txndate", "transactiondate", "trandate", "postingdate", "postdate", "valuedate",
             "trnsdate", "transdate", "dateoftransaction"),
    "narration": ("narration", "description", "particulars", "details", "transactiondetails", "remarks",
                  "transactionremarks", "transactionparticulars", "naration"),
    "ref": ("chqrefno", "chequeno", "chqno", "refno", "refnochequeno", "referenceno", "reference", "utr",
            "utrno", "chqnorefno", "instrumentno", "chequenumber", "refnumber", "transactionid", "tranid"),
    "debit": ("withdrawalamt", "withdrawal", "withdrawals", "withdrawalamount", "withdrawalamountinr", "debit",
              "debitamount", "dr", "debitamt", "paidout", "amountdebited"),
    "credit": ("depositamt", "deposit", "deposits", "depositamount", "depositamountinr", "credit",
               "creditamount", "cr", "creditamt", "paidin", "amountcredited"),
    "amount": ("amount", "amountinr", "transactionamount", "txnamount"),
    "drcr": ("drcr", "crdr", "debitcredit", "creditdebit", "type", "transactiontype", "drcrindicator"),
    "balance": ("closingbalance", "balance", "balanceinr", "runningbalance", "availablebalance", "bal"),
}
SKIP_TEXT = re.compile(r"^\s*(opening balance|closing balance|total|grand total|\*+|statement summary)", re.I)
UPI = re.compile(r"\bUPI[/\-: ]+(?:(?P<ref1>\d{9,14})[/\-](?P<name1>[^/\-@]{2,40})|(?P<name2>[^/\-@\d]{2,40})"
                 r"[/\-][^/\-]*@[^/\-]+[/\-](?P<ref2>\d{9,14}))", re.I)
BANKREF = re.compile(r"\b(NEFT|IMPS|RTGS)[/\-: ]+(?:[A-Z]{0,4}[/\-])?(?P<ref>[A-Z0-9]{8,22})[/\-](?P<name>[^/\-]{2,40})",
                     re.I)
BALANCE_SLACK = 100  # paise


def _key(header: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (header or "").lower())


def _which(header: str) -> str:
    k = _key(header)
    for col, names in COLUMNS.items():
        if k in names:
            return col
    return ""


def _sniff_rows(text: str) -> List[List[str]]:
    text = (text or "").lstrip("\ufeff")
    sample = "\n".join(text.splitlines()[:60])
    counts = {d: sample.count(d) for d in (",", "\t", ";", "|")}
    delim = max(counts, key=counts.get) if any(counts.values()) else ","
    return [r for r in csv.reader(io.StringIO(text), delimiter=delim)]


def _xlsx_rows(data: bytes) -> List[List[str]]:
    """The first sheet of an .xlsx workbook as rows of text (shared strings, inline strings,
    numbers, and dates stored as serial numbers in a date-looking column)."""
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise AccountingError("this isn't a readable Excel (.xlsx) file; save it as CSV or .xlsx")
    names = z.namelist()
    shared: List[str] = []
    if "xl/sharedStrings.xml" in names:
        root = ET.fromstring(z.read("xl/sharedStrings.xml"))
        for si in root.findall("m:si", ns):
            shared.append("".join(t.text or "" for t in si.iter(f"{{{ns['m']}}}t")))
    sheets = sorted(n for n in names if re.match(r"xl/worksheets/sheet\d+\.xml$", n))
    if not sheets:
        raise AccountingError("the workbook has no sheets")
    root = ET.fromstring(z.read(sheets[0]))
    rows: List[List[str]] = []
    for r in root.iter(f"{{{ns['m']}}}row"):
        cells: Dict[int, str] = {}
        for c in r.findall("m:c", ns):
            ref = c.get("r", "")
            letters = re.match(r"[A-Z]*", ref).group(0)
            col = 0
            for ch in letters:
                col = col * 26 + ord(ch) - 64
            col = col - 1 if letters else (max(cells) + 1 if cells else 0)
            t, v = c.get("t"), c.find("m:v", ns)
            if t == "s" and v is not None:
                val = shared[int(v.text)]
            elif t == "inlineStr":
                val = "".join(x.text or "" for x in c.iter(f"{{{ns['m']}}}t"))
            else:
                val = v.text if v is not None and v.text is not None else ""
            cells[col] = val
        if cells:
            rows.append([cells.get(i, "") for i in range(max(cells) + 1)])
    return rows


def _excel_day(text: str) -> str:
    """An Excel serial date (e.g. 46113) as dd/mm/yyyy; anything else unchanged."""
    from datetime import date, timedelta
    if re.fullmatch(r"\d{5}(\.\d+)?", text or ""):
        d = date(1899, 12, 30) + timedelta(days=int(float(text)))
        return d.strftime("%d/%m/%Y")
    return text


def _header_at(rows: List[List[str]]) -> Tuple[int, Dict[str, int]]:
    for i, row in enumerate(rows[:80]):
        cols: Dict[str, int] = {}
        date_key = ""
        for j, cell in enumerate(row):
            c = _which(cell)
            if not c:
                continue
            if c == "date":
                k = _key(cell)
                if "date" not in cols or (date_key == "valuedate" and k != "valuedate"):
                    cols["date"], date_key = j, k  # the transaction date wins over the value date
                continue
            cols.setdefault(c, j)
        if "date" in cols and ({"debit", "credit"} & set(cols) or "amount" in cols):
            return i, cols
    raise AccountingError("couldn't find the statement's header row (a date column and debit/credit "
                          "or amount columns)")


def parties(text: str) -> Dict[str, str]:
    """The reference and other party in a UPI, NEFT, IMPS or RTGS narration, where it shows them."""
    m = UPI.search(text or "")
    if m:
        return {"via": "UPI", "ref": m.group("ref1") or m.group("ref2") or "",
                "party": (m.group("name1") or m.group("name2") or "").strip()}
    m = BANKREF.search(text or "")
    if m:
        return {"via": m.group(1).upper(), "ref": m.group("ref").upper(), "party": m.group("name").strip()}
    return {}


def read_rows(rows: List[List[str]], side: str = "bank") -> Dict[str, Any]:
    at, cols = _header_at(rows)
    header = rows[at]
    lines: List[Line] = []
    balances: List[Tuple[int, int, int, int]] = []  # (row, amount, balance, amounts of rows since the last balance)
    gap = 0
    skipped = 0
    for i, row in enumerate(rows[at + 1:], start=at + 2):
        cell = lambda c: (row[cols[c]].strip() if c in cols and cols[c] < len(row) else "")  # noqa: E731
        when = _excel_day(cell("date"))
        text = cell("narration")
        if not when or SKIP_TEXT.match(text) or SKIP_TEXT.match(when):
            if any(x.strip() for x in row):
                skipped += 1
            continue
        try:
            day = parse_date(when)
        except AccountingError:
            skipped += 1  # a legend or footer line under the table
            continue
        try:
            if "debit" in cols or "credit" in cols:
                amount = abs(parse_amount(cell("credit"))) - abs(parse_amount(cell("debit")))
                if not amount and cell("amount"):
                    amount = parse_amount(cell("amount"))
            else:
                amount = abs(parse_amount(cell("amount")))
                flag = cell("drcr").lower()
                if flag.startswith(("dr", "d", "withdraw", "debit")):
                    amount = -amount
                elif not flag and parse_amount(cell("amount")) < 0:
                    amount = -amount
        except AccountingError as exc:
            raise AccountingError(f"row {i}: {exc}")
        info = parties(text)
        ref = cell("ref") or info.get("ref", "")
        if ref.strip("0 ") == "":
            ref = info.get("ref", "")
        raw = {header[j] if j < len(header) else f"col{j}": v for j, v in enumerate(row)}
        if info.get("party"):
            raw["party"] = info["party"]
        lines.append(Line(side, i, day, amount, text, ref, raw))
        bal = None
        if "balance" in cols and cell("balance"):
            try:
                bal = parse_amount(cell("balance"))
            except AccountingError:
                bal = None
        if bal is None:
            gap += amount  # a line with no balance shown still moves the balance
        else:
            balances.append((i, amount, bal, gap))
            gap = 0
    if not lines:
        raise AccountingError("the statement has a header but no transactions under it")
    return {"lines": lines, "header_row": at + 1, "columns": sorted(cols), "skipped": skipped,
            "balance": check_balance(balances)}


def check_balance(balances: List[Tuple[int, ...]]) -> Dict[str, Any]:
    """Each running balance should be the one before plus the lines in between (a statement can
    leave the balance blank on some lines), or, for a statement newest first, the other way round.
    Returns which way it runs and any breaks."""
    seq = [tuple(b) + (0,) * (4 - len(b)) for b in balances]
    if len(seq) < 2:
        return {"checked": False, "why": "no running balance column"}

    def breaks_up():
        out = []
        for (r0, _, b0, _g0), (r1, a1, b1, g1) in zip(seq, seq[1:]):
            want = b0 + g1 + a1
            if abs(want - b1) > BALANCE_SLACK:
                out.append({"after_row": r0, "row": r1, "expected": round(want / 100, 2), "statement": round(b1 / 100, 2)})
        return out

    def breaks_down():
        out = []
        for (ry, ay, by, _gy), (rx, _ax, bx, gx) in zip(seq, seq[1:]):  # x is older, y newer
            want = bx + gx + ay
            if abs(want - by) > BALANCE_SLACK:
                out.append({"after_row": rx, "row": ry, "expected": round(want / 100, 2), "statement": round(by / 100, 2)})
        return out

    up, down = breaks_up(), breaks_down()
    newest_first = len(down) < len(up)
    found = down if newest_first else up
    first, last = (seq[-1], seq[0]) if newest_first else (seq[0], seq[-1])
    return {"checked": True, "order": "newest first" if newest_first else "oldest first", "ok": not found,
            "breaks": found, "opening": round((first[2] - first[1]) / 100, 2), "closing": round(last[2] / 100, 2),
            "note": "" if not found else "a line is missing, doubled or changed near each break; download the "
                                         "statement again for those dates"}


def read_statement(path: str, side: str = "bank") -> Dict[str, Any]:
    """Read a CSV, TSV or .xlsx statement file. Returns the lines and what was found about the file."""
    p = Path(path)
    data = p.read_bytes()
    if data[:2] == b"PK":
        rows = _xlsx_rows(data)
    elif data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        raise AccountingError("this is an old Excel (.xls) file; open it and save it as .xlsx or CSV")
    else:
        for enc in ("utf-8-sig", "cp1252", "latin-1"):
            try:
                text = data.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        rows = _sniff_rows(text)
    return read_rows(rows, side)


def lines_from(path: str, side: str = "bank") -> List[Line]:
    return read_statement(path, side)["lines"]


def merge(statements: Iterable[List[Line]]) -> Dict[str, Any]:
    """Lines from overlapping downloads, kept once each (same date, amount and reference, or
    narration where there's no reference)."""
    seen, out, doubled = set(), [], 0
    for lines in statements:
        for l in lines:
            key = (l.when, l.amount, l.ref.upper() or re.sub(r"\s+", " ", l.text.strip().upper()))
            if key in seen:
                doubled += 1
                continue
            seen.add(key)
            out.append(l)
    return {"lines": sorted(out, key=lambda l: (l.when, l.row)), "doubled": doubled}


def summary(result: Dict[str, Any]) -> Dict[str, Any]:
    lines = result["lines"]
    return {"transactions": len(lines), "money_in": round(sum(l.amount for l in lines if l.amount > 0) / 100, 2),
            "money_out": round(-sum(l.amount for l in lines if l.amount < 0) / 100, 2),
            "from": min(l.when for l in lines).isoformat(), "to": max(l.when for l in lines).isoformat(),
            "header_row": result["header_row"], "columns": result["columns"], "skipped_lines": result["skipped"],
            "balance": result["balance"],
            "with_party": sum(1 for l in lines if l.raw.get("party"))}
