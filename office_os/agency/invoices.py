"""Invoice and bill capture: read a document, check every figure, then ask.

    text, csv, xml, json  read as they are
    pdf                   a small reader pulls the text out of plain and
                          Flate (zlib) content streams (Tj / TJ); best effort
    png, jpg, webp        sent to a NIM vision model as an image

The brain (or the vision model) only proposes the fields. Code re-checks all of
them before anything moves: amounts and dates must parse, the GSTIN must pass
its check digit, the GST split and arithmetic go through
`accounting.check_invoice`, total = taxable + tax, and for text documents the
GSTIN, number and total must actually be printed on the page. With no
NVIDIA_API_KEY, or when the brain fails, `parse_without_brain` reads common
Indian invoice layouts with plain rules, so capture works with no model at all.

`capture_and_ask` stores the document and puts its voucher on the Approvals
tab only when there are no problems; otherwise the problems go to a person.
Nothing is ever posted here.
"""
from __future__ import annotations

import base64
import os
import re
import zlib
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import ledger as L
from .accounting import (RATES, AccountingError, check_invoice, gstin_problems, parse_amount,
                         parse_date)
from .brain import Brain, BrainError, parse_json

TEXT_SUFFIXES = (".txt", ".csv", ".xml", ".json", ".md", ".tsv")
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}
DEFAULT_VISION = "meta/llama-3.2-90b-vision-instruct"
MAX_TEXT = 12000          # characters of a document sent to the brain
MAX_IMAGE = 4 * 1024 * 1024
DUPLICATE_DAYS = 3
TOLERANCE = 100           # ₹1 in paise, the usual round-off on an invoice

FIELDS = ("number", "party", "gstin", "our_gstin", "place_of_supply", "issued", "due",
          "taxable", "cgst", "sgst", "igst", "rate", "total", "lines", "category")

PROMPT = (
    "You read Indian GST invoices and bills. Answer with one JSON object only, with keys: "
    "number (invoice number as printed), party (the {party_role}), gstin (the {party_role}'s GSTIN), "
    "our_gstin (the other GSTIN on the document, or \"\"), place_of_supply (2-digit state code or \"\"), "
    "issued and due (dates as YYYY-MM-DD; due \"\" if not printed), taxable, cgst, sgst, igst, total "
    "(amounts in rupees as printed, 0 if absent), rate (GST percent), lines (list of "
    "{{description, qty, amount}}), category (one of: {categories}). "
    "Copy figures exactly as printed. Do not compute or guess a value that is not on the document; "
    "use \"\" or 0 instead.")


# --- text out of files ---------------------------------------------------------------------------

def extract_text(path: Any) -> str:
    """Text from a document file; "" for images (they go to vision) and unreadable files."""
    p = Path(path)
    suffix = p.suffix.lower()
    if suffix in IMAGE_TYPES:
        return ""
    try:
        data = p.read_bytes()
    except OSError:
        return ""
    if suffix == ".pdf" or data[:5] == b"%PDF-":
        return pdf_text(data)
    if suffix in TEXT_SUFFIXES or not suffix:
        for enc in ("utf-8-sig", "latin-1"):
            try:
                return data.decode(enc)
            except UnicodeDecodeError:
                continue
    return ""


_STREAM_RE = re.compile(rb"stream\r?\n")


def _streams(data: bytes) -> List[Tuple[bytes, bytes]]:
    """(dictionary, raw bytes) for every stream object in a PDF."""
    out = []
    pos = 0
    while True:
        m = _STREAM_RE.search(data, pos)
        if not m:
            break
        start = m.end()
        end = data.find(b"endstream", start)
        if end < 0:
            break
        head = data[max(0, m.start() - 400):m.start()]
        dict_start = head.rfind(b"<<")
        out.append((head[dict_start:] if dict_start >= 0 else head, data[start:end]))
        pos = end + 9
    return out


