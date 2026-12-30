from datetime import date

import pytest

from office_os.agency import checks
from office_os.agency import ledger as L
from office_os.agency.accounting import AccountingError


def _inv(n="GW/1", total=118000):
    return L.Document("invoice", n, "Myntra", date(2026, 12, 1), date(2026, 12, 31), 100000, 18000)


def test_voucher_posts_only_after_yes(office):
    v = _inv().voucher()
    assert v.problems() == []
    c = L.ask(office, v)
    assert c["status"] == "pending"
    with pytest.raises(checks.CheckError):
        L.post(office, c["id"])
    checks.decide(office, c["id"], True, "yes book it", "aryan")
    L.post(office, c["id"])
    bal = L.balances(L.Ledger(office).all_vouchers())
    assert bal == {"Accounts receivable": 118000, "Sales": -100000, "GST output": -18000}
    with pytest.raises(checks.CheckError):
        L.post(office, c["id"])  # runs once


def test_unbalanced_and_locked_refused(office):
    bad = L.Voucher(date(2026, 12, 2), "x", [L.Leg("Bank", 100), L.Leg("Sales", -90)])
    with pytest.raises(AccountingError, match="differ"):
        L.ask(office, bad)
    led = L.Ledger(office)
    led.lock_month("2026-11")
    with pytest.raises(AccountingError, match="locked"):
        L.ask(office, L.Voucher(date(2026, 11, 30), "late", [L.Leg("Bank", 100), L.Leg("Sales", -100)]))


def test_documents_and_payments(office):
    led = L.Ledger(office)
    led.add_document(_inv())
    led.add_document(_inv())  # duplicate kept once
    assert len(led.documents("invoice")) == 1
    d = led.apply_payment("invoice", "GW/1", 18000)
    assert d.open_amount == 100000
    bill = L.Document("bill", "B-9", "Fabric Co", date(2026, 12, 3), date(2026, 12, 18), 50000, 2500,
                      category="Purchases")
    legs = {l.account: l.amount for l in bill.voucher().legs}
    assert legs == {"Purchases": 50000, "GST input": 2500, "Accounts payable": -52500}
