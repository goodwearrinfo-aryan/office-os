"""TDS customers deducted, matched against Form 26AS."""
from datetime import date

import pytest

from office_os.agency import checks, tds_credit
from office_os.agency import ledger as L
from office_os.agency.accounting import AccountingError

AS26 = ("Form 26AS,,,,,,\n"
        "Assessee PAN,ABCDE1234F,,,,,\n"
        ",,,,,,\n"
        "Sr. No.,Name of Deductor,TAN of Deductor,Section,Transaction Date,Status of Booking,Amount Paid / Credited,Tax Deducted\n"
        "1,MEHTA TRADERS PRIVATE LIMITED,DELM12345A,194C,15-May-2026,F,\"1,00,000.00\",\"2,000.00\"\n"
        "2,Rao and Sons,BLRR54321B,194J,10-Jun-2026,F,50000.00,3000.00\n"
        "3,Unknown Media LLP,MUMU11111C,194C,01-Jul-2026,F,40000.00,800.00\n"
        ",Total,,,,,190000.00,5800.00\n")


def inv(number, party, day, taxable, paid, tan=""):
    return {"number": number, "party": party, "tan": tan, "date": day, "taxable": taxable * 100,
            "total": taxable * 100, "paid": paid * 100}


def test_reads_a_26as_export_with_lines_above_the_header():
    lines = tds_credit.read_26as(AS26)
    assert len(lines) == 3 and lines[0]["tan"] == "DELM12345A" and lines[0]["tds"] == 2_000_00
    assert lines[1]["date"] == date(2026, 6, 10) and lines[0]["booked"] == "F"
    with pytest.raises(AccountingError):
        tds_credit.read_26as("a,b\n1,2\n")


def test_names_match_without_the_company_words():
    assert tds_credit.same_party("Mehta Traders", "MEHTA TRADERS PRIVATE LIMITED")
    assert tds_credit.same_party("Rao & Sons", "Rao and Sons")
    assert not tds_credit.same_party("Mehta Traders", "Mehta Fabrics")


def test_each_customer_is_matched_and_the_gaps_are_named():
    credits = tds_credit.read_26as(AS26)
    invoices = [inv("GW/1", "Mehta Traders", date(2026, 5, 1), 100000, 98000),   # 2,000 kept back = 26AS
                inv("GW/2", "Rao & Sons", date(2026, 6, 1), 50000, 45000),       # 5,000 kept back, 26AS 3,000
                inv("GW/3", "Priya Stores", date(2026, 7, 1), 20000, 19600),     # 400 kept back, nothing in 26AS
                inv("GW/4", "Late Payer", date(2026, 7, 1), 20000, 0)]           # unpaid is no TDS
    r = tds_credit.match(credits, invoices, "2026-27")
    status = {x["party"]: x["status"] for x in r["rows"]}
    assert status == {"Mehta Traders": "matched", "Rao & Sons": "credit_gap", "Priya Stores": "missing_credit"}
    flags = {(f["party"], f["flag"]) for f in r["flags"]}
    assert ("Unknown Media LLP", "not_in_books") in flags and ("Priya Stores", "missing_credit") in flags
    out = tds_credit.readable(r)
    assert out["tds_in_26as"] == 5800.0 and out["kept_back_by_customers"] == 7400.0


def test_a_tan_on_the_customer_wins_over_the_name():
    credits = tds_credit.read_26as(AS26)
    r = tds_credit.match(credits, [inv("GW/9", "MT Group", date(2026, 5, 1), 100000, 98000, tan="DELM12345A")],
                         "2026-27")
    assert r["rows"][0]["status"] == "matched"


def test_more_paid_in_26as_than_invoiced_means_income_may_be_missing():
    credits = tds_credit.read_26as(AS26)
    r = tds_credit.match(credits, [inv("GW/1", "Mehta Traders", date(2026, 5, 1), 60000, 58000)], "2026-27")
    assert any(f["flag"] == "more_than_invoiced" for f in r["flags"])


def test_other_years_are_left_out():
    credits = tds_credit.read_26as(AS26)
    r = tds_credit.match(credits, [inv("GW/1", "Mehta Traders", date(2026, 5, 1), 100000, 98000)], "2025-26")
    assert r["credit_total"] == 0


def test_missing_credit_becomes_a_drafted_note_that_waits_for_a_yes(office):
    led = L.Ledger(office)
    led.add_document(L.Document("invoice", "GW/3", "Priya Stores", date(2026, 7, 1), date(2026, 7, 31),
                                2_000_000, 0, paid=1_960_000))
    r = tds_credit.match(tds_credit.read_26as(AS26), tds_credit.invoices_from_ledger(office, "2026-27"), "2026-27")
    made = tds_credit.ask_customers(office, r)
    assert len(made) == 1 and made[0]["action"] == "reminder.draft" and made[0]["status"] == checks.PENDING
    assert "₹400.00" in made[0]["args"]["text"] and "GW/3" in made[0]["args"]["text"]
    assert tds_credit.ask_customers(office, r)[0]["id"] == made[0]["id"]  # not asked twice


def test_the_dashboard_wrapper(office, tmp_path):
    from office_os.agency import accounting_tab as acct
    f = tmp_path / "26as.csv"
    f.write_text(AS26)
    out = acct.tds_credit_match(office, str(f), "2026-27")
    assert out["tds_in_26as"] == 5800.0 and any(x["flag"] == "not_in_books" for x in out["flags"])
    assert "error" in acct.tds_credit_match(office, str(f), "2026")