def _inflate(raw: bytes) -> Optional[bytes]:
    for chunk in (raw, raw.rstrip(b"\r\n")):
        try:
            return zlib.decompress(chunk)
        except zlib.error:
            pass
    try:  # a truncated or padded stream: take what inflates
        return zlib.decompressobj().decompress(raw)
    except zlib.error:
        return None


def _unfilter(raw: bytes, filters: List[bytes]) -> Optional[bytes]:
    """Undo a stream's filters in order. Only Flate, ASCII85 and ASCIIHex are read; anything else
    (DCT images, LZW, JBIG2...) is not text we can read."""
    body: Optional[bytes] = raw
    for f in filters:
        if body is None:
            return None
        if f == b"FlateDecode":
            body = _inflate(body)
        elif f == b"ASCII85Decode":
            a = body.strip()
            a = a[2:] if a.startswith(b"<~") else a
            a = a[:a.find(b"~>")] if b"~>" in a else a
            try:
                body = base64.a85decode(a)
            except ValueError:
                return None
        elif f == b"ASCIIHexDecode":
            h = re.sub(rb"[^0-9A-Fa-f]", b"", body.split(b">")[0])
            body = bytes.fromhex((h + b"0" * (len(h) % 2)).decode())
        else:
            return None
    return body


def pdf_text(data: bytes) -> str:
    """Best-effort text from a PDF's content streams. Fonts with custom encodings come out garbled."""
    pieces = []
    for head, raw in _streams(data):
        body = _unfilter(raw, re.findall(rb"/(\w+Decode)\b", head))
        if body and b"BT" in body:
            text = _content_text(body)
            if text.strip():
                pieces.append(text)
    lines = [" ".join(l.split()) for l in "\n".join(pieces).splitlines()]
    return "\n".join(l for l in lines if l)


_ESCAPES = {ord("n"): b"\n", ord("r"): b"\r", ord("t"): b"\t", ord("b"): b"\b", ord("f"): b"\f",
            ord("("): b"(", ord(")"): b")", ord("\\"): b"\\"}
_DELIMS = b"()<>[]{}/% \t\r\n\f\x00"


def _literal(buf: bytes, i: int) -> Tuple[bytes, int]:
    """Read a (literal string) starting just after '('; return its bytes and the index after ')'."""
    out = bytearray()
    depth = 1
    n = len(buf)
    while i < n:
        c = buf[i]
        if c == 0x5C:  # backslash
            i += 1
            if i >= n:
                break
            e = buf[i]
            if e in _ESCAPES:
                out += _ESCAPES[e]
                i += 1
            elif 0x30 <= e <= 0x37:
                j = i
                while j < n and j < i + 3 and 0x30 <= buf[j] <= 0x37:
                    j += 1
                out.append(int(buf[i:j], 8) & 0xFF)
                i = j
            elif e in (0x0A, 0x0D):  # line continuation
                i += 1
                if e == 0x0D and i < n and buf[i] == 0x0A:
                    i += 1
            else:
                out.append(e)
                i += 1
            continue
        if c == 0x28:
            depth += 1
        elif c == 0x29:
            depth -= 1
            if depth == 0:
                return bytes(out), i + 1
        out.append(c)
        i += 1
    return bytes(out), i


def _decode(raw: bytes) -> str:
    if raw.startswith(b"\xfe\xff"):
        return raw[2:].decode("utf-16-be", "replace")
    if len(raw) >= 2 and len(raw) % 2 == 0 and raw[0::2].count(0) * 2 >= len(raw) // 2:
        return raw.decode("utf-16-be", "replace")  # two-byte text with mostly zero high bytes
    return raw.decode("latin-1")


