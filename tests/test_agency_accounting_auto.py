"""Tests for office_os.agency.accounting: parsing, line reading, suggestions."""
from datetime import date

import pytest

from office_os.agency.accounting import (
    AccountingError,
    Line,
    parse_amount,
    parse_date,
    read_lines,
    suggest_account,
)


def test_parse_amount_handles_indian_formats():
    # '1,23,456.70' -> 12345670 paise; '(500)' -> -50000; '500 Dr' -> -50000; '-500' -> -50000
    assert parse_amount("1,23,456.70") == 12345670
    assert parse_amount("(500)") == -50000
    assert parse_amount("500 Dr") == -50000
    assert parse_amount("-500") == -50000
    assert parse_amount("") == 0


def test_parse_date_accepts_common_formats_and_rejects_junk():
    assert parse_date("25/12/2023") == date(2023, 12, 25)
    assert parse_date("2023-12-25") == date(2023, 12, 25)
    assert parse_date("25-Dec-2023") == date(2023, 12, 25)
    with pytest.raises(AccountingError):
        parse_date("not a date")


def test_read_lines_reads_amount_and_debit_credit_csvs():
    one_col = "Date,Amount,Description\n02/01/2024,\"1,000.00\",NEFT UTR ABC12345\n"
    lines = read_lines(one_col, "bank")
    assert len(lines) == 1
    assert lines[0].amount == 100000
    assert lines[0].when == date(2024, 1, 2)
    assert lines[0].side == "bank"
    assert lines[0].row == 2

    two_col = "Date,Credit,Debit,Narration\n03/01/2024,,250.50,Card fee\n"
    lines2 = read_lines(two_col, "books")
    assert len(lines2) == 1
    assert lines2[0].amount == -25050  # 250.50 debit -> money out, negative paise


def test_line_refs_finds_labelled_and_bare_references():
    line = Line("bank", 2, date(2024, 1, 2), 50000,
                "UPI/REF/UTR9Z8Y7X6 payment inv INV-2024-001 AB12CD34EF56")
    refs = line.refs()
    assert "UTR9Z8Y7X6" in refs          # labelled UTR
    assert "AB12CD34EF56" in refs        # bare ref: 12 chars, letters and digits
    assert "INV-2024-001" not in refs    # has a hyphen, so not a bare ref


def test_suggest_account_matches_gst_charges_before_plain_charges():
    gst_line = Line("bank", 2, date(2024, 1, 2), -1180, "GST on chq charges IGST 18%")
    assert suggest_account(gst_line) == "GST input on bank charges"
    fee_line = Line("bank", 3, date(2024, 1, 2), -2500, "Annual maintenance fee")
    assert suggest_account(fee_line) == "Bank charges"
    int_in = Line("bank", 4, date(2024, 1, 2), 1200, "Interest credit")
    assert suggest_account(int_in) == "Interest received"
    int_out = Line("bank", 5, date(2024, 1, 2), -900, "Interest debited")
    assert suggest_account(int_out) == "Interest paid"
    other = Line("bank", 6, date(2024, 1, 2), 5000, "Customer payment")
    assert suggest_account(other) is None


def test_read_lines_rejects_empty_csv():
    with pytest.raises(AccountingError):
        read_lines("Date,Amount\n", "bank")
