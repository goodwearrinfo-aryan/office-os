import json
from datetime import date

import pytest

from office_os.agency import ewaybill
from office_os.agency import ledger as L
from office_os.agency.accounting import AccountingError

OURS = "27AAPFU0939F1ZV"
BUYER = "29ABCDE1234F1ZW"
SELLER = {"gstin": OURS, "name": "Good Wearr", "address": "Plot 4, MIDC", "place": "Pune", "pin": "411001"}
BUYER_ADDR = {"address": "12 MG Road", "place": "Bengaluru", "pin": "560001"}


def invoice(taxable=5000000, tax=900000, gstin=BUYER, number="GW/0101", issued=date(2026, 12, 20)):
    return L.Document("invoice", number, "Kanpur Retail", issued, issued, taxable, tax, gstin=gstin,
                      lines=[{"description": "Sports bra", "qty": 40, "amount": 600000, "hsn": "61124100"},
                             {"description": "Leggings", "qty": 20, "amount": taxable - 600000, "hsn": "61046300"}])


def test_ewaybill_json_and_checks():
    out = ewaybill.build(invoice(), SELLER, BUYER_ADDR, 840, vehicle="mh 12 ab 1234", today=date(2026, 12, 25))
    assert out["ready"] and out["needed"] and out["problems"] == []
    d = out["draft"]
    assert d["version"] == "1.0.0621"
    bill = d["billLists"][0]
    assert bill["docNo"] == "GW/0101" and bill["docDate"] == "20/12/2026" and bill["supplyType"] == "O"
    assert bill["fromStateCode"] == 27 and bill["toStateCode"] == 29 and bill["toPincode"] == 560001
    assert bill["igstValue"] == 9000.0 and bill["cgstValue"] == 0.0 and bill["totInvValue"] == 59000.0
    assert bill["vehicleNo"] == "MH12AB1234" and bill["transMode"] == "1" and bill["transDistance"] == "840"
    assert bill["itemList"][0]["igstRate"] == 18.0 and bill["itemList"][0]["hsnCode"] == 61124100
    assert any("valid until midnight on 29 Dec 2026" in n for n in out["notes"])  # 840 km: 5 days
    json.loads(ewaybill.to_json(out))


def test_what_the_portal_would_refuse():
    old = invoice(number="-GW1", issued=date(2026, 5, 1))
    out = ewaybill.build(old, dict(SELLER, pin="4110"), dict(BUYER_ADDR, place=""), 5000, vehicle="12345",
                         today=date(2026, 12, 25))
    probs = " | ".join(out["problems"])
    for want in ("invoice number '-GW1'", "238 days old", "your PIN code", "buyer's place", "distance should be",
                 "vehicle number '12345'"):
        assert want in probs, want
    out = ewaybill.build(invoice(), SELLER, BUYER_ADDR, 100, today=date(2026, 12, 25))
    assert any("vehicle number, or a transporter ID" in p for p in out["problems"])
    out = ewaybill.build(invoice(), SELLER, BUYER_ADDR, 100, transporter_id="29ABCDE1234F1ZW",
                         today=date(2026, 12, 25))
    assert out["ready"]
    with pytest.raises(AccountingError):
        ewaybill.build(L.Document("bill", "B1", "X", date(2026, 12, 1), date(2026, 12, 1), 100, 18),
                       SELLER, BUYER_ADDR, 10)


def test_small_in_state_sale_to_an_unregistered_buyer():
    small = invoice(taxable=800000, tax=40000, gstin="")
    out = ewaybill.build(small, SELLER, dict(BUYER_ADDR, place="Mumbai", pin="400001", state_code="27"), 150,
                         vehicle="MH01AB1234", today=date(2026, 12, 25))
    bill = out["draft"]["billLists"][0]
    assert not out["needed"] and any("isn't usually needed" in n for n in out["notes"])
    assert bill["toGstin"] == "URP" and bill["cgstValue"] == 200.0 and bill["sgstValue"] == 200.0
    assert ewaybill.validity(150, date(2026, 12, 25)) == date(2026, 12, 25)
    assert ewaybill.validity(201, date(2026, 12, 25)) == date(2026, 12, 26)


def test_dashboard_wrapper_saves_the_draft(office):
    from office_os.agency import accounting_tab as acct
    L.Ledger(office).add_document(invoice())
    env = {"OFFICE_SELLER": json.dumps(SELLER)}
    out = acct.ewaybill_prep(office, "GW/0101", "840", "MH12AB1234", "", "12 MG Road", "Bengaluru", "560001",
                             env=env)
    assert out["ready"] and json.loads(open(out["file"]).read())["billLists"][0]["docNo"] == "GW/0101"
    assert acct.ewaybill_prep(office, "GW/0101", "840", env={})["error"].startswith("set OFFICE_SELLER")
