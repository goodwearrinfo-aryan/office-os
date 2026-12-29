"""Tests for the SAP Business One connector – no network, no real keys."""
from __future__ import annotations

import json
from datetime import date
from unittest.mock import MagicMock

import pytest

from office_os.agency.connectors.sap_b1 import SapB1
from office_os.agency.connectors.base import ConnectorError
from office_os.agency.ledger import Voucher


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _env(**overrides):
    """Return a minimal valid env dict, with optional overrides."""
    base = {
        "SAP_B1_URL": "https://sap.example.com:50000/b1s/v1",
        "SAP_B1_COMPANY": "SBODemo",
        "SAP_B1_USER": "manager",
        "SAP_B1_PASSWORD": "S3cr3t!",
        "SAP_B1_ACCOUNT_MAP": json.dumps({"Bank": "120", "Sales": "4000"}),
    }
    base.update(overrides)
    return base


def _login_response(session_id="abc123"):
    return {"SessionId": session_id}


def _invoices_page(docs, next_link=None):
    page = {"value": docs}
    if next_link:
        page["odata"] = {"nextLink": next_link}
    return page


def _make_voucher():
    """A simple voucher with two lines for testing push_voucher."""
    from office_os.agency.ledger import VoucherLine
    lines = [
        VoucherLine(account="Bank", debit=118050, credit=0, narration="Received"),
        VoucherLine(account="Sales", debit=0, credit=118050, narration="Invoice"),
    ]
    return Voucher(
        date=date(2024, 6, 15),
        narration="Payment received",
        lines=lines,
    )


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def office(tmp_path):
    """Minimal Office Settings object (mock)."""
    settings = MagicMock()
    settings.data_dir = tmp_path
    return settings


@pytest.fixture()
def transport():
    """A fake transport callable that records calls and returns canned responses."""
    calls = []
    responses = []

    def fake(method, url, headers, body):
        calls.append({"method": method, "url": url, "headers": dict(headers), "body": body})
        if responses:
            return responses.pop(0)
        return {}

    fake.calls = calls
    fake.responses = responses
    return fake


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestSapB1Init:
    """Connector initialisation and environment validation."""

    def test_name_and_label(self):
        c = SapB1(_env())
        assert c.name == "sap_b1"
        assert c.label == "SAP Business One"

    def test_map_env(self):
        c = SapB1(_env())
        assert c.map_env == "SAP_B1_ACCOUNT_MAP"

    def test_strict_accounts(self):
        c = SapB1(_env())
        assert c.strict_accounts is True

    def test_missing_env_names(self):
        """When required env vars are missing, the error names them."""
        env = _env()
        del env["SAP_B1_PASSWORD"]
        with pytest.raises(ConnectorError, match="SAP_B1_PASSWORD"):
            SapB1(env)

    def test_missing_multiple_env(self):
        env = _env()
        del env["SAP_B1_USER"]
        del env["SAP_B1_COMPANY"]
        with pytest.raises(ConnectorError) as exc_info:
            SapB1(env)
        msg = str(exc_info.value)
        assert "SAP_B1_USER" in msg
        assert "SAP_B1_COMPANY" in msg

    def test_http_refused(self):
        """Non-https URL is rejected."""
        env = _env(SAP_B1_URL="http://sap.example.com/b1s/v1")
        with pytest.raises(ConnectorError, match="https"):
            SapB1(env)

    def test_url_stored_without_trailing_slash(self):
        env = _env(SAP_B1_URL="https://sap.example.com:50000/b1s/v1/")
        c = SapB1(env)
        assert not c.url.endswith("/")


class TestLogin:
    """Login flow and session cookie handling."""

    def test_login_sets_cookie(self, transport):
        transport.responses.append(_login_response("sess42"))
        c = SapB1(_env(), transport=transport)
        c.login()
        # First call is POST .../Login
        call = transport.calls[0]
        assert call["method"] == "POST"
        assert call["url"].endswith("/Login")
        body = call["body"]
        assert body["CompanyDB"] == "SBODemo"
        assert body["UserName"] == "manager"
        assert body["Password"] == "S3cr3t!"

    def test_session_id_stored(self, transport):
        transport.responses.append(_login_response("sess99"))
        c = SapB1(_env(), transport=transport)
        c.login()
        assert c._session_id == "sess99"

    def test_cookie_header_on_subsequent_calls(self, transport):
        transport.responses.append(_login_response("sess77"))
        transport.responses.append({"value": []})
        c = SapB1(_env(), transport=transport)
        c.login()
        c.fetch_invoices(None)
        # The second call (GET /Invoices) should carry the cookie
        call = transport.calls[1]
        assert "B1SESSION=sess77" in call["headers"].get("Cookie", "")


