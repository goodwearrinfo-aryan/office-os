import json
from datetime import date

import pytest

from office_os.agency import gstr1
from office_os.agency.accounting import AccountingError

OURS = "27AAPFU0939F1ZV"   # Maharashtra
BUYER = "29ABCDE1234F1ZW"  # Karnataka


def register():
    return ("Invoice number,Invoice date,Buyer,Buyer GSTIN,Place of supply,Taxable value,Rate,IGST,CGST,SGST,HSN,Status\n"
            f"GW/0001,02/11/2026,Kanpur Retail,{BUYER},29,10000,18,1800,,,6109,\n"   # B2B inter-state
            "GW/0002,03/11/2026,Walk-in,,27,1000,5,,25,25,6109,\n"                     # B2CS intra
            "GW/0003,04/11/2026,Asha,,07,150000,12,18000,,,6112,\n"                    # B2CL (>1 lakh, inter)
            "GW/0004,05/11/2026,Ravi,,07,2000,12,240,,,6112,\n"                        # B2CS inter
            "GW/0006,06/11/2026,Walk-in,,27,1000,5,,25,25,6109,\n"                     # 0005 is skipped
            "GW/0007,07/11/2026,Wrong Tax,,27,1000,18,,25,25,6109,\n"                  # tax doesn't fit 18%
            "GW/0008,08/11/2026,Mixed,,07,1000,18,,90,90,6109,\n"                      # CGST on inter-state
            "GW/0009,09/11/2026,Gone,,27,1000,5,,25,25,6109,cancelled\n"
            "GW/0010,01/10/2026,Old,,27,1000,5,,25,25,6109,\n")                        # October: left out


def test_gstr1_draft_and_checks():
    sales = gstr1.read_register(register(), OURS[:2])
    out = gstr1.build(sales, OURS, "2026-11")
    d, s = out["draft"], out["summary"]
    assert d["gstin"] == OURS and d["fp"] == "112026"
    assert [b["ctin"] for b in d["b2b"]] == [BUYER]
    inv = d["b2b"][0]["inv"][0]
    assert inv["inum"] == "GW/0001" and inv["idt"] == "02-11-2026" and inv["pos"] == "29" and inv["val"] == 11800.0
    assert inv["itms"][0]["itm_det"] == {"txval": 10000.0, "rt": 18.0, "iamt": 1800.0, "camt": 0.0, "samt": 0.0,
                                         "csamt": 0.0}
    assert d["b2cl"][0]["pos"] == "07" and d["b2cl"][0]["inv"][0]["inum"] == "GW/0003"
    intra5 = [r for r in d["b2cs"] if r["sply_ty"] == "INTRA" and r["rt"] == 5.0][0]
    assert intra5["txval"] == 2000.0 and intra5["camt"] == 50.0  # GW/0002 and GW/0006, not the cancelled one
    assert {h["hsn_sc"] for h in d["hsn"]["data"]} == {"6109", "6112"}
    series = d["doc_issue"]["doc_det"][0]["docs"][0]
    assert series["from"] == "GW/0001" and series["to"] == "GW/0009" and series["cancel"] == 1
    assert s["cancelled"] == 1 and s["missing_numbers"] == ["GW/0005"] and s["left_out_other_months"] == 1
    assert s["invoices"] == 7
    probs = " | ".join(out["problems"])
    assert "GW/0005 is skipped" in probs
    assert "GW/0007: tax is ₹50.00 but 18% of ₹1,000.00 is ₹180.00" in probs
    assert "GW/0008 is inter-state" in probs
    assert "GW/0001" not in probs and "GW/0010" not in probs
    json.loads(gstr1.to_json(out))


def test_bad_gstins_are_caught():
    sales = gstr1.read_register(register().replace(BUYER, "29ABCDE1234F1ZA"), OURS[:2])
    out = gstr1.build(sales, OURS, "2026-11")
    assert any("check digit" in p for p in out["problems"])
    with pytest.raises(AccountingError):
        gstr1.build(sales, "27AAPFU0939F1ZA", "2026-11")


def test_from_the_books_and_dashboard(office, tmp_path):
    from office_os.agency import accounting_tab as acct
    from office_os.agency import ledger as L
    led = L.Ledger(office)
    led.add_document(L.Document("invoice", "GW/0101", "Kanpur Retail", date(2026, 11, 2), date(2026, 12, 2),
                                1000000, 180000, gstin=BUYER))
    led.add_document(L.Document("invoice", "GW/0102", "Walk-in", date(2026, 11, 3), date(2026, 11, 3),
                                100000, 5000))
    out = acct.gstr1_prep(office, "2026-11", OURS)
    assert out["summary"]["to_registered_buyers"] == 1 and out["summary"]["small_b2c_rows"] == 1
    assert out["problems"] == []
    draft = json.loads(open(out["file"]).read())
    b2cs = draft["b2cs"][0]
    assert b2cs["sply_ty"] == "INTRA" and b2cs["camt"] == 25.0 and b2cs["samt"] == 25.0  # tax split in-state
    assert draft["b2b"][0]["inv"][0]["itms"][0]["itm_det"]["iamt"] == 1800.0
    assert acct.gstr1_prep(office, "Nov", OURS)["error"].startswith("month")
