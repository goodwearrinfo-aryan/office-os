"""SAP Business One connector – thin wrapper around the SAP B1 Service Layer."""

from __future__ import annotations

import json
from datetime import date
from typing import Any, Dict, Optional

from .. import checks, accounting, ledger
from ..accounting import parse_amount, parse_date, money, money_text, to_paise
from ..ledger import Document, Voucher, VoucherLine
from .base import (
    Connector,
    ConnectorError,
    require_url,
    same_host,
    http_json,
    http_text,
    need,
    account_map,
    to_date,
    since_date,
    MAX_PAGES,
)

# ---------------------------------------------------------------------------
# SapB1 connector
# ---------------------------------------------------------------------------

class SapB1(Connector):
    """Connector for SAP Business One (Service Layer)."""

    name = "sap_b1"
    label = "SAP Business One"
    map_env = "SAP_B1_ACCOUNT_MAP"
    strict_accounts = True

    def __init__(self, env: Dict[str, str]) -> None:
        # Validate required environment variables
        required = need(env, "SAP Business One", "SAP_B1_URL", "SAP_B1_COMPANY",
                        "SAP_B1_USER", "SAP_B1_PASSWORD")
        self.url = require_url(required["SAP_B1_URL"], "SAP_B1_URL")
        self.company = required["SAP_B1_COMPANY"]
        self.user = required["SAP_B1_USER"]
        self.password = required["SAP_B1_PASSWORD"]
        self.account_map = account_map(env, "SAP_B1_ACCOUNT_MAP")
        self.strict_accounts = True
        self._session_id: Optional[str] = None

    # -----------------------------------------------------------------------
    # Login
    # -----------------------------------------------------------------------
    def login(self) -> None:
        """Obtain a session token and store it for subsequent calls."""
        login_url = f"{self.url}/Login"
        body = {
            "CompanyDB": self.company,
            "UserName": self.user,
            "Password": self.password,
        }
        resp = http_json("POST", login_url, {}, body)
        self._session_id = resp.get("SessionId")
        if not self._session_id:
            raise ConnectorError("login failed – no session token received")

    # -----------------------------------------------------------------------
    # Helper: build request headers (adds cookie when logged in)
    # -----------------------------------------------------------------------
    def _headers(self) -> Dict[str, str]:
        hdrs = {}
        if self._session_id:
            hdrs["Cookie"] = f"B1SESSION={self._session_id}"
        return hdrs

    # -----------------------------------------------------------------------
    # Fetch invoices
    # -----------------------------------------------------------------------
    def fetch_invoices(self, since: Optional[Any]) -> list[Document]:
        """Retrieve invoices (documents) newer than *since*."""
        since_date_val = since_date(since)
        endpoint = f"{self.url}/Invoices"
        params: Dict[str, Any] = {
            "$select": "DocEntry,DocNum,CardName,DocDate,DocDueDate,DocTotal,VatSum,PaidToDate,Cancelled",
            "$filter": "DocDate ge '2000-01-01'"  # placeholder; will be refined below
        }
        if since_date_val:
            params["$filter"] = f"DocDate ge '{since_date_val.isoformat()}'"

        docs: list[Document] = []
        url: Optional[str] = endpoint
        page_count = 0

        while url and page_count < MAX_PAGES:
            # Ensure next page stays on the same host
            url = same_host(url, self.url)

            resp = http_json("GET", url, self._headers(), params)
            for rec in resp.get("value", []):
                # Skip cancelled invoices
                if rec.get("Cancelled") == "tYES":
                    continue
                docs.append(self._doc_to_document(rec))

            # Pagination handling
            url = resp.get("odata", {}).get("nextLink")
            page_count += 1

        return docs

    # -----------------------------------------------------------------------
    # Fetch bills (purchase invoices)
    # -----------------------------------------------------------------------
    def fetch_bills(self, since: Optional[Any]) -> list[Document]:
        """Retrieve purchase invoices (bills) newer than *since*."""
        since_date_val = since_date(since)
        endpoint = f"{self.url}/PurchaseInvoices"
        params: Dict[str, Any] = {
            "$select": "DocEntry,DocNum,CardName,DocDate,DocDueDate,DocTotal,VatSum,PaidToDate,Cancelled",
            "$filter": "DocDate ge '2000-01-01'"
        }
        if since_date_val:
            params["$filter"] = f"DocDate ge '{since_date_val.isoformat()}'"

        docs: list[Document] = []
        url: Optional[str] = endpoint
        page_count = 0

        while url and page_count < MAX_PAGES:
            url = same_host(url, self.url)

            resp = http_json("GET", url, self._headers(), params)
            for rec in resp.get("value", []):
                if rec.get("Cancelled") == "tYES":
                    continue
                docs.append(self._doc_to_document(rec))

            url = resp.get("odata", {}).get("nextLink")
            page_count += 1

        return docs

    # -----------------------------------------------------------------------
    # Document conversion
    # -----------------------------------------------------------------------
    def _doc_to_document(self, rec: Dict[str, Any]) -> Document:
        """Convert a raw SAP B1 record into a Document instance."""
        number = rec["DocNum"]
        party = rec["CardName"]
        doc_date = to_date(rec["DocDate"])
        total_paise = to_paise(rec["DocTotal"])
        tax_paise = to_paise(rec["VatSum"])
        paid_paise = to_paise(rec["PaidToDate"])
        cancelled = rec.get("Cancelled") == "tYES"

        # The `kind` argument distinguishes invoice from bill.
        kind = "Invoice" if rec.get("DocEntry") else "Bill"  # fallback; adjust as needed
        return make_doc(
            kind,
            number=number,
            party=party,
            date=doc_date,
            total=total_paise,
            tax=tax_paise,
            paid=paid_paise,
            cancelled=cancelled,
            extra=rec.get("DocEntry"),
        )

    # -----------------------------------------------------------------------
    # Voucher push
    # -----------------------------------------------------------------------
    def ready(self, voucher: Voucher) -> None:
        """Ensure the connector is ready to push a voucher (e.g., logged in)."""
        if self._session_id is None:
            raise ConnectorError("connector not logged in – call login() first")

    def push_voucher(self, voucher: Voucher) -> Dict[str, str]:
        """Push a voucher to SAP Business One as a journal entry."""
        self.ready(voucher)

        # Build journal entry payload
        payload = {
            "ReferenceDate": to_date(voucher.date).isoformat(),
            "Memo": voucher.narration[:50],
            "JournalEntryLines": [],
        }

        for line in voucher.lines:
            account_name = line.account
            account_code = self.account_map.get(account_name)
            if account_code is None:
                raise ConnectorError(f"account {account_name!r} not mapped")
            payload["JournalEntryLines"].append(
                {
                    "AccountCode": account_code,
                    "Debit": line.debit,
                    "Credit": line.credit,
                    "LineMemo": line.narration,
                }
            )

        # Perform POST
        post_url = f"{self.url}/JournalEntries"
        resp = http_json("POST", post_url, self._headers(), payload)

        # Expected response contains the app‑generated document number (JdtNum)
        jdt_num = resp.get("DocEntry")  # typical field name; adjust if needed
        if not jdt_num:
            raise ConnectorError("failed to obtain JdtNum from journal entry response")
        return {"app": "SAP_B1", "id": str(jdt_num)}
