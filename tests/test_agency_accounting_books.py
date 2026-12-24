import csv
import io
from datetime import date

import pytest

from office_os.agency import books, checks
from office_os.agency.brain import ScriptedBrain

INVOICE = {"number": "S-88", "date": "2026-12-03", "seller_name": "Sun Fabrics", "seller_gstin": "27AAPFU0939F1ZV",
           "buyer_gstin": None, "place_of_supply": "27", "taxable": 1000, "rate": 18, "cgst": 90, "sgst": 90,
           "igst": 0, "total": 1180}


def rows(text):
    return list(csv.DictReader(io.StringIO(text)))


def test_invoice_capture(office):
    out = books.capture_invoice(office, ScriptedBrain([INVOICE]), "TAX INVOICE Sun Fabrics ...")
    assert out["problems"] == [] and "buyer_gstin" not in out["fields"]
    c = checks.get(office, out["check"])
    assert c["status"] == "pending" and "Sun Fabrics" in c["summary"] and c["risk"] == "medium"
    bad = dict(INVOICE, number="S-89", igst=180, cgst=0, sgst=0)
    out = books.capture_invoice(office, ScriptedBrain([bad]), "...")
    assert out["problems"] and checks.get(office, out["check"])["risk"] == "high"


def test_aging_and_reminders(office):
    report = books.aging(rows("""party,invoice,due date,amount,paid
Myntra,INV-1,2026-12-20,10000,0
Rahul Traders,INV-2,2026-10-01,5000,1000
Rahul Traders,INV-3,2026-12-30,2000,2000
"""), today=date(2026, 12, 24))
    assert report["totals"]["1-30"] == 10000 and report["totals"]["61-90"] == 4000
    assert report["parties"]["Rahul Traders"]["61-90"] == 4000 and len(report["items"]) == 2
    made = books.ask_reminders(office, report)
    assert len(made) == 2 and all(c["status"] == "pending" for c in made)
    assert "INV-2" in made[0]["args"]["text"]


def test_reports_and_gst_summary():
    out = books.reports(rows("""account,type,debit,credit
Sales,income,,50000
Purchases,expense,30000,
Rent,expense,8000,
Bank,asset,12000,
"""))
    assert out["profit_and_loss"] == {"income": 50000, "expenses": 38000, "profit": 12000}
    assert out["balanced"] and out["trial_balance"]["Rent"]["debit"] == 8000
    s = books.gst_summary([INVOICE, dict(INVOICE, cgst=0, sgst=0, igst=180)], "input")
    assert s["tax"] == 360 and s["igst"] == 180


def test_expense_claims(office):
    ok = books.claim_expense(office, "Rohit", "05/12/2026", "450", "travel", "auto to warehouse", {"travel": 1000})
    over = books.claim_expense(office, "Rohit", "06/12/2026", "2500", "travel", "taxi", {"travel": 1000})
    assert ok["risk"] == "low" and over["risk"] == "high" and "over the" in over["summary"]


def test_month_end_close(office):
    from office_os.agency import accounting as acc
    recon = acc.reconcile(acc.read_lines("Date,Narration,Amount\n01/12/2026,UPI A,500\n", "bank"),
                          acc.read_lines("Date,Particulars,Amount\n01/12/2026,A,500\n", "books"))
    cl = books.close_checklist(office, "2026-12", recon=recon,
                               gst={"with_problems": 0}, aging_report={"items": []})
    assert cl["ready"] and not cl["closed"]
    j = books.claim_expense(office, "Rohit", "05/12/2026", "450", "travel", "auto", {})
    checks.decide(office, j["id"], True, "yes pay him", "aryan")
    lock = books.ask_to_lock(office, "2026-12", cl)
    with pytest.raises(checks.CheckError):
        books.apply_lock(office, lock["id"])  # not approved yet
    checks.decide(office, lock["id"], True, "yes close December", "aryan")
    books.apply_lock(office, lock["id"])
    assert books.closed_periods(office) == ["2026-12"]
    assert books.approved_journals(office)[0]["refused"] == "its month is closed"


def test_exports_tally_zoho_csv(office):
    e = {"date": "2026-12-05", "amount": -17.7, "debit": "Bank charges", "credit": "Bank",
         "narration": "SMS <charges> & fees", "check": 1, "refused": ""}
    xml = books.tally_xml([e], "Good Wearr")
    assert "<DATE>20261205</DATE>" in xml and "&lt;charges&gt; &amp; fees" in xml
    assert "<AMOUNT>-17.70</AMOUNT>" in xml and "<AMOUNT>17.70</AMOUNT>" in xml
    sent = []
    z = books.ZohoBooks("tok", "600", {"Bank charges": "a1", "Bank": "a2"},
                        transport=lambda u, h, b: sent.append((u, h, b)) or {"code": 0})
    z.post(e)
    assert sent[0][0].endswith("organization_id=600") and sent[0][1]["Authorization"] == "Zoho-oauthtoken tok"
    assert [li["debit_or_credit"] for li in sent[0][2]["line_items"]] == ["debit", "credit"]
    with pytest.raises(ValueError):
        z.post(dict(e, refused="its month is closed"))
    lines = books.journal_csv([e]).splitlines()
    assert lines[1].startswith("2026-12-05,Bank charges,17.70")
