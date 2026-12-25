"""Month-end close also checks TDS on the month's bills and a bank statement that doesn't add up."""
from datetime import date

from office_os.agency import close
from office_os.agency import ledger as L


def _bill(led, number, party, day, rupees, category, pan="", tds=None):
    extra = {"pan": pan}
    if tds is not None:
        extra["tds"] = int(tds * 100)
    led.add_document(L.Document("bill", number, party, day, day, int(rupees * 100), 0, category=category, extra=extra))


def step(result, name):
    return next(s for s in result["steps"] if s["step"] == name)


def test_close_lists_tds_to_deposit_and_holds_for_a_short_deduction(office):
    led = L.Ledger(office)
    _bill(led, "P-1", "Shree Printers", date(2026, 11, 10), 40000, "printing", pan="AAAFA1234B", tds=800)
    ok = step(close.checklist(office, "2026-11"), "TDS")
    assert ok["done"] and "₹800.00 TDS to deposit by 2026-12-07" in ok["note"]
    _bill(led, "L-9", "Mehta & Co", date(2026, 11, 20), 60000, "legal fees", pan="AAAFA1234B", tds=0)
    held = close.checklist(office, "2026-11")
    t = step(held, "TDS")
    assert not t["done"] and "1 bill(s) to sort out first" in t["note"] and t["todo"][0]["flag"] == "short"
    assert "TDS" in held["left"]


def test_earlier_months_count_toward_the_yearly_limit(office):
    led = L.Ledger(office)
    for n, day in enumerate((date(2026, 9, 5), date(2026, 9, 25), date(2026, 11, 5), date(2026, 11, 25))):
        _bill(led, f"F-{n}", "Speedy Freight", day, 29000, "freight", pan="AAAFA1234B")  # each under ₹30,000
    t = step(close.checklist(office, "2026-11"), "TDS")
    assert "₹2,320.00 TDS" in t["note"]  # 2% of the year's 1,16,000, once the yearly limit is crossed


def test_a_bank_statement_with_a_balance_break_keeps_the_bank_step_open(office):
    rec = {"matched": [], "unmatched_bank": [], "unmatched_books": [],
           "statement": {"balance": {"checked": True, "ok": False,
                                     "breaks": [{"after_row": 3, "row": 4, "expected": 1300.0, "statement": 1100.0}]}}}
    b = step(close.checklist(office, "2026-11", reconciliation=rec), "bank reconciled")
    assert not b["done"] and "breaks 1 time" in b["note"]


def test_two_suppliers_bills_with_the_same_number_are_kept_apart(office):
    led = L.Ledger(office)
    _bill(led, "101", "Old Printers", date(2026, 4, 10), 40000, "printing", pan="AAAFA1234B", tds=0)  # April: short
    _bill(led, "101", "New Printers", date(2026, 11, 10), 40000, "printing", pan="AAAFB1234C", tds=800)  # fine
    t = step(close.checklist(office, "2026-11"), "TDS")
    assert t["done"], t  # April's short bill doesn't hold November's close
    assert not step(close.checklist(office, "2026-04"), "TDS")["done"]
