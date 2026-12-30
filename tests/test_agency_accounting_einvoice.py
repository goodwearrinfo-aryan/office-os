import json
from datetime import date

import pytest

from office_os.agency import einvoice
from office_os.agency import ledger as L
from office_os.agency.accounting import AccountingError

OURS = "27AAPFU0939F1ZV"   # Maharashtra
BUYER = "29ABCDE1234F1ZW"  # Karnataka
SELLER = {"gstin": OURS, "name": "Good Wearr", "address": "Plot 4, MIDC", "place": "Pune", "pin": "411001"}
BUYER_ADDR = {"address": "12 MG Road", "place": "Bengaluru", "pin": "560001"}


def invoice(number="GW/0101", taxable=1000000, tax=180000, lines=None, gstin=BUYER, issued=date(2026, 12, 20)):
    return L.Document("invoice", number, "Kanpur Retail", issued, issued, taxable, tax, gstin=gstin,
                      lines=lines if lines is not None else [
                          {"description": "Sports bra", "qty": 40, "amount": 600000, "hsn": "61124100"},
                          {"description": "Leggings", "qty": 20, "amount": 400000, "hsn": "61046300"}])


def test_einvoice_json_and_checks():
    out = einvoice.build(invoice(), SELLER, BUYER_ADDR, today=date(2026, 12, 25))
    assert out["ready"] and out["problems"] == []
    d = out["draft"]
    assert d["Version"] == "1.1" and d["TranDtls"]["SupTyp"] == "B2B"
    assert d["DocDtls"] == {"Typ": "INV", "No": "GW/0101", "Dt": "20/12/2026"}
    assert d["SellerDtls"]["Stcd"] == "27" and d["SellerDtls"]["Pin"] == 411001
    assert d["BuyerDtls"]["Gstin"] == BUYER and d["BuyerDtls"]["Pos"] == "29"
    first = d["ItemList"][0]
    assert first["HsnCd"] == "61124100" and first["GstRt"] == 18.0 and first["IgstAmt"] == 1080.0
    assert first["CgstAmt"] == 0.0 and first["UnitPrice"] == 150.0 and first["TotItemVal"] == 7080.0
    assert d["ValDtls"] == {"AssVal": 10000.0, "CgstVal": 0.0, "SgstVal": 0.0, "IgstVal": 1800.0,
                            "RndOffAmt": 0.0, "TotInvVal": 11800.0}
    json.dumps(d)


def test_what_the_portal_would_refuse():
    bad = invoice(number="0GW#1", gstin="29ABCDE1234F1ZA", lines=[{"description": "x", "qty": 1, "amount": 900000,
                                                                     "hsn": "61"}])
    out = einvoice.build(bad, dict(SELLER, pin="41100"), dict(BUYER_ADDR, place="B"), today=date(2027, 2, 1),
                         big_business=True)
    probs = " | ".join(out["problems"])
    assert not out["ready"]
    for want in ("invoice number '0GW#1'", "buyer's GSTIN: check digit", "your PIN code", "buyer's place",
                 "HSN code should be 4, 6 or 8 digits", "the lines add to ₹9,000.00", "43 days old"):
        assert want in probs, want
    with pytest.raises(AccountingError):
        einvoice.build(L.Document("bill", "B1", "X", date(2026, 12, 1), date(2026, 12, 1), 100, 18),
                       SELLER, BUYER_ADDR)


def test_in_state_sale_splits_cgst_and_sgst():
    out = einvoice.build(invoice(gstin="27AAPFU0939F1ZV"), SELLER, BUYER_ADDR, today=date(2026, 12, 25))
    v = out["draft"]["ValDtls"]
    assert v["IgstVal"] == 0.0 and v["CgstVal"] == 900.0 and v["SgstVal"] == 900.0


def test_dashboard_wrapper_saves_the_draft(office):
    from office_os.agency import accounting_tab as acct
    L.Ledger(office).add_document(invoice())
    env = {"OFFICE_SELLER": json.dumps(SELLER)}
    out = acct.einvoice_prep(office, "GW/0101", "12 MG Road", "Bengaluru", "560001", env=env)
    assert out["ready"] and json.loads(open(out["file"]).read())[0]["DocDtls"]["No"] == "GW/0101"
    assert acct.einvoice_prep(office, "nope", env=env)["error"].startswith("no sales invoice")
    assert acct.einvoice_prep(office, "GW/0101", env={})["error"].startswith("set OFFICE_SELLER")
