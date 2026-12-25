"""TallyPrime / Tally.ERP 9 through Tally's own XML server.

Tally listens on a port of the machine it runs on (F1 > Settings >
Connectivity in TallyPrime; port 9000 unless changed). Office sends it an
XML envelope over HTTP:

  push     an "Import Data" envelope with one VOUCHER, debits as negative
           AMOUNTs with ISDEEMEDPOSITIVE Yes, credits positive with No
  fetch    an "Export Data" request for the Day Book between two dates;
           Sales vouchers become invoices, Purchase vouchers bills

`voucher_xml(v)` works offline too: save it as a .xml file and import it in
Tally (Import > Transactions) by hand, with no server at all.

Settings (environment): TALLY_URL (default http://localhost:9000; plain http
only for this machine, anything else must be https, for instance a tunnel),
TALLY_COMPANY (the company to use when more than one is open) and
TALLY_LEDGER_MAP (JSON of Office account name -> Tally ledger name).
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from datetime import date
from typing import Any, Dict, List, Mapping, Optional

from ..ledger import Document, Voucher
from .base import (ConnectorError, Connector, TextTransport, account_map, http_text, keep_since,
                   make_doc, money_text, require_url, since_date, to_date, to_paise)

DEFAULT_URL = "http://localhost:9000"
VOUCHER_TYPES = {"journal": "Journal", "sales": "Sales", "purchase": "Purchase", "receipt": "Receipt",
                 "payment": "Payment", "expense": "Journal"}
TAX_LEDGER = re.compile(r"gst|\btax\b|\bcess\b|\bvat\b", re.I)
_BAD_CHARS = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f]")
# Tally sometimes writes character references XML doesn't allow, such as &#4;
_BAD_REFS = re.compile(r"&#(?:0*(?:[0-8]|1[124-9]|2\d|3[01])|x0*(?:[0-8bBcCeEfF]|1[0-9a-fA-F]));")
HEADERS = {"Content-Type": "text/xml; charset=utf-8"}


def _sub(parent: ET.Element, tag: str, text: Any = None) -> ET.Element:
    el = ET.SubElement(parent, tag)
    if text is not None:
        el.text = _BAD_CHARS.sub("", str(text))
    return el


def _xml(root: ET.Element) -> str:
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode")


def tally_amount(paise: int) -> str:
    """Tally's sign: a debit is negative, a credit positive."""
    return money_text(-paise)


def voucher_xml(v: Voucher, company: str = "", ledgers: Optional[Dict[str, Any]] = None) -> str:
    """The import envelope for one voucher, as text. Safe to save and import by hand."""
    probs = v.problems()
    if probs:
        raise ConnectorError("; ".join(probs))
    ledgers = ledgers or {}
    name = lambda account: str(ledgers.get(account, account))  # noqa: E731

    env = ET.Element("ENVELOPE")
    _sub(_sub(env, "HEADER"), "TALLYREQUEST", "Import Data")
    imp = _sub(_sub(env, "BODY"), "IMPORTDATA")
    desc = _sub(imp, "REQUESTDESC")
    _sub(desc, "REPORTNAME", "Vouchers")
    if company:
        _sub(_sub(desc, "STATICVARIABLES"), "SVCURRENTCOMPANY", company)
    msg = _sub(_sub(imp, "REQUESTDATA"), "TALLYMESSAGE")
    vtype = VOUCHER_TYPES.get(v.kind, "Journal")
    vch = ET.SubElement(msg, "VOUCHER", {"VCHTYPE": vtype, "ACTION": "Create"})
    _sub(vch, "DATE", v.when.strftime("%Y%m%d"))
    _sub(vch, "VOUCHERTYPENAME", vtype)
    if v.ref:
        _sub(vch, "VOUCHERNUMBER", v.ref)
        _sub(vch, "REFERENCE", v.ref)
    legs = [(name(l.account), l.amount) for l in v.legs]
    party = name(v.party) if v.party else ""
    if party and party in {n for n, _ in legs}:
        _sub(vch, "PARTYLEDGERNAME", party)   # only a ledger the voucher already uses
    _sub(vch, "NARRATION", v.narration)
    for ledger, amount in legs:
        entry = _sub(vch, "ALLLEDGERENTRIES.LIST")
        _sub(entry, "LEDGERNAME", ledger)
        _sub(entry, "ISDEEMEDPOSITIVE", "Yes" if amount > 0 else "No")
        _sub(entry, "AMOUNT", tally_amount(amount))
    return _xml(env)


