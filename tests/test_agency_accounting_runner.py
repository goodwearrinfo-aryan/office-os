from datetime import date

import pytest

from office_os.agency import accounting_runner as runner
from office_os.agency import accounting_tab as tab
from office_os.agency import books, checks, close
from office_os.agency import ledger as L
from office_os.agency.accounting import AccountingError


def _v(day=date(2026, 12, 5), amt=10000):
    return L.Voucher(day, "Shopify payout", [L.Leg("Bank", amt), L.Leg("Sales", -amt)], "receipt", "P-1")


def test_runner_does_approved_steps_once(office):
    c = L.ask(office, _v())
    assert runner.carry_out(office, env={})["done"] == []  # pending: nothing happens
    checks.decide(office, c["id"], True, "yes book it", "aryan")
    out = runner.carry_out(office, env={})
    assert [d["action"] for d in out["done"]] == ["ledger.post"]
    assert runner.carry_out(office, env={})["done"] == []  # once only
    vid = out["done"][0]["voucher"]
    sent = []
    push = tab.push_to_app(office, "webhook", vid)
    checks.decide(office, push["id"], True, "yes send to the ERP", "aryan")
    assert runner.carry_out(office, env={})["skipped"][0]["check"] == push["id"]  # no settings yet: waits
    env = {"ERP_WEBHOOK_URL": "https://hooks.example.com/erp"}
    out = runner.carry_out(office, env=env, transport=lambda *a: sent.append(a) or {"id": "E-9"})
    assert out["done"][0]["action"] == "connector.push" and len(sent) == 1
    assert checks.get(office, push["id"])["status"] == "done"


def test_reminders_never_sent_by_runner(office):
    r = checks.ask(office, "accounting.apar", "reminder.send", {"party": "Myntra", "text": "Hi"}, "Remind Myntra")
    checks.decide(office, r["id"], True, "yes remind them", "aryan")
    out = runner.carry_out(office, env={})
    assert out["ready_to_send"][0]["party"] == "Myntra" and out["done"] == []
    assert checks.get(office, r["id"])["status"] == "approved"


def test_one_lock_for_books_and_ledger(office):
    c = books.ask_to_lock(office, "2026-11", {"items": []})
    checks.decide(office, c["id"], True, "yes close November", "aryan")
    runner.carry_out(office, env={})
    with pytest.raises(AccountingError, match="locked"):
        L.ask(office, _v(date(2026, 11, 20)))
    res = close.checklist(office, "2026-10", {"unmatched_bank": [], "unmatched_books": []})
    c2 = close.ask_to_close(office, "2026-10", res)
    checks.decide(office, c2["id"], True, "yes close October", "aryan")
    runner.carry_out(office, env={})
    assert "2026-10" in books.closed_periods(office) and "2026-11" in books.closed_periods(office)