def _content_text(buf: bytes) -> str:
    """Walk a content stream's tokens and keep the strings shown by Tj, TJ, ' and "."""
    out: List[str] = []
    operands: List[Any] = []
    stack: List[List[Any]] = []
    i, n = 0, len(buf)
    while i < n:
        c = buf[i]
        if c in b" \t\r\n\f\x00":
            i += 1
        elif c == 0x25:  # % comment
            while i < n and buf[i] not in b"\r\n":
                i += 1
        elif c == 0x28:
            s, i = _literal(buf, i + 1)
            (stack[-1] if stack else operands).append(_decode(s))
        elif c == 0x3C and buf[i + 1:i + 2] == b"<":
            i += 2  # dictionary start (inline image params, marked content): skip the token
        elif c == 0x3E and buf[i + 1:i + 2] == b">":
            i += 2
        elif c == 0x3C:
            j = buf.find(b">", i)
            j = n if j < 0 else j
            hexs = re.sub(rb"[^0-9A-Fa-f]", b"", buf[i + 1:j])
            if len(hexs) % 2:
                hexs += b"0"
            (stack[-1] if stack else operands).append(_decode(bytes.fromhex(hexs.decode())))
            i = j + 1
        elif c == 0x5B:
            stack.append([])
            i += 1
        elif c == 0x5D:
            arr = stack.pop() if stack else []
            (stack[-1] if stack else operands).append(arr)
            i += 1
        else:
            j = i + 1 if c == 0x2F else i
            while j < n and buf[j] not in _DELIMS:
                j += 1
            if j == i:
                i += 1
                continue
            tok = buf[i:j].decode("latin-1")
            i = j
            if tok.startswith("/"):
                (stack[-1] if stack else operands).append(tok)
                continue
            try:
                (stack[-1] if stack else operands).append(float(tok))
                continue
            except ValueError:
                pass
            if stack:
                continue  # stray keyword inside an array
            op = tok
            if op == "BI":  # inline image: skip to EI
                k = buf.find(b"EI", i)
                i = n if k < 0 else k + 2
            elif op == "Tj" and operands and isinstance(operands[-1], str):
                out.append(operands[-1])
            elif op in ("'", '"') and operands and isinstance(operands[-1], str):
                out.append("\n" + operands[-1])
            elif op == "TJ" and operands and isinstance(operands[-1], list):
                parts = []
                for x in operands[-1]:
                    if isinstance(x, str):
                        parts.append(x)
                    elif isinstance(x, float) and x < -180:
                        parts.append(" ")  # a wide kern is a word gap
                out.append("".join(parts))
            elif op in ("Td", "TD"):
                nums = [x for x in operands if isinstance(x, float)]
                out.append("\n" if len(nums) >= 2 and abs(nums[-1]) > 0.01 else " ")
            elif op in ("T*", "Tm", "ET"):
                out.append("\n")
            operands = []
    return "".join(out)


# --- the rules reader (no model) -----------------------------------------------------------------

GSTIN_FIND = re.compile(r"\b(\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z])\b")
AMOUNT = r"(?:₹|Rs\.?|INR)?\s*(-?\d[\d,]*(?:\.\d{1,2})?)"
DATE = (r"(\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4}|\d{4}-\d{2}-\d{2}|"
        r"\d{1,2}[\s\-](?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*[\s\-,]+\d{2,4})")
NUMBER_RE = re.compile(
    r"\b(?:tax\s+)?(?:invoice|inv|bill)\s*(?:no\.?|number|num|#)\s*[:.\-#]?\s*([A-Z0-9][A-Z0-9/\-_.]*[A-Z0-9])",
    re.I)
ISSUED_RE = re.compile(r"\b(?:invoice|inv|bill)?\s*(?:date|dated)\b\s*[:.\-]?\s*" + DATE, re.I)
DUE_RE = re.compile(r"\bdue\s*(?:date|on|by)?\b\s*[:.\-]?\s*" + DATE, re.I)
TOTAL_LABELS = (r"grand\s+total", r"total\s+invoice\s+(?:value|amount)", r"invoice\s+(?:total|value)",
                r"total\s+amount(?:\s+(?:payable|due))?", r"amount\s+(?:payable|due)", r"net\s+(?:amount|payable)",
                r"total\s+(?:payable|due)", r"(?<!sub\s)(?<!sub-)(?<!sub)\btotal")
TAXABLE_LABELS = (r"taxable\s+(?:value|amount)", r"sub\s*-?\s*total", r"amount\s+before\s+tax",
                  r"assessable\s+value")