def day_book_xml(since: date, until: date, company: str = "") -> str:
    env = ET.Element("ENVELOPE")
    _sub(_sub(env, "HEADER"), "TALLYREQUEST", "Export Data")
    desc = _sub(_sub(_sub(env, "BODY"), "EXPORTDATA"), "REQUESTDESC")
    _sub(desc, "REPORTNAME", "Day Book")
    sv = _sub(desc, "STATICVARIABLES")
    _sub(sv, "SVEXPORTFORMAT", "$$SysName:XML")
    _sub(sv, "SVFROMDATE", since.strftime("%Y%m%d"))
    _sub(sv, "SVTODATE", until.strftime("%Y%m%d"))
    if company:
        _sub(sv, "SVCURRENTCOMPANY", company)
    return _xml(env)


def parse_xml(text: str) -> ET.Element:
    """Parse Tally's answer. Entity declarations are refused (no expansion tricks)."""
    text = (text or "").lstrip("\ufeff").strip()
    if not text:
        raise ConnectorError("Tally sent an empty answer")
    if re.search(r"<!DOCTYPE|<!ENTITY", text, re.I):
        raise ConnectorError("Tally's answer declares entities; refused")
    try:
        return ET.fromstring(_BAD_REFS.sub("", text))
    except ET.ParseError as exc:
        raise ConnectorError(f"couldn't read Tally's answer: {exc}")


def _int(root: ET.Element, tag: str) -> int:
    total = 0
    for el in root.iter(tag):
        try:
            total += int((el.text or "0").strip() or 0)
        except ValueError:
            pass
    return total


def parse_import_response(text: str) -> Dict[str, Any]:
    root = parse_xml(text)
    if not any(True for _ in root.iter("CREATED")) and not any(True for _ in root.iter("ERRORS")):
        line = [e.text.strip() for e in root.iter("LINEERROR") if e.text and e.text.strip()]
        if line:
            return {"created": 0, "altered": 0, "deleted": 0, "ignored": 0, "errors": len(line),
                    "exceptions": 0, "cancelled": 0, "last_voucher_id": "", "line_errors": line}
        raise ConnectorError("Tally's answer has no import result")
    last = next((e.text.strip() for e in root.iter("LASTVCHID") if e.text and e.text.strip()), "")
    return {"created": _int(root, "CREATED"), "altered": _int(root, "ALTERED"),
            "deleted": _int(root, "DELETED"), "ignored": _int(root, "IGNORED"),
            "errors": _int(root, "ERRORS"), "exceptions": _int(root, "EXCEPTIONS"),
            "cancelled": _int(root, "CANCELLED"), "last_voucher_id": last,
            "line_errors": [e.text.strip() for e in root.iter("LINEERROR") if e.text and e.text.strip()]}


def _text(el: ET.Element, *tags: str) -> str:
    for tag in tags:
        child = el.find(tag)
        if child is not None and child.text and child.text.strip():
            return child.text.strip()
    return ""


def _yes(el: ET.Element, tag: str) -> bool:
    return _text(el, tag).lower() == "yes"


def _doc_kind(vtype: str) -> Optional[str]:
    t = vtype.lower()
    if "order" in t or "note" in t:
        return None    # sales/purchase orders, credit and debit notes
    if t.startswith("sales"):
        return "invoice"
    if t.startswith("purchase"):
        return "bill"
    return None