class TestFetchInvoices:
    """fetch_invoices reads GET /Invoices with correct params."""

    def test_basic_fetch(self, transport):
        transport.responses.append(_login_response("s1"))
        doc = {
            "DocEntry": 1,
            "DocNum": 101,
            "CardName": "Acme Corp",
            "DocDate": "2024-06-01",
            "DocDueDate": "2024-06-30",
            "DocTotal": 1180.50,
            "VatSum": 180.50,
            "PaidToDate": 0,
            "Cancelled": "tNO",
        }
        transport.responses.append(_invoices_page([doc]))
        c = SapB1(_env(), transport=transport)
        c.login()
        docs = c.fetch_invoices(None)
        assert len(docs) == 1
        assert docs[0].number == 101
        assert docs[0].party == "Acme Corp"

    def test_filter_with_since(self, transport):
        transport.responses.append(_login_response("s2"))
        transport.responses.append(_invoices_page([]))
        c = SapB1(_env(), transport=transport)
        c.login()
        c.fetch_invoices("2024-01-15")
        call = transport.calls[1]
        assert "$filter=" in call["url"]
        assert "2024-01-15" in call["url"]

    def test_cancelled_skipped(self, transport):
        transport.responses.append(_login_response("s3"))
        doc_cancelled = {
            "DocEntry": 2,
            "DocNum": 202,
            "CardName": "Ghost",
            "DocDate": "2024-05-01",
            "DocDueDate": "2024-05-30",
            "DocTotal": 500.0,
            "VatSum": 0,
            "PaidToDate": 0,
            "Cancelled": "tYES",
        }
        doc_ok = {
            "DocEntry": 3,
            "DocNum": 303,
            "CardName": "Real",
            "DocDate": "2024-05-02",
            "DocDueDate": "2024-05-31",
            "DocTotal": 600.0,
            "VatSum": 50.0,
            "PaidToDate": 0,
            "Cancelled": "tNO",
        }
        transport.responses.append(_invoices_page([doc_cancelled, doc_ok]))
        c = SapB1(_env(), transport=transport)
        c.login()
        docs = c.fetch_invoices(None)
        assert len(docs) == 1
        assert docs[0].number == 303

    def test_pagination_same_host(self, transport):
        transport.responses.append(_login_response("s4"))
        next_url = "https://sap.example.com:50000/b1s/v1/Invoices?$skip=4"
        transport.responses.append(_invoices_page(
            [{"DocEntry": 1, "DocNum": 1, "CardName": "A", "DocDate": "2024-01-01",
              "DocDueDate": "2024-01-31", "DocTotal": 100.0, "VatSum": 0,
              "PaidToDate": 0, "Cancelled": "tNO"}],
            next_link=next_url,
        ))
        transport.responses.append(_invoices_page(
            [{"DocEntry": 2, "DocNum": 2, "CardName": "B", "DocDate": "2024-01-02",
              "DocDueDate": "2024-02-01", "DocTotal": 200.0, "VatSum": 0,
              "PaidToDate": 0, "Cancelled": "tNO"}],
        ))
        c = SapB1(_env(), transport=transport)
        c.login()
        docs = c.fetch_invoices(None)
        assert len(docs) == 2

    def test_pagination_different_host_stops(self, transport):
        transport.responses.append(_login_response("s5"))
        evil_url = "https://evil.com/b1s/v1/Invoices?$skip=4"
        transport.responses.append(_invoices_page(
            [{"DocEntry": 1, "DocNum": 1, "CardName": "A", "DocDate": "2024-01-01",
              "DocDueDate": "2024-01-31", "DocTotal": 100.0, "VatSum": 0,
              "PaidToDate": 0, "Cancelled": "tNO"}],
            next_link=evil_url,
        ))
        c = SapB1(_env(), transport=transport)
        c.login()
        with pytest.raises(ConnectorError, match="another address"):
            c.fetch_invoices(None)


