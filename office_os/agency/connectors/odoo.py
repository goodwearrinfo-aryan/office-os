"""Odoo, through its external JSON-RPC endpoint (/jsonrpc).

Logs in with service "common" / method "login", then calls service "object" /
method "execute_kw" on account.move. Reads posted moves with move_type
out_invoice (invoices) and in_invoice (vendor bills); writes one move with
move_type "entry" whose line_ids are (0, 0, {account_id, debit, credit})
commands. Odoo keeps a new entry as a draft; the owner posts it in Odoo.

Environment: ODOO_URL (https), ODOO_DB, ODOO_USER, ODOO_API_KEY,
ODOO_ACCOUNT_MAP (JSON of Office account name -> Odoo account id; every leg
needs one) and ODOO_JOURNAL_ID (optional, the miscellaneous journal's id).
"""
from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional

from ..ledger import Document, Voucher
from .base import (MAX_PAGES, ConnectorError, Connector, Transport, account_map, keep_since, make_doc,
                   money, need, require_url, since_date)

MOVE_FIELDS = ["name", "ref", "partner_id", "invoice_date", "invoice_date_due", "amount_untaxed",
               "amount_tax", "amount_total", "amount_residual", "state", "move_type"]
PAGE = 500


def _int_id(value: Any, what: str) -> int:
    if isinstance(value, bool):
        raise ConnectorError(f"{what} must be an Odoo id number")
    if isinstance(value, int):
        return value
    if str(value).strip().isdigit():
        return int(str(value).strip())
    raise ConnectorError(f"{what} must be an Odoo id number, not {value!r}")


class Odoo(Connector):
    name = "odoo"
    label = "Odoo"
    map_env = "ODOO_ACCOUNT_MAP"
    strict_accounts = True

    def __init__(self, url: str, db: str, user: str, api_key: str, accounts: Optional[Dict[str, Any]] = None,
                 journal_id: Any = None, transport: Optional[Transport] = None):
        super().__init__(transport, accounts)
        self.endpoint = require_url(url, "ODOO_URL") + "/jsonrpc"
        if not (db and user and api_key):
            raise ConnectorError("Odoo needs ODOO_DB, ODOO_USER and ODOO_API_KEY")
        self.db, self.user, self._key = db, user, api_key
        self.journal_id = _int_id(journal_id, "ODOO_JOURNAL_ID") if journal_id not in (None, "") else None
        self._uid: Optional[int] = None
        self._n = 0

    @classmethod
    def from_env(cls, env: Mapping[str, str], transport: Optional[Transport] = None) -> "Odoo":
        v = need(env, cls.label, "ODOO_URL", "ODOO_DB", "ODOO_USER", "ODOO_API_KEY")
        return cls(v["ODOO_URL"], v["ODOO_DB"], v["ODOO_USER"], v["ODOO_API_KEY"],
                   account_map(env, cls.map_env), env.get("ODOO_JOURNAL_ID") or None, transport)

    def _rpc(self, service: str, method: str, args: List[Any]) -> Any:
        self._n += 1
        body = {"jsonrpc": "2.0", "method": "call",
                "params": {"service": service, "method": method, "args": args}, "id": self._n}
        out = self.transport("POST", self.endpoint, {"Content-Type": "application/json",
                                                     "Accept": "application/json"}, body)
        if not isinstance(out, dict):
            raise ConnectorError("Odoo sent an answer Office can't read")
        if out.get("error"):
            err = out["error"]
            msg = (err.get("data") or {}).get("message") or err.get("message") or "error"
            raise ConnectorError(f"Odoo said: {msg}")
        return out.get("result")

    def uid(self) -> int:
        if self._uid is None:
            uid = self._rpc("common", "login", [self.db, self.user, self._key])
            if not uid or isinstance(uid, bool):
                raise ConnectorError("Odoo refused the login; check ODOO_DB, ODOO_USER and ODOO_API_KEY")
            self._uid = int(uid)
        return self._uid

    def execute(self, model: str, method: str, args: List[Any], kwargs: Optional[Dict[str, Any]] = None) -> Any:
        return self._rpc("object", "execute_kw", [self.db, self.uid(), self._key, model, method, args,
                                                  kwargs or {}])

    def _moves(self, move_type: str, since: Any) -> List[Dict[str, Any]]:
        start = since_date(since)
        domain: List[Any] = [["move_type", "=", move_type], ["state", "=", "posted"]]
        if start:
            domain.append(["invoice_date", ">=", start.isoformat()])
        rows: List[Dict[str, Any]] = []
        for page in range(MAX_PAGES):
            got = self.execute("account.move", "search_read", [domain],
                               {"fields": MOVE_FIELDS, "limit": PAGE, "offset": page * PAGE,
                                "order": "invoice_date asc, id asc"}) or []
            rows.extend(got)
            if len(got) < PAGE:
                break
        return rows

    def _docs(self, kind: str, rows: List[Dict[str, Any]], since: Any) -> List[Document]:
        out = []
        for r in rows:
            partner = r.get("partner_id")
            party = partner[1] if isinstance(partner, (list, tuple)) and len(partner) > 1 else ""
            ref = r.get("ref") or ""
            number = (ref or r.get("name")) if kind == "bill" else r.get("name")
            out.append(make_doc(kind, number=number, party=party, issued=r.get("invoice_date"),
                                due=r.get("invoice_date_due") or None, total=r.get("amount_total"),
                                tax=r.get("amount_tax") or 0, taxable=r.get("amount_untaxed"),
                                balance=r.get("amount_residual"),
                                extra={"app": self.name, "id": str(r.get("id", "")), "name": r.get("name") or "",
                                       "ref": ref or ""}))
        return keep_since(out, since_date(since))

    def fetch_invoices(self, since: Any = None) -> List[Document]:
        return self._docs("invoice", self._moves("out_invoice", since), since)

    def fetch_bills(self, since: Any = None) -> List[Document]:
        return self._docs("bill", self._moves("in_invoice", since), since)

    def entry_values(self, v: Voucher) -> Dict[str, Any]:
        self.ready(v)
        lines = []
        for l in v.legs:
            lines.append([0, 0, {"account_id": _int_id(self.account(l.account), f"the Odoo account for {l.account}"),
                                 "name": v.narration[:256],
                                 "debit": money(l.amount) if l.amount > 0 else 0.0,
                                 "credit": money(-l.amount) if l.amount < 0 else 0.0}])
        values: Dict[str, Any] = {"move_type": "entry", "date": v.when.isoformat(),
                                  "ref": (v.ref or v.narration)[:256], "line_ids": lines}
        if self.journal_id is not None:
            values["journal_id"] = self.journal_id
        return values

    def push_voucher(self, v: Voucher) -> Dict[str, Any]:
        new_id = self.execute("account.move", "create", [self.entry_values(v)])
        if isinstance(new_id, list):
            new_id = new_id[0] if new_id else None
        if not new_id:
            raise ConnectorError("Odoo didn't return the new entry's id")
        return {"app": self.name, "id": str(new_id), "state": "draft"}
