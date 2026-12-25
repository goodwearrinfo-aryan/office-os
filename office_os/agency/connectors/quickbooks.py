"""QuickBooks Online, Accounting API v3.

Reads Invoice and Bill records through the query endpoint
(GET /v3/company/{realm}/query?query=select ...); writes a JournalEntry
(POST /v3/company/{realm}/journalentry) whose Line items carry PostingType
"Debit" or "Credit" with a positive Amount and an AccountRef.

Environment: QBO_TOKEN (an OAuth access token), QBO_REALM (the company id),
QBO_ENV ("sandbox", the default, or "production") and QBO_ACCOUNT_MAP (JSON of
Office account name -> QuickBooks account Id; every leg needs one).
"""
from __future__ import annotations

import urllib.parse
from typing import Any, Dict, List, Mapping, Optional

from ..ledger import Document, Voucher
from .base import (MAX_PAGES, ConnectorError, Connector, Transport, account_map, keep_since, make_doc,
                   money, need, since_date)

BASES = {"sandbox": "https://sandbox-quickbooks.api.intuit.com",
         "production": "https://quickbooks.api.intuit.com"}
MINOR_VERSION = "75"
PAGE = 1000


class QuickBooks(Connector):
    name = "quickbooks"
    label = "QuickBooks Online"
    map_env = "QBO_ACCOUNT_MAP"
    strict_accounts = True

    def __init__(self, token: str, realm: str, environment: str = "sandbox",
                 accounts: Optional[Dict[str, Any]] = None, transport: Optional[Transport] = None):
        super().__init__(transport, accounts)
        if not token:
            raise ConnectorError("QuickBooks Online needs the environment variable QBO_TOKEN")
        if not str(realm or "").isdigit():
            raise ConnectorError("QBO_REALM must be the numeric company (realm) id")
        environment = (environment or "sandbox").strip().lower()
        if environment not in BASES:
            raise ConnectorError("QBO_ENV must be sandbox or production")
        self.base = f"{BASES[environment]}/v3/company/{realm}"
        self._headers = {"Authorization": f"Bearer {token}", "Accept": "application/json",
                         "Content-Type": "application/json"}

    @classmethod
    def from_env(cls, env: Mapping[str, str], transport: Optional[Transport] = None) -> "QuickBooks":
        v = need(env, cls.label, "QBO_TOKEN", "QBO_REALM")
        return cls(v["QBO_TOKEN"], v["QBO_REALM"], str(env.get("QBO_ENV") or "sandbox"),
                   account_map(env, cls.map_env), transport)

    def _call(self, method: str, path: str, body: Any = None, **params: Any) -> Dict[str, Any]:
        query = urllib.parse.urlencode(dict(params, minorversion=MINOR_VERSION))
        out = self.transport(method, f"{self.base}{path}?{query}", dict(self._headers), body)
        if not isinstance(out, dict):
            raise ConnectorError("QuickBooks sent an answer Office can't read")
        fault = out.get("Fault")
        if fault:
            errs = fault.get("Error") or [{}]
            raise ConnectorError("QuickBooks said: " + "; ".join(
                str(e.get("Detail") or e.get("Message") or "error") for e in errs))
        return out

    def _query(self, entity: str, since: Any) -> List[Dict[str, Any]]:
        start = since_date(since)
        where = f" WHERE TxnDate >= '{start.isoformat()}'" if start else ""
        rows: List[Dict[str, Any]] = []
        for page in range(MAX_PAGES):
            q = f"SELECT * FROM {entity}{where} STARTPOSITION {page * PAGE + 1} MAXRESULTS {PAGE}"
            got = (self._call("GET", "/query", query=q).get("QueryResponse") or {}).get(entity) or []
            rows.extend(got)
            if len(got) < PAGE:
                break
        return rows

    def _docs(self, kind: str, rows: List[Dict[str, Any]], since: Any) -> List[Document]:
        out = []
        for r in rows:
            ref = r.get("CustomerRef") if kind == "invoice" else r.get("VendorRef")
            out.append(make_doc(kind, number=r.get("DocNumber") or r.get("Id"),
                                party=(ref or {}).get("name", ""), issued=r.get("TxnDate"),
                                due=r.get("DueDate"), total=r.get("TotalAmt"),
                                tax=(r.get("TxnTaxDetail") or {}).get("TotalTax") or 0,
                                balance=r.get("Balance"),
                                extra={"app": self.name, "id": str(r.get("Id", ""))}))
        return keep_since(out, since_date(since))

    def fetch_invoices(self, since: Any = None) -> List[Document]:
        return self._docs("invoice", self._query("Invoice", since), since)

    def fetch_bills(self, since: Any = None) -> List[Document]:
        return self._docs("bill", self._query("Bill", since), since)

    def journal_body(self, v: Voucher) -> Dict[str, Any]:
        self.ready(v)
        lines = [{"Amount": money(abs(l.amount)), "DetailType": "JournalEntryLineDetail",
                  "Description": v.narration[:4000],
                  "JournalEntryLineDetail": {"PostingType": "Debit" if l.amount > 0 else "Credit",
                                             "AccountRef": {"value": str(self.account(l.account))}}}
                 for l in v.legs]
        body: Dict[str, Any] = {"TxnDate": v.when.isoformat(), "PrivateNote": v.narration[:4000], "Line": lines}
        if v.ref:
            body["DocNumber"] = v.ref[:21]
        return body

    def push_voucher(self, v: Voucher) -> Dict[str, Any]:
        out = self._call("POST", "/journalentry", self.journal_body(v))
        je = out.get("JournalEntry") or {}
        return {"app": self.name, "id": str(je.get("Id", "")), "sync_token": str(je.get("SyncToken", ""))}
