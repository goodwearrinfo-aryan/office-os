"""Xero, Accounting API 2.0.

Reads Invoices: Type ACCREC is a sales invoice, ACCPAY a bill. Writes a
ManualJournal whose JournalLines carry LineAmount positive for a debit and
negative for a credit, with the account's code. Journals are sent as DRAFT
unless XERO_JOURNAL_STATUS=POSTED, so the owner can look them over in Xero.

Environment: XERO_TOKEN (an OAuth access token), XERO_TENANT (the tenant id,
sent as the xero-tenant-id header), XERO_ACCOUNT_MAP (JSON of Office account
name -> Xero account code; every leg needs one), XERO_JOURNAL_STATUS.
"""
from __future__ import annotations

import re
import urllib.parse
from typing import Any, Dict, List, Mapping, Optional

from ..ledger import Document, Voucher
from .base import (MAX_PAGES, ConnectorError, Connector, Transport, account_map, keep_since, make_doc,
                   money, need, since_date)

BASE = "https://api.xero.com/api.xro/2.0"
SKIP_STATUS = ("DELETED", "VOIDED", "DRAFT")
PAGE = 100


class Xero(Connector):
    name = "xero"
    label = "Xero"
    map_env = "XERO_ACCOUNT_MAP"
    strict_accounts = True

    def __init__(self, token: str, tenant: str, accounts: Optional[Dict[str, Any]] = None,
                 status: str = "DRAFT", transport: Optional[Transport] = None):
        super().__init__(transport, accounts)
        if not token:
            raise ConnectorError("Xero needs the environment variable XERO_TOKEN")
        if not re.match(r"^[0-9A-Za-z-]{8,64}$", str(tenant or "")):
            raise ConnectorError("XERO_TENANT must be the Xero tenant id")
        status = (status or "DRAFT").strip().upper()
        if status not in ("DRAFT", "POSTED"):
            raise ConnectorError("XERO_JOURNAL_STATUS must be DRAFT or POSTED")
        self.status = status
        self._headers = {"Authorization": f"Bearer {token}", "xero-tenant-id": str(tenant),
                         "Accept": "application/json", "Content-Type": "application/json"}

    @classmethod
    def from_env(cls, env: Mapping[str, str], transport: Optional[Transport] = None) -> "Xero":
        v = need(env, cls.label, "XERO_TOKEN", "XERO_TENANT")
        return cls(v["XERO_TOKEN"], v["XERO_TENANT"], account_map(env, cls.map_env),
                   str(env.get("XERO_JOURNAL_STATUS") or "DRAFT"), transport)

    def _call(self, method: str, path: str, body: Any = None, **params: Any) -> Dict[str, Any]:
        url = f"{BASE}{path}" + (f"?{urllib.parse.urlencode(params)}" if params else "")
        out = self.transport(method, url, dict(self._headers), body)
        if not isinstance(out, dict):
            raise ConnectorError("Xero sent an answer Office can't read")
        return out

    def _invoices(self, xero_type: str, since: Any) -> List[Dict[str, Any]]:
        start = since_date(since)
        where = f'Type=="{xero_type}"'
        if start:
            where += f" AND Date>=DateTime({start.year},{start.month:02d},{start.day:02d})"
        rows: List[Dict[str, Any]] = []
        for page in range(1, MAX_PAGES + 1):
            got = self._call("GET", "/Invoices", where=where, page=page).get("Invoices") or []
            rows.extend(got)
            if len(got) < PAGE:
                break
        return rows

    def _docs(self, kind: str, rows: List[Dict[str, Any]], since: Any) -> List[Document]:
        out = []
        for r in rows:
            if str(r.get("Status", "")).upper() in SKIP_STATUS:
                continue
            out.append(make_doc(kind, number=r.get("InvoiceNumber") or r.get("Reference") or "",
                                party=(r.get("Contact") or {}).get("Name", ""),
                                issued=r.get("DateString") or r.get("Date"),
                                due=r.get("DueDateString") or r.get("DueDate"),
                                total=r.get("Total"), tax=r.get("TotalTax") or 0, taxable=r.get("SubTotal"),
                                paid=r.get("AmountPaid"),
                                extra={"app": self.name, "id": str(r.get("InvoiceID", "")),
                                       "status": r.get("Status", ""), "currency": r.get("CurrencyCode", "")}))
        return keep_since(out, since_date(since))

    def fetch_invoices(self, since: Any = None) -> List[Document]:
        return self._docs("invoice", self._invoices("ACCREC", since), since)

    def fetch_bills(self, since: Any = None) -> List[Document]:
        return self._docs("bill", self._invoices("ACCPAY", since), since)

    def journal_body(self, v: Voucher) -> Dict[str, Any]:
        self.ready(v)
        narration = v.narration if not v.ref else f"{v.narration} ({v.ref})"
        lines = [{"LineAmount": money(l.amount), "AccountCode": str(self.account(l.account)),
                  "Description": v.narration[:4000]} for l in v.legs]
        return {"ManualJournals": [{"Narration": narration[:4000], "Date": v.when.isoformat(),
                                    "Status": self.status, "JournalLines": lines}]}

    def push_voucher(self, v: Voucher) -> Dict[str, Any]:
        out = self._call("POST", "/ManualJournals", self.journal_body(v))
        journals = out.get("ManualJournals") or [{}]
        first = journals[0] or {}
        errors = first.get("ValidationErrors") or []
        if errors:
            raise ConnectorError("Xero said: " + "; ".join(str(e.get("Message", e)) for e in errors))
        return {"app": self.name, "id": str(first.get("ManualJournalID", "")),
                "status": str(first.get("Status", self.status))}
