"""Tests for office_os.agency.pay_rules."""
import pytest
from office_os.agency.pay_rules import (
    fingerprint,
    tag,
    check,
    entry,
    line,
)


def test_check_missing_field():
    req = {"kind": "charge", "amount": 1000, "currency": "INR", "customer": "cust", "invoice": "inv", "mode": "test", "at": 1000.0}
    result = check(req, [], [], 10000, 1000.0)
    assert result["verdict"] == "stop"
    assert any("missing field: id" in r for r in result["reasons"])


def test_check_bool_amount():
    req = {"id": "1", "kind": "charge", "amount": True, "currency": "INR", "customer": "cust", "invoice": "inv", "mode": "test", "at": 1000.0}
    result = check(req, [], [], 10000, 1000.0)
    assert result["verdict"] == "stop"
    assert any("amount not int" in r for r in result["reasons"])


def test_check_negative_amount():
    req = {"id": "1", "kind": "charge", "amount": -5, "currency": "INR", "customer": "cust", "invoice": "inv", "mode": "test", "at": 1000.0}
    result = check(req, [], [], 10000, 1000.0)
    assert result["verdict"] == "stop"
    assert any("amount zero or negative" in r for r in result["reasons"])


def test_check_unknown_kind():
    req = {"id": "1", "kind": "bonus", "amount": 1000, "currency": "INR", "customer": "cust", "invoice": "inv", "mode": "test", "at": 1000.0}
    result = check(req, [], [], 10000, 1000.0)
    assert result["verdict"] == "stop"
    assert any("unknown kind: bonus" in r for r in result["reasons"])


def test_check_unknown_mode():
    req = {"id": "1", "kind": "charge", "amount": 1000, "currency": "INR", "customer": "cust", "invoice": "inv", "mode": "testx", "at": 1000.0}
    result = check(req, [], [], 10000, 1000.0)
    assert result["verdict"] == "stop"
    assert any("unknown mode: testx" in r for r in result["reasons"])


def test_check_spend_kind():
    req = {"id": "1", "kind": "spend", "amount": 1000, "currency": "INR", "customer": "cust", "invoice": "inv", "mode": "test", "at": 1000.0}
    result = check(req, [], [], 10000, 1000.0)
    assert result["verdict"] == "stop"
    assert any("kind spend" in r for r in result["reasons"])


def test_check_card_in_customer():
    req = {"id": "1", "kind": "charge", "amount": 1000, "currency": "INR", "customer": "4111 1111 1111 1111", "invoice": "inv", "mode": "test", "at": 1000.0}
    result = check(req, [], [], 10000, 1000.0)
    assert result["verdict"] == "stop"
    assert any("looks like a card" in r for r in result["reasons"])


def test_check_key_in_customer():
    req = {"id": "1", "kind": "charge", "amount": 1000, "currency": "INR", "customer": "sk-abc", "invoice": "inv", "mode": "test", "at": 1000.0}
    result = check(req, [], [], 10000, 1000.0)
    assert result["verdict"] == "stop"
    assert any("looks like a key" in r for r in result["reasons"])


def test_check_refund_above_paid():
    req = {"id": "1", "kind": "refund", "amount": 100, "currency": "INR", "customer": "cust", "invoice": "inv1", "mode": "test", "at": 1000.0}
    invoices = [{"id": "inv1", "customer": "cust", "amount": 200, "currency": "INR", "paid": 50, "status": "open"}]
    result = check(req, invoices, [], 10000, 1000.0)
    assert result["verdict"] == "stop"
    assert any("refund above paid" in r for r in result["reasons"])


def test_check_id_duplicate_fingerprint():
    req1 = {"id": "1", "kind": "charge", "amount": 1000, "currency": "INR", "customer": "cust", "invoice": "inv1", "mode": "test", "at": 1000.0}
    req2 = {"id": "1", "kind": "charge", "amount": 2000, "currency": "INR", "customer": "cust", "invoice": "inv1", "mode": "test", "at": 1000.0}
    history = [{"id": "1", "fingerprint": fingerprint(req1), "customer": tag("cust"), "amount": 1000, "at": 1000.0, "verdict": "ready"}]
    result = check(req2, [], history, 10000, 1000.0)
    assert result["verdict"] == "stop"
    assert any("duplicate id with different fingerprint" in r for r in result["reasons"])