class TestFetchBills:
    """fetch_bills reads GET /PurchaseInvoices."""

    def test_basic_fetch(self, transport):
        transport.responses.append(_login_response("s6"))
        bill = {
            "DocEntry": 10,
            "DocNum": 501,
            "CardName": "Supplier X",
            "DocDate": "2024-03-01",
            "DocDueDate": "2024-03-31",
            "DocTotal": 5000.0,
            "VatSum": 500.0,
            "PaidToDate": 2000.0,
            "Cancelled": "tNO",
        }
        transport.responses.append(_invoices_page([bill]))
        c = SapB1(_env(), transport=transport)
        c.login()
        docs = c.fetch_bills(None)
        assert len(docs) == 1
        assert docs[0].number == 501
        assert docs[0].party == "Supplier X"

    def test_bills_cancelled_skipped(self, transport):
        transport.responses.append(_login_response("s7"))
        bill = {
            "DocEntry": 11,
            "DocNum": 502,
            "CardName": "Ghost Supplier",
            "DocDate": "2024-03-02",
            "DocDueDate": "2024-04-01",
            "DocTotal": 1000.0,
            "VatSum": 0,
            "PaidToDate": 0,
            "Cancelled": "tYES",
        }
        transport.responses.append(_invoices_page([bill]))
        c = SapB1(_env(), transport=transport)
        c.login()
        docs = c.fetch_bills(None)
        assert len(docs) == 0


class TestPushVoucher:
    """push_voucher posts a journal entry."""

    def test_push_creates_journal_entry(self, transport):
        transport.responses.append(_login_response("s8"))
        transport.responses.append({"JdtNum": 42, "DocNum": 1})
        c = SapB1(_env(), transport=transport)
        c.login()
        v = _make_voucher()
        result = c.push_voucher(v)
        assert result == {"app": "sap_b1", "id": "42"}
        # Verify the POST body
        call = transport.calls[1]
        assert call["method"] == "POST"
        assert call["url"].endswith("/JournalEntries")
        body = call["body"]
        assert body["ReferenceDate"] == "2024-06-15"
        lines = body["JournalEntryLines"]
        assert len(lines) == 2
        # Bank line: debit 1180.50
        bank_line = lines[0]
        assert bank_line["AccountCode"] == "120"
        assert bank_line["Debit"] == 1180.50
        assert bank_line["Credit"] == 0
        # Sales line: credit 1180.50
        sales_line = lines[1]
        assert sales_line["AccountCode"] == "4000"
        assert sales_line["Debit"] == 0
        assert sales_line["Credit"] == 1180.50

    def test_memo_truncated_to_50(self, transport):
        transport.responses.append(_login_response("s9"))
        transport.responses.append({"JdtNum": 99})
        c = SapB1(_env(), transport=transport)
        c.login()
        from office_os.agency.ledger import VoucherLine
        long_narration = "A" * 100
        v = Voucher(
            date=date(2024, 1, 1),
            narration=long_narration,
            lines=[
                VoucherLine(account="Bank", debit=100, credit=0),
                VoucherLine(account="Sales", debit=0, credit=100),
            ],
        )
        c.push_voucher(v)
        call = transport.calls[1]
        memo = call["body"]["Memo"]
        assert len(memo) <= 50


class TestPasswordSafety:
    """Password and session id must never appear in repr or error messages."""

    def test_password_not_in_repr(self):
        c = SapB1(_env())
        r = repr(c)
        assert "S3cr3t!" not in r

    def test_password_not_in_error_on_missing(self):
        env = _env()
        del env["SAP_B1_PASSWORD"]
        with pytest.raises(ConnectorError) as exc_info:
            SapB1(env)
        assert "S3cr3t!" not in str(exc_info.value)

    def test_session_id_not_in_repr_after_login(self, transport):
        transport.responses.append(_login_response("supersecret_session"))
        c = SapB1(_env(), transport=transport)
        c.login()
        r = repr(c)
        assert "supersecret_session" not in r

    def test_password_not_in_error_messages(self, transport):
        transport.responses.append(_login_response("s10"))
        transport.responses.append(_invoices_page([]))
        c = SapB1(_env(), transport=transport)
        c.login()
        # Force an error by providing bad next link
        transport.responses.clear()
        transport.responses.append(_invoices_page(
            [{"DocEntry": 1, "DocNum": 1, "CardName": "X", "DocDate": "2024-01-01",
              "DocDueDate": "2024-01-31", "DocTotal": 100.0, "VatSum": 0,
              "PaidToDate": 0, "Cancelled": "tNO"}],
            next_link="https://evil.com/steal",
        ))
        with pytest.raises(ConnectorError) as exc_info:
            c.fetch_invoices(None)
        err = str(exc_info.value)
        assert "S3cr3t!" not in err
        assert "s10" not in err
