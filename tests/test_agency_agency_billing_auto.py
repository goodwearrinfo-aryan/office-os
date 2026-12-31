"""Tests for office_os.agency.agency_billing (status and reminder_text)."""
from datetime import date

from office_os.agency import agency_billing


def test_status_sums_open_and_overdue_per_client():
    """Two invoices for one client are summed; overdue counts only unpaid past-due."""
    invoices = [
        {"client": "Sharma Traders", "number": "A1", "issued": date(2024, 1, 1),
         "due": date(2024, 1, 10), "amount": 500_00, "paid": 200_00},
        {"client": "Sharma Traders", "number": "A2", "issued": date(2024, 1, 2),
         "due": date(2024, 2, 1), "amount": 300_00, "paid": 0},
    ]
    rows = agency_billing.status(invoices, today=date(2024, 1, 20))
    assert len(rows) == 1
    row = rows[0]
    assert row["client"] == "Sharma Traders"
    assert row["open_paise"] == 300_00 + 300_00
    assert row["overdue_paise"] == 300_00
    assert row["days_overdue"] == 10  # 2024-01-10 -> 2024-01-20


def test_status_worst_client_is_listed_first():
    """The client with the largest overdue amount comes first."""
    invoices = [
        {"client": "Alpha", "number": "1", "issued": date(2024, 1, 1),
         "due": date(2024, 1, 5), "amount": 100_00, "paid": 0},
        {"client": "Beta", "number": "2", "issued": date(2024, 1, 1),
         "due": date(2024, 1, 5), "amount": 900_00, "paid": 0},
    ]
    rows = agency_billing.status(invoices, today=date(2024, 1, 6))
    assert [r["client"] for r in rows] == ["Beta", "Alpha"]


def test_status_ignores_paid_and_future_invoices():
    """Fully paid or not-yet-due invoices add open but no overdue."""
    invoices = [
        {"client": "Gamma", "number": "1", "issued": date(2024, 1, 1),
         "due": date(2024, 1, 5), "amount": 400_00, "paid": 400_00},
        {"client": "Gamma", "number": "2", "issued": date(2024, 1, 1),
         "due": date(2024, 3, 1), "amount": 250_00, "paid": 0},
    ]
    rows = agency_billing.status(invoices, today=date(2024, 2, 1))
    assert rows == [
        {"client": "Gamma", "open_paise": 250_00, "overdue_paise": 0, "days_overdue": 0}
    ]


def test_status_overpaid_invoice_clamps_open_to_zero():
    """Paid more than owed never yields a negative open amount."""
    invoices = [
        {"client": "Delta", "number": "1", "issued": date(2024, 1, 1),
         "due": date(2024, 1, 5), "amount": 100_00, "paid": 150_00},
    ]
    rows = agency_billing.status(invoices, today=date(2024, 1, 20))
    assert rows[0]["open_paise"] == 0
    assert rows[0]["overdue_paise"] == 0


def test_reminder_text_lists_each_invoice_with_outstanding():
    """Reminder greets the client and shows rupees and due date per invoice."""
    items = [
        {"client": "Sharma Traders", "number": "A1", "issued": date(2024, 1, 1),
         "due": date(2024, 1, 10), "amount": 500_00, "paid": 100_00},
        {"client": "Sharma Traders", "number": "A2", "issued": date(2024, 1, 2),
         "due": date(2024, 2, 1), "amount": 250_50, "paid": 0},
    ]
    text = agency_billing.reminder_text("Sharma Traders", items)
    assert text.startswith("Hi Sharma Traders,")
    assert "Invoice A1: ₹400.00 outstanding, due 2024-01-10" in text
    assert "Invoice A2: ₹250.50 outstanding, due 2024-02-01" in text
    assert text.endswith("Please settle at your earliest convenience. Thank you.")
