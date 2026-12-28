"""Accounting connectors: every request is built against a fake transport, no network."""
from __future__ import annotations

import json
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import date
from typing import Any, List

import pytest

from office_os.agency import checks
from office_os.agency import connectors as C
from office_os.agency.connectors import tally as T
from office_os.agency.ledger import Leg, Voucher

GUID = "11111111-2222-3333-4444-555555555555"


class Fake:
    """Records each call and answers from a queue (a value, or a function of the call)."""

    def __init__(self, *answers: Any):
        self.answers = list(answers)
        self.calls: List[dict] = []

    def __call__(self, method, url, headers, body):
        self.calls.append({"method": method, "url": url, "headers": dict(headers), "body": body})
        if not self.answers:
            raise AssertionError(f"unexpected call {method} {url}")
        a = self.answers.pop(0)
        return a(method, url, headers, body) if callable(a) else a


def bill_voucher(narration="Fabric & trims <rush>") -> Voucher:
    return Voucher(date(2026, 12, 5), narration,
                   [Leg("Purchases", 100000), Leg("GST input", 18000), Leg("Accounts payable", -118000)],
                   "purchase", "B-77", "Fabric Co")


def query(url: str) -> dict:
    return dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))


MAPS = {"Purchases": "5000", "GST input": "1400", "Accounts payable": "2000"}


# --- Tally ------------------------------------------------------------------

TALLY_OK = """<RESPONSE><CREATED>1</CREATED><ALTERED>0</ALTERED><DELETED>0</DELETED>
<LASTVCHID>4521</LASTVCHID><LASTMID>0</LASTMID><COMBINED>0</COMBINED><IGNORED>0</IGNORED>
<ERRORS>0</ERRORS><CANCELLED>0</CANCELLED><EXCEPTIONS>0</EXCEPTIONS></RESPONSE>"""


def test_tally_voucher_xml():
    v = bill_voucher()
    text = C.voucher_xml(v, company="Good & Co")
    assert "Fabric &amp; trims &lt;rush&gt;" in text and "<rush>" not in text
    root = ET.fromstring(text)
    assert root.findtext("HEADER/TALLYREQUEST") == "Import Data"
    assert root.findtext("BODY/IMPORTDATA/REQUESTDESC/REPORTNAME") == "Vouchers"
    assert root.findtext("BODY/IMPORTDATA/REQUESTDESC/STATICVARIABLES/SVCURRENTCOMPANY") == "Good & Co"
    vch = root.find("BODY/IMPORTDATA/REQUESTDATA/TALLYMESSAGE/VOUCHER")
    assert vch.get("VCHTYPE") == "Purchase"
    assert vch.findtext("DATE") == "20261205"
    assert vch.findtext("VOUCHERTYPENAME") == "Purchase"
    assert vch.findtext("NARRATION") == "Fabric & trims <rush>"   # round trip
    assert vch.findtext("VOUCHERNUMBER") == "B-77"
    assert vch.find("PARTYLEDGERNAME") is None      # "Fabric Co" isn't one of the ledgers used
    entries = [(e.findtext("LEDGERNAME"), e.findtext("ISDEEMEDPOSITIVE"), e.findtext("AMOUNT"))
               for e in vch.findall("ALLLEDGERENTRIES.LIST")]
    assert entries == [("Purchases", "Yes", "-1000.00"), ("GST input", "Yes", "-180.00"),
                       ("Accounts payable", "No", "1180.00")]

    # pushing sends the same envelope to the local server, mapped ledger names included
    fake = Fake(TALLY_OK)
    conn = C.make("tally", {"TALLY_LEDGER_MAP": json.dumps({"Accounts payable": "Fabric Co"})}, fake)
    out = conn.push_voucher(v)
    assert out == {"app": "tally", "id": "4521", "created": 1}
    call = fake.calls[0]
    assert call["method"] == "POST" and call["url"] == "http://localhost:9000"
    sent = ET.fromstring(call["body"]).find(".//VOUCHER")
    assert sent.findtext("PARTYLEDGERNAME") == "Fabric Co"
    assert [e.findtext("LEDGERNAME") for e in sent.findall("ALLLEDGERENTRIES.LIST")][-1] == "Fabric Co"

    with pytest.raises(C.ConnectorError, match="differ"):
        C.voucher_xml(Voucher(date(2026, 12, 5), "x", [Leg("Bank", 100), Leg("Sales", -90)]))


def test_tally_response_parsing():
    out = T.parse_import_response(TALLY_OK)
    assert out["created"] == 1 and out["errors"] == 0 and out["last_voucher_id"] == "4521"
    wrapped = ("<ENVELOPE><HEADER><VERSION>1</VERSION><STATUS>1</STATUS></HEADER><BODY><DATA><IMPORTRESULT>"
               "<CREATED>0</CREATED><ERRORS>1</ERRORS><EXCEPTIONS>0</EXCEPTIONS>"
               "<LINEERROR>Ledger 'Purchases' does not exist!</LINEERROR>"
               "</IMPORTRESULT></DATA></BODY></ENVELOPE>")
    bad = T.parse_import_response(wrapped)
    assert bad["errors"] == 1 and bad["line_errors"] == ["Ledger 'Purchases' does not exist!"]
    conn = C.make("tally", {}, Fake(wrapped))
    with pytest.raises(C.ConnectorError, match="does not exist"):
        conn.push_voucher(bill_voucher())
    with pytest.raises(C.ConnectorError, match="entities"):
        T.parse_import_response('<!DOCTYPE x [<!ENTITY a "b">]><RESPONSE>&a;</RESPONSE>')
    # a stray control-character reference from Tally doesn't break parsing
    assert T.parse_import_response(TALLY_OK.replace("<LASTMID>", "<NOTE>&#4;</NOTE><LASTMID>"))["created"] == 1