PARTY_LABELS = {"bill": (r"supplier", r"seller", r"sold\s+by", r"billed\s+by", r"vendor", r"from"),
                "invoice": (r"bill(?:ed)?\s+to", r"buyer", r"customer", r"recipient", r"ship\s+to", r"to")}
HEADERS = re.compile(r"^(?:tax\s+invoice|invoice|bill\s+of\s+supply|original\s+for\s+recipient|"
                     r"retail\s+invoice|bill|receipt)\b", re.I)


def _month_fix(text: str) -> str:
    """'5 December, 2026' -> '05 Dec 2026' so `parse_date` reads it."""
    m = re.match(r"(\d{1,2})[\s\-]([A-Za-z]{3})[a-z]*[\s\-,]+(\d{2,4})$", text.strip())
    if not m:
        return text.strip()
    return f"{int(m.group(1)):02d} {m.group(2).title()} {m.group(3)}" if len(m.group(3)) == 4 \
        else f"{int(m.group(1)):02d}-{m.group(2).title()}-{m.group(3)}"


def _date_or_blank(text: str) -> str:
    try:
        return parse_date(_month_fix(text)).isoformat()
    except AccountingError:
        return ""


def _last_amount(line: str) -> Optional[str]:
    found = [a for a in re.findall(AMOUNT, line) if re.search(r"\d", a)]
    found = [a for a in found if not re.fullmatch(r"\d{1,2}(?:\.\d+)?", a) or "." in a]
    return found[-1] if found else None


def _labelled_amount(text: str, labels) -> str:
    for label in labels:
        rx = re.compile(r"\b" + label if not label.startswith("(?") else label, re.I)
        for line in text.splitlines():
            m = rx.search(line)
            if not m or re.search(r"\b(qty|quantity|tax\s+amount|total\s+tax|items?)\b", line[m.start():], re.I):
                continue
            amt = _last_amount(line[m.end():])
            if amt:
                return amt
    return ""


def _tax_line(text: str, name: str) -> Tuple[str, str]:
    """(amount, rate) on the first line naming CGST/SGST/IGST with an amount."""
    names = r"(?:SGST|UTGST)" if name == "SGST" else name
    for line in text.splitlines():
        m = re.search(r"\b" + names + r"\b", line, re.I)
        if not m:
            continue
        rest = line[m.end():]
        rate = re.search(r"(\d{1,2}(?:\.\d+)?)\s*%", rest)
        cleaned = re.sub(r"\d{1,2}(?:\.\d+)?\s*%", " ", rest)
        amt = _last_amount(cleaned)
        if amt:
            return amt, rate.group(1) if rate else ""
    return "", ""


def _party(text: str, kind: str) -> str:
    for label in PARTY_LABELS["invoice" if kind == "invoice" else "bill"]:
        m = re.search(r"^\s*(?:" + label + r")\b(?:\s+(?:name|details))?\s*[:\-]\s*(.+)$", text, re.I | re.M)
        if m:
            name = GSTIN_FIND.sub("", m.group(1)).strip(" ,.-:")
            if name and not re.match(r"^\d", name):
                return name[:120]
    if kind != "invoice":
        for line in text.splitlines():
            s = line.strip()
            if s and not HEADERS.match(s) and not GSTIN_FIND.search(s) and re.search(r"[A-Za-z]{3}", s):
                return s[:120]
    return ""


