"""Tests for office_os.agency.returns_risk."""
from __future__ import annotations

import pytest

from office_os.agency.returns_risk import (
    ReturnsRiskError,
    ScoreResult,
    _customer_return_rate,
    _cod_signal,
    _size_return_rate,
    _multi_size_signal,
    _pin_return_rate,
    score,
    flag,
    rto_by_pin,
    return_reasons,
)


def test_score_returns_zero_when_no_history(office, tmp_path):
    """Score is 0 with empty history and no reasons."""
    order = {
        "customer_id": "Customer A",
        "payment_method": "prepaid",
        "pin_code": "110001",
        "items": [{"sku": "SKU1", "size": "M"}],
    }
    result = score(order, [])
    assert result.score == 0
    assert result.reasons == []


def test_score_returns_high_when_many_returns(office, tmp_path):
    """High score when customer, size, pin have high return rates and COD."""
    history = [
        # Customer A returned 3 out of 4 orders
        {"customer_id": "Customer A", "returned": True, "pin_code": "110001", "items": [{"sku": "SKU1", "size": "M"}]},
        {"customer_id": "Customer A", "returned": True, "pin_code": "110001", "items": [{"sku": "SKU1", "size": "M"}]},
        {"customer_id": "Customer A", "returned": True, "pin_code": "110001", "items": [{"sku": "SKU1", "size": "M"}]},
        {"customer_id": "Customer A", "returned": False, "pin_code": "110001", "items": [{"sku": "SKU1", "size": "M"}]},
        # Pin 110001 has 3 returns out of 4 orders (same as above)
        # Size M of SKU1 has 3 returns out of 4 orders
    ]
    order = {
        "customer_id": "Customer A",
        "payment_method": "cod",
        "pin_code": "110001",
        "items": [{"sku": "SKU1", "size": "M"}],
    }
    result = score(order, history)
    # customer rate 0.75 -> 22 points (int(0.75*30)=22)
    # cod 15
    # size rate 0.75 -> 18 points (int(0.75*25)=18)
    # pin rate 0.75 -> 15 points (int(0.75*20)=15)
    # total = 22+15+18+15 = 70
    assert result.score == 70
    assert len(result.reasons) == 4
    # Check each reason present
    reason_text = " ".join(result.reasons)
    assert "customer return rate 75%" in reason_text
    assert "cash on delivery" in reason_text
    assert "size M of SKU1 return rate 75%" in reason_text
    assert "pin 110001 return rate 75%" in reason_text


def test_flag_lists_above_limit(office, tmp_path):
    """Flag returns orders with score >= limit, sorted high to low."""
    history = [
        {"customer_id": "Customer A", "returned": True, "pin_code": "110001", "items": [{"sku": "SKU1", "size": "M"}]},
        {"customer_id": "Customer A", "returned": True, "pin_code": "110001", "items": [{"sku": "SKU1", "size": "M"}]},
        {"customer_id": "Customer B", "returned": False, "pin_code": "110002", "items": [{"sku": "SKU2", "size": "L"}]},
    ]
    orders = [
        {"id": "O1", "customer_id": "Customer A", "payment_method": "cod", "pin_code": "110001", "items": [{"sku": "SKU1", "size": "M"}]},
        {"id": "O2", "customer_id": "Customer B", "payment_method": "prepaid", "pin_code": "110002", "items": [{"sku": "SKU2", "size": "L"}]},
    ]
    flagged = flag(orders, history, limit=60)
    # O1 should be flagged (high score), O2 not
    assert len(flagged) == 1
    assert flagged[0][0]["id"] == "O1"
    assert flagged[0][1].score >= 60