DAY_BOOK = """<ENVELOPE><BODY><IMPORTDATA><REQUESTDATA>
<TALLYMESSAGE><VOUCHER VCHTYPE="Sales" ACTION="Create">
  <DATE>20261202</DATE><VOUCHERTYPENAME>Sales</VOUCHERTYPENAME><VOUCHERNUMBER>GW/101</VOUCHERNUMBER>
  <PARTYLEDGERNAME>Myntra</PARTYLEDGERNAME><PARTYGSTIN>29ABCDE1234F1Z5</PARTYGSTIN>
  <ALLLEDGERENTRIES.LIST><LEDGERNAME>Myntra</LEDGERNAME><ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE>
    <ISPARTYLEDGER>Yes</ISPARTYLEDGER><AMOUNT>-1180.00</AMOUNT></ALLLEDGERENTRIES.LIST>
  <ALLLEDGERENTRIES.LIST><LEDGERNAME>Sales</LEDGERNAME><ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE>
    <AMOUNT>1000.00</AMOUNT></ALLLEDGERENTRIES.LIST>
  <ALLLEDGERENTRIES.LIST><LEDGERNAME>Output IGST 18%</LEDGERNAME><ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE>
    <AMOUNT>180.00</AMOUNT></ALLLEDGERENTRIES.LIST>
</VOUCHER></TALLYMESSAGE>
<TALLYMESSAGE><VOUCHER VCHTYPE="Purchase">
  <DATE>20261203</DATE><VOUCHERTYPENAME>Purchase</VOUCHERTYPENAME><VOUCHERNUMBER>7</VOUCHERNUMBER>
  <REFERENCE>FC/88</REFERENCE><PARTYLEDGERNAME>Fabric Co</PARTYLEDGERNAME>
  <LEDGERENTRIES.LIST><LEDGERNAME>Fabric Co</LEDGERNAME><AMOUNT>525.00</AMOUNT></LEDGERENTRIES.LIST>
  <LEDGERENTRIES.LIST><LEDGERNAME>Purchases</LEDGERNAME><AMOUNT>-500.00</AMOUNT></LEDGERENTRIES.LIST>
  <LEDGERENTRIES.LIST><LEDGERNAME>Input CGST</LEDGERNAME><AMOUNT>-12.50</AMOUNT></LEDGERENTRIES.LIST>
  <LEDGERENTRIES.LIST><LEDGERNAME>Input SGST</LEDGERNAME><AMOUNT>-12.50</AMOUNT></LEDGERENTRIES.LIST>
</VOUCHER></TALLYMESSAGE>
<TALLYMESSAGE><VOUCHER VCHTYPE="Sales"><DATE>20261204</DATE><VOUCHERTYPENAME>Sales</VOUCHERTYPENAME>
  <ISCANCELLED>Yes</ISCANCELLED><VOUCHERNUMBER>GW/102</VOUCHERNUMBER></VOUCHER></TALLYMESSAGE>
<TALLYMESSAGE><VOUCHER VCHTYPE="Receipt"><DATE>20261204</DATE><VOUCHERTYPENAME>Receipt</VOUCHERTYPENAME>
</VOUCHER></TALLYMESSAGE>
</REQUESTDATA></IMPORTDATA></BODY></ENVELOPE>"""


def test_tally_day_book():
    fake = Fake(DAY_BOOK, DAY_BOOK)
    conn = C.make("tally", {"TALLY_COMPANY": "Good Wearr"}, fake)
    inv = conn.fetch_invoices(date(2026, 12, 1))
    assert len(inv) == 1
    d = inv[0]
    assert (d.kind, d.number, d.party, d.issued) == ("invoice", "GW/101", "Myntra", date(2026, 12, 2))
    assert (d.total, d.tax, d.taxable, d.gstin) == (118000, 18000, 100000, "29ABCDE1234F1Z5")
    bills = conn.fetch_bills("2026-12-01")
    assert [(b.number, b.party, b.total, b.tax, b.taxable) for b in bills] == [
        ("FC/88", "Fabric Co", 52500, 2500, 50000)]
    req = ET.fromstring(fake.calls[0]["body"])
    assert req.findtext("HEADER/TALLYREQUEST") == "Export Data"
    sv = req.find("BODY/EXPORTDATA/REQUESTDESC/STATICVARIABLES")
    assert req.findtext("BODY/EXPORTDATA/REQUESTDESC/REPORTNAME") == "Day Book"
    assert sv.findtext("SVFROMDATE") == "20261201" and sv.findtext("SVCURRENTCOMPANY") == "Good Wearr"