def parse_day_book(text: str) -> List[Document]:
    """Sales and Purchase vouchers in a Day Book export -> Documents (cancelled and optional ones left out)."""
    out = []
    for vch in parse_xml(text).iter("VOUCHER"):
        vtype = _text(vch, "VOUCHERTYPENAME") or vch.get("VCHTYPE", "")
        kind = _doc_kind(vtype)
        if not kind or _yes(vch, "ISCANCELLED") or _yes(vch, "ISOPTIONAL") or _yes(vch, "ISDELETED"):
            continue
        party = _text(vch, "PARTYLEDGERNAME", "PARTYNAME")
        entries = [e for e in list(vch) if e.tag in ("ALLLEDGERENTRIES.LIST", "LEDGERENTRIES.LIST")]
        total = tax = every = 0
        for e in entries:
            ledger, amount = _text(e, "LEDGERNAME"), abs(to_paise(_text(e, "AMOUNT")))
            every += amount
            if _yes(e, "ISPARTYLEDGER") or (party and ledger == party):
                total += amount
            elif TAX_LEDGER.search(ledger):
                tax += amount
        if not total:
            total = every // 2   # no party line marked: each side holds half of all entries
        number = _text(vch, "VOUCHERNUMBER")
        if kind == "bill":
            number = _text(vch, "REFERENCE") or number   # the supplier's own bill number
        out.append(make_doc(kind, number=number, party=party, issued=to_date(_text(vch, "DATE")),
                            total=money_text(total), tax=money_text(tax),
                            gstin=_text(vch, "PARTYGSTIN", "GSTIN"),
                            extra={"app": "tally", "voucher_type": vtype,
                                   "voucher_number": _text(vch, "VOUCHERNUMBER"),
                                   "guid": _text(vch, "GUID"), "master_id": _text(vch, "MASTERID")}))
    return out


def _fy_start(today: date) -> date:
    return date(today.year if today.month >= 4 else today.year - 1, 4, 1)


class Tally(Connector):
    name = "tally"
    label = "Tally"
    map_env = "TALLY_LEDGER_MAP"

    def __init__(self, url: str = DEFAULT_URL, company: str = "", ledgers: Optional[Dict[str, Any]] = None,
                 transport: Optional[TextTransport] = None):
        super().__init__(transport or http_text, ledgers)
        self.url = require_url(url or DEFAULT_URL, "TALLY_URL", allow_local_http=True)
        self.company = company

    @classmethod
    def from_env(cls, env: Mapping[str, str], transport: Optional[TextTransport] = None) -> "Tally":
        return cls(str(env.get("TALLY_URL") or DEFAULT_URL), str(env.get("TALLY_COMPANY") or ""),
                   account_map(env, cls.map_env), transport)

    def voucher_xml(self, v: Voucher) -> str:
        return voucher_xml(v, self.company, self.accounts)

    def push_voucher(self, v: Voucher) -> Dict[str, Any]:
        self.ready(v)
        out = parse_import_response(self.transport("POST", self.url, dict(HEADERS), self.voucher_xml(v)))
        if out["errors"] or out["exceptions"] or not (out["created"] or out["altered"]):
            why = "; ".join(out["line_errors"]) or (
                f"created {out['created']}, errors {out['errors']}, exceptions {out['exceptions']}")
            raise ConnectorError(f"Tally didn't take the voucher: {why}")
        return {"app": self.name, "id": out["last_voucher_id"], "created": out["created"]}

    def _day_book(self, since: Any, until: Optional[date] = None) -> List[Document]:
        until = until or date.today()
        start = since_date(since) or _fy_start(until)
        text = self.transport("POST", self.url, dict(HEADERS), day_book_xml(start, until, self.company))
        return keep_since(parse_day_book(text), start)

    def fetch_invoices(self, since: Any = None) -> List[Document]:
        return [d for d in self._day_book(since) if d.kind == "invoice"]

    def fetch_bills(self, since: Any = None) -> List[Document]:
        return [d for d in self._day_book(since) if d.kind == "bill"]
