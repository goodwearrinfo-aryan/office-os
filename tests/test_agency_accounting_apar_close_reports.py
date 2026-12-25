from datetime import date

import pytest

from office_os.agency import apar, checks, close, reports
from office_os.agency import ledger as L
from office_os.agency.accounting import AccountingError, read_lines


def _book(office, v):
    c = L.ask(office, v)
    checks.decide(office, c["id"], True, "yes book it", "aryan")
    return L.post(office, c["id"])


def _setup(office):
    led = L.Ledger(office)
    docs = [
        L.Document("invoice", "GW/101", "Myntra", date(2026, 10, 1), date(2026, 10, 31), 100000, 18000),
        L.Document("invoice", "GW/102", "Rahul Traders", date(2026, 12, 1), date(2026, 12, 16), 50000, 9000),
        L.Document("bill", "FAB-7", "Fabric Co", date(2026, 12, 3), date(2026, 12, 20), 40000, 2000,
                   category="Purchases"),
    ]
    for d in docs:
        led.add_document(d)
        _book(office, d.voucher())
    return led


def test_ap_ar_aging_and_receipts(office):
    led = _setup(office)
    ag = apar.aging(office, "invoice", date(2026, 12, 24))
    assert ag["buckets"]["31-60"] == 1180.0 and ag["buckets"]["1-30"] == 590.0 and ag["total"] == 1770.0
    assert apar.aging(office, "bill", date(2026, 12, 24))["buckets"]["1-30"] == 420.0
    bank = read_lines("Date,Narration,Debit,Credit\n"
                      "20/12/2026,NEFT from MYNTRA ref GW/101,,1180\n"
                      "21/12/2026,UPI RAHUL TRADERS,,590\n"
                      "22/12/2026,To Fabric Co FAB-7,420,\n"
                      "23/12/2026,Unknown credit,,77\n", "bank")
    out = apar.match_receipts(office, bank)
    assert [(m["document"], m["how"]) for m in out["matched"]] == [
        ("GW/101", "number"), ("GW/102", "amount and party"), ("FAB-7", "number")]
    assert [u["text"] for u in out["unmatched"]] == ["Unknown credit"]
    for m in out["matched"]:
        assert checks.get(office, m["check"])["status"] == "pending"  # nothing posted without a yes
    checks.decide(office, out["matched"][0]["check"], True, "yes Myntra paid", "aryan")
    L.post(office, out["matched"][0]["check"])
    assert apar.aging(office, "invoice", date(2026, 12, 24))["total"] == 590.0  # GW/101 now settled
    plan = apar.pay_plan(office, cash_free=30000, as_of=date(2026, 12, 10))
    assert plan["wait"][0]["number"] == "FAB-7" and plan["pay"] == []


def test_reminders_are_drafts(office):
    _setup(office)
    made = apar.reminders(office, as_of=date(2026, 12, 24))
    assert [c["args"]["party"] for c in made] == ["Myntra", "Rahul Traders"]
    assert all(c["status"] == "pending" and c["action"] == "reminder.send" for c in made)
    assert "GW/101" in made[0]["args"]["text"] and "₹1,180.00" in made[0]["args"]["text"]
    assert apar.reminders(office, as_of=date(2026, 12, 24))[0]["id"] == made[0]["id"]  # not asked twice


def test_reports_balance(office):
    _setup(office)
    _book(office, L.Voucher(date(2026, 12, 5), "Owner capital", [L.Leg("Bank", 500000), L.Leg("Capital", -500000)]))
    _book(office, L.Voucher(date(2026, 12, 6), "Rent December", [L.Leg("Rent", 20000), L.Leg("Bank", -20000)],
                            "payment"))
    tb = reports.trial_balance(office, date(2026, 12, 31))
    assert tb["balanced"]
    pl = reports.profit_and_loss(office, date(2026, 4, 1), date(2027, 3, 31))
    assert pl["total_income"] == 1500.0 and pl["total_expenses"] == 600.0 and pl["net_profit"] == 900.0
    assert pl["gross_profit"] == 1100.0
    bs = reports.balance_sheet(office, date(2026, 12, 31))
    assert bs["balanced"] and bs["equity"]["Profit to date"] == 900.0
    cf = reports.cash_flow(office, date(2026, 12, 1), date(2026, 12, 31))
    assert cf["net_change"] == 4800.0 and cf["by_kind"] == {"journal": 5000.0, "payment": -200.0}
    gst = reports.gst_summary(office, "2026-12")
    assert gst["output_gst"] == 90.0 and gst["input_gst"] == 20.0 and gst["payable"] == 70.0
    assert reports.to_csv(tb["rows"]).splitlines()[0] == "account,debit,credit"


def test_month_close_locks_after_yes(office):
    led = _setup(office)
    _book(office, L.Voucher(date(2026, 11, 5), "Rent November", [L.Leg("Rent", 20000), L.Leg("Bank", -20000)]))
    recon = {"unmatched_bank": [], "unmatched_books": []}
    res = close.checklist(office, "2026-12", recon)
    assert "accruals" in res["left"] and "receivables chased" in res["left"]
    with pytest.raises(AccountingError, match="still open"):
        close.ask_to_close(office, "2026-12", res)
    made = close.ask_suggested(office, res)
    assert made and made[0]["args"]["legs"][0]["account"] == "Rent"
    checks.decide(office, made[0]["id"], True, "yes accrue rent", "aryan")
    L.post(office, made[0]["id"])
    apar.reminders(office, as_of=date(2026, 12, 31))
    res = close.checklist(office, "2026-12", recon)
    assert res["ready"], res["left"]
    c = close.ask_to_close(office, "2026-12", res)
    assert not led.is_locked(date(2026, 12, 15))
    checks.decide(office, c["id"], True, "yes close December", "aryan")
    close.close(office, c["id"])
    with pytest.raises(AccountingError, match="locked"):
        L.ask(office, L.Voucher(date(2026, 12, 30), "late", [L.Leg("Bank", 100), L.Leg("Sales", -100)]))
