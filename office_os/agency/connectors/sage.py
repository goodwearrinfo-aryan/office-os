"""Sage Business Cloud Accounting, API v3.1.

Reads sales_invoices and purchase_invoices (voided ones skipped), following
the API's own $next links, which must stay on Sage's host. Writes one
journal, with each line's debit or credit in rupees and its ledger account id.

Environment: SAGE_TOKEN (an OAuth access token), SAGE_BUSINESS (the business
id, sent as the X-Business header), SAGE_ACCOUNT_MAP (JSON of Office account
name -> Sage ledger account id; every leg needs one).
"""
from __future__ import annotations

import re
import urllib.parse
from typing import Any, Dict, List, Mapping, Optional

from ..ledger import Document, Voucher
from .base import (MAX_PAGES, ConnectorError, Connector, Transport, account_map, keep_since, make_doc,
                   money, need, same_host, since_date)

BASE = "https://api.accounting.sage.com/v3.1"
PATHS = {"invoice": "/sales_invoices", "bill": "/purchase_invoices"}
SKIP_STATUS = ("VOID", "DRAFT")
PAGE = 200


class Sage(Connector):
    name = "sage"
    label = "Sage Accounting"
    map_env = "SAGE_ACCOUNT_MAP"
    strict_accounts = True

    def __init__(self, token: str, business: str, accounts: Optional[Dict[str, Any]] = None,
                 transport: Optional[Transport] = None):
        super().__init__(transport, accounts)
        if not token:
            raise ConnectorError("Sage Accounting needs the environment variable SAGE_TOKEN")
        if not re.match(r"^[0-9A-Za-z-]{6,64}$", str(business or "")):
            raise ConnectorError("SAGE_BUSINESS must be the Sage business id")
        self.base = BASE
        self._headers = {"Authorization": f"Bearer {token}", "X-Business": str(business),
                         "Accept": "application/json", "Content-Type": "application/json"}

    @classmethod
    def from_env(cls, env: Mapping[str, str], transport: Optional[Transport] = None) -> "Sage":
        v = need(env, cls.label, "SAGE_TOKEN", "SAGE_BUSINESS")
        return cls(v["SAGE_TOKEN"], v["SAGE_BUSINESS"], account_map(env, cls.map_env), transport)

    def _get(self, url: str) -> Dict[str, Any]:
        out = self.transport("GET", url, dict(self._headers), None)
        if not isinstance(out, dict):
            raise ConnectorError("Sage sent an answer Office can't read")
        return out

    def _rows(self, kind: str, since: Any) -> List[Dict[str, Any]]:
        params = {"attributes": "all", "items_per_page": PAGE}
        start = since_date(since)
        if start:
            params["from_date"] = start.isoformat()
        url = f"{BASE}{PATHS[kind]}?{urllib.parse.urlencode(params)}"
        rows: List[Dict[str, Any]] = []
        for _ in range(MAX_PAGES):
            out = self._get(url)
            rows.extend(out.get("$items") or [])
            nxt = out.get("$next")
            if not nxt:
                break
            url = same_host(nxt if str(nxt).startswith("https://") else BASE + str(nxt), BASE)
        return rows

    def _docs(self, kind: str, since: Any) -> List[Document]:
        out = []
        for r in self._rows(kind, since):
            status = str((r.get("status") or {}).get("id", "")).upper()
            if status in SKIP_STATUS:
                continue
            number = r.get("invoice_number") or r.get("vendor_reference") or r.get("displayed_as") or ""
            out.append(make_doc(kind, number=number, party=(r.get("contact") or {}).get("displayed_as", ""),
                                issued=r.get("date"), due=r.get("due_date") or None,
                                total=r.get("total_amount"), tax=r.get("tax_amount") or 0,
                                taxable=r.get("net_amount"), balance=r.get("outstanding_amount"),
                                extra={"app": self.name, "id": str(r.get("id", "")), "status": status,
                                       "currency": (r.get("currency") or {}).get("id", "")}))
        return keep_since(out, since_date(since))

    def fetch_invoices(self, since: Any = None) -> List[Document]:
        return self._docs("invoice", since)

    def fetch_bills(self, since: Any = None) -> List[Document]:
        return self._docs("bill", since)

    def journal_body(self, v: Voucher) -> Dict[str, Any]:
        self.ready(v)
        lines = [{"ledger_account_id": str(self.account(l.account)),
                  "debit": money(l.amount) if l.amount > 0 else 0,
                  "credit": money(-l.amount) if l.amount < 0 else 0,
                  "details": v.narration[:200]} for l in v.legs]
        return {"journal": {"date": v.when.isoformat(), "reference": (v.ref or v.kind)[:25],
                            "description": v.narration[:200], "journal_lines": lines}}

    def push_voucher(self, v: Voucher) -> Dict[str, Any]:
        out = self.transport("POST", f"{BASE}/journals", dict(self._headers), self.journal_body(v))
        if isinstance(out, list):  # Sage answers a refusal as a list of errors
            raise ConnectorError("Sage said: " + "; ".join(str(e.get("$message", e)) if isinstance(e, dict)
                                                         else str(e) for e in out))
        if not isinstance(out, dict) or not out.get("id"):
            raise ConnectorError("Sage didn't send back the new journal's id")
        return {"app": self.name, "id": str(out["id"])}
