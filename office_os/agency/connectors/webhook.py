"""A bridge to any ERP that Office has no direct connector for.

SAP, NetSuite, Sage and the rest are reached through an automation tool the
owner already runs (n8n, Zapier, Make): Office POSTs JSON to one https
webhook, and the flow on the other side talks to the ERP.

  push   {"event": "voucher", "voucher": {...}, "units": "paise"}
         the voucher as Office keeps it: legs in paise, debit positive.
         The flow answers {"id": "<the ERP's id>"}.
  fetch  {"event": "fetch", "kind": "invoice" | "bill", "since": "YYYY-MM-DD"}
         The flow answers {"documents": [{"number", "party", "issued", "due",
         "total", "tax", "taxable", "paid", "gstin"}, ...]} with amounts in
         rupees, or {"units": "paise", "documents": [...]} with paise.

Environment: ERP_WEBHOOK_URL (https), ERP_WEBHOOK_SECRET (optional, sent as
X-Office-Secret so the flow can tell the call is Office's) and
ERP_WEBHOOK_NAME (optional label, such as "SAP").
"""
from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional

from ..ledger import Document, Voucher
from .base import (ConnectorError, Connector, Transport, keep_since, make_doc, money_text, need,
                   require_url, since_date)


class Webhook(Connector):
    name = "webhook"
    label = "ERP webhook"

    def __init__(self, url: str, secret: str = "", erp: str = "", transport: Optional[Transport] = None):
        super().__init__(transport)
        self.url = require_url(url, "ERP_WEBHOOK_URL")
        self._secret = secret
        self.erp = erp

    @classmethod
    def from_env(cls, env: Mapping[str, str], transport: Optional[Transport] = None) -> "Webhook":
        v = need(env, cls.label, "ERP_WEBHOOK_URL")
        return cls(v["ERP_WEBHOOK_URL"], str(env.get("ERP_WEBHOOK_SECRET") or ""),
                   str(env.get("ERP_WEBHOOK_NAME") or ""), transport)

    def _post(self, body: Dict[str, Any]) -> Any:
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self._secret:
            headers["X-Office-Secret"] = self._secret
        if self.erp:
            body = dict(body, erp=self.erp)
        return self.transport("POST", self.url, headers, body)

    def push_voucher(self, v: Voucher) -> Dict[str, Any]:
        self.ready(v)
        out = self._post({"event": "voucher", "voucher": v.to_dict(), "units": "paise"})
        if not isinstance(out, dict):
            raise ConnectorError("the ERP webhook sent an answer Office can't read")
        if out.get("error"):
            raise ConnectorError(f"the ERP webhook said: {str(out['error'])[:300]}")
        return {"app": self.name, "id": str(out.get("id", "")), "erp": self.erp}

    def _fetch(self, kind: str, since: Any) -> List[Document]:
        start = since_date(since)
        out = self._post({"event": "fetch", "kind": kind, "since": start.isoformat() if start else None})
        paise = isinstance(out, dict) and out.get("units") == "paise"
        rows = out.get("documents") if isinstance(out, dict) else out
        if not isinstance(rows, list):
            raise ConnectorError("the ERP webhook should answer {\"documents\": [...]}")
        docs = []
        for r in rows:
            if not isinstance(r, dict):
                continue
            amount = (lambda x: money_text(int(x)) if paise and x not in (None, "") else x)  # noqa: E731
            docs.append(make_doc(kind, number=r.get("number"), party=r.get("party"),
                                 issued=r.get("issued") or r.get("date"), due=r.get("due") or None,
                                 total=amount(r.get("total")), tax=amount(r.get("tax")) or 0,
                                 taxable=amount(r.get("taxable")), paid=amount(r.get("paid")),
                                 gstin=r.get("gstin") or "",
                                 extra={"app": self.erp or self.name, "id": str(r.get("id", ""))}))
        return keep_since(docs, start)

    def fetch_invoices(self, since: Any = None) -> List[Document]:
        return self._fetch("invoice", since)

    def fetch_bills(self, since: Any = None) -> List[Document]:
        return self._fetch("bill", since)

