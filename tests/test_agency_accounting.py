from office_os.agency import accounting as acc
from office_os.agency import checks

BANK = """Date,Narration,Debit,Credit
01/12/2026,NEFT UTR SBIN0001234567 from Myntra,,"1,18,000.00"
02/12/2026,UPI from Rahul Traders,,5000
03/12/2026,Payout Shopify settlement,,9000
05/12/2026,SMS CHARGES,17.70,
05/12/2026,Cheque deposit unknown,,250
"""
BOOKS = """Date,Particulars,Amount,Ref No
30/11/2026,Myntra receipt,118000,SBIN0001234567
03/12/2026,Rahul Traders receipt,5000,
02/12/2026,Shopify order 1001,4000,
03/12/2026,Shopify order 1002,5000,
06/12/2026,Supplier payment,-3000,
"""


def test_reconcile_four_passes(office):
    out = acc.reconcile(acc.read_lines(BANK, "bank"), acc.read_lines(BOOKS, "books"))
    by = out["summary"]["by_method"]
    assert by == {"reference": 1, "amount": 1, "split": 1}
    assert [x["text"] for x in out["unmatched_bank"]] == ["SMS CHARGES", "Cheque deposit unknown"]
    assert [x["text"] for x in out["unmatched_books"]] == ["Supplier payment"]
    sug = out["suggested_entries"]
    assert len(sug) == 1 and sug[0]["account"] == "Bank charges" and sug[0]["entry"]["debit"] == "Bank charges"
    assert out["summary"]["difference"] == round(132232.30 - 129000, 2)


def test_journal_needs_yes(office):
    out = acc.reconcile(acc.read_lines(BANK, "bank"), acc.read_lines(BOOKS, "books"))
    made = acc.ask_to_post(office, out)
    assert len(made) == 1 and made[0]["status"] == "pending"
    assert acc.ask_to_post(office, out)[0]["id"] == made[0]["id"]  # not asked twice
    assert acc.export_approved(office).count("\n") == 1  # header only until approved
    checks.decide(office, made[0]["id"], True, "yes, book it", "aryan")
    csv_text = acc.export_approved(office)
    assert "Bank charges,Bank,17.70,SMS CHARGES" in csv_text


def test_amounts_and_dates():
    assert acc.parse_amount("1,23,456.70") == 12345670
    assert acc.parse_amount("(500)") == -50000 and acc.parse_amount("500 Dr") == -50000
    assert str(acc.parse_date("05-Dec-2026")) == "2026-12-05"


def test_gst_invoice_checks():
    ok_intra = {"number": "GW/1", "seller_gstin": "27AAPFU0939F1ZV", "place_of_supply": "27",
                "taxable": 1000, "rate": 18, "cgst": 90, "sgst": 90, "igst": 0, "total": 1180}
    ok_inter = dict(ok_intra, number="GW/2", place_of_supply="09", cgst=0, sgst=0, igst=180)
    wrong_split = dict(ok_intra, number="GW/3", cgst=0, sgst=0, igst=180)
    typo = dict(ok_intra, number="GW/4", seller_gstin="27AAPFU0939F1ZX")
    bad_rate = dict(ok_intra, number="GW/5", rate=17)
    dup = dict(ok_intra)
    out = acc.check_invoices([ok_intra, ok_inter, wrong_split, typo, bad_rate, dup])
    probs = {r["number"] + str(r["line"]): r["problems"] for r in out["invoices"]}
    assert probs["GW/11"] == [] and probs["GW/22"] == []
    assert any("CGST + SGST" in p for p in probs["GW/33"])
    assert any("check digit" in p for p in probs["GW/44"])
    assert any("isn't a GST rate" in p for p in probs["GW/55"])
    assert any("used again" in p for p in probs["GW/16"])
    assert acc.gstin_problems("27AAPFU0939F1ZV") == []
