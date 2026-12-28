"""Connectors: Office reads from and writes to the owner's accounting app or ERP.

  tally             TallyPrime / Tally.ERP 9, over Tally's local XML server
  zoho_books        Zoho Books API v3 (India data centre by default)
  quickbooks        QuickBooks Online API v3
  xero              Xero Accounting API 2.0
  odoo              Odoo external JSON-RPC
  erpnext           ERPNext / Frappe REST
  business_central  Microsoft Dynamics 365 Business Central API v2.0
  netsuite          Oracle NetSuite REST web services (SuiteQL, journalEntry)
  sage              Sage Business Cloud Accounting API v3.1
  webhook           any other ERP (SAP and the rest) through an n8n,
                    Zapier or Make webhook

Each gives `fetch_invoices(since)`, `fetch_bills(since)` (lists of
`ledger.Document`) and `push_voucher(voucher)` (the app's id). Pushing is
never done on its own: `ask_push` puts it on the Approvals tab and
`push_approved` carries out an approved check once.

    conn = make("zoho_books", os.environ)
    check = ask_push(settings, "zoho_books", voucher)
    ... the owner says yes on the dashboard ...
    push_approved(settings, conn, check["id"])

Secrets are read from environment variables only and never logged.
"""
from __future__ import annotations

import os
from typing import Callable, Dict, Mapping, Optional, Type

from .base import PUSH_ACTION, Connector, ConnectorError, ask_push, push_approved
from .business_central import BusinessCentral
from .erpnext import ERPNext
from .netsuite import NetSuite
from .odoo import Odoo
from .quickbooks import QuickBooks
from .sage import Sage
from .tally import Tally, voucher_xml
from .webhook import Webhook
from .xero import Xero
from .zoho_books import ZohoBooks

CONNECTORS: Dict[str, Type[Connector]] = {
    "tally": Tally,
    "zoho_books": ZohoBooks,
    "quickbooks": QuickBooks,
    "xero": Xero,
    "odoo": Odoo,
    "erpnext": ERPNext,
    "business_central": BusinessCentral,
    "netsuite": NetSuite,
    "sage": Sage,
    "webhook": Webhook,
}
ALIASES = {"zoho": "zoho_books", "qbo": "quickbooks", "bc": "business_central", "dynamics": "business_central",
           "frappe": "erpnext", "tallyprime": "tally", "erp_webhook": "webhook",
           "oracle_netsuite": "netsuite", "sage_accounting": "sage", "sage_business_cloud": "sage"}


def canonical(name: str) -> str:
    key = str(name or "").strip().lower().replace("-", "_").replace(" ", "_")
    return ALIASES.get(key, key)


def make(name: str, env: Optional[Mapping[str, str]] = None, transport: Optional[Callable] = None) -> Connector:
    """Build a connector from environment variables (os.environ when env is None)."""
    key = canonical(name)
    if key not in CONNECTORS:
        raise ConnectorError(f"no connector called {name!r}; pick one of {', '.join(CONNECTORS)}")
    return CONNECTORS[key].from_env(os.environ if env is None else env, transport)


__all__ = ["CONNECTORS", "PUSH_ACTION", "Connector", "ConnectorError", "ask_push", "canonical", "make",
           "push_approved", "voucher_xml"]
