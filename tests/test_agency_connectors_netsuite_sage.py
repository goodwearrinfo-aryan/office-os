"""NetSuite and Sage Accounting connectors: reads, journals, and the safety rules."""
from __future__ import annotations

import json
import urllib.parse
from datetime import date
from typing import Any, List

import pytest

from office_os.agency import connectors as C
from office_os.agency.connectors import netsuite as N
from office_os.agency.ledger import Leg, Voucher


class Fake:
    def __init__(self, *answers: Any):
        self.answers = list(answers)
        self.calls: List[dict] = []

    def __call__(self, method, url, headers, body):
        self.calls.append({"method": method, "url": url, "headers": dict(headers), "body": body})
        if not self.answers:
            raise AssertionError(f"unexpected call {method} {url}")
        a = self.answers.pop(0)
        return a(method, url, headers, body) if callable(a) else a


def bill_voucher() -> Voucher:
    return Voucher(date(2026, 12, 5), "Fabric & trims",
                   [Leg("Purchases", 100000), Leg("GST input", 18000), Leg("Accounts payable", -118000)],
                   "purchase", "B-77", "Fabric Co")


NS_MAP = json.dumps({"Purchases": "512", "GST input": "140", "Accounts payable": "200"})
NS_ENV = {"NETSUITE_ACCOUNT": "1234567_SB1", "NETSUITE_TOKEN": "tok-secret", "NETSUITE_ACCOUNT_MAP": NS_MAP,
          "NETSUITE_SUBSIDIARY": "3"}
SAGE_MAP = json.dumps({"Purchases": "aa11bb", "GST input": "cc22dd", "Accounts payable": "ee33ff"})
SAGE_ENV = {"SAGE_TOKEN": "tok-secret", "SAGE_BUSINESS": "biz-1234", "SAGE_ACCOUNT_MAP": SAGE_MAP}


# --- NetSuite ---------------------------------------------------------------

def test_netsuite_journal():
    fake = Fake({}, {"items": [{"id": "9001"}], "hasMore": False})
    conn = C.make("netsuite", NS_ENV, fake)
    assert conn.base == "https://1234567-sb1.suitetalk.api.netsuite.com/services/rest"
    out = conn.push_voucher(bill_voucher())
    post, find = fake.calls
    assert post["method"] == "POST" and post["url"].endswith("/record/v1/journalEntry")
    assert post["headers"]["Authorization"] == "Bearer tok-secret"
    body = post["body"]
    assert body["tranDate"] == "2026-12-05" and body["subsidiary"] == {"id": "3"}
    assert body["memo"] == "Fabric & trims (B-77)"
    lines = body["line"]["items"]
    assert lines[0] == {"account": {"id": "512"}, "memo": "Fabric & trims (B-77)", "debit": 1000.0}
    assert lines[2]["credit"] == 1180.0 and "debit" not in lines[2]
    # the new journal is found by its externalId, which a resend repeats exactly
    assert body["externalId"] == N.external_id(bill_voucher()) and body["externalId"].startswith("office-")
    assert body["externalId"] in find["body"]["q"] and find["headers"]["Prefer"] == "transient"
    assert out == {"app": "netsuite", "id": "9001", "external_id": body["externalId"]}


def test_netsuite_journal_not_found_says_look_first():
    with pytest.raises(C.ConnectorError, match="look in NetSuite before sending it again"):
        C.make("netsuite", NS_ENV, Fake({}, {"items": [], "hasMore": False})).push_voucher(bill_voucher())


def test_netsuite_needs_every_account_and_numbers():
    env = dict(NS_ENV, NETSUITE_ACCOUNT_MAP=json.dumps({"Purchases": "512"}))
    with pytest.raises(C.ConnectorError, match="GST input"):
        C.make("netsuite", env, Fake()).push_voucher(bill_voucher())
    with pytest.raises(C.ConnectorError, match="internal ids"):
        C.make("netsuite", dict(NS_ENV, NETSUITE_ACCOUNT_MAP=json.dumps({"Purchases": "Cost of goods"})))
    with pytest.raises(C.ConnectorError, match="NETSUITE_SUBSIDIARY"):
        C.make("netsuite", dict(NS_ENV, NETSUITE_SUBSIDIARY="HQ"))
    for bad in ("evil.com/x", "12", "1234567.evil.com"):
        with pytest.raises(C.ConnectorError, match="NETSUITE_ACCOUNT"):
            C.make("netsuite", dict(NS_ENV, NETSUITE_ACCOUNT=bad))


