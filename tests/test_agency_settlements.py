"""Tests for office_os/agency/settlements.py"""

from datetime import datetime

import pytest

from office_os.agency.settlements import read, _to_int, _parse_date, match, gst_draft


def test_read_basic(tmp_path, office):
    text = "Order ID,Payout Amount,Fee,Order Date\nO1,5000,500,2025-01-05"
    result = read("meesho", text)
    assert result == [
        {
            "order id": "O1",
            "payout amount": "5000",
            "fee": "500",
            "order date": "2025-01-05",
        }
    ]


def test_read_empty():
    assert read("meesho", "") == []


def test_read_case_insensitive_header(tmp_path, office):
    text = "order id, payout amount, fee, order date\nO1,5000,500,2025-01-05"
    result = read("myntra", text)
    assert result == [
        {
            "order id": "O1",
            "payout amount": "5000",
            "fee": "500",
            "order date": "2025-01-05",
        }
    ]


def test_to_int():
    assert _to_int("5000") == 5000
    assert _to_int("5 000") == 5000
    assert _to_int("") == 0


def test_parse_date():
    assert _parse_date("2025-01-05") == datetime(2025, 1, 5)


def test_match_short_paid():
    payouts = [
        {"order id": "O1", "payout amount": "4500", "fee": "500"},
    ]
    orders = [
        {"order id": "O1", "order total": "5000", "order date": "2025-06-01"},
    ]
    result = match(payouts, orders, now=datetime(2025, 6, 15))
    assert "short_paid" in result
    assert result["short_paid"][0]["shortfall"] == 500


def test_match_unpaid_order_not_paid():
    payouts = []
    orders = [
        {"order id": "O1", "order total": "5000", "order date": "2025-01-01"},
    ]
    result = match(payouts, orders, now=datetime(2025, 6, 15))
    assert "unpaid" in result
    assert result["unpaid"][0]["order id"] == "O1"


def test_match_overcharged():
    payouts = [
        {"order id": "O1", "payout amount": "5000", "fee": "350"},
    ]
    orders = [
        {"order id": "O1", "order total": "5000", "order date": "2025-06-01"},
    ]
    result = match(payouts, orders, now=datetime(2025, 6, 15))
    assert "overcharged" in result
    assert result["overcharged"][0]["fee"] == 350


def test_match_within_fee_limit():
    payouts = [
        {"order id": "O1", "payout amount": "5000", "fee": "300"},
    ]
    orders = [
        {"order id": "O1", "order total": "5000", "order date": "2025-06-01"},
    ]
    result = match(payouts, orders, now=datetime(2025, 6, 15))
    assert "overcharged" not in result


def test_gst_draft():
    payouts = [
        {"order date": "2025-01-15", "taxable value": "10000", "tcs": "200"},
        {"order date": "2025-01-20", "taxable value": "5000", "tcs": "100"},
        {"order date": "2025-02-10", "taxable value": "7000", "tcs": "140"},
    ]
    result = gst_draft(payouts)
    assert result["2025-01"] == [15000, 300]
    assert result["2025-02"] == [7000, 140]


def test_gst_draft_ignores_missing_date():
    payouts = [
        {"order date": "", "taxable value": "10000", "tcs": "200"},
    ]
    assert gst_draft(payouts) == {}