def test_flag_nothing_below_limit(office, tmp_path):
    """Flag returns empty list when all orders below limit."""
    history = [
        {"customer_id": "Customer A", "returned": False, "pin_code": "110001", "items": [{"sku": "SKU1", "size": "M"}]},
    ]
    orders = [
        {"id": "O1", "customer_id": "Customer A", "payment_method": "prepaid", "pin_code": "110001", "items": [{"sku": "SKU1", "size": "M"}]},
    ]
    flagged = flag(orders, history, limit=60)
    assert flagged == []


def test_rto_warns_above_rate(office, tmp_path):
    """RTO warns for pins with return rate strictly above threshold."""
    history = [
        {"pin_code": "110001", "returned": True},
        {"pin_code": "110001", "returned": True},
        {"pin_code": "110001", "returned": False},  # rate 2/3 = 0.666 > 0.3
        {"pin_code": "110002", "returned": False},
        {"pin_code": "110002", "returned": False},  # rate 0
    ]
    rates, warnings = rto_by_pin(history, warn_threshold=0.3)
    assert rates["110001"] == pytest.approx(2/3)
    assert rates["110002"] == 0.0
    assert len(warnings) == 1
    assert "110001" in warnings[0]
    assert "67%" in warnings[0]  # 2/3 ≈ 67%


def test_return_reasons_orders_by_count(office, tmp_path):
    """Return reasons sorted by count descending, then reason for stability."""
    returns = [
        {"reason": "size"},
        {"reason": "fit"},
        {"reason": "size"},
        {"reason": "color"},
        {"reason": "fit"},
        {"reason": "size"},
    ]
    result = return_reasons(returns)
    assert result == [("size", 3), ("fit", 2), ("color", 1)]


def test_score_mixed_signals_balances(office, tmp_path):
    """Score with mixed signals stays between 0 and 100."""
    history = [
        {"customer_id": "Customer A", "returned": True, "pin_code": "110001", "items": [{"sku": "SKU1", "size": "M"}]},
        {"customer_id": "Customer A", "returned": False, "pin_code": "110001", "items": [{"sku": "SKU1", "size": "M"}]},
    ]
    order = {
        "customer_id": "Customer A",
        "payment_method": "prepaid",
        "pin_code": "110001",
        "items": [{"sku": "SKU1", "size": "M"}],
    }
    result = score(order, history)
    # customer rate 0.5 -> 15, size rate 0.5 -> 12, pin rate 0.5 -> 10, no cod, no multi
    # total = 37
    assert 0 <= result.score <= 100
    assert result.score == 37


def test_flag_includes_exactly_at_limit(office, tmp_path):
    """Flag includes orders with score exactly equal to limit."""
    history = [
        {"customer_id": "Customer A", "returned": True, "pin_code": "110001", "items": [{"sku": "SKU1", "size": "M"}]},
        {"customer_id": "Customer A", "returned": False, "pin_code": "110001", "items": [{"sku": "SKU1", "size": "M"}]},
    ]
    order = {
        "id": "O1", "customer_id": "Customer A", "payment_method": "prepaid", "pin_code": "110001",
        "items": [{"sku": "SKU1", "size": "M"}],
    }
    # Score = 37 (from above). Set limit to 37.
    flagged = flag([order], history, limit=37)
    assert len(flagged) == 1
    assert flagged[0][1].score == 37


def test_rto_exact_threshold_no_warn(office, tmp_path):
    """Pin at exact threshold does not warn (strict >)."""
    history = [
        {"pin_code": "110001", "returned": True},
        {"pin_code": "110001", "returned": False},  # rate 0.5
    ]
    rates, warnings = rto_by_pin(history, warn_threshold=0.5)
    assert rates["110001"] == 0.5
    assert warnings == []


def test_return_reasons_tied_counts_stable_order(office, tmp_path):
    """Tied counts sorted by reason string for stability."""
    returns = [
        {"reason": "b"},
        {"reason": "a"},
        {"reason": "b"},
        {"reason": "a"},
    ]
    result = return_reasons(returns)
    # Both have count 2, sorted by reason: a then b
    assert result == [("a", 2), ("b", 2)]
