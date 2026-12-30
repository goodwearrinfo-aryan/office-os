from office_os.agency import gstr1, gstr2b, gstr3b
from tests.test_agency_accounting_gstr1 import OURS, register
from tests.test_agency_accounting_gstr2b import portal_json, register_csv


def test_gstr3b_worksheet_and_set_off():
    sales = gstr1.read_register(register(), OURS[:2])
    portal = gstr2b.read_2b(portal_json())
    match = gstr2b.match(portal, gstr2b.read_register(register_csv()))
    w = gstr3b.worksheet(sales, "2026-11", portal, match)
    # 3.1(a): the month's live invoices, the cancelled one and October's left out
    assert w["3.1a_outward_taxable"]["taxable"] == 166000.0 and w["3.1a_outward_taxable"]["igst"] == 20040.0
    assert w["3.2_interstate_to_unregistered"]["07"] == {"taxable": 152000.0, "igst": 18240.0}
    # 4(A)(5): matched ₹1,800 + the lower of a mismatch ₹600 + probable ₹360, less a ₹90 credit note
    assert w["4A5_itc_all_other"]["igst"] == 2670.0
    assert w["4A3_itc_reverse_charge"]["igst"] == 540.0 and w["3.1d_inward_reverse_charge"]["igst"] == 540.0
    assert w["4D_itc_blocked"]["igst"] == 180.0
    # credit used IGST first; reverse-charge tax is paid in cash on top
    used, cash = w["6.1_credit_used"], w["6.1_cash_to_pay"]
    assert used["igst"]["igst"] == 3210.0
    assert cash["igst"] == round(20040.0 - 3210.0 + 540.0, 2)
    assert any("isn't counted" in n for n in w["notes"])


def test_set_off_order():
    used, cash = gstr3b.set_off({"igst": 100, "cgst": 50, "sgst": 50, "cess": 0},
                                {"igst": 180, "cgst": 0, "sgst": 70, "cess": 0})
    assert used["igst"] == {"igst": 100, "cgst": 50, "sgst": 30, "cess": 0}
    assert used["sgst"]["sgst"] == 20 and used["sgst"]["igst"] == 0  # IGST was already covered
    assert cash == {"igst": 0, "cgst": 0, "sgst": 0, "cess": 0}
    used, cash = gstr3b.set_off({"igst": 0, "cgst": 100, "sgst": 100, "cess": 0},
                                {"igst": 0, "cgst": 150, "sgst": 0, "cess": 0})
    assert used["cgst"]["sgst"] == 0 and cash["sgst"] == 100  # CGST credit never pays SGST


def test_without_2b_and_from_the_dashboard(office, tmp_path):
    from office_os.agency import accounting_tab as acct
    w = gstr3b.worksheet(gstr1.read_register(register(), OURS[:2]), "2026-11")
    assert w["cash_total"] == round(sum(w["6.1_cash_to_pay"].values()), 2)
    assert any("No GSTR-2B" in n for n in w["notes"])
    s, b, p = tmp_path / "s.csv", tmp_path / "2b.json", tmp_path / "p.csv"
    s.write_text(register())
    b.write_text(portal_json())
    p.write_text(register_csv())
    out = acct.gstr3b_prep(office, "2026-11", OURS, str(s), str(b), str(p))
    assert out["4A5_itc_all_other"]["igst"] == 2670.0
    assert acct.gstr3b_prep(office, "Nov", OURS)["error"].startswith("month")