def parse_without_brain(text: str, kind: str = "bill", our_gstin: str = "") -> Dict[str, Any]:
    """Fields from common Indian invoice layouts, by rules only. Blanks where nothing was found."""
    text = text or ""
    ours = (our_gstin or os.environ.get("OFFICE_GSTIN", "")).strip().upper()
    gstins: List[str] = []
    for g in GSTIN_FIND.findall(text.upper()):
        if g not in gstins:
            gstins.append(g)
    theirs = [g for g in gstins if g != ours]
    if kind == "invoice":
        # we raised it: our GSTIN is usually first, the buyer's after it
        party_gstin = theirs[-1] if theirs else ""
        other = ours or (gstins[0] if len(gstins) > 1 else "")
    else:
        party_gstin = theirs[0] if theirs else ""
        other = ours or (theirs[1] if len(theirs) > 1 else "")
    m = NUMBER_RE.search(text)
    number = m.group(1) if m else ""
    issued = ""
    for m in ISSUED_RE.finditer(text):
        if not re.search(r"due\s*$", text[max(0, m.start() - 6):m.start()], re.I):
            issued = _date_or_blank(m.group(1))
            if issued:
                break
    if not issued:
        m = re.search(DATE, text, re.I)
        issued = _date_or_blank(m.group(1)) if m else ""
    m = DUE_RE.search(text)
    due = _date_or_blank(m.group(1)) if m else ""
    cgst, cr = _tax_line(text, "CGST")
    sgst, sr = _tax_line(text, "SGST")
    igst, ir = _tax_line(text, "IGST")
    rate: Any = ""
    if ir:
        rate = float(ir)
    elif cr:
        rate = float(cr) * 2
    elif sr:
        rate = float(sr) * 2
    pos = ""
    m = re.search(r"place\s+of\s+supply\s*[:\-]?\s*(?:[A-Za-z .]*\(?\s*)?(\d{2})\b", text, re.I)
    if m:
        pos = m.group(1)
    return {"number": number, "party": _party(text, kind), "gstin": party_gstin, "our_gstin": other,
            "place_of_supply": pos, "issued": issued, "due": due,
            "taxable": _labelled_amount(text, TAXABLE_LABELS), "cgst": cgst or 0, "sgst": sgst or 0,
            "igst": igst or 0, "rate": rate, "total": _labelled_amount(text, TOTAL_LABELS),
            "lines": [], "category": ""}


# --- the vision brain ----------------------------------------------------------------------------

class VisionBrain(Brain):
    """The same NIM client (key, daily cap, token log), pointed at a vision model as tier "vision"."""

    def __init__(self, settings, env: Optional[Dict[str, str]] = None, transport=None, **kw):
        super().__init__(settings, env=env, transport=transport, **kw)
        env = dict(os.environ if env is None else env)
        self.models["vision"] = env.get("OFFICE_NIM_VISION_MODEL", "").strip() or DEFAULT_VISION
        if isinstance(getattr(self, "fallbacks", None), dict):
            self.fallbacks["vision"] = []  # no second vision model to fall back to yet


def vision_message(prompt: str, image: bytes, mime: str) -> List[Dict[str, Any]]:
    """An OpenAI-style message carrying one inline image."""
    url = f"data:{mime};base64,{base64.b64encode(image).decode()}"
    return [{"role": "user", "content": [{"type": "text", "text": prompt},
                                         {"type": "image_url", "image_url": {"url": url}}]}]


def _have_key() -> bool:
    return bool(os.environ.get("NVIDIA_API_KEY"))


# --- checking what was read ----------------------------------------------------------------------

def _categories(settings) -> List[str]:
    return sorted(a for a, k in L.Ledger(settings).accounts().items() if k == L.EXPENSE)


def _numbers_in(text: str) -> set:
    out = set()
    for m in re.finditer(r"\d[\d,]*(?:\.\d{1,2})?", text):
        try:
            out.add(parse_amount(m.group(0)))
        except AccountingError:
            pass
    return out


def _squash(s: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(s or "").upper())


def _nearest_rate(rate: float) -> float:
    best = min(RATES, key=lambda r: abs(r - rate))
    return float(best) if abs(best - rate) <= 0.05 else round(rate, 2)