def test_tally_url_rules():
    assert C.make("tally", {"TALLY_URL": "http://127.0.0.1:9000"}).url == "http://127.0.0.1:9000"
    assert C.make("tally", {"TALLY_URL": "https://tally.example.com"}).url == "https://tally.example.com"
    with pytest.raises(C.ConnectorError, match="localhost"):
        C.make("tally", {"TALLY_URL": "http://tally.example.com:9000"})


# --- Zoho Books -------------------------------------------------------------

def test_zoho_books_journal():
    fake = Fake({"code": 0, "message": "The journal entry has been created.",
                 "journal": {"journal_id": "4600000000123", "entry_number": "J-12"}})
    env = {"ZOHO_BOOKS_TOKEN": "tok-secret", "ZOHO_BOOKS_ORG": "60012345",
           "ZOHO_BOOKS_ACCOUNT_MAP": json.dumps(MAPS)}
    conn = C.make("zoho_books", env, fake)
    assert "tok-secret" not in repr(conn)
    out = conn.push_voucher(bill_voucher())
    assert out["id"] == "4600000000123"
    call = fake.calls[0]
    assert call["method"] == "POST"
    assert call["url"].startswith("https://www.zohoapis.in/books/v3/journals?")
    assert query(call["url"]) == {"organization_id": "60012345"}
    assert call["headers"]["Authorization"] == "Zoho-oauthtoken tok-secret"
    body = call["body"]
    assert body["journal_date"] == "2026-12-05" and body["reference_number"] == "B-77"
    assert [(l["account_id"], l["debit_or_credit"], l["amount"]) for l in body["line_items"]] == [
        ("5000", "debit", 1000.0), ("1400", "debit", 180.0), ("2000", "credit", 1180.0)]

    # every leg needs a Zoho account id; nothing is sent without it
    bare = C.make("zoho_books", {"ZOHO_BOOKS_TOKEN": "t", "ZOHO_BOOKS_ORG": "1"}, Fake())
    with pytest.raises(C.ConnectorError, match="ZOHO_BOOKS_ACCOUNT_MAP"):
        bare.push_voucher(bill_voucher())
    with pytest.raises(C.ConnectorError, match="ZOHO_BOOKS_DOMAIN"):
        C.make("zoho_books", dict(env, ZOHO_BOOKS_DOMAIN="evil.example"))
    assert C.make("zoho_books", dict(env, ZOHO_BOOKS_DOMAIN="com")).base == "https://www.zohoapis.com/books/v3"
    with pytest.raises(C.ConnectorError, match="Zoho Books said: Invalid account"):
        C.make("zoho_books", env, Fake({"code": 1001, "message": "Invalid account"})).push_voucher(bill_voucher())


def test_zoho_books_fetch():
    page1 = {"code": 0, "invoices": [
        {"invoice_id": "1", "invoice_number": "INV-1", "customer_name": "Myntra", "date": "2026-12-02",
         "due_date": "2026-12-17", "total": 1180.0, "sub_total": 1000.0, "tax_total": 180.0, "balance": 180.0,
         "status": "partially_paid", "gst_no": "29ABCDE1234F1Z5"},
        {"invoice_id": "2", "invoice_number": "INV-2", "customer_name": "X", "date": "2026-12-03",
         "total": 50, "balance": 50, "status": "void"}],
        "page_context": {"has_more_page": True}}
    page2 = {"code": 0, "invoices": [
        {"invoice_id": "3", "invoice_number": "INV-3", "customer_name": "Meesho", "date": "2026-12-04",
         "due_date": "2026-12-04", "total": 590, "balance": 0, "status": "paid"}],
        "page_context": {"has_more_page": False}}
    fake = Fake(page1, page2)
    conn = C.make("zoho_books", {"ZOHO_BOOKS_TOKEN": "t", "ZOHO_BOOKS_ORG": "9"}, fake)
    docs = conn.fetch_invoices(date(2026, 12, 1))
    assert [(d.number, d.total, d.tax, d.taxable, d.paid) for d in docs] == [
        ("INV-1", 118000, 18000, 100000, 100000), ("INV-3", 59000, 0, 59000, 59000)]
    assert docs[0].gstin == "29ABCDE1234F1Z5" and docs[0].due == date(2026, 12, 17)
    assert query(fake.calls[0]["url"])["date_start"] == "2026-12-01"
    assert query(fake.calls[1]["url"])["page"] == "2"
    bills = C.make("zoho_books", {"ZOHO_BOOKS_TOKEN": "t", "ZOHO_BOOKS_ORG": "9"}, Fake({"code": 0, "bills": [
        {"bill_id": "8", "bill_number": "FC/88", "vendor_name": "Fabric Co", "date": "2026-12-03",
         "due_date": "2026-12-18", "total": 525.0, "balance": 525.0, "status": "open"}]})).fetch_bills()
    assert [(b.kind, b.number, b.party, b.total, b.paid) for b in bills] == [("bill", "FC/88", "Fabric Co", 52500, 0)]


# --- QuickBooks -------------------------------------------------------------

