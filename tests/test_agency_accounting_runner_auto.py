"""Tests for office_os.agency.accounting_runner.carry_out."""
from __future__ import annotations

import pytest
from office_os.agency import accounting_runner


class FakeCheck:
    """A minimal approved check dict."""
    def __init__(self, id: str, action: str, args: dict | None = None):
        self.id = id
        self.action = action
        self.args = args or {}


def test_carry_out_ledger_post(office, tmp_path, monkeypatch):
    """carry_out posts a ledger voucher for an approved ledger.post check."""
    # Arrange: one approved ledger.post check
    check = {"id": "chk-1", "action": "ledger.post", "args": {}}
    monkeypatch.setattr(accounting_runner.checks, "listing", lambda s, status: [check])

    # Fake ledger.post returns a voucher row
    def fake_post(settings, check_id):
        return {"id": "voucher-42", "amount": 10000}
    monkeypatch.setattr("office_os.agency.ledger.post", fake_post)

    # Act
    result = accounting_runner.carry_out(office, limit=10)

    # Assert: one done entry with voucher id
    assert result["done"] == [{"check": "chk-1", "action": "ledger.post", "voucher": "voucher-42"}]
    assert result["failed"] == []
    assert result["skipped"] == []
    assert result["ready_to_send"] == []


def test_carry_out_close_lock(office, tmp_path, monkeypatch):
    """carry_out locks a month via close.lock for an approved close.lock check."""
    check = {"id": "chk-2", "action": "close.lock", "args": {"period": "2024-01"}}
    monkeypatch.setattr(accounting_runner.checks, "listing", lambda s, status: [check])

    # Fake close.close returns a dict with locked period
    def fake_close(settings, check_id):
        return {"locked": "2024-01", "by": "tester"}
    monkeypatch.setattr("office_os.agency.close.close", fake_close)

    result = accounting_runner.carry_out(office, limit=10)

    # close.close result is merged with check and action
    assert result["done"] == [{
        "check": "chk-2",
        "action": "close.lock",
        "locked": "2024-01",
        "by": "tester"
    }]
    assert result["failed"] == []


def test_carry_out_accounting_lock_period(office, tmp_path, monkeypatch):
    """carry_out applies a period lock via accounting.lock_period."""
    check = {"id": "chk-3", "action": "accounting.lock_period", "args": {"period": "2024-02"}}
    monkeypatch.setattr(accounting_runner.checks, "listing", lambda s, status: [check])

    # Fake books.apply_lock returns None (mutates state)
    def fake_apply_lock(settings, check_id):
        return None
    monkeypatch.setattr("office_os.agency.books.apply_lock", fake_apply_lock)

    result = accounting_runner.carry_out(office, limit=10)

    assert result["done"] == [{
        "check": "chk-3",
        "action": "accounting.lock_period",
        "locked": "2024-02"
    }]
    assert result["failed"] == []


def test_carry_out_connector_push_success(office, tmp_path, monkeypatch):
    """carry_out pushes a voucher via connector.push when connector exists."""
    check = {"id": "chk-4", "action": "connector.push", "args": {"connector": "tally"}}
    monkeypatch.setattr(accounting_runner.checks, "listing", lambda s, status: [check])

    # Fake connector.make returns a dummy connector object
    class DummyConn:
        pass
    def fake_make(name, env, transport):
        return DummyConn()
    monkeypatch.setattr("office_os.agency.connectors.make", fake_make)

    # Fake push_approved returns a result dict
    def fake_push_approved(settings, conn, check_id):
        return {"pushed": True, "external_id": "ext-123"}
    monkeypatch.setattr("office_os.agency.connectors.push_approved", fake_push_approved)

    result = accounting_runner.carry_out(office, limit=10)

    assert result["done"] == [{
        "check": "chk-4",
        "action": "connector.push",
        "result": {"pushed": True, "external_id": "ext-123"}
    }]
    assert result["skipped"] == []


