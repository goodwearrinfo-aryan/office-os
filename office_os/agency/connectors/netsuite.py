"""Oracle NetSuite, REST web services (SuiteQL to read, record API to write).

Reads with SuiteQL: CustInvc is a sales invoice, VendBill a bill. Dates are
asked for as YYYY-MM-DD with TO_CHAR, because NetSuite otherwise answers in
each user's own date format. Voided transactions are skipped. Tax is not read
(NetSuite keeps it on lines or in SuiteTax), so a document's taxable amount is
its total; Office's GST checks work from the GST returns instead.

Writes one journalEntry. NetSuite answers a new record with no body, only a
Location header, so every journal carries an externalId made from the
voucher: NetSuite refuses a second journal with the same externalId (a resend
can't post twice), and Office finds the new journal's id by that externalId.

Environment: NETSUITE_ACCOUNT (the account id, such as 1234567 or
1234567_SB1 for a sandbox), NETSUITE_TOKEN (an OAuth 2.0 access token),
NETSUITE_ACCOUNT_MAP (JSON of Office account name -> NetSuite account
internal id; every leg needs one), NETSUITE_SUBSIDIARY (the subsidiary
internal id, needed on OneWorld accounts).
"""
from __future__ import annotations

import hashlib
import re
from typing import Any, Dict, List, Mapping, Optional

from ..ledger import Document, Voucher
from .base import (MAX_PAGES, ConnectorError, Connector, Transport, account_map, keep_since, make_doc,
                   money, need, since_date)

PAGE = 1000
KINDS = {"invoice": "CustInvc", "bill": "VendBill"}


def host_for(account: str) -> str:
    """'1234567_SB1' -> '1234567-sb1.suitetalk.api.netsuite.com'."""
    acc = str(account or "").strip()
    if not re.match(r"^[0-9A-Za-z_]{3,40}$", acc):
        raise ConnectorError("NETSUITE_ACCOUNT must be the NetSuite account id, such as 1234567 or 1234567_SB1")
    return f"{acc.lower().replace('_', '-')}.suitetalk.api.netsuite.com"


def external_id(v: Voucher) -> str:
    """The same voucher always gives the same id, so NetSuite refuses a second copy."""
    raw = "|".join([v.when.isoformat(), v.kind, v.ref, v.party, v.narration] +
                   [f"{l.account}:{l.amount}" for l in v.legs])
    return "office-" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


class NetSuite(Connector):
    name = "netsuite"
    label = "NetSuite"
    map_env = "NETSUITE_ACCOUNT_MAP"
    strict_accounts = True

    def __init__(self, account: str, token: str, accounts: Optional[Dict[str, Any]] = None,
                 subsidiary: str = "", transport: Optional[Transport] = None):
        super().__init__(transport, accounts)
        if not token:
            raise ConnectorError("NetSuite needs the environment variable NETSUITE_TOKEN")
        sub = str(subsidiary or "").strip()
        if sub and not sub.isdigit():
            raise ConnectorError("NETSUITE_SUBSIDIARY must be the subsidiary's internal id (a number)")
        bad = [k for k, val in self.accounts.items() if not str(val).strip().isdigit()]
        if bad:
            raise ConnectorError(f"NETSUITE_ACCOUNT_MAP needs NetSuite internal ids (numbers) for: {', '.join(bad)}")
        self.subsidiary = sub
        self.base = f"https://{host_for(account)}/services/rest"
        self._headers = {"Authorization": f"Bearer {token}", "Accept": "application/json",
                         "Content-Type": "application/json"}

    @classmethod
    def from_env(cls, env: Mapping[str, str], transport: Optional[Transport] = None) -> "NetSuite":
        v = need(env, cls.label, "NETSUITE_ACCOUNT", "NETSUITE_TOKEN")
        return cls(v["NETSUITE_ACCOUNT"], v["NETSUITE_TOKEN"], account_map(env, cls.map_env),
                   str(env.get("NETSUITE_SUBSIDIARY") or ""), transport)

    def _call(self, method: str, path: str, body: Any = None, extra: Optional[Dict[str, str]] = None) -> Any:
        headers = dict(self._headers, **(extra or {}))
        return self.transport(method, f"{self.base}{path}", headers, body)

    def suiteql(self, q: str) -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        for page in range(MAX_PAGES):
            out = self._call("POST", f"/query/v1/suiteql?limit={PAGE}&offset={page * PAGE}", {"q": q},
                             {"Prefer": "transient"})
            if not isinstance(out, dict):
                raise ConnectorError("NetSuite sent an answer Office can't read")
            rows.extend(out.get("items") or [])
            if not out.get("hasMore"):
                break
        return rows

    def query_for(self, kind: str, since: Any) -> str:
        start = since_date(since)
        q = ("SELECT t.id, t.tranid, TO_CHAR(t.trandate, 'YYYY-MM-DD') AS trandate, "
             "TO_CHAR(t.duedate, 'YYYY-MM-DD') AS duedate, t.foreigntotal, t.foreignamountunpaid, "
             "BUILTIN.DF(t.entity) AS party, BUILTIN.DF(t.currency) AS currency, BUILTIN.DF(t.status) AS status "
             f"FROM transaction t WHERE t.type = '{KINDS[kind]}' AND t.voided = 'F'")
        if start:
            q += f" AND t.trandate >= TO_DATE('{start.isoformat()}', 'YYYY-MM-DD')"
        return q + " ORDER BY t.trandate, t.id"

    def _docs(self, kind: str, since: Any) -> List[Document]:
        out = []
        for r in self.suiteql(self.query_for(kind, since)):
            total = r.get("foreigntotal") or 0
            out.append(make_doc(kind, number=r.get("tranid") or r.get("id") or "", party=r.get("party", ""),
                                issued=r.get("trandate"), due=r.get("duedate") or None, total=total,
                                tax=0, taxable=total, balance=r.get("foreignamountunpaid"),
                                extra={"app": self.name, "id": str(r.get("id", "")),
                                       "status": r.get("status", ""), "currency": r.get("currency", "")}))
        return keep_since(out, since_date(since))

    def fetch_invoices(self, since: Any = None) -> List[Document]:
        return self._docs("invoice", since)

    def fetch_bills(self, since: Any = None) -> List[Document]:
        return self._docs("bill", since)

    def journal_body(self, v: Voucher) -> Dict[str, Any]:
        self.ready(v)
        memo = v.narration if not v.ref else f"{v.narration} ({v.ref})"
        lines = []
        for l in v.legs:
            line: Dict[str, Any] = {"account": {"id": str(self.account(l.account))}, "memo": memo[:999]}
            line["debit" if l.amount > 0 else "credit"] = money(abs(l.amount))
            lines.append(line)
        body: Dict[str, Any] = {"externalId": external_id(v), "tranDate": v.when.isoformat(),
                                "memo": memo[:999], "line": {"items": lines}}
        if self.subsidiary:
            body["subsidiary"] = {"id": self.subsidiary}
        return body

    def push_voucher(self, v: Voucher) -> Dict[str, Any]:
        body = self.journal_body(v)
        self._call("POST", "/record/v1/journalEntry", body)
        found = self.suiteql(f"SELECT t.id FROM transaction t WHERE t.externalid = '{body['externalId']}'")
        if not found:
            raise ConnectorError("NetSuite took the journal but Office couldn't find it by its externalId; "
                                 "look in NetSuite before sending it again")
        return {"app": self.name, "id": str(found[0].get("id", "")), "external_id": body["externalId"]}
