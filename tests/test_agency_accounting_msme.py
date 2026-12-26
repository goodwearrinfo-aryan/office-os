from datetime import date

from office_os.agency import accounting_tab, apar, comparison, msme
from office_os.agency import ledger as L

REGISTER = """Supplier,Category,Activity,Udyam,Agreed days
Fabric Co Pvt Ltd,Micro,Manufacturing,UDYAM-UP-29-0012345,30
Stitch Works,Small,Services,UDYAM-DL-11-0000042,
Big Mill,Medium,Manufacturing,UDYAM-GJ-01-0099999,60
Button Mart,Micro,Trading,UDYAM-UP-29-0054321,
Thread House,Small,Manufacturing,UDYAM-12345,90
"""


def _bill(led, number, party, issued, total):
    led.add_document(L.Document("bill", number, party, issued, issued, total))


def _setup(office, tmp_path):
    led = L.Ledger(office)
    _bill(led, "FAB-1", "Fabric Co", date(2027, 1, 2), 100000)       # 30 agreed days: Feb 1
    _bill(led, "ST-1", "Stitch Works", date(2027, 1, 20), 50000)     # no agreement: 15 days, Feb 4
    _bill(led, "ST-0", "Stitch Works", date(2026, 12, 1), 40000)     # paid Dec 20: 4 days late
    apar.settle(office, "bill", "ST-0", 40000, on=date(2026, 12, 20))
    _bill(led, "TH-1", "Thread House", date(2026, 12, 20), 70000)    # 90 agreed days are cut to 45: Feb 3
    _bill(led, "BM-1", "Big Mill", date(2027, 1, 1), 900000)         # medium: not covered
    _bill(led, "BT-1", "Button Mart", date(2027, 1, 1), 5000)        # trader: not covered
    _bill(led, "ZZ-1", "Zed Supplies", date(2027, 1, 5), 20000)      # status unknown
    path = tmp_path / "suppliers.csv"
    path.write_text(REGISTER)
    return msme.read_suppliers(REGISTER), path


def test_late_and_soon_bills_from_micro_and_small_suppliers(office, tmp_path):
    sup, _ = _setup(office, tmp_path)
    r = msme.check(msme.from_ledger(office), sup, as_of=date(2027, 2, 2))
    by = {b["number"]: b for b in r["bills"]}
    assert by["FAB-1"]["last_day"] == "2027-02-01" and by["FAB-1"]["state"] == "late" and by["FAB-1"]["days_late"] == 1
    assert by["ST-1"]["limit_days"] == 15 and by["ST-1"]["state"] == "due soon"
    assert by["ST-0"]["state"] == "paid late" and by["ST-0"]["days_late"] == 4
    assert by["TH-1"]["limit_days"] == 45 and "cut to 45" in by["TH-1"]["notes"][0]
    assert "Udyam number doesn't look right" in by["TH-1"]["notes"][1]
    assert [p["number"] for p in r["pay_first"]] == ["FAB-1", "TH-1", "ST-1"]
    assert {n["party"]: n["why"] for n in r["not_covered"]} == {"Big Mill": "medium enterprise",
                                                                  "Button Mart": "a trader"}
    assert r["ask_status"] == [{"party": "Zed Supplies", "open": 200.0}]


def test_year_end_moves_late_expenses_to_the_year_paid(office, tmp_path):
    led = L.Ledger(office)
    _bill(led, "M-1", "Fabric Co", date(2027, 2, 1), 30000)    # last day Mar 3, still open on Apr 10
    _bill(led, "M-2", "Fabric Co", date(2027, 3, 20), 20000)   # last day Apr 19, still open: pay by then to keep
    _bill(led, "M-3", "Stitch Works", date(2027, 3, 25), 10000)  # last day Apr 9, paid Apr 5: kept
    apar.settle(office, "bill", "M-3", 10000, on=date(2027, 4, 5))
    r = msme.readable(msme.check(msme.from_ledger(office), msme.read_suppliers(REGISTER), as_of=date(2027, 4, 10)))
    y = r["years"]["2026-27"]
    assert [b["number"] for b in y["moves_to_year_paid"]] == ["M-1"]
    assert [b["number"] for b in y["pay_by_last_day_to_keep"]] == ["M-2"]
    assert any("move to the year they're paid" in s for s in r["summary"])


def test_a_bill_can_carry_its_own_msme_fields_and_acceptance_day(office):
    led = L.Ledger(office)
    led.add_document(L.Document("bill", "X-1", "New Vendor", date(2027, 1, 1), date(2027, 1, 1), 1000,
                                extra={"msme_category": "Micro", "msme_activity": "Services",
                                       "udyam": "UDYAM-KA-03-0000001", "accepted": "2027-01-10"}))
    r = msme.check(msme.from_ledger(office), {}, as_of=date(2027, 1, 12))
    assert r["bills"][0]["last_day"] == "2027-01-25" and r["bills"][0]["notes"] == []


def test_the_dashboard_reads_the_register(office, tmp_path):
    _, path = _setup(office, tmp_path)
    out = accounting_tab.msme_check(office, str(path), as_of="02/02/2027")
    assert out["counts"]["late"] == 1 and out["summary"][0].startswith("1 bill(s)")
    assert "msme_payments" in comparison.OURS["accounting"]