def test_netsuite_fetch_pages_and_dates():
    row = {"id": "11", "tranid": "INV-1", "trandate": "2026-12-01", "duedate": "2026-12-31",
           "foreigntotal": "1180.00", "foreignamountunpaid": "180.00", "party": "Asha Retail",
           "currency": "INR", "status": "Open"}
    fake = Fake({"items": [row], "hasMore": True}, {"items": [dict(row, id="12", tranid="INV-2")], "hasMore": False})
    docs = C.make("netsuite", NS_ENV, fake).fetch_invoices("2026-12-01")
    assert [d.number for d in docs] == ["INV-1", "INV-2"]
    d = docs[0]
    assert (d.party, d.issued, d.due, d.total, d.paid) == ("Asha Retail", date(2026, 12, 1), date(2026, 12, 31),
                                                           118000, 100000)
    q = fake.calls[0]["body"]["q"]
    assert "t.type = 'CustInvc'" in q and "t.voided = 'F'" in q
    assert "TO_DATE('2026-12-01', 'YYYY-MM-DD')" in q and "TO_CHAR(t.trandate, 'YYYY-MM-DD')" in q
    assert "offset=0" in fake.calls[0]["url"] and "offset=1000" in fake.calls[1]["url"]
    bills = Fake({"items": [], "hasMore": False})
    C.make("netsuite", NS_ENV, bills).fetch_bills()
    assert "'VendBill'" in bills.calls[0]["body"]["q"] and "TO_DATE" not in bills.calls[0]["body"]["q"]


def test_netsuite_secret_never_shown():
    conn = C.make("netsuite", NS_ENV)
    assert "tok-secret" not in repr(conn)


# --- Sage Accounting --------------------------------------------------------

def test_sage_journal():
    fake = Fake({"id": "j-55", "displayed_as": "B-77"})
    out = C.make("sage", SAGE_ENV, fake).push_voucher(bill_voucher())
    call = fake.calls[0]
    assert call["url"] == "https://api.accounting.sage.com/v3.1/journals"
    assert call["headers"]["X-Business"] == "biz-1234"
    j = call["body"]["journal"]
    assert j["date"] == "2026-12-05" and j["reference"] == "B-77"
    assert j["journal_lines"][0] == {"ledger_account_id": "aa11bb", "debit": 1000.0, "credit": 0,
                                     "details": "Fabric & trims"}
    assert j["journal_lines"][2]["credit"] == 1180.0 and j["journal_lines"][2]["debit"] == 0
    assert out == {"app": "sage", "id": "j-55"}


def test_sage_refusal_named():
    with pytest.raises(C.ConnectorError, match="Sage said: Journal does not balance"):
        C.make("sage", SAGE_ENV, Fake([{"$message": "Journal does not balance"}])).push_voucher(bill_voucher())
    with pytest.raises(C.ConnectorError, match="new journal's id"):
        C.make("sage", SAGE_ENV, Fake({})).push_voucher(bill_voucher())


def test_sage_fetch_follows_next_on_sage_only():
    row = {"id": "s1", "invoice_number": "SI-1", "contact": {"displayed_as": "Asha Retail"}, "date": "2026-12-02",
           "due_date": "2026-12-30", "total_amount": 1180, "tax_amount": 180, "net_amount": 1000,
           "outstanding_amount": 1180, "status": {"id": "UNPAID"}, "currency": {"id": "INR"}}
    void = dict(row, id="s2", invoice_number="SI-2", status={"id": "VOID"})
    fake = Fake({"$items": [row], "$next": "/sales_invoices?page=2&items_per_page=200"}, {"$items": [void]})
    docs = C.make("sage", SAGE_ENV, fake).fetch_invoices("2026-12-01")
    assert [d.number for d in docs] == ["SI-1"]
    assert (docs[0].total, docs[0].tax, docs[0].taxable, docs[0].paid) == (118000, 18000, 100000, 0)
    first = urllib.parse.urlsplit(fake.calls[0]["url"])
    assert first.path == "/v3.1/sales_invoices" and "from_date=2026-12-01" in first.query
    assert fake.calls[1]["url"].startswith("https://api.accounting.sage.com/v3.1/sales_invoices?page=2")
    evil = Fake({"$items": [], "$next": "https://evil.example/steal"})
    with pytest.raises(C.ConnectorError, match="another address"):
        C.make("sage", SAGE_ENV, evil).fetch_bills()


@pytest.mark.parametrize("name,env,missing", [
    ("netsuite", {"NETSUITE_TOKEN": "t"}, "NETSUITE_ACCOUNT"),
    ("netsuite", {"NETSUITE_ACCOUNT": "1234567"}, "NETSUITE_TOKEN"),
    ("sage", {"SAGE_BUSINESS": "biz-1234"}, "SAGE_TOKEN"),
    ("sage", {"SAGE_TOKEN": "t"}, "SAGE_BUSINESS"),
])
def test_missing_env_named(name, env, missing):
    with pytest.raises(C.ConnectorError, match=missing):
        C.make(name, env)


def test_aliases():
    assert isinstance(C.make("Oracle NetSuite", {"NETSUITE_ACCOUNT": "1234567", "NETSUITE_TOKEN": "t"}), N.NetSuite)
    assert C.canonical("sage-accounting") == "sage"
