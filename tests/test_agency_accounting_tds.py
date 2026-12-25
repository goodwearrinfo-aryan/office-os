"""TDS worksheet under section 393(1) of the Income-tax Act, 2025."""
from datetime import date

import pytest

from office_os.agency import tds
from office_os.agency.accounting import AccountingError

FIRM = "AAAFA1234B"      # a firm: 2% on contracts
PERSON = "ABCPK1234L"    # an individual: 1% on contracts


def bill(day, party, pan, nature, rupees, tds_deducted=None, number=""):
    b = {"row": number or day, "date": date.fromisoformat(day), "party": party, "pan": pan,
         "nature_text": nature, "amount": int(round(rupees * 100)), "number": number,
         "deducted": int(round((tds_deducted or 0) * 100)), "has_deducted": tds_deducted is not None}
    return b


def test_natures_and_payees_are_read_from_plain_words():
    assert tds.nature_of("Legal fees") == "professional"
    assert tds.nature_of("Office rent") == "rent_building"
    assert tds.nature_of("Generator hire rent") == "rent_plant"
    assert tds.nature_of("Machine purchase") == "goods"
    assert tds.nature_of("Courier and freight") == "contract"
    assert tds.nature_of("Tea and snacks") == ""
    assert tds.payee_kind(PERSON) == "individual" and tds.payee_kind(FIRM) == "other"
    assert tds.payee_kind("ABCDE12345") == ""


def test_a_big_contract_bill_has_tds_at_the_payees_rate():
    r = tds.check([bill("2026-05-10", "Shree Printers", FIRM, "printing", 40000),
                   bill("2026-05-11", "Ravi Kumar", PERSON, "job work", 40000)])
    firm, person = r["lines"]
    assert firm["due"] == 800_00 and firm["entry"] == "6(i)"  # 2%
    assert person["due"] == 400_00  # 1% to an individual


def test_crossing_the_yearly_contract_limit_brings_a_catch_up():
    r = tds.check([bill("2026-04-10", "Speedy Freight", FIRM, "freight", 25000),
                   bill("2026-06-10", "Speedy Freight", FIRM, "freight", 25000),
                   bill("2026-08-10", "Speedy Freight", FIRM, "freight", 25000),
                   bill("2026-10-10", "Speedy Freight", FIRM, "freight", 30000),
                   bill("2026-11-10", "Speedy Freight", FIRM, "freight", 10000)])
    dues = [l["due"] for l in r["lines"]]
    assert dues[:3] == [0, 0, 0]
    assert r["lines"][3]["base"] == 105_000_00 and dues[3] == 2_100_00  # the whole year, once
    assert r["lines"][3]["catch_up"] == 75_000_00
    assert dues[4] == 200_00  # after the limit, every bill
    assert any(f["flag"] == "limit_crossed" for f in r["flags"])


def test_professional_fees_start_after_fifty_thousand_a_year():
    r = tds.check([bill("2026-07-01", "Mehta & Co", FIRM, "audit fee", 30000),
                   bill("2026-09-01", "Mehta & Co", FIRM, "audit fee", 30000)])
    assert r["lines"][0]["due"] == 0 and r["lines"][1]["due"] == 6_000_00  # 10% of 60,000


def test_rent_is_by_the_month():
    r = tds.check([bill("2026-04-01", "Landlord", PERSON, "office rent", 45000),
                   bill("2026-05-01", "Landlord", PERSON, "office rent", 60000)])
    assert r["lines"][0]["due"] == 0 and r["lines"][1]["due"] == 6_000_00  # 10% of 60,000


def test_goods_pay_tds_only_beyond_fifty_lakh_and_say_to_check_liability():
    r = tds.check([bill("2026-04-05", "Fabric Mills", FIRM, "fabric", 40_00_000),
                   bill("2026-06-05", "Fabric Mills", FIRM, "fabric", 20_00_000)])
    assert r["lines"][0]["due"] == 0
    assert r["lines"][1]["base"] == 10_00_000_00 and r["lines"][1]["due"] == 1_000_00  # 0.1% of 10 lakh
    assert any(f["flag"] == "goods_condition" for f in r["flags"])
    assert tds.check([bill("2026-04-05", "Fabric Mills", FIRM, "fabric", 60_00_000)],
                     goods_buyer_liable=False)["lines"][0]["due"] == 0


def test_no_pan_means_the_higher_rate():
    r = tds.check([bill("2026-05-10", "Unknown Agency", "", "commission", 30000)])
    assert r["lines"][0]["rate_bp"] == 2000 and r["lines"][0]["due"] == 6_000_00
    assert any(f["flag"] == "no_pan" for f in r["flags"])


def test_short_deduction_is_flagged():
    r = tds.check([bill("2026-05-10", "Shree Printers", FIRM, "printing", 40000, tds_deducted=400)])
    f = [x for x in r["flags"] if x["flag"] == "short"]
    assert f and "₹400.00 less" in f[0]["why"]


def test_an_individual_payer_deducts_only_on_rent_and_big_pooled_payments():
    r = tds.check([bill("2026-05-10", "Shree Printers", FIRM, "printing", 40000),
                   bill("2026-05-11", "Landlord", PERSON, "rent", 60000)], payer="individual")
    assert r["lines"][0]["due"] == 0
    assert r["lines"][1]["entry"] == "2(i)" and r["lines"][1]["due"] == 1_200_00  # 2%
    with pytest.raises(AccountingError):
        tds.check([], payer="company")


def test_deposits_and_return_lines():
    r = tds.check([bill("2027-03-15", "Mehta & Co", FIRM, "legal", 60000),
                   bill("2026-12-20", "Shree Printers", FIRM, "printing", 40000)])
    deps = {d["month"]: d for d in r["deposits"]}
    assert deps["2027-03"]["deposit_by"] == "2027-04-30"
    assert deps["2026-12"]["deposit_by"] == "2027-01-07"
    assert set(r["returns"]) == {"2026-27 Q4", "2026-27 Q3"}
    out = tds.readable(r)
    assert out["total_due"] == 6800.0 and out["bills_with_tds"] == 2
    assert "CA" in out["note"]


def test_reads_a_register_csv():
    text = ("Date,Vendor,PAN,Category,Taxable,TDS\n"
            "10/05/2026,Shree Printers,AAAFA1234B,Printing,\"40,000\",800\n"
            "11/05/2026,Cafe,,Tea and snacks,500,\n")
    rows = tds.read_register(text)
    assert rows[0]["amount"] == 40_000_00 and rows[0]["has_deducted"] and not rows[1]["has_deducted"]
    r = tds.check(rows)
    assert r["lines"][0]["due"] == 800_00 and not [f for f in r["flags"] if f["flag"] == "short"]
    with pytest.raises(AccountingError):
        tds.read_register("Date,Vendor,Amount\nsoon,X,5\n")


def test_the_dashboard_wrapper_reads_a_file_and_picks_a_quarter(office, tmp_path):
    from office_os.agency import accounting_tab as acct
    f = tmp_path / "bills.csv"
    f.write_text("Date,Vendor,PAN,Category,Amount\n2026-05-10,Shree Printers,AAAFA1234B,Printing,40000\n"
                 "2026-11-10,Mehta & Co,AAAFA1234B,Legal,60000\n")
    out = acct.tds_check(office, str(f), quarter="Q1")
    assert out["total_due"] == 6800.0 and list(out["returns"]) == ["2026-27 Q1"]
    assert "error" in acct.tds_check(office)  # no bills in the books yet