def test_check_same_customer_amount_600s():
    req = {"id": "2", "kind": "charge", "amount": 1000, "currency": "INR", "customer": "cust", "invoice": "inv2", "mode": "test", "at": 1000.0}
    history = [{"id": "1", "fingerprint": "abc", "customer": tag("cust"), "amount": 1000, "at": 1000.0, "verdict": "ready"}]
    result = check(req, [], history, 10000, 1500.0)  # within 600 seconds
    assert result["verdict"] == "hold"
    assert any("same customer and amount within 600 seconds" in r for r in result["reasons"])


def test_check_live_above_limit():
    req = {"id": "1", "kind": "charge", "amount": 20000, "currency": "INR", "customer": "cust", "invoice": "inv1", "mode": "live", "at": 1000.0}
    invoices = [{"id": "inv1", "customer": "cust", "amount": 30000, "currency": "INR", "paid": 0, "status": "open"}]
    result = check(req, invoices, [], 10000, 1000.0)
    assert result["verdict"] == "hold"
    assert any("live request above limit" in r for r in result["reasons"])


def test_check_live_any_when_none():
    req = {"id": "1", "kind": "charge", "amount": 1000, "currency": "INR", "customer": "cust", "invoice": "inv1", "mode": "live", "at": 1000.0}
    invoices = [{"id": "inv1", "customer": "cust", "amount": 2000, "currency": "INR", "paid": 0, "status": "open"}]
    result = check(req, invoices, [], None, 1000.0)
    assert result["verdict"] == "hold"
    assert any("any live request when limit is None" in r for r in result["reasons"])


def test_check_no_invoice():
    req = {"id": "1", "kind": "charge", "amount": 1000, "currency": "INR", "customer": "cust", "invoice": "missing", "mode": "test", "at": 1000.0}
    result = check(req, [], [], 10000, 1000.0)
    assert result["verdict"] == "hold"
    assert any("no invoice with missing" in r for r in result["reasons"])


def test_check_ready_live():
    req = {"id": "1", "kind": "charge", "amount": 1000, "currency": "INR", "customer": "cust", "invoice": "inv1", "mode": "live", "at": 1000.0}
    invoices = [{"id": "inv1", "customer": "cust", "amount": 2000, "currency": "INR", "paid": 0, "status": "open"}]
    result = check(req, invoices, [], 10000, 1000.0)
    assert result["verdict"] == "ready"
    assert any("Real money: waits for your yes" in r for r in result["reasons"])


def test_check_same_id_same_fingerprint_repeats_verdict():
    req = {"id": "1", "kind": "charge", "amount": 1000, "currency": "INR", "customer": "cust", "invoice": "inv1", "mode": "test", "at": 1000.0}
    history = [{"id": "1", "fingerprint": fingerprint(req), "customer": tag("cust"), "amount": 1000, "at": 1000.0, "verdict": "hold"}]
    result = check(req, [], history, 10000, 1000.0)
    assert result["verdict"] == "hold"
    assert result["reasons"] == []


def test_line():
    req = {"id": "1", "kind": "charge", "amount": 118000, "currency": "INR", "customer": "cust", "invoice": "inv1", "mode": "test", "at": 1000.0}
    result = {"verdict": "ready", "reasons": []}
    sentence = line(req, result)
    assert "₹1,180.00" in sentence
    assert "Charge" in sentence
    assert "ready" in sentence
    assert len(sentence.split()) < 30


def test_entry():
    req = {"id": "1", "kind": "charge", "amount": 1000, "currency": "INR", "customer": "cust", "invoice": "inv1", "mode": "test", "at": 1000.0}
    result = {"verdict": "ready", "reasons": []}
    now = 1000.0
    ent = entry(req, result, now)
    assert ent["id"] == "1"
    assert ent["fingerprint"] == fingerprint(req)
    assert ent["customer"] == tag("cust")
    assert ent["amount"] == 1000
    assert ent["at"] == now
    assert ent["verdict"] == "ready"
