"""ERPNext (Frappe), through its REST resource API.

Reads submitted Sales Invoice and Purchase Invoice records
(GET /api/resource/<doctype>); writes a Journal Entry
(POST /api/resource/Journal Entry) whose accounts rows carry
debit_in_account_currency or credit_in_account_currency. A new entry is a
draft (docstatus 0); the owner submits it in ERPNext.

Environment: ERPNEXT_URL (https), ERPNEXT_KEY and ERPNEXT_SECRET (an API key
pair, sent as "token KEY:SECRET"), ERPNEXT_COMPANY (optional) and
ERPNEXT_ACCOUNT_MAP (JSON of Office account name -> ERPNext account name, such
as "Sales - GW"; a leg without one is sent under its own name).
"""
from __future__ import annotations

import json
import urllib.parse
from typing import Any, Dict, List, Mapping, Optional

from ..ledger import Document, Voucher
from .base import (MAX_PAGES, ConnectorError, Connector, Transport, account_map, keep_since, make_doc,
                   money, need, require_url, since_date)

PAGE = 500
SALES_FIELDS = ["name", "customer", "customer_name", "posting_date", "due_date", "net_total",
                "total_taxes_and_charges", "grand_total", "outstanding_amount", "tax_id", "status"]
PURCHASE_FIELDS = ["name", "supplier", "supplier_name", "bill_no", "bill_date", "posting_date", "due_date",
                   "net_total", "total_taxes_and_charges", "grand_total", "outstanding_amount", "tax_id",
                   "status"]


class ERPNext(Connector):
    name = "erpnext"
    label = "ERPNext"
    map_env = "ERPNEXT_ACCOUNT_MAP"

    def __init__(self, url: str, key: str, secret: str, company: str = "",
                 accounts: Optional[Dict[str, Any]] = None, transport: Optional[Transport] = None):
        super().__init__(transport, accounts)
        self.base = require_url(url, "ERPNEXT_URL")
        if not (key and secret):
            raise ConnectorError("ERPNext needs ERPNEXT_KEY and ERPNEXT_SECRET")
        self.company = company
        self._headers = {"Authorization": f"token {key}:{secret}", "Accept": "application/json",
                         "Content-Type": "application/json"}

    @classmethod
    def from_env(cls, env: Mapping[str, str], transport: Optional[Transport] = None) -> "ERPNext":
        v = need(env, cls.label, "ERPNEXT_URL", "ERPNEXT_KEY", "ERPNEXT_SECRET")
        return cls(v["ERPNEXT_URL"], v["ERPNEXT_KEY"], v["ERPNEXT_SECRET"], str(env.get("ERPNEXT_COMPANY") or ""),
                   account_map(env, cls.map_env), transport)

    def resource_url(self, doctype: str, **params: Any) -> str:
        url = f"{self.base}/api/resource/{urllib.parse.quote(doctype)}"
        return url + (f"?{urllib.parse.urlencode(params)}" if params else "")

    def _call(self, method: str, url: str, body: Any = None) -> Dict[str, Any]:
        out = self.transport(method, url, dict(self._headers), body)
        if not isinstance(out, dict):
            raise ConnectorError("ERPNext sent an answer Office can't read")
        if out.get("exc_type") or out.get("exception"):
            raise ConnectorError(f"ERPNext said: {out.get('exception') or out.get('exc_type')}"[:300])
        return out

    def _list(self, doctype: str, fields: List[str], since: Any) -> List[Dict[str, Any]]:
        start = since_date(since)
        filters: List[Any] = [["docstatus", "=", 1]]
        if start:
            filters.append(["posting_date", ">=", start.isoformat()])
        if self.company:
            filters.append(["company", "=", self.company])
        rows: List[Dict[str, Any]] = []
        for page in range(MAX_PAGES):
            url = self.resource_url(doctype, fields=json.dumps(fields), filters=json.dumps(filters),
                                    order_by="posting_date asc", limit_start=page * PAGE,
                                    limit_page_length=PAGE)
            got = self._call("GET", url).get("data") or []
            rows.extend(got)
            if len(got) < PAGE:
                break
        return rows

    def _docs(self, kind: str, rows: List[Dict[str, Any]], since: Any) -> List[Document]:
        out = []
        for r in rows:
            if kind == "invoice":
                number, party = r.get("name"), r.get("customer_name") or r.get("customer")
            else:
                number, party = r.get("bill_no") or r.get("name"), r.get("supplier_name") or r.get("supplier")
            out.append(make_doc(kind, number=number, party=party,
                                issued=r.get("posting_date") if kind == "invoice"
                                else (r.get("bill_date") or r.get("posting_date")),
                                due=r.get("due_date") or None, total=r.get("grand_total"),
                                tax=r.get("total_taxes_and_charges") or 0, taxable=r.get("net_total"),
                                balance=r.get("outstanding_amount"), gstin=r.get("tax_id") or "",
                                extra={"app": self.name, "id": str(r.get("name", "")),
                                       "status": r.get("status", "")}))
        return keep_since(out, since_date(since))

    def fetch_invoices(self, since: Any = None) -> List[Document]:
        return self._docs("invoice", self._list("Sales Invoice", SALES_FIELDS, since), since)

    def fetch_bills(self, since: Any = None) -> List[Document]:
        return self._docs("bill", self._list("Purchase Invoice", PURCHASE_FIELDS, since), since)

    def journal_body(self, v: Voucher) -> Dict[str, Any]:
        self.ready(v)
        rows = [{"account": str(self.account(l.account)),
                 "debit_in_account_currency": money(l.amount) if l.amount > 0 else 0,
                 "credit_in_account_currency": money(-l.amount) if l.amount < 0 else 0} for l in v.legs]
        body: Dict[str, Any] = {"doctype": "Journal Entry", "voucher_type": "Journal Entry",
                                "posting_date": v.when.isoformat(), "user_remark": v.narration,
                                "accounts": rows}
        if v.ref:
            body.update(cheque_no=v.ref[:140], cheque_date=v.when.isoformat())
        if self.company:
            body["company"] = self.company
        return body

    def push_voucher(self, v: Voucher) -> Dict[str, Any]:
        out = self._call("POST", self.resource_url("Journal Entry"), self.journal_body(v))
        data = out.get("data") or {}
        if not data.get("name"):
            raise ConnectorError("ERPNext didn't return the new Journal Entry's name")
        return {"app": self.name, "id": str(data["name"]), "docstatus": data.get("docstatus", 0)}
