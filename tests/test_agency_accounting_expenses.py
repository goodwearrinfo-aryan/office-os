import json
from datetime import date

import pytest

from office_os.agency import checks
from office_os.agency import expenses as E
from office_os.agency import ledger as L
from office_os.agency.accounting import AccountingError
from office_os.agency.brain import ScriptedBrain

TODAY = date(2026, 12, 24)


@pytest.fixture
def receipt(tmp_path):
    f = tmp_path / "receipt.jpg"
    f.write_bytes(b"jpeg")
    return str(f)


def _claim(**kw):
    base = {"employee": "Ravi Kumar", "date": "2026-12-20", "amount": "820", "category": "Meals",
            "description": "Team lunch, Zomato", "receipt": ""}
    base.update(kw)
    return base


def test_expense_policy_rules(office, tmp_path, receipt, monkeypatch):
    p = E.Policy()
    assert p.limits["Meals"] == 150000 and p.receipt_over == 50000 and p.max_age_days == 60
    assert "Travel" in p.allowed(office) and "Sales" not in p.allowed(office)

    def probs(**kw):
        return E.submit(office, _claim(**kw), p, TODAY)["problems"]
    assert any("receipt is needed" in x for x in probs())                          # ₹820 > ₹500
    assert probs(amount="450") == []                                               # small: no receipt needed
    assert any("future" in x for x in probs(date="2026-12-30", receipt=receipt))
    assert any("days old" in x for x in probs(date="2026-09-01", receipt=receipt))
    assert any("allowed category" in x for x in probs(category="Gifts", receipt=receipt))
    assert any("more than zero" in x for x in probs(amount="0"))
    assert any("can't read the amount" in x for x in probs(amount="lots"))
    assert any("possible duplicate" in x for x in probs(amount="450"))             # same as the one above

    over = E.submit(office, _claim(amount="1,800", receipt=receipt, date="2026-12-21"), p, TODAY)
    assert over["problems"] == [] and over["check"]["risk"] == "medium"
    assert any(w.startswith("over limit") for w in over["warnings"])
    assert "[over limit]" in over["check"]["summary"]

    # categorize: rules first, the brain only when no rule fits
    assert E.categorize("Uber to airport") == "Travel"
    assert E.categorize("IRCTC ticket") == "Travel"
    assert E.categorize("Swiggy dinner") == "Meals"
    assert E.categorize("Google Ads December") == "Marketing"
    assert E.categorize("Google Workspace seats") == "Software"
    assert E.categorize("Shiprocket COD charges") == "Shipping"
    assert E.categorize("Coca cola") is None                                       # "ola" needs a word boundary
    brain = ScriptedBrain([{"category": "office supplies"}, {"category": "Yachts"}])
    assert E.categorize("whiteboard markers", brain) == "Office supplies"
    assert E.categorize("a boat", brain) is None
    guessed = E.submit(office, _claim(category="", description="Ola cab to warehouse", amount="300",
                                      date="2026-12-19"), p, TODAY)
    assert guessed["claim"]["category"] == "Travel" and guessed["problems"] == []

    # a policy file from the environment, in rupees, with no weekend meals
    f = tmp_path / "policy.json"
    f.write_text(json.dumps({"limits": {"Meals": 500}, "receipt_over": 1000, "no_weekend_meals": True,
                             "max_age_days": 30, "categories": ["Meals", "Travel"]}))
    monkeypatch.setenv("OFFICE_EXPENSE_POLICY", str(f))
    q = E.load_policy()
    assert q.limits == {"Meals": 50000} and q.receipt_over == 100000 and q.max_age_days == 30
    assert q.allowed(office) == ["Meals", "Travel"]
    sunday = E.submit(office, _claim(employee="Asha", date="2026-12-20", amount="400"), None, TODAY)
    assert any("weekend" in w for w in sunday["warnings"]) and sunday["check"]["risk"] == "medium"
    assert any("allowed category" in x for x in E.submit(
        office, _claim(employee="Asha", category="Software", amount="99"), None, TODAY)["problems"])
    with pytest.raises(AccountingError):
        E.load_policy(str(tmp_path / "missing.json"))


