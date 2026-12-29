"""Tests for office_os.agency.competitor_watch."""

from office_os.agency.competitor_watch import (
    THRESHOLD,
    _key,
    _index,
    _pct_change,
    compare,
    line,
)


def _item(brand="Acme", product="Widget", channel="web", price=10000,
          discount=0, in_stock=True, rating=4.5):
    return {
        "brand": brand,
        "product": product,
        "channel": channel,
        "price": price,
        "discount": discount,
        "in_stock": in_stock,
        "rating": rating,
    }


def test_key_and_index():
    item = _item()
    assert _key(item) == ("Acme", "Widget", "web")
    idx = _index([item])
    assert idx[("Acme", "Widget", "web")] is item


def test_pct_change():
    assert _pct_change(0, 100) == 0.0
    assert _pct_change(10000, 9000) == -10.0
    assert _pct_change(10000, 11000) == 10.0


def test_compare_price_drop_and_rise():
    old = [_item(price=10000), _item(product="Gadget", price=10000)]
    new = [_item(price=8000), _item(product="Gadget", price=12000)]
    changes = compare(old, new)
    types = [c["type"] for c in changes["Acme"]]
    assert "price_drop" in types
    assert "price_rise" in types


def test_compare_new_removed_stock_out():
    old = [
        _item(product="A", in_stock=True),
        _item(product="B"),
    ]
    new = [
        _item(product="A", in_stock=False),
        _item(product="C"),
    ]
    changes = compare(old, new)
    types = [c["type"] for c in changes["Acme"]]
    assert "stock_out" in types
    assert "removed" in types
    assert "new" in types


def test_compare_groups_by_brand():
    old = [_item(brand="Acme"), _item(brand="Beta")]
    new = [_item(brand="Acme", price=5000), _item(brand="Beta", price=5000)]
    changes = compare(old, new)
    assert set(changes) == {"Acme", "Beta"}


def test_line_empty_and_summary():
    assert line({}) == "No competitor changes."
    changes = {"Acme": [{"type": "price_drop"}, {"type": "stock_out"}],
               "Beta": [{"type": "new"}, {"type": "removed"}]}
    text = line(changes)
    assert "1 price drop(s)" in text
    assert "1 stock-out(s)" in text
    assert "1 new" in text
    assert "1 removed" in text
    assert "2 brand(s)" in text


def test_threshold_value():
    assert THRESHOLD == 5.0


def test_office_fixture_available(office):
    assert office is not None
