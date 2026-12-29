from __future__ import annotations

import re
from datetime import date
from pathlib import Path

import pytest

from office_os.agency.seller import (
    CHANNELS,
    sample_seller,
    _parse_date,
    read_orders,
    stock_view,
    _new_orders_lines,
    _late_lines,
    _return_lines,
    _low_stock_lines,
    day_view,
)

SAMPLE_CSV = Path(__file__).resolve().parents[1] / "docs" / "samples" / "seller-orders.csv"
TODAY = date(2025, 1, 12)


@pytest.fixture
def orders():
    return read_orders(SAMPLE_CSV)


@pytest.fixture
def stock(tmp_path):
    p = tmp_path / "stock.csv"
    p.write_text("sku,stock\nSO-BLK-M,3\nSO-WHT-L,10\nSO-NAV-S,5\n")
    return stock_view(p)


def test_sample_seller_is_invented():
    s = sample_seller()
    assert s["name"] == "Seller One"
    assert set(s["channels"]) == set(CHANNELS)
    assert s["skus"]


def test_parse_date():
    assert _parse_date("2025-01-12") == date(2025, 1, 12)
    assert _parse_date("12-01-2025") == date(2025, 1, 12)
    assert _parse_date("") is None
    assert _parse_date(None) is None


def test_read_orders_reads_each_channel(orders):
    assert orders
    channels = {o["channel"] for o in orders}
    assert channels == {"shopify", "myntra", "meesho"}
    for o in orders:
        assert o["order_id"]
        assert o["sku"]
        assert o["qty"] >= 1


def test_stock_view_reads_csv(stock):
    assert stock == {"SO-BLK-M": 3, "SO-WHT-L": 10, "SO-NAV-S": 5}


def test_new_orders_per_channel(orders):
    lines = _new_orders_lines(sample_seller(), orders, TODAY)
    assert lines == ["shopify: 2 new orders", "myntra: 2 new orders", "meesho: 0 new orders"]


def test_late_orders(orders):
    lines = _late_lines(orders, TODAY)
    assert len(lines) == 1
    assert "2 orders" in lines[0]
    assert "SO-1003" in lines[0]
    assert "SO-1007" in lines[0]


def test_returns(orders):
    lines = _return_lines(orders)
    assert len(lines) == 1
    assert "returns: 2" in lines[0]
    assert "SO-1004" in lines[0]
    assert "SO-1009" in lines[0]


def test_low_stock_worst_first(orders, stock):
    lines = _low_stock_lines(sample_seller(), orders, stock, TODAY)
    assert lines[0].startswith("low stock: SO-BLK-M")
    assert lines[1].startswith("low stock: SO-NAV-S")
    assert not any("SO-WHT-L" in l for l in lines)


def test_day_view_lines(orders, stock, office):
    lines = day_view(sample_seller(), orders, stock, TODAY)
    assert lines[0].startswith("shopify:")
    assert any(l.startswith("late:") for l in lines)
    assert any(l.startswith("returns:") for l in lines)
    assert any(l.startswith("low stock:") for l in lines)


def test_no_phone_or_email_in_lines(orders, stock, office):
    lines = day_view(sample_seller(), orders, stock, TODAY)
    phone = re.compile(r"(?:\+?91[\s-]?)?[6-9]\d{9}")
    email = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
    for line in lines:
        assert not phone.search(line)
        assert not email.search(line)