def test_quickbooks_journal():
    fake = Fake({"JournalEntry": {"Id": "145", "SyncToken": "0"}})
    env = {"QBO_TOKEN": "qbo-secret", "QBO_REALM": "9130350000000", "QBO_ACCOUNT_MAP": json.dumps(MAPS)}
    out = C.make("quickbooks", env, fake).push_voucher(bill_voucher())
    assert out["id"] == "145"
    call = fake.calls[0]
    assert call["method"] == "POST"
    assert call["url"].startswith(
        "https://sandbox-quickbooks.api.intuit.com/v3/company/9130350000000/journalentry?")
    assert call["headers"]["Authorization"] == "Bearer qbo-secret"
    body = call["body"]
    assert body["TxnDate"] == "2026-12-05" and body["DocNumber"] == "B-77"
    assert [(l["Amount"], l["DetailType"], l["JournalEntryLineDetail"]["PostingType"],
             l["JournalEntryLineDetail"]["AccountRef"]["value"]) for l in body["Line"]] == [
        (1000.0, "JournalEntryLineDetail", "Debit", "5000"),
        (180.0, "JournalEntryLineDetail", "Debit", "1400"),
        (1180.0, "JournalEntryLineDetail", "Credit", "2000")]
    prod = C.make("quickbooks", dict(env, QBO_ENV="production"))
    assert prod.base == "https://quickbooks.api.intuit.com/v3/company/9130350000000"
    with pytest.raises(C.ConnectorError, match="QBO_ENV"):
        C.make("quickbooks", dict(env, QBO_ENV="http://evil"))
    with pytest.raises(C.ConnectorError, match="Business Validation Error"):
        C.make("quickbooks", env, Fake({"Fault": {"Error": [{"Message": "x", "Detail": "Business Validation Error"}]}})
               ).push_voucher(bill_voucher())


def test_quickbooks_fetch():
    fake = Fake({"QueryResponse": {"Invoice": [
        {"Id": "130", "DocNumber": "1037", "TxnDate": "2026-12-02", "DueDate": "2027-01-01", "TotalAmt": 1180.0,
         "Balance": 1180.0, "CustomerRef": {"value": "3", "name": "Myntra"},
         "TxnTaxDetail": {"TotalTax": 180.0}}]}})
    conn = C.make("quickbooks", {"QBO_TOKEN": "t", "QBO_REALM": "1"}, fake)
    docs = conn.fetch_invoices(date(2026, 12, 1))
    assert [(d.number, d.party, d.total, d.tax, d.taxable, d.paid) for d in docs] == [
        ("1037", "Myntra", 118000, 18000, 100000, 0)]
    q = query(fake.calls[0]["url"])["query"]
    assert q.startswith("SELECT * FROM Invoice WHERE TxnDate >= '2026-12-01'") and "MAXRESULTS 1000" in q
    bills = C.make("quickbooks", {"QBO_TOKEN": "t", "QBO_REALM": "1"}, Fake({"QueryResponse": {"Bill": [
        {"Id": "9", "TxnDate": "2026-12-03", "TotalAmt": "525.00", "Balance": 0,
         "VendorRef": {"name": "Fabric Co"}}]}})).fetch_bills()
    assert [(b.number, b.party, b.total, b.paid) for b in bills] == [("9", "Fabric Co", 52500, 52500)]


# --- Xero -------------------------------------------------------------------

def test_xero_manual_journal():
    fake = Fake({"ManualJournals": [{"ManualJournalID": "a1b2", "Status": "DRAFT"}]})
    env = {"XERO_TOKEN": "xero-secret", "XERO_TENANT": GUID, "XERO_ACCOUNT_MAP": json.dumps(MAPS)}
    out = C.make("xero", env, fake).push_voucher(bill_voucher())
    assert out == {"app": "xero", "id": "a1b2", "status": "DRAFT"}
    call = fake.calls[0]
    assert (call["method"], call["url"]) == ("POST", "https://api.xero.com/api.xro/2.0/ManualJournals")
    assert call["headers"]["xero-tenant-id"] == GUID
    assert call["headers"]["Authorization"] == "Bearer xero-secret"
    mj = call["body"]["ManualJournals"][0]
    assert mj["Date"] == "2026-12-05" and mj["Status"] == "DRAFT" and "B-77" in mj["Narration"]
    assert [(l["AccountCode"], l["LineAmount"]) for l in mj["JournalLines"]] == [
        ("5000", 1000.0), ("1400", 180.0), ("2000", -1180.0)]
    assert sum(l["LineAmount"] for l in mj["JournalLines"]) == 0
    posted = C.make("xero", dict(env, XERO_JOURNAL_STATUS="posted"), Fake({"ManualJournals": [{}]}))
    posted.push_voucher(bill_voucher())
    assert posted.transport.calls[0]["body"]["ManualJournals"][0]["Status"] == "POSTED"
    with pytest.raises(C.ConnectorError, match="XERO_TENANT"):
        C.make("xero", dict(env, XERO_TENANT="../x"))


