"""Bank statements as Indian banks export them: header rows, many column names, Excel."""
import zipfile

import pytest

from office_os.agency import accounting, bankfile
from office_os.agency.accounting import AccountingError

PREAMBLE = (
    "Statement of account\n"
    "Account Name :,GOOD WEAR TEST\n"
    "Account No :,XXXXXX1234\n"
    "Period :,01/04/2026 To 30/04/2026\n"
    "\n"
)


def write(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return str(p)


def test_a_statement_with_lines_above_the_header_and_withdrawal_deposit_columns(tmp_path):
    f = write(tmp_path, "a.csv", PREAMBLE +
              "Date,Narration,Chq./Ref.No.,Value Dt,Withdrawal Amt.,Deposit Amt.,Closing Balance\n"
              "01/04/26,UPI/612345678901/Mehta Traders/mehta@okaxis/Payment,0000612345678901,01/04/26,,\"12,500.00\",\"62,500.00\"\n"
              "03/04/26,NEFT-HDFCN52026040312345-SHREE PRINTERS-INV 77,HDFCN52026040312345,03/04/26,\"4,000.00\",,\"58,500.00\"\n"
              "05/04/26,ATM WDL,000000000000,05/04/26,500.00,,\"58,000.00\"\n"
              "\n"
              "STATEMENT SUMMARY :-,,,,,,\n"
              "Opening Balance,Dr Count,Cr Count,Debits,Credits,Closing Bal,\n"
              "\"50,000.00\",2,1,\"4,500.00\",\"12,500.00\",\"58,000.00\"\n")
    r = bankfile.read_statement(f)
    lines = r["lines"]
    assert [l.amount for l in lines] == [12_500_00, -4_000_00, -500_00]
    assert r["header_row"] == 6 and r["balance"]["ok"] and r["balance"]["opening"] == 50000.0
    assert lines[0].ref == "0000612345678901" and lines[0].raw["party"] == "Mehta Traders"
    assert lines[1].raw["party"] == "SHREE PRINTERS"
    assert lines[2].ref == ""  # a zero cheque number isn't a reference
    s = bankfile.summary(r)
    assert s["money_in"] == 12500.0 and s["money_out"] == 4500.0 and s["with_party"] == 2


def test_one_amount_column_with_a_dr_cr_flag_and_a_value_date_first(tmp_path):
    f = write(tmp_path, "b.csv",
              "Sl. No.,Value Date,Transaction Date,Description,Debit/Credit,Amount,Balance\n"
              "1,02-Apr-2026,01-Apr-2026,UPI-RAVI KUMAR-ravi@ybl-612398765432-tea,Dr,250.00,9750.00\n"
              "2,02-Apr-2026,02-Apr-2026,IMPS/P2A/612311112222/ACME LTD,Cr,1000.00,10750.00\n")
    lines = bankfile.lines_from(f)
    assert [l.when.isoformat() for l in lines] == ["2026-04-01", "2026-04-02"]  # the transaction date
    assert [l.amount for l in lines] == [-250_00, 1_000_00]
    assert lines[0].raw["party"] == "RAVI KUMAR" and lines[0].ref == "612398765432"


def test_a_missing_line_shows_up_as_a_balance_break(tmp_path):
    f = write(tmp_path, "c.csv",
              "Txn Date;Description;Debit;Credit;Balance\n"
              "1 Apr 2026;Opening Balance;;;1000.00\n"
              "1 Apr 2026;Rent;200.00;;800.00\n"
              "4 Apr 2026;Sale;;500.00;1100.00\n"     # 800 + 500 is 1300: a 200 debit is missing
              "6 Apr 2026;Fees;100.00;;1000.00\n")
    r = bankfile.read_statement(f)
    assert len(r["lines"]) == 3  # the opening balance line is skipped
    b = r["balance"]
    assert not b["ok"] and b["breaks"][0]["expected"] == 1300.0 and b["breaks"][0]["statement"] == 1100.0
    assert "missing" in b["note"]


def test_newest_first_statements_are_checked_the_right_way(tmp_path):
    f = write(tmp_path, "d.csv",
              "Tran Date,PARTICULARS,DR,CR,BAL\n"
              "05-04-2026,B,100.00,,900.00\n"
              "03-04-2026,A,,500.00,1000.00\n")
    b = bankfile.read_statement(f)["balance"]
    assert b["ok"] and b["order"] == "newest first" and b["closing"] == 900.0


def _xlsx(path, rows):
    shared, idx = [], {}
    def s(v):
        if v not in idx:
            idx[v] = len(shared)
            shared.append(v)
        return idx[v]
    xml_rows = []
    for r, row in enumerate(rows, start=1):
        cells = []
        for c, v in enumerate(row):
            ref = f"{chr(65 + c)}{r}"
            if isinstance(v, (int, float)):
                cells.append(f'<c r="{ref}"><v>{v}</v></c>')
            elif v != "":
                cells.append(f'<c r="{ref}" t="s"><v>{s(v)}</v></c>')
        xml_rows.append(f'<row r="{r}">{"".join(cells)}</row>')
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/sharedStrings.xml", f'<sst {ns}>' + "".join(f"<si><t>{x}</t></si>" for x in shared) + "</sst>")
        z.writestr("xl/worksheets/sheet1.xml", f'<worksheet {ns}><sheetData>{"".join(xml_rows)}</sheetData></worksheet>')
    return str(path)


def test_an_excel_statement_with_serial_dates(tmp_path):
    f = _xlsx(tmp_path / "e.xlsx", [
        ["ACCOUNT STATEMENT"], [""],
        ["Transaction Date", "Transaction Remarks", "Withdrawal Amount (INR )", "Deposit Amount (INR )", "Balance (INR )"],
        [46113, "UPI/612300001111/Priya S/priya@oksbi/x", "", 2000, 7000],
        [46114, "CHQ 004512 GST payment", 1500.5, "", 5499.5],
    ])
    r = bankfile.read_statement(f)
    assert [l.when.isoformat() for l in r["lines"]] == ["2026-04-01", "2026-04-02"]
    assert [l.amount for l in r["lines"]] == [2_000_00, -1_500_50] and r["balance"]["ok"]
    assert r["lines"][0].raw["party"] == "Priya S"


def test_old_excel_and_files_without_a_header_say_what_to_do(tmp_path):
    p = tmp_path / "old.xls"
    p.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 32)
    with pytest.raises(AccountingError, match="save it as .xlsx or CSV"):
        bankfile.read_statement(str(p))
    with pytest.raises(AccountingError, match="header row"):
        bankfile.read_statement(write(tmp_path, "x.csv", "hello,world\n1,2\n"))