def check_fields(settings, raw: Dict[str, Any], kind: str = "bill", text: str = "",
                 today: Optional[date] = None) -> Tuple[Optional[L.Document], List[str], List[str]]:
    """Re-check every field a model (or the rules) read. Returns (document or None, problems, warnings)."""
    today = today or date.today()
    probs: List[str] = []
    warns: List[str] = []
    number = str(raw.get("number") or "").strip()
    party = " ".join(str(raw.get("party") or "").split())
    gstin = _squash(raw.get("gstin"))
    ours = _squash(raw.get("our_gstin")) or _squash(os.environ.get("OFFICE_GSTIN", ""))
    if not number:
        probs.append("no invoice number found")
    if not party:
        probs.append("no party name found")

    amounts: Dict[str, int] = {}
    for k in ("taxable", "cgst", "sgst", "igst", "total"):
        v = raw.get(k)
        try:
            amounts[k] = parse_amount("" if v is None or isinstance(v, bool) else v)
        except AccountingError:
            probs.append(f"can't read the {k} amount {v!r}")
            amounts[k] = 0
        if amounts[k] < 0:
            probs.append(f"the {k} amount is negative")
    taxable, total = amounts["taxable"], amounts["total"]
    cgst, sgst, igst = amounts["cgst"], amounts["sgst"], amounts["igst"]
    tax = cgst + sgst + igst
    if not total and not taxable:
        probs.append("no total found")
    if not taxable and total:
        taxable = total - tax
        warns.append("taxable value not printed; taken as total minus tax")
    if not total:
        total = taxable + tax
        warns.append("total not printed; taken as taxable plus tax")
    if abs(total - (taxable + tax)) > TOLERANCE:
        probs.append(f"total ₹{total / 100:,.2f} isn't taxable ₹{taxable / 100:,.2f} + tax ₹{tax / 100:,.2f}")

    issued = due = None
    for k in ("issued", "due"):
        v = str(raw.get(k) or "").strip()
        if not v:
            continue
        try:
            d = parse_date(_month_fix(v))
        except AccountingError:
            probs.append(f"can't read the {k} date {v!r}")
            continue
        if k == "issued":
            issued = d
        else:
            due = d
    if issued is None and not any("issued date" in p for p in probs):
        probs.append("no invoice date found")
    if issued and issued > today + timedelta(days=1):
        probs.append(f"invoice date {issued} is in the future")
    if issued and due and due < issued:
        probs.append("due date is before the invoice date")

    if gstin:
        probs += [f"{'supplier' if kind != 'invoice' else 'buyer'} GSTIN: {p}" for p in gstin_problems(gstin)]
    elif tax and kind != "invoice":
        probs.append("GST is charged but no supplier GSTIN was found")
    elif tax:
        warns.append("no buyer GSTIN (a B2C sale?)")
    if ours:
        probs += [f"our GSTIN: {p}" for p in gstin_problems(ours)]
    elif tax and kind == "invoice":
        probs.append("GST is charged but our GSTIN isn't on the invoice (or set OFFICE_GSTIN)")

    if tax:
        seller, buyer = (gstin, ours) if kind != "invoice" else (ours, gstin)
        pos = str(raw.get("place_of_supply") or "").strip()
        pos = pos.zfill(2) if pos.isdigit() else ""
        if not pos and not buyer:
            # nothing says where it was supplied: take the split as printed, still check the sums
            pos = seller[:2] if (cgst or sgst) else "00"
            warns.append("no place of supply or buyer GSTIN; GST split taken as printed")
        rate_v = raw.get("rate")
        try:
            rate = float(str(rate_v).strip().rstrip("%")) if str(rate_v or "").strip() else None
        except ValueError:
            probs.append(f"can't read the GST rate {rate_v!r}")
            rate = None
        if rate is None and taxable:
            rate = _nearest_rate(tax * 100 / taxable)
            warns.append(f"GST rate not printed; worked out as {rate:g}%")
        if seller and rate is not None:
            inv = {"number": number, "seller_gstin": seller, "buyer_gstin": buyer, "place_of_supply": pos,
                   "taxable": str(taxable / 100), "cgst": str(cgst / 100), "sgst": str(sgst / 100),
                   "igst": str(igst / 100), "total": str(total / 100), "rate": rate}
            already = set(probs)
            for p in check_invoice(inv):
                if p.startswith(("seller ", "buyer ")) and "GSTIN" in p:
                    continue  # GSTINs were checked above, with clearer labels
                if p not in already:
                    probs.append(p)

    if text:  # a text document: what the model read must be on the page
        flat = _squash(text)
        if gstin and gstin not in flat:
            probs.append(f"GSTIN {gstin} isn't printed on the document")
        if number and _squash(number) not in flat:
            probs.append(f"invoice number {number} isn't printed on the document")
        printed = _numbers_in(text)
        if raw.get("total") and total and total not in printed:
            probs.append(f"total ₹{total / 100:,.2f} isn't printed on the document")
        for k in ("taxable", "cgst", "sgst", "igst"):
            if raw.get(k) and amounts[k] and amounts[k] not in printed:
                warns.append(f"{k} ₹{amounts[k] / 100:,.2f} isn't printed on the document")

    lines = []
    for ln in raw.get("lines") or []:
        if not isinstance(ln, dict):
            continue
        try:
            amt = parse_amount(ln.get("amount", 0))
        except AccountingError:
            warns.append(f"line {str(ln.get('description', ''))[:30]!r}: can't read its amount")
            continue
        lines.append({"description": str(ln.get("description", ""))[:200], "qty": ln.get("qty", ""),
                      "amount": amt})
    if lines:
        s = sum(l["amount"] for l in lines)
        if abs(s - taxable) > TOLERANCE and abs(s - total) > TOLERANCE:
            warns.append(f"line amounts add to ₹{s / 100:,.2f}, not the taxable value or the total")

    cats = _categories(settings)
    lower = {c.lower(): c for c in cats}
    category = lower.get(str(raw.get("category") or "").strip().lower(), "")
    if kind != "invoice" and not category:
        from .expenses import categorize  # rules only here: no second model call
        guess = categorize(" ".join([party] + [l["description"] for l in lines]))
        category = guess if guess in cats else "Purchases"

    if probs and (issued is None or not number or not party):
        return None, probs, warns
    try:
        doc = L.Document(kind, number, party, issued or today, due or issued or today, taxable, tax, total,
                         gstin=gstin, category=category if kind != "invoice" else "", lines=lines,
                         extra={"cgst": cgst, "sgst": sgst, "igst": igst, "our_gstin": ours,
                                "place_of_supply": str(raw.get("place_of_supply") or "")})
    except AccountingError as exc:
        return None, probs + [str(exc)], warns
    return doc, probs, warns