def test_xero_fetch():
    fake = Fake({"Invoices": [
        {"InvoiceID": "i1", "InvoiceNumber": "INV-0007", "Type": "ACCREC", "Contact": {"Name": "Myntra"},
         "Date": "/Date(1796169600000+0000)/", "DueDateString": "2026-12-31T00:00:00", "SubTotal": 1000.0,
         "TotalTax": 180.0, "Total": 1180.0, "AmountPaid": 100.0, "Status": "AUTHORISED"},
        {"InvoiceID": "i2", "InvoiceNumber": "INV-0008", "Type": "ACCREC", "Contact": {"Name": "X"},
         "DateString": "2026-12-03T00:00:00", "Total": 10, "Status": "VOIDED"}]})
    conn = C.make("xero", {"XERO_TOKEN": "t", "XERO_TENANT": GUID}, fake)
    docs = conn.fetch_invoices(date(2026, 12, 1))
    assert [(d.number, d.party, d.issued, d.due, d.total, d.tax, d.paid) for d in docs] == [
        ("INV-0007", "Myntra", date(2026, 12, 2), date(2026, 12, 31), 118000, 18000, 10000)]
    assert query(fake.calls[0]["url"])["where"] == 'Type=="ACCREC" AND Date>=DateTime(2026,12,01)'
    bill_fake = Fake({"Invoices": []})
    C.make("xero", {"XERO_TOKEN": "t", "XERO_TENANT": GUID}, bill_fake).fetch_bills()
    assert query(bill_fake.calls[0]["url"])["where"] == 'Type=="ACCPAY"'


# --- Odoo -------------------------------------------------------------------

ODOO_ENV = {"ODOO_URL": "https://gw.odoo.com", "ODOO_DB": "gw", "ODOO_USER": "a@gw.in",
            "ODOO_API_KEY": "odoo-secret", "ODOO_ACCOUNT_MAP": json.dumps({"Purchases": 41, "GST input": "42",
                                                                          "Accounts payable": 17})}


def test_odoo_entry():
    fake = Fake({"jsonrpc": "2.0", "id": 1, "result": 2}, {"jsonrpc": "2.0", "id": 2, "result": 901})
    out = C.make("odoo", dict(ODOO_ENV, ODOO_JOURNAL_ID="3"), fake).push_voucher(bill_voucher())
    assert out == {"app": "odoo", "id": "901", "state": "draft"}
    login, create = fake.calls
    assert login["url"] == create["url"] == "https://gw.odoo.com/jsonrpc"
    assert login["body"]["params"] == {"service": "common", "method": "login",
                                       "args": ["gw", "a@gw.in", "odoo-secret"]}
    p = create["body"]["params"]
    assert (p["service"], p["method"]) == ("object", "execute_kw")
    db, uid, key, model, method, args, kwargs = p["args"]
    assert (db, uid, key, model, method) == ("gw", 2, "odoo-secret", "account.move", "create")
    values = args[0]
    assert values["move_type"] == "entry" and values["date"] == "2026-12-05" and values["journal_id"] == 3
    assert [(cmd[0], cmd[1], cmd[2]["account_id"], cmd[2]["debit"], cmd[2]["credit"]) for cmd in values["line_ids"]] == [
        (0, 0, 41, 1000.0, 0.0), (0, 0, 42, 180.0, 0.0), (0, 0, 17, 0.0, 1180.0)]
    with pytest.raises(C.ConnectorError, match="refused the login"):
        C.make("odoo", ODOO_ENV, Fake({"result": False})).push_voucher(bill_voucher())
    with pytest.raises(C.ConnectorError, match="Odoo said: Access Denied"):
        C.make("odoo", ODOO_ENV, Fake({"error": {"message": "Odoo Server Error",
                                                 "data": {"message": "Access Denied"}}})).fetch_bills()
    with pytest.raises(C.ConnectorError, match="Odoo account"):
        C.make("odoo", dict(ODOO_ENV, ODOO_ACCOUNT_MAP=json.dumps(dict(MAPS, Purchases="sales"))),
               Fake()).push_voucher(bill_voucher())


def test_odoo_fetch():
    rows = [{"id": 7, "name": "BILL/2026/12/0001", "ref": "FC/88", "partner_id": [5, "Fabric Co"],
             "invoice_date": "2026-12-03", "invoice_date_due": "2026-12-18", "amount_untaxed": 500.0,
             "amount_tax": 25.0, "amount_total": 525.0, "amount_residual": 125.0, "state": "posted"}]
    fake = Fake({"result": 2}, {"result": rows})
    docs = C.make("odoo", ODOO_ENV, fake).fetch_bills(date(2026, 12, 1))
    assert [(d.kind, d.number, d.party, d.total, d.tax, d.taxable, d.paid, d.due) for d in docs] == [
        ("bill", "FC/88", "Fabric Co", 52500, 2500, 50000, 40000, date(2026, 12, 18))]
    args = fake.calls[1]["body"]["params"]["args"]
    assert args[4] == "search_read"
    assert args[5][0] == [["move_type", "=", "in_invoice"], ["state", "=", "posted"],
                          ["invoice_date", ">=", "2026-12-01"]]


# --- ERPNext ----------------------------------------------------------------

