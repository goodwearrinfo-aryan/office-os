from datetime import date

import pytest

from office_os.agency.agency_billing import _open_paise, _rupees, status, reminder_text


def test_open_paise_never_negative():
    assert _open_paise({"amount": 1000, "paid": 1500}) == 0
    assert _open_paise({"amount": 1000, "paid": 400}) == 600
    assert _open_paise({"amount": 1000}) == 1000


def test_rupees_format():
    assert _rupees(0) == "₹0.00"
    assert _rupees(5) == "₹0.05"
    assert _rupees(123456) == "₹1234.56"


def test_status_worst_first(office):
    assert office is not None
    today = date(2024, 6, 15)
    invoices = [
        {"client": "Alpha Traders", "number": "A-1", "issued": date(2024, 5, 1),
         "due": date(2024, 6, 1), "amount": 100000, "paid": 0},
        {"client": "Beta Supplies", "number": "B-1", "issued": date(2024, 5, 1),
         "due": date(2024, 6, 10), "amount": 50000, "paid": 10000},
        {"client": "Alpha Traders", "number": "A-2", "issued": date(2024, 5, 20),
         "due": date(2024, 7, 1), "amount": 20000, "paid": 0},
    ]
    rows = status(invoices, today)
    assert [r["client"] for r in rows] == ["Alpha Traders", "Beta Supplies"]
    alpha = rows[0]
    assert alpha["open_paise"] == 120000
    assert alpha["overdue_paise"] == 100000
    assert alpha["days_overdue"] == 14
    beta = rows[1]
    assert beta["open_paise"] == 40000
    assert beta["overdue_paise"] == 40000
    assert beta["days_overdue"] == 5


def test_status_not_overdue_when_due_in_future(office):
    today = date(2024, 6, 15)
    invoices = [
        {"client": "Gamma Goods", "number": "G-1", "issued": date(2024, 6, 1),
         "due": date(2024, 7, 1), "amount": 30000, "paid": 0},
    ]
    rows = status(invoices, today)
    assert rows[0]["overdue_paise"] == 0
    assert rows[0]["days_overdue"] == 0
    assert rows[0]["open_paise"] == 30000


def test_status_paid_invoice_is_not_overdue(office):
    today = date(2024, 6, 15)
    invoices = [
        {"client": "Delta Mart", "number": "D-1", "issued": date(2024, 5, 1),
         "due": date(2024, 6, 1), "amount": 80000, "paid": 80000},
    ]
    rows = status(invoices, today)
    assert rows[0]["open_paise"] == 0
    assert rows[0]["overdue_paise"] == 0
    assert rows[0]["days_overdue"] == 0


def test_reminder_text_lists_items(office):
    items = [
        {"client": "Alpha Traders", "number": "A-1", "issued": date(2024, 5, 1),
         "due": date(2024, 6, 1), "amount": 100000, "paid": 0},
        {"client": "Alpha Traders", "number": "A-2", "issued": date(2024, 5, 20),
         "due": date(2024, 7, 1), "amount": 20000, "paid": 5000},
    ]
    text = reminder_text("Alpha Traders", items)
    assert "Alpha Traders" in text
    assert "A-1" in text
    assert "₹1000.00" in text
    assert "2024-06-01" in text
    assert "A-2" in text
    assert "₹150.00" in text
    assert "earliest convenience" in text