def _norm(s: str) -> str:
    s = re.sub(r"\b(pvt|private|ltd|limited|llp|inc|co|company|the)\b", " ", str(s or "").lower())
    return " ".join(re.findall(r"[a-z0-9]+", s))


def duplicates(settings, doc: L.Document) -> List[str]:
    """Earlier documents that look like this one: same party and number, or same party and total
    within a few days."""
    out = []
    for d in L.Ledger(settings).documents(doc.kind):
        same_party = (_norm(d.party) == _norm(doc.party)) or (doc.gstin and d.gstin == doc.gstin)
        if not same_party:
            continue
        what = f"{d.kind} {d.number} from {d.party} dated {d.issued}"
        if _squash(d.number) == _squash(doc.number):
            out.append(f"possible duplicate of {what} (same number)")
        elif d.total == doc.total and abs((d.issued - doc.issued).days) <= DUPLICATE_DAYS:
            out.append(f"possible duplicate of {what} (same total within {DUPLICATE_DAYS} days)")
    return out


# --- capture -------------------------------------------------------------------------------------

def _source(path_or_text: Any) -> Tuple[Optional[Path], str]:
    if isinstance(path_or_text, Path):
        return path_or_text, ""
    s = str(path_or_text or "")
    if len(s) < 1024 and "\n" not in s:
        try:
            if os.path.isfile(s):
                return Path(s), ""
        except (OSError, ValueError):
            pass
    return None, s