ERP_ENV = {"ERPNEXT_URL": "https://erp.goodwearr.in/", "ERPNEXT_KEY": "k1", "ERPNEXT_SECRET": "s1"}


def test_erpnext_journal():
    fake = Fake({"data": {"name": "ACC-JV-2026-00012", "docstatus": 0}})
    env = dict(ERP_ENV, ERPNEXT_COMPANY="Good Wearr",
               ERPNEXT_ACCOUNT_MAP=json.dumps({"Accounts payable": "Creditors - GW"}))
    out = C.make("erpnext", env, fake).push_voucher(bill_voucher())
    assert out == {"app": "erpnext", "id": "ACC-JV-2026-00012", "docstatus": 0}
    call = fake.calls[0]
    assert (call["method"], call["url"]) == ("POST", "https://erp.goodwearr.in/api/resource/Journal%20Entry")
    assert call["headers"]["Authorization"] == "token k1:s1"
    body = call["body"]
    assert body["voucher_type"] == "Journal Entry" and body["posting_date"] == "2026-12-05"
    assert body["company"] == "Good Wearr" and body["cheque_no"] == "B-77"
    assert [(a["account"], a["debit_in_account_currency"], a["credit_in_account_currency"])
            for a in body["accounts"]] == [("Purchases", 1000.0, 0), ("GST input", 180.0, 0),
                                           ("Creditors - GW", 0, 1180.0)]


def test_erpnext_fetch():
    fake = Fake({"data": [{"name": "ACC-PINV-2026-00003", "supplier": "Fabric Co", "bill_no": "FC/88",
                           "bill_date": "2026-12-03", "posting_date": "2026-12-04", "due_date": "2026-12-18",
                           "net_total": 500, "total_taxes_and_charges": 25, "grand_total": 525,
                           "outstanding_amount": 525}]})
    docs = C.make("erpnext", ERP_ENV, fake).fetch_bills(date(2026, 12, 1))
    assert [(d.number, d.party, d.issued, d.total, d.tax, d.paid) for d in docs] == [
        ("FC/88", "Fabric Co", date(2026, 12, 3), 52500, 2500, 0)]
    url = fake.calls[0]["url"]
    assert url.startswith("https://erp.goodwearr.in/api/resource/Purchase%20Invoice?")
    assert json.loads(query(url)["filters"]) == [["docstatus", "=", 1], ["posting_date", ">=", "2026-12-01"]]
    inv = C.make("erpnext", ERP_ENV, Fake({"data": [
        {"name": "SINV-1", "customer": "Myntra", "posting_date": "2026-12-02", "net_total": 1000,
         "total_taxes_and_charges": 180, "grand_total": 1180, "outstanding_amount": 0}]})).fetch_invoices()
    assert [(d.number, d.party, d.total, d.paid) for d in inv] == [("SINV-1", "Myntra", 118000, 118000)]


# --- Business Central -------------------------------------------------------

BC_ENV = {"BC_TOKEN": "bc-secret", "BC_TENANT": "contoso.onmicrosoft.com", "BC_ENV": "production",
          "BC_COMPANY": GUID, "BC_ACCOUNT_MAP": json.dumps(MAPS)}
BC_BASE = (f"https://api.businesscentral.dynamics.com/v2.0/contoso.onmicrosoft.com/production/api/v2.0/"
           f"companies({GUID})")
JOURNAL = "99999999-8888-7777-6666-555555555555"


def test_business_central_journal():
    fake = Fake({"value": [{"id": JOURNAL, "code": "GENERAL"}]},
                {"id": "l1"}, {"id": "l2"}, {"id": "l3"})
    out = C.make("business_central", BC_ENV, fake).push_voucher(bill_voucher())
    assert out == {"app": "business_central", "id": "B-77", "journal": JOURNAL, "lines": ["l1", "l2", "l3"]}
    lookup, *lines = fake.calls
    assert lookup["method"] == "GET"
    assert urllib.parse.unquote(lookup["url"]) == f"{BC_BASE}/journals?$filter=code eq 'GENERAL'"
    assert lookup["headers"]["Authorization"] == "Bearer bc-secret"
    assert {c["url"] for c in lines} == {f"{BC_BASE}/journals({JOURNAL})/journalLines"}
    assert [(c["method"], c["body"]["accountNumber"], c["body"]["amount"], c["body"]["documentNumber"],
             c["body"]["postingDate"]) for c in lines] == [
        ("POST", "5000", 1000.0, "B-77", "2026-12-05"), ("POST", "1400", 180.0, "B-77", "2026-12-05"),
        ("POST", "2000", -1180.0, "B-77", "2026-12-05")]

    def fail(*_):
        raise C.ConnectorError("api.businesscentral.dynamics.com answered 400")
    half = Fake({"value": [{"id": JOURNAL}]}, {"id": "l1"}, fail)
    with pytest.raises(C.ConnectorError, match="after 1 of 3 lines"):
        C.make("business_central", BC_ENV, half).push_voucher(bill_voucher())
    with pytest.raises(C.ConnectorError, match="BC_TENANT"):
        C.make("business_central", dict(BC_ENV, BC_TENANT="evil.com/x"))


