from datetime import date

from office_os.agency import accounting_tab as tab
from office_os.agency import checks
from office_os.agency import ledger as L


def test_accounting_tab_end_to_end(office, tmp_path, monkeypatch):
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    bill = tmp_path / "bill.txt"
    bill.write_text("TAX INVOICE\nFabric Co\nGSTIN: 27AAPFU0939F1ZV\nInvoice No: FAB-12\n"
                    "Invoice Date: 03/12/2026\nPlace of Supply: 27\nTaxable Value: 1,000.00\n"
                    "CGST @ 9%: 90.00\nSGST @ 9%: 90.00\nGrand Total: 1,180.00\n")
    cap = tab.capture_file(office, str(bill), "bill")
    assert cap["source"] == "rules" and cap.get("check"), cap["problems"]
    assert tab.ledger_summary(office)["bills"] == 1
    assert checks.get(office, cap["check"]["id"])["status"] == "pending"
    for name in tab.REPORTS:
        assert isinstance(tab.report(office, name, end="31/12/2026"), dict)
    assert tab.aging(office, "bill", "24/12/2026")["kind"] == "payables"
    res = tab.month_close(office, "2026-12")
    assert "bank reconciled" in res["left"]
    st = tab.connectors_status({})
    assert set(st) >= {"tally", "zoho_books", "quickbooks", "xero", "odoo", "erpnext", "business_central", "webhook"}
    assert st["zoho_books"] != "ready" and "ZOHO" in st["zoho_books"]
    exp = tab.submit_expense(office, "Priya", date.today().strftime("%d/%m/%Y"), "450", "", "Uber to warehouse")
    assert exp["claim"]["category"] == "Travel" or exp.get("document", {}).get("category") == "Travel"