def test_expense_needs_yes(office, receipt):
    out = E.submit(office, _claim(receipt=receipt), E.Policy(), TODAY)
    assert out["problems"] == []
    c = out["check"]
    assert c["status"] == "pending" and c["action"] == "ledger.post" and c["risk"] == "low"
    doc = out["document"]
    assert doc["kind"] == "expense" and doc["party"] == "Ravi Kumar"
    assert doc["extra"]["employee"] == "Ravi Kumar" and doc["extra"]["receipt"] == receipt
    assert doc["extra"]["check"] == c["id"]
    assert L.Ledger(office).all_vouchers() == []                                   # nothing booked yet
    with pytest.raises(checks.CheckError):
        L.post(office, c["id"])
    checks.decide(office, c["id"], True, "yes, approve Ravi's lunch", "aryan")
    L.post(office, c["id"])
    assert L.balances(L.Ledger(office).all_vouchers()) == {"Meals": 82000, "Employee reimbursements": -82000}

    # a claim with a hard problem is returned, not stored or asked
    bad = E.submit(office, _claim(amount="900", date="2026-12-22"), E.Policy(), TODAY)
    assert bad["check"] is None and bad["document"] is None
    assert len(L.Ledger(office).documents("expense")) == 1

    # GST on a claim with a valid GSTIN is split out as input credit; a bad one is not claimed
    gst = E.submit(office, _claim(amount="1180", tax="180", gstin="09AAGCN5678K1ZQ", category="Software",
                                  description="Notion seats", receipt=receipt), E.Policy(), TODAY)
    legs = {l["account"]: l["amount"] for l in gst["check"]["args"]["legs"]}
    assert legs == {"Software": 100000, "GST input": 18000, "Employee reimbursements": -118000}
    nogst = E.submit(office, _claim(amount="1190", tax="180", gstin="09AAGCN5678K1ZX", category="Software",
                                    description="Figma", receipt=receipt), E.Policy(), TODAY)
    assert any("GST input not claimed" in w for w in nogst["warnings"])
    assert {l["account"] for l in nogst["check"]["args"]["legs"]} == {"Software", "Employee reimbursements"}


def test_expense_summary_and_reimburse(office, receipt):
    p = E.Policy()
    a = E.submit(office, _claim(amount="400", date="2026-12-02"), p, TODAY)
    b = E.submit(office, _claim(amount="2,500", category="Travel", description="Uber", receipt=receipt,
                                date="2026-12-03"), p, TODAY)
    c = E.submit(office, _claim(employee="Asha", amount="300", date="2026-12-04"), p, TODAY)
    d = E.submit(office, _claim(employee="Asha", amount="350", date="2026-11-28"), p, TODAY)
    for out in (a, b, c, d):
        assert out["problems"] == [], out["problems"]
    checks.decide(office, a["check"]["id"], True, "approve", "aryan")
    L.post(office, a["check"]["id"])
    checks.decide(office, b["check"]["id"], True, "approve", "aryan")      # approved, not yet booked
    checks.decide(office, c["check"]["id"], False, "no, personal", "aryan")

    s = E.summary(office, "2026-12")
    assert s["total"] == 40000 + 250000 + 30000
    assert s["by_employee"] == {"Ravi Kumar": 290000, "Asha": 30000}
    assert s["by_category"] == {"Meals": 70000, "Travel": 250000}
    assert s["claims"]["approved"] == 2 and s["claims"]["declined"] == 1 and s["claims"]["pending"] == 0
    assert s["owed"] == {"Ravi Kumar": 290000}                             # Asha's is declined or pending
    with pytest.raises(AccountingError):
        E.summary(office, "December")

    with pytest.raises(AccountingError, match="is owed"):
        E.reimburse(office, "Ravi Kumar", "3,000", "2026-12-24")
    with pytest.raises(AccountingError, match="is owed"):
        E.reimburse(office, "Asha", "300", "2026-12-24")
    r = E.reimburse(office, "Ravi Kumar", "2,900", "2026-12-24")
    v = r["voucher"]
    assert v["kind"] == "payment" and v["party"] == "Ravi Kumar"
    assert {l["account"]: l["amount"] for l in v["legs"]} == {"Employee reimbursements": 290000, "Bank": -290000}
    assert r["check"]["status"] == "pending"                               # on the Approvals tab, not posted
    assert not any(x.kind == "payment" for x in L.Ledger(office).all_vouchers())
    with pytest.raises(AccountingError, match="is owed"):                  # already asked for
        E.reimburse(office, "Ravi Kumar", "100", "2026-12-24")
    checks.decide(office, r["check"]["id"], True, "pay Ravi", "aryan")
    L.post(office, r["check"]["id"])
    assert E.owed(office) == {}
    assert E.summary(office, "2026-11")["by_employee"] == {"Asha": 35000}
