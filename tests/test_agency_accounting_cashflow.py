from datetime import date

from office_os.agency import accounting_tab, apar, cashflow, comparison
from office_os.agency import ledger as L

AS_OF = date(2026, 12, 28)   # a Monday


def _docs(office):
    led = L.Ledger(office)
    # Myntra paid two earlier invoices 20 and 30 days late: it usually pays 25 days late.
    for n, due, paid_on in (("GW/90", date(2026, 9, 30), date(2026, 10, 20)),
                            ("GW/95", date(2026, 10, 31), date(2026, 11, 30))):
        led.add_document(L.Document("invoice", n, "Myntra", date(2026, 9, 1), due, 100000))
        apar.settle(office, "invoice", n, 100000, on=paid_on)
    led.add_document(L.Document("invoice", "GW/120", "Myntra", date(2026, 12, 10), date(2027, 1, 9), 200000))
    led.add_document(L.Document("invoice", "GW/121", "Rahul Traders", date(2026, 12, 10), date(2027, 1, 4), 50000))
    led.add_document(L.Document("invoice", "GW/60", "Old Shop", date(2026, 7, 1), date(2026, 8, 1), 30000))
    led.add_document(L.Document("bill", "FAB-9", "Fabric Co", date(2026, 12, 1), date(2026, 12, 20), 120000))
    led.add_document(L.Document("bill", "PKG-3", "Pack Co", date(2026, 12, 15), date(2027, 1, 12), 80000))
    return led


def test_the_forecast_waits_for_slow_payers(office):
    _docs(office)
    r = cashflow.forecast(office, opening=150000, as_of=AS_OF, floor=50000)
    assert r["habits"] == {"Myntra": 25} and r["habit_default"] == 25
    days = {i["what"]: (w["week"], i["day"]) for w in r["weeks"] for i in w["items"]}
    assert days["invoice GW/120"] == (6, "2027-02-03")       # due Jan 9, plus Myntra's 25 days
    assert days["invoice GW/121"][1] == "2027-01-29"         # no history: everyone's median, 25 days
    assert days["bill FAB-9"] == (1, "2026-12-28")           # overdue bills fall in the first week
    assert [d["number"] for d in r["doubtful"]] == ["GW/60"]  # 149 days late, left out
    assert r["weeks"][0]["closing"] == 300.0 and r["closing"] == 2000.0


def test_the_first_week_under_the_floor_names_the_bills(office):
    _docs(office)
    r = cashflow.readable(cashflow.forecast(office, opening=150000, as_of=AS_OF, floor=50000))
    b = r["below_floor"]
    assert b["week"] == 1 and b["short_by"] == 200.0 and [i["what"] for i in b["bills_that_week"]] == ["bill FAB-9"]
    assert r["lowest"] == {"week": 3, "balance": -500.0}     # Pack Co is paid before either invoice comes in
    assert any("doubtful" in line for line in r["summary"])


def test_repeats_land_monthly_and_every_n_days(office):
    rep = [{"name": "Salaries", "amount": -100000, "day_of_month": 31},
           {"name": "Ads", "amount": -10000, "every_days": 14, "first": "2026-12-30"}]
    r = cashflow.forecast(office, opening=1000000, as_of=AS_OF, weeks=9, repeats=rep)
    sal = [i["day"] for w in r["weeks"] for i in w["items"] if i["what"] == "Salaries"]
    ads = [i["day"] for w in r["weeks"] for i in w["items"] if i["what"] == "Ads"]
    assert sal == ["2026-12-31", "2027-01-31", "2027-02-28"]  # short months use their last day
    assert ads[:3] == ["2026-12-30", "2027-01-13", "2027-01-27"]


def test_payments_from_posted_receipts_are_dated(office):
    led = L.Ledger(office)
    led.add_document(L.Document("invoice", "GW/7", "Myntra", date(2026, 11, 1), date(2026, 11, 30), 100000))
    led.apply_payment("invoice", "GW/7", 100000, on=date(2026, 12, 12))
    assert cashflow.payment_habits(led.documents("invoice"))["parties"]["Myntra"] == {"days_late": 12, "paid_invoices": 1}


def test_the_dashboard_reads_repeats_in_plain_lines(office):
    _docs(office)
    out = accounting_tab.cash_forecast(office, "1,500", floor="500", weeks=4,
                                       repeats="Salaries, -2,50,000, day 1\nRent, -600, every 30 days", as_of="28/12/2026")
    sal = [i for w in out["weeks"] for i in w["items"] if i["what"] == "Salaries"]
    assert sal and sal[0]["amount"] == -250000.0 and len(out["weeks"]) == 4
    assert "error" in accounting_tab.cash_forecast(office, "100", repeats="Rent every month")
    assert "cash_forecast" in comparison.OURS["accounting"]
