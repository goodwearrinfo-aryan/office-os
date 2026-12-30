import json
from datetime import date

import pytest

from office_os.agency import checks, gstr2b
from office_os.agency.accounting import AccountingError

A = "27AAPFU0939F1ZV"  # valid check digits
B = "29ABCDE1234F1ZW"


def portal_json():
    return json.dumps({"data": {"rtnprd": "112026", "docdata": {
        "b2b": [
            {"ctin": A, "trdnm": "Acme Fabrics", "inv": [
                {"inum": "INV/001/26-27", "dt": "05-11-2026", "txval": 10000, "igst": 1800, "itcavl": "Y", "rev": "N"},
                {"inum": "INV-2", "dt": "07-11-2026", "txval": 5000, "igst": 600, "itcavl": "Y", "rev": "N"},
                {"inum": "A-77", "dt": "09-11-2026", "txval": 2000, "igst": 360, "itcavl": "Y", "rev": "N"},
                {"inum": "X9", "dt": "10-11-2026", "txval": 1000, "igst": 180, "itcavl": "N", "rsn": "P"}]},
            {"ctin": B, "trdnm": "Bolt Threads", "inv": [
                {"inum": "BT-500", "dt": "12-11-2026", "txval": 4000, "cgst": 360, "sgst": 360, "itcavl": "Y",
                 "rev": "N"},
                {"inum": "BT-501", "dt": "15-11-2026", "txval": 3000, "igst": 540, "itcavl": "Y", "rev": "Y"}]}],
        "cdnr": [{"ctin": B, "trdnm": "Bolt Threads", "nt": [
            {"ntnum": "CN-1", "dt": "20-11-2026", "typ": "C", "txval": 500, "igst": 90, "itcavl": "Y"}]}]}}})


def register_csv():
    return ("Supplier GSTIN,Supplier,Invoice number,Invoice date,Taxable value,IGST,CGST,SGST\n"
            f"{A},Acme Fabrics,inv-1-26-27,05/11/2026,10000,1800,,\n"     # same invoice, written differently
            f"{A},Acme Fabrics,INV-2,07/11/2026,5000,900,,\n"             # tax differs: 900 vs 600
            f"{A},Acme Fabrics,A77/2026,09/11/2026,2000,360,,\n"          # number differs more: probable
            f"{B},Bolt Threads,BT-499,02/11/2026,7000,1260,,\n"           # not reported: at risk
            f"{A},Acme Fabrics,X9,10/11/2026,1000,180,,\n")               # blocked on the portal


def test_gstr2b_itc_match(office):
    portal = gstr2b.read_2b(portal_json())
    assert len(portal) == 7 and portal[-1]["kind"] == "credit note" and portal[-1]["tax"] == -9000
    books = gstr2b.read_register(register_csv())
    r = gstr2b.match(portal, books)
    c = r["summary"]["counts"]
    assert c == {"matched": 1, "amount_mismatch": 1, "probable": 1, "only_in_books": 1, "only_in_2b": 2,
                 "blocked": 1, "reverse_charge": 1}
    assert r["matched"][0]["number"] == "inv-1-26-27"
    mm = r["amount_mismatch"][0]
    assert mm["difference"] == 30000 and mm["claimable"] == 60000  # claim the lower, ₹600
    assert r["probable"][0]["portal_number"] == "A-77"
    assert r["only_in_books"][0]["number"] == "BT-499"
    assert {x["number"] for x in r["only_in_2b"]} == {"BT-500", "CN-1"}
    s = r["summary"]
    assert s["credit_safe_to_claim"] == 180000 + 60000 + 36000
    assert s["credit_at_risk"] == 126000 + 30000
    assert s["credit_blocked"] == 18000 and s["bills_to_record"] == 2 and s["suppliers_to_follow_up"] == 2
    assert gstr2b.readable(r)["summary"]["credit_at_risk"] == "₹1,560.00"
    # follow-ups are drafts that wait; nothing is sent
    made = gstr2b.ask_followups(office, r, "2026-11")
    assert len(made) == 2 and all(m["status"] == checks.PENDING and m["action"] == "reminder.send" for m in made)
    bolt = [m for m in made if m["args"]["gstin"] == B][0]
    assert "BT-499" in bolt["args"]["text"] and "GSTR-1" in bolt["args"]["text"]
    assert gstr2b.ask_followups(office, r, "2026-11")[0]["id"] in {m["id"] for m in made}  # no duplicates


def test_numbers_written_differently_are_the_same():
    assert gstr2b.norm_number("INV/001/24-25") == gstr2b.norm_number("inv-1-24-25") == "INV12425"
    assert gstr2b.norm_number("A-0077") == "A77"


def test_csv_from_the_portal_and_bad_files():
    text = ("GSTIN of supplier,Trade/Legal name,Invoice number,Invoice date,Taxable Value (₹),"
            "Integrated Tax(₹),Central Tax(₹),State/UT Tax(₹),Cess(₹),ITC Availability,Supply Attract Reverse Charge\n"
            f"{A},Acme,INV-9,01/11/2026,\"1,000.00\",180,0,0,0,Yes,No\n")
    rows = gstr2b.read_2b(text)
    assert rows[0]["tax"] == 18000 and rows[0]["itc"] and not rows[0]["reverse_charge"]
    with pytest.raises(AccountingError):
        gstr2b.read_2b("")
    with pytest.raises(AccountingError):
        gstr2b.read_2b('{"hello": 1}')


def test_bills_from_the_books_and_gstin_typos(office):
    from office_os.agency import ledger as L
    led = L.Ledger(office)
    led.add_document(L.Document("bill", "BT-500", "Bolt Threads", date(2026, 11, 12), date(2026, 12, 12),
                                400000, 72000, gstin=B))
    led.add_document(L.Document("bill", "Q-1", "Typo Traders", date(2026, 11, 3), date(2026, 12, 3),
                                100000, 18000, gstin="27AAPFU0939F1ZA"))
    books = gstr2b.books_from_ledger(office)
    r = gstr2b.match(gstr2b.read_2b(portal_json()), books)
    assert [m["number"] for m in r["matched"]] == ["BT-500"]
    assert any("check digit" in p for p in r["problems"])


def test_dashboard_wrapper(office, tmp_path):
    from office_os.agency import accounting_tab as acct
    f = tmp_path / "2b.json"
    f.write_text(portal_json())
    reg = tmp_path / "register.csv"
    reg.write_text(register_csv())
    out = acct.gstr2b_match(office, str(f), str(reg), ask=True)
    assert out["summary"]["credit_blocked"] == "₹180.00" and out["follow_ups"]["drafted"] == 2
