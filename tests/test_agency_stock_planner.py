"""Tests for office_os/agency/stock_planner.py."""

import pytest

from office_os.agency.stock_planner import reorder, festival


@pytest.fixture
def office():
    """Office settings (placeholder for future config)."""
    return None


def test_reorder_basic(office):
    stock = {"SKU01": 50, "SKU02": 200}
    sales = {"SKU01": 5, "SKU02": 10}
    result = reorder(stock, sales, lead_days=10)
    assert len(result) == 1
    assert result[0]["sku"] == "SKU01"
    assert result[0]["run_out_in"] == 10
    assert result[0]["suggested_order"] == 0


def test_reorder_no_stock(office):
    result = reorder({}, {}, lead_days=5)
    assert result == []


def test_reorder_high_stock(office):
    stock = {"SKU01": 1000}
    sales = {"SKU01": 5}
    result = reorder(stock, sales, lead_days=10)
    assert result == []


def test_reorder_zero_sales(office):
    stock = {"SKU01": 10}
    sales = {"SKU01": 0}
    result = reorder(stock, sales, lead_days=5)
    assert result == []


def test_festival_basic(office):
    extra = festival(sales_last_year=100000, festival_days=5, uplift=2.0)
    assert extra > 0


def test_festival_uplift(office):
    base = festival(sales_last_year=36500, festival_days=1, uplift=1.0)
    high = festival(sales_last_year=36500, festival_days=1, uplift=2.0)
    assert high == base * 2


def test_festival_zero_sales(office):
    extra = festival(sales_last_year=0, festival_days=10, uplift=1.5)
    assert extra == 0
