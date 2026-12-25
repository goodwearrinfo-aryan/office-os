"""Zoho Books, API v3.

Reads invoices (GET /invoices) and bills (GET /bills); writes a manual journal
(POST /journals, one line_item per leg with debit_or_credit "debit"/"credit"
and a positive amount). Every call carries organization_id.

Environment: ZOHO_BOOKS_TOKEN (an OAuth access token), ZOHO_BOOKS_ORG (the
organization id), ZOHO_BOOKS_DOMAIN (data centre: "in" by default for India,
or com, eu, com.au, jp, ca, com.cn, sa) and ZOHO_BOOKS_ACCOUNT_MAP (JSON of
Office account name -> Zoho account_id; journals need one for every leg).
"""
from __future__ import annotations

import urllib.parse
from typing import Any, Dict, List, Mapping, Optional

from ..ledger import Document, Voucher
from .base import (MAX_PAGES, ConnectorError, Connector, Transport, account_map, keep_since, make_doc,
                   money, need, since_date)

DOMAINS = ("in", "com", "eu", "com.au", "jp", "ca", "com.cn", "sa")
SKIP_STATUS = ("void", "draft")


class ZohoBooks(Connector):
    name = "zoho_books"
    label = "Zoho Books"
    map_env = "ZOHO_BOOKS_ACCOUNT_MAP"
    strict_accounts = True

    def __init__(self, token: str, organization_id: str, domain: str = "in",
                 accounts: Optional[Dict[str, Any]] = None, transport: Optional[Transport] = None):
        super().__init__(transport, accounts)
        if not token:
            raise ConnectorError("Zoho Books needs the environment variable ZOHO_BOOKS_TOKEN")
        if not str(organization_id or "").isdigit():
            raise ConnectorError("ZOHO_BOOKS_ORG must be the numeric organization id")
        domain = (domain or "in").strip().lower()
        if domain not in DOMAINS:
            raise ConnectorError(f"ZOHO_BOOKS_DOMAIN must be one of {', '.join(DOMAINS)}")
        self.base = f"https://www.zohoapis.{domain}/books/v3"
        self.org = str(organization_id)
        self._headers = {"Authorization": f"Zoho-oauthtoken {token}", "Accept": "application/json",
                         "Content-Type": "application/json"}

    @classmethod
    def from_env(cls, env: Mapping[str, str], transport: Optional[Transport] = None) -> "ZohoBooks":
        v = need(env, cls.label, "ZOHO_BOOKS_TOKEN", "ZOHO_BOOKS_ORG")
        return cls(v["ZOHO_BOOKS_TOKEN"], v["ZOHO_BOOKS_ORG"], str(env.get("ZOHO_BOOKS_DOMAIN") or "in"),
                   account_map(env, cls.map_env), transport)

    def _call(self, method: str, path: str, body: Any = None, **params: Any) -> Dict[str, Any]:
        query = urllib.parse.urlencode(dict({"organization_id": self.org}, **params))
        out = self.transport(method, f"{self.base}{path}?{query}", dict(self._headers), body)
        if not isinstance(out, dict):
            raise ConnectorError("Zoho Books sent an answer Office can't read")
        if out.get("code", 0) not in (0, "0"):
            raise ConnectorError(f"Zoho Books said: {out.get('message') or out.get('code')}")
        return out

    def _list(self, path: str, key: str, since: Any) -> List[Dict[str, Any]]:
        start = since_date(since)
        rows: List[Dict[str, Any]] = []
        for page in range(1, MAX_PAGES + 1):
            params: Dict[str, Any] = {"page": page, "per_page": 200}
            if start:
                params["date_start"] = start.isoformat()
            out = self._call("GET", path, **params)
            rows.extend(out.get(key) or [])
            if not (out.get("page_context") or {}).get("has_more_page"):
                break
        return rows

    def _docs(self, kind: str, rows: List[Dict[str, Any]], since: Any) -> List[Document]:
        out = []
        for r in rows:
            if str(r.get("status", "")).lower() in SKIP_STATUS:
                continue
            number = r.get("invoice_number") if kind == "invoice" else r.get("bill_number")
            party = r.get("customer_name") if kind == "invoice" else r.get("vendor_name")
            tax = r.get("tax_total")
            out.append(make_doc(kind, number=number, party=party, issued=r.get("date"),
                                due=r.get("due_date"), total=r.get("total"), tax=tax or 0,
                                taxable=r.get("sub_total") if tax not in (None, "") else None,
                                balance=r.get("balance"), gstin=r.get("gst_no", ""),
                                extra={"app": self.name, "id": str(r.get("invoice_id") or r.get("bill_id") or ""),
                                       "status": r.get("status", "")}))
        return keep_since(out, since_date(since))

    def fetch_invoices(self, since: Any = None) -> List[Document]:
        return self._docs("invoice", self._list("/invoices", "invoices", since), since)

    def fetch_bills(self, since: Any = None) -> List[Document]:
        return self._docs("bill", self._list("/bills", "bills", since), since)

    def journal_body(self, v: Voucher) -> Dict[str, Any]:
        self.ready(v)
        lines = [{"account_id": str(self.account(l.account)),
                  "debit_or_credit": "debit" if l.amount > 0 else "credit",
                  "amount": money(abs(l.amount)), "description": v.narration[:500]} for l in v.legs]
        body: Dict[str, Any] = {"journal_date": v.when.isoformat(), "notes": v.narration[:500],
                                "line_items": lines}
        if v.ref:
            body["reference_number"] = v.ref[:100]
        return body

    def push_voucher(self, v: Voucher) -> Dict[str, Any]:
        out = self._call("POST", "/journals", self.journal_body(v))
        journal = out.get("journal") or {}
        return {"app": self.name, "id": str(journal.get("journal_id", "")),
                "number": str(journal.get("entry_number", ""))}