def capture(settings, path_or_text: Any, kind: str = "bill", brain=None, vision_brain=None,
            today: Optional[date] = None) -> Dict[str, Any]:
    """Read one invoice or bill. Returns {document, problems, warnings, confidence, source}."""
    if kind not in ("invoice", "bill"):
        raise AccountingError("capture reads an invoice or a bill")
    path, text = _source(path_or_text)
    warns: List[str] = []
    raw: Optional[Dict[str, Any]] = None
    source = "rules"
    if path is not None:
        if not path.exists():
            raise AccountingError(f"no file at {path}")
        text = extract_text(path)
    cats = ", ".join(_categories(settings))
    prompt = PROMPT.format(party_role="supplier" if kind == "bill" else "buyer", categories=cats)

    if text.strip():
        if brain is None and _have_key():
            brain = Brain(settings)
        if brain is not None:
            try:
                raw = brain.chat_json([{"role": "system", "content": prompt},
                                       {"role": "user", "content": text[:MAX_TEXT]}],
                                      tier="fast", purpose=f"read {kind}", max_tokens=900)
                source = "brain"
            except BrainError as exc:
                warns.append(f"the brain couldn't read it ({exc}); read by rules instead")
        if raw is None:
            raw = parse_without_brain(text, kind)
            source = "rules"
    elif path is not None and path.suffix.lower() in IMAGE_TYPES:
        image = path.read_bytes()
        if len(image) > MAX_IMAGE:
            return _result(None, [f"the image is over {MAX_IMAGE // (1024 * 1024)} MB"], warns, "vision")
        if vision_brain is None and _have_key():
            vision_brain = VisionBrain(settings)
        if vision_brain is None:
            return _result(None, ["this is an image; reading it needs a vision model (NVIDIA_API_KEY isn't set)"],
                           warns, "vision")
        msgs = vision_message(prompt + " The document is the attached image.", image,
                              IMAGE_TYPES[path.suffix.lower()])
        try:
            answer = vision_brain.chat(msgs, tier="vision", purpose=f"read {kind} image", max_tokens=900)
            raw = parse_json(answer)
            if raw is None:
                answer = vision_brain.chat(msgs, tier="vision", purpose=f"read {kind} image again",
                                           max_tokens=900)
                raw = parse_json(answer)
        except BrainError as exc:
            return _result(None, [f"the vision model couldn't read it: {exc}"], warns, "vision")
        if raw is None:
            return _result(None, ["the vision model's answer wasn't JSON"], warns, "vision")
        source = "vision"
        warns.append("read from an image: figures can't be matched to printed text")
    else:
        return _result(None, ["no text could be read from the document"], warns, source)

    raw = {k: raw.get(k) for k in FIELDS}
    doc, probs, more = check_fields(settings, raw, kind, text if source != "vision" else "", today)
    warns += more
    if doc is not None:
        probs += duplicates(settings, doc)
    return _result(doc, probs, warns, source, raw)


def _result(doc: Optional[L.Document], probs: List[str], warns: List[str], source: str,
            raw: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    return {"document": doc.to_dict() if doc else (dict(raw or {}, unread=True) if raw else None),
            "problems": probs, "warnings": warns,
            "confidence": "checked" if doc is not None and not probs else "needs review",
            "source": source}


def capture_and_ask(settings, path_or_text: Any, kind: str = "bill", brain=None, vision_brain=None,
                    today: Optional[date] = None, risk: str = "medium") -> Dict[str, Any]:
    """Capture, then (only with no problems) store the document and ask a person to book it."""
    out = capture(settings, path_or_text, kind, brain, vision_brain, today)
    out["check"] = None
    out["stored"] = None
    if out["problems"] or out["document"] is None:
        return out  # for a person to look at; nothing stored, nothing asked
    doc = L.Document.from_dict(out["document"])
    try:
        voucher = doc.voucher()
        L.Ledger(settings)._check(voucher)
    except AccountingError as exc:
        out["problems"].append(str(exc))
        out["confidence"] = "needs review"
        return out
    out["stored"] = L.Ledger(settings).add_document(doc)
    out["check"] = L.ask(settings, voucher, source=f"invoices:{out['source']}", risk=risk)
    return out
