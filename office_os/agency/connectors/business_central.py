"""Microsoft Dynamics 365 Business Central, API v2.0.

Every call goes under
https://api.businesscentral.dynamics.com/v2.0/{tenant}/{environment}/api/v2.0/companies({company})/
Reads salesInvoices and purchaseInvoices (following @odata.nextLink pages);
writes one journalLine per leg into a general journal batch
(journals({id})/journalLines), amount positive for a debit and negative for a
credit, all under one documentNumber. The lines wait in the batch; the owner
posts the journal in Business Central.

Environment: BC_TOKEN (an OAuth access token), BC_TENANT, BC_ENV (such as
"production" or "sandbox"), BC_COMPANY (the company id), BC_JOURNAL (the
batch code, "GENERAL" by default) and BC_ACCOUNT_MAP (JSON of Office account
name -> G/L account number; every leg needs one).
"""
from __future__ import annotations

import re
import urllib.parse
from typing import Any, Dict, List, Mapping, Optional

from ..ledger import Document, Voucher
from .base import (MAX_PAGES, ConnectorError, Connector, Transport, account_map, keep_since, make_doc,
                   money, need, same_host, since_date)

HOST = "https://api.businesscentral.dynamics.com"
SAFE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
GUID = re.compile(r"^[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}$")
JOURNAL_CODE = re.compile(r"^[A-Za-z0-9_-]{1,10}$")
SKIP_STATUS = ("draft", "canceled", "cancelled")
GL_ACCOUNT = "G/L Account"


class BusinessCentral(Connector):
    name = "business_central"
    label = "Business Central"
    map_env = "BC_ACCOUNT_MAP"
    strict_accounts = True

    def __init__(self, token: str, tenant: str, environment: str, company: str, journal: str = "GENERAL",
                 accounts: Optional[Dict[str, Any]] = None, transport: Optional[Transport] = None):
        super().__init__(transport, accounts)
        if not token:
            raise ConnectorError("Business Central needs the environment variable BC_TOKEN")
        for var, value in (("BC_TENANT", tenant), ("BC_ENV", environment)):
            if not SAFE.match(str(value or "")):
                raise ConnectorError(f"{var} may hold only letters, digits, dots, dashes and underscores")
        if not GUID.match(str(company or "")):
            raise ConnectorError("BC_COMPANY must be the company id (a GUID)")
        if not JOURNAL_CODE.match(str(journal or "")):
            raise ConnectorError("BC_JOURNAL must be a journal batch code such as GENERAL")
        self.base = f"{HOST}/v2.0/{tenant}/{environment}/api/v2.0/companies({company})"
        self.journal = journal.upper()
        self._headers = {"Authorization": f"Bearer {token}", "Accept": "application/json",
                         "Content-Type": "application/json"}

    @classmethod
    def from_env(cls, env: Mapping[str, str], transport: Optional[Transport] = None) -> "BusinessCentral":
        v = need(env, cls.label, "BC_TOKEN", "BC_TENANT", "BC_ENV", "BC_COMPANY")
        return cls(v["BC_TOKEN"], v["BC_TENANT"], v["BC_ENV"], v["BC_COMPANY"],
                   str(env.get("BC_JOURNAL") or "GENERAL"), account_map(env, cls.map_env), transport)

    def _call(self, method: str, url: str, body: Any = None) -> Dict[str, Any]:
        out = self.transport(method, url, dict(self._headers), body)
        if not isinstance(out, dict):
            raise ConnectorError("Business Central sent an answer Office can't read")
        if out.get("error"):
            err = out["error"]
            raise ConnectorError(f"Business Central said: {err.get('message') or err.get('code')}")
        return out

    @staticmethod
    def _filter(expr: str) -> str:
        return "?$filter=" + urllib.parse.quote(expr)

    def _list(self, entity: str, since: Any) -> List[Dict[str, Any]]:
        start = since_date(since)
        url = f"{self.base}/{entity}" + (self._filter(f"invoiceDate ge {start.isoformat()}") if start else "")
        rows: List[Dict[str, Any]] = []
        for _ in range(MAX_PAGES):
            out = self._call("GET", url)
            rows.extend(out.get("value") or [])
            nxt = out.get("@odata.nextLink")
            if not nxt:
                break
            url = same_host(nxt, HOST)
        return rows

    def _docs(self, kind: str, rows: List[Dict[str, Any]], since: Any) -> List[Document]:
        out = []
        for r in rows:
            if str(r.get("status", "")).lower() in SKIP_STATUS:
                continue
            if kind == "invoice":
                number, party = r.get("number"), r.get("customerName")
            else:
                number, party = r.get("vendorInvoiceNumber") or r.get("number"), r.get("vendorName")
            out.append(make_doc(kind, number=number, party=party, issued=r.get("invoiceDate"),
                                due=r.get("dueDate") or None, total=r.get("totalAmountIncludingTax"),
                                tax=r.get("totalTaxAmount") or 0, taxable=r.get("totalAmountExcludingTax"),
                                balance=r.get("remainingAmount"),
                                extra={"app": self.name, "id": str(r.get("id", "")), "number": r.get("number", ""),
                                       "status": r.get("status", "")}))
        return keep_since(out, since_date(since))

    def fetch_invoices(self, since: Any = None) -> List[Document]:
        return self._docs("invoice", self._list("salesInvoices", since), since)

    def fetch_bills(self, since: Any = None) -> List[Document]:
        return self._docs("bill", self._list("purchaseInvoices", since), since)

    def journal_id(self) -> str:
        out = self._call("GET", f"{self.base}/journals" + self._filter(f"code eq '{self.journal}'"))
        found = out.get("value") or []
        jid = str((found[0] if found else {}).get("id", ""))
        if not GUID.match(jid):
            raise ConnectorError(f"Business Central has no journal batch {self.journal}")
        return jid

    def journal_lines(self, v: Voucher) -> List[Dict[str, Any]]:
        self.ready(v)
        doc_no = (v.ref or f"OFFICE-{v.when:%Y%m%d}")[:20]
        return [{"accountType": GL_ACCOUNT, "accountNumber": str(self.account(l.account)),
                 "postingDate": v.when.isoformat(), "documentNumber": doc_no,
                 "description": v.narration[:100], "amount": money(l.amount)} for l in v.legs]

    def push_voucher(self, v: Voucher) -> Dict[str, Any]:
        lines = self.journal_lines(v)
        jid = self.journal_id()
        made: List[str] = []
        for line in lines:
            try:
                out = self._call("POST", f"{self.base}/journals({jid})/journalLines", line)
            except ConnectorError as exc:
                raise ConnectorError(f"{exc} (after {len(made)} of {len(lines)} lines went in; "
                                     f"check batch {self.journal} in Business Central)")
            made.append(str(out.get("id", "")))
        return {"app": self.name, "id": lines[0]["documentNumber"], "journal": jid, "lines": made}