def test_business_central_fetch():
    page1 = {"value": [{"id": "s1", "number": "S-INV-1", "customerName": "Myntra", "invoiceDate": "2026-12-02",
                        "dueDate": "2027-01-01", "totalAmountExcludingTax": 1000, "totalTaxAmount": 180,
                        "totalAmountIncludingTax": 1180, "remainingAmount": 1180, "status": "Open"},
                       {"id": "s2", "number": "S-INV-2", "invoiceDate": "2026-12-03", "status": "Draft"}],
             "@odata.nextLink": f"{BC_BASE}/salesInvoices?$skiptoken=2"}
    page2 = {"value": [{"id": "s3", "number": "S-INV-3", "customerName": "Meesho", "invoiceDate": "2026-12-04",
                        "totalAmountExcludingTax": 500, "totalTaxAmount": 0, "totalAmountIncludingTax": 500,
                        "remainingAmount": 0, "status": "Paid"}]}
    fake = Fake(page1, page2)
    docs = C.make("business_central", BC_ENV, fake).fetch_invoices(date(2026, 12, 1))
    assert [(d.number, d.party, d.total, d.paid) for d in docs] == [("S-INV-1", "Myntra", 118000, 0),
                                                                     ("S-INV-3", "Meesho", 50000, 50000)]
    assert urllib.parse.unquote(fake.calls[0]["url"]) == f"{BC_BASE}/salesInvoices?$filter=invoiceDate ge 2026-12-01"
    assert fake.calls[1]["url"] == page1["@odata.nextLink"]
    off_host = Fake({"value": [], "@odata.nextLink": "https://evil.example/next"})
    with pytest.raises(C.ConnectorError, match="another address"):
        C.make("business_central", BC_ENV, off_host).fetch_bills()


# --- webhook bridge ---------------------------------------------------------

def test_erp_webhook_bridge():
    env = {"ERP_WEBHOOK_URL": "https://n8n.goodwearr.in/webhook/erp", "ERP_WEBHOOK_SECRET": "hook-secret",
           "ERP_WEBHOOK_NAME": "SAP"}
    fake = Fake({"id": "SAP-5100000123"},
                {"documents": [{"number": "90001", "party": "Myntra", "issued": "02/12/2026", "due": "2026-12-31",
                                "total": "1,180.00", "tax": 180, "paid": 0}]},
                {"units": "paise", "documents": [{"number": "FC/88", "party": "Fabric Co", "issued": "2026-12-03",
                                                  "total": 52500, "tax": 2500}]})
    conn = C.make("webhook", env, fake)
    assert "hook-secret" not in repr(conn)
    v = bill_voucher()
    assert conn.push_voucher(v) == {"app": "webhook", "id": "SAP-5100000123", "erp": "SAP"}
    push = fake.calls[0]
    assert (push["method"], push["url"]) == ("POST", "https://n8n.goodwearr.in/webhook/erp")
    assert push["headers"]["X-Office-Secret"] == "hook-secret"
    assert push["body"]["event"] == "voucher" and push["body"]["erp"] == "SAP"
    assert push["body"]["voucher"] == v.to_dict()
    assert [l["amount"] for l in push["body"]["voucher"]["legs"]] == [100000, 18000, -118000]

    inv = conn.fetch_invoices(date(2026, 12, 1))
    assert fake.calls[1]["body"] == {"event": "fetch", "kind": "invoice", "since": "2026-12-01", "erp": "SAP"}
    assert [(d.number, d.issued, d.total, d.tax, d.taxable) for d in inv] == [
        ("90001", date(2026, 12, 2), 118000, 18000, 100000)]
    bills = conn.fetch_bills()
    assert [(b.kind, b.number, b.total, b.tax, b.taxable) for b in bills] == [("bill", "FC/88", 52500, 2500, 50000)]

    with pytest.raises(C.ConnectorError, match="https"):
        C.make("webhook", {"ERP_WEBHOOK_URL": "http://n8n.goodwearr.in/webhook/erp"})
    with pytest.raises(C.ConnectorError, match="said: ledger locked"):
        C.make("webhook", env, Fake({"error": "ledger locked"})).push_voucher(v)


# --- environment and https, every connector ---------------------------------

@pytest.mark.parametrize("name,env,missing", [
    ("zoho_books", {"ZOHO_BOOKS_ORG": "1"}, "ZOHO_BOOKS_TOKEN"),
    ("quickbooks", {"QBO_TOKEN": "t"}, "QBO_REALM"),
    ("xero", {"XERO_TENANT": GUID}, "XERO_TOKEN"),
    ("odoo", {"ODOO_URL": "https://o.example", "ODOO_DB": "d", "ODOO_USER": "u"}, "ODOO_API_KEY"),
    ("erpnext", {"ERPNEXT_URL": "https://e.example", "ERPNEXT_KEY": "k"}, "ERPNEXT_SECRET"),
    ("business_central", {"BC_TOKEN": "t", "BC_TENANT": "x", "BC_COMPANY": GUID}, "BC_ENV"),
    ("webhook", {}, "ERP_WEBHOOK_URL"),
])
def test_missing_env_named(name, env, missing):
    with pytest.raises(C.ConnectorError, match=missing):
        C.make(name, env)


