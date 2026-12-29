"""Tests for Office order profit and courier comparison.

Made-up numbers only; no network, no keys, no real clocks.
"""

import office_os.agency.order_profit as op


def test_profit_subtracts_all_cost_keys():
    order = {"sale_price": 50000}
    costs = {"goods": 20000, "fees": 3000, "shipping": 5000,
             "packaging": 1000, "returns": 2000}
    assert op.profit(order, costs) == 19000


def test_profit_missing_costs_count_as_zero():
    order = {"sale_price": 10000}
    assert op.profit(order, {"goods": 4000}) == 6000


def test_profit_with_gst_bps():
    order = {"sale_price": 10000}
    costs = {"goods": 5000}
    # 18% GST on 10000 paise = 1800 paise
    assert op.profit(order, costs, gst_bps=1800) == 3200


def test_profit_gst_is_floor_division():
    order = {"sale_price": 9999}
    assert op.profit(order, {}, gst_bps=1800) == 9999 - (9999 * 1800) // 10000


def test_profit_zero_sale_is_non_positive():
    assert op.profit({}, {}) == 0


def test_cost_keys_are_the_five_expected():
    assert op.COST_KEYS == ("goods", "fees", "shipping", "packaging", "returns")


def test_couriers_rank_by_price_then_days():
    rates = [
        {"name": "BlueDart", "price": 6000, "days": 2},
        {"name": "India Post", "price": 4000, "days": 5},
        {"name": "Delhivery", "price": 6000, "days": 1},
    ]
    parcel = {"weight_g": 500, "pincode": "560001"}
    ranked = op.couriers(rates, parcel)
    assert [q["name"] for q in ranked] == [
        "India Post", "Delhivery", "BlueDart"]


def test_couriers_attach_parcel_copy():
    parcel = {"weight_g": 500}
    ranked = op.couriers([{"name": "X", "price": 100, "days": 1}], parcel)
    assert ranked[0]["parcel"] == parcel
    assert ranked[0]["parcel"] is not parcel


def test_couriers_do_not_mutate_input():
    rates = [{"name": "Y", "price": 200, "days": 3}]
    parcel = {"weight_g": 100}
    op.couriers(rates, parcel)
    assert rates == [{"name": "Y", "price": 200, "days": 3}]


def test_couriers_empty_rates():
    assert op.couriers([], {"weight_g": 1}) == []
