"""Tests for office_os/agency/order_profit.py."""

import pytest
from datetime import datetime, timedelta

from office_os.agency.order_profit import Order, Costs, profit, couriers


@pytest.fixture
def office():
    """Provide a dummy Office Settings object for tests."""
    class DummySettings:
        pass

    return DummySettings()


def test_profit_basic():
    order = Order(revenue=10000)  # 100 rupees
    costs = Costs(
        goods=2000,
        marketplace_fee=1000,
        shipping=500,
        packaging=200,
        returns=100,
        gst=800,
    )
    assert profit(order, costs) == 5400  # 54 rupees


def test_profit_negative():
    order = Order(revenue=5000)
    costs = Costs(
        goods=6000,
        marketplace_fee=1000,
        shipping=500,
        packaging=200,
        returns=100,
        gst=800,
    )
    assert profit(order, costs) == -3600  # loss of 36 rupees


def test_couriers_empty():
    rates = []
    parcel = "parcel-123"
    result = couriers(rates, parcel)
    assert result == {"best_price": 0, "best_days": 0}


def test_couriers_multiple():
    rates = [(5000, 2), (3000, 5), (5000, 1)]
    parcel = "parcel-123"
    result = couriers(rates, parcel)
    # smallest price is 3000, days=5
    assert result == {"best_price": 3000, "best_days": 5}


def test_couriers_tie_price():
    rates = [(4000, 3), (4000, 1), (5000, 2)]
    parcel = "parcel-123"
    result = couriers(rates, parcel)
    # tie on price, choose smallest days
    assert result == {"best_price": 4000, "best_days": 1}


def test_couriers_tie_days():
    rates = [(4000, 2), (3000, 3), (3000, 1)]
    parcel = "parcel-123"
    result = couriers(rates, parcel)
    # smallest price is 3000, choose smallest days (1)
    assert result == {"best_price": 3000, "best_days": 1}


def test_couriers_single():
    rates = [(2500, 4)]
    parcel = "parcel-123"
    result = couriers(rates, parcel)
    assert result == {"best_price": 2500, "best_days": 4}


def test_couriers_with_parcel_not_used():
    rates = [(1000, 1), (2000, 2)]
    parcel = "some-very-long-identifier-that-should-not-matter"
    result = couriers(rates, parcel)
    assert result == {"best_price": 1000, "best_days": 1}


def test_profit_with_zero_values():
    order = Order(revenue=0)
    costs = Costs(
        goods=0,
        marketplace_fee=0,
        shipping=0,
        packaging=0,
        returns=0,
        gst=0,
    )
    assert profit(order, costs) == 0


def test_couriers_with_negative_prices():
    # Not expected in production, but test that min works with negative values.
    rates = [(-500, 1), (-300, 2), (-500, 3)]
    parcel = "parcel-123"
    result = couriers(rates, parcel)
    # smallest price is -500, tie on price choose smallest days (1)
    assert result == {"best_price": -500, "best_days": 1}