def test_carry_out_connector_push_skipped_on_error(office, tmp_path, monkeypatch):
    """carry_out skips connector.push when make raises ConnectorError or ValueError."""
    from office_os.agency.connectors.base import ConnectorError
    check = {"id": "chk-5", "action": "connector.push", "args": {"connector": "unknown"}}
    monkeypatch.setattr(accounting_runner.checks, "listing", lambda s, status: [check])

    def fake_make(name, env, transport):
        raise ConnectorError("no such connector")
    monkeypatch.setattr("office_os.agency.connectors.make", fake_make)

    result = accounting_runner.carry_out(office, limit=10)

    assert result["done"] == []
    assert result["skipped"] == [{
        "check": "chk-5",
        "action": "connector.push",
        "why": "no such connector"
    }]


def test_carry_out_reminder_send_ready_to_send(office, tmp_path, monkeypatch):
    """carry_out lists reminder.send checks in ready_to_send, does not send."""
    check = {
        "id": "chk-6",
        "action": "reminder.send",
        "args": {"party": "cust-1", "text": "Please pay"}
    }
    monkeypatch.setattr(accounting_runner.checks, "listing", lambda s, status: [check])

    result = accounting_runner.carry_out(office, limit=10)

    assert result["done"] == []
    assert result["ready_to_send"] == [{
        "check": "chk-6",
        "party": "cust-1",
        "text": "Please pay"
    }]


def test_carry_out_reminder_draft_ready_to_send(office, tmp_path, monkeypatch):
    """carry_out lists reminder.draft checks in ready_to_send."""
    check = {
        "id": "chk-7",
        "action": "reminder.draft",
        "args": {"party": "cust-2", "text": "Draft reminder"}
    }
    monkeypatch.setattr(accounting_runner.checks, "listing", lambda s, status: [check])

    result = accounting_runner.carry_out(office, limit=10)

    assert result["ready_to_send"] == [{
        "check": "chk-7",
        "party": "cust-2",
        "text": "Draft reminder"
    }]


def test_carry_out_failed_check_isolated(office, tmp_path, monkeypatch):
    """carry_out records a failed check but continues processing others."""
    check_ok = {"id": "chk-ok", "action": "ledger.post", "args": {}}
    check_fail = {"id": "chk-fail", "action": "ledger.post", "args": {}}
    monkeypatch.setattr(accounting_runner.checks, "listing", lambda s, status: [check_ok, check_fail])

    call_count = {"n": 0}
    def fake_post(settings, check_id):
        call_count["n"] += 1
        if check_id == "chk-fail":
            raise RuntimeError("ledger down")
        return {"id": "v-1"}
    monkeypatch.setattr("office_os.agency.ledger.post", fake_post)

    result = accounting_runner.carry_out(office, limit=10)

    # First succeeds, second fails, both attempted
    assert call_count["n"] == 2
    assert result["done"] == [{"check": "chk-ok", "action": "ledger.post", "voucher": "v-1"}]
    assert result["failed"] == [{
        "check": "chk-fail",
        "action": "ledger.post",
        "why": "ledger down"
    }]


def test_carry_out_respects_limit(office, tmp_path, monkeypatch):
    """carry_out processes at most `limit` checks."""
    checks_list = [
        {"id": f"chk-{i}", "action": "ledger.post", "args": {}}
        for i in range(5)
    ]
    monkeypatch.setattr(accounting_runner.checks, "listing", lambda s, status: checks_list)

    def fake_post(settings, check_id):
        return {"id": f"v-{check_id}"}
    monkeypatch.setattr("office_os.agency.ledger.post", fake_post)

    result = accounting_runner.carry_out(office, limit=3)

    assert len(result["done"]) == 3
    assert result["done"][0]["check"] == "chk-0"
    assert result["done"][2]["check"] == "chk-2"


def test_carry_out_empty_listing(office, tmp_path, monkeypatch):
    """carry_out returns empty lists when no approved checks exist."""
    monkeypatch.setattr(accounting_runner.checks, "listing", lambda s, status: [])

    result = accounting_runner.carry_out(office, limit=10)

    assert result == {
        "done": [],
        "failed": [],
        "skipped": [],
        "ready_to_send": []
    }