def test_overlapping_downloads_keep_each_line_once(tmp_path):
    a = bankfile.lines_from(write(tmp_path, "m1.csv", "Date,Narration,Debit,Credit\n01/04/2026,A,,100\n02/04/2026,B,50,\n"))
    b = bankfile.lines_from(write(tmp_path, "m2.csv", "Date,Narration,Debit,Credit\n02/04/2026,B,50,\n03/04/2026,C,,70\n"))
    m = bankfile.merge([a, b])
    assert len(m["lines"]) == 3 and m["doubled"] == 1


def test_messy_statements_reconcile_like_clean_ones(tmp_path):
    bank = bankfile.lines_from(write(tmp_path, "bank.csv", PREAMBLE +
                                     "Date,Narration,Chq./Ref.No.,Withdrawal Amt.,Deposit Amt.,Closing Balance\n"
                                     "01/04/26,NEFT-UTIB12345678-MEHTA TRADERS-INV 12,UTIB12345678,,12500.00,62500.00\n"))
    books = accounting.read_lines("date,amount,description,reference\n2026-04-01,12500,Mehta Traders INV 12,UTIB12345678\n",
                                  "books")
    out = accounting.reconcile(bank, books)
    assert len(out["matched"]) == 1 and not out["unmatched_bank"] and not out["unmatched_books"]


def test_the_dashboard_reconciles_a_bank_export_as_it_comes(office, tmp_path):
    from office_os.agency import space
    bank = write(tmp_path, "s.csv", PREAMBLE + "Date,Narration,Withdrawal Amt.,Deposit Amt.,Closing Balance\n"
                 "01/04/26,UPI/612345678901/Mehta Traders/m@okaxis/x,,500.00,1500.00\n")
    books = write(tmp_path, "k.csv", "date,amount,description\n2026-04-01,500,Mehta Traders\n")
    out = space.reconcile_files(office, bank, books)
    assert len(out["matched"]) == 1 and out["statement"]["header_row"] == 6


def test_lines_without_a_balance_still_add_up(tmp_path):
    # some banks show the balance only on the last line of each day
    f = write(tmp_path, "g.csv",
              "Date,Narration,Withdrawal Amt.,Deposit Amt.,Closing Balance\n"
              "01/04/2026,A,,1000.00,11000.00\n"
              "02/04/2026,B,200.00,,\n"
              "02/04/2026,C,300.00,,10500.00\n"
              "03/04/2026,D,,\"1,500.00\",\"12,000.00\"\n")
    b = bankfile.read_statement(f)["balance"]
    assert b["ok"] and b["opening"] == 10000.0 and b["closing"] == 12000.0
    rev = write(tmp_path, "h.csv",
                "Date,Narration,Debit,Credit,Balance\n"
                "03/04/2026,D,,1500.00,12000.00\n"
                "02/04/2026,C,300.00,,10500.00\n"
                "02/04/2026,B,200.00,,\n"
                "01/04/2026,A,,1000.00,11000.00\n")
    b = bankfile.read_statement(rev)["balance"]
    assert b["ok"] and b["order"] == "newest first"


def test_an_overdrawn_balance_marked_dr_is_read_as_negative(tmp_path):
    f = write(tmp_path, "od.csv",
              "Date,Narration,Withdrawal Amt.,Deposit Amt.,Closing Balance\n"
              "01/04/2026,A,500.00,,\"200.00 Dr\"\n"
              "02/04/2026,B,,700.00,500.00\n")
    assert bankfile.read_statement(f)["balance"]["ok"]