@pytest.mark.parametrize("name,env", [
    ("odoo", {"ODOO_URL": "http://o.example", "ODOO_DB": "d", "ODOO_USER": "u", "ODOO_API_KEY": "k"}),
    ("erpnext", {"ERPNEXT_URL": "http://e.example", "ERPNEXT_KEY": "k", "ERPNEXT_SECRET": "s"}),
    ("erpnext", {"ERPNEXT_URL": "http://localhost:8000", "ERPNEXT_KEY": "k", "ERPNEXT_SECRET": "s"}),
    ("webhook", {"ERP_WEBHOOK_URL": "ftp://hook.example/x"}),
    ("webhook", {"ERP_WEBHOOK_URL": "https://user:pw@hook.example/x"}),
    ("tally", {"TALLY_URL": "http://192.168.1.5:9000"}),
])
def test_https_enforced(name, env):
    with pytest.raises(C.ConnectorError):
        C.make(name, env)


def test_fixed_bases_are_https():
    conns = [C.make("zoho_books", {"ZOHO_BOOKS_TOKEN": "t", "ZOHO_BOOKS_ORG": "1"}),
             C.make("quickbooks", {"QBO_TOKEN": "t", "QBO_REALM": "1"}),
             C.make("business_central", BC_ENV)]
    assert all(c.base.startswith("https://") for c in conns)


def test_registry_and_bad_map():
    assert set(C.CONNECTORS) == {"tally", "zoho_books", "quickbooks", "xero", "odoo", "erpnext",
                                 "business_central", "netsuite", "sage", "webhook"}
    assert isinstance(C.make("Zoho", {"ZOHO_BOOKS_TOKEN": "t", "ZOHO_BOOKS_ORG": "1"}), C.CONNECTORS["zoho_books"])
    with pytest.raises(C.ConnectorError, match="no connector called"):
        C.make("sap-direct", {})
    with pytest.raises(C.ConnectorError, match="XERO_ACCOUNT_MAP"):
        C.make("xero", {"XERO_TOKEN": "t", "XERO_TENANT": GUID, "XERO_ACCOUNT_MAP": "not json"})


# --- the human check --------------------------------------------------------

def test_push_needs_approved_check(office):
    v = bill_voucher()
    c = C.ask_push(office, "webhook", v)
    assert c["status"] == "pending" and c["action"] == C.PUSH_ACTION
    assert c["args"]["connector"] == "webhook" and c["args"]["voucher"] == v.to_dict()
    assert C.ask_push(office, "webhook", v)["id"] == c["id"]      # asked once
    fake = Fake({"id": "SAP-1"})
    conn = C.make("webhook", {"ERP_WEBHOOK_URL": "https://hook.example/erp"}, fake)

    with pytest.raises(checks.CheckError, match="pending"):
        C.push_approved(office, conn, c["id"])
    assert fake.calls == []

    checks.decide(office, c["id"], True, "yes send it to SAP", "aryan")
    assert C.push_approved(office, conn, c["id"])["id"] == "SAP-1"
    assert len(fake.calls) == 1
    done = checks.get(office, c["id"])
    assert done["status"] == "done" and done["result"]["id"] == "SAP-1"
    with pytest.raises(checks.CheckError):
        C.push_approved(office, conn, c["id"])                       # runs once
    assert len(fake.calls) == 1

    # another action's check is refused and left as it was
    other = checks.ask(office, "accounting", "ledger.post", v.to_dict(), "Book it")
    checks.decide(office, other["id"], True, "yes book it", "aryan")
    with pytest.raises(C.ConnectorError, match="not a connector push"):
        C.push_approved(office, conn, other["id"])
    assert checks.get(office, other["id"])["status"] == "approved"

    # a check for another app is refused too
    xc = C.ask_push(office, "xero", v)
    checks.decide(office, xc["id"], True, "yes", "aryan")
    with pytest.raises(C.ConnectorError, match="for xero"):
        C.push_approved(office, conn, xc["id"])
    assert checks.get(office, xc["id"])["status"] == "approved"

    # a failed push is recorded, and doesn't run again
    v2 = bill_voucher("Second bill")
    c2 = C.ask_push(office, "webhook", v2)
    checks.decide(office, c2["id"], True, "yes", "aryan")
    broken = C.make("webhook", {"ERP_WEBHOOK_URL": "https://hook.example/erp"}, Fake({"error": "SAP is down"}))
    with pytest.raises(C.ConnectorError, match="SAP is down"):
        C.push_approved(office, broken, c2["id"])
    failed = checks.get(office, c2["id"])
    assert failed["status"] == "failed" and "SAP is down" in failed["result"]
    with pytest.raises(checks.CheckError):
        C.push_approved(office, broken, c2["id"])

    with pytest.raises(C.ConnectorError, match="no connector"):
        C.ask_push(office, "sage-direct", v)
    with pytest.raises(C.ConnectorError, match="differ"):
        C.ask_push(office, "webhook", Voucher(date(2026, 12, 5), "x", [Leg("Bank", 100), Leg("Sales", -90)]))
