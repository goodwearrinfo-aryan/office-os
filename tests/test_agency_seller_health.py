from __future__ import annotations

import pytest
from typing import List, Dict, Any

from office_os.agency.seller_health import SellerHealth


def test_score_calculates_correct_value_and_highest_factor(office, tmp_path: pytest.Path) -> None:
    seller = SellerHealth("Seller One")
    metrics = {
        "orders": 10,
        "returns": 0,
        "cancellations": 0,
        "late_shipments": 0,
        "stockouts": 0,
        "avg_rating": 500,
        "gross": 1000000,
    }
    score, highest_factor = seller.score(metrics)
    # orders: 10*10=100, avg_rating: 500*0.2=100, gross: 1000000*0.0001=100 -> all capped at 100
    # priority order: avg_rating, gross, orders -> highest_factor is "avg_rating"
    # total_score is max component score = 100
    assert score == 100
    assert highest_factor == "avg_rating"


def test_score_handles_zero_values(office, tmp_path: pytest.Path) -> None:
    seller = SellerHealth("Seller One")
    metrics = {
        "orders": 0,
        "returns": 0,
        "cancellations": 0,
        "late_shipments": 0,
        "stockouts": 0,
        "avg_rating": 0,
        "gross": 0,
    }
    score, highest_factor = seller.score(metrics)
    assert score == 0
    assert highest_factor == "avg_rating"


def test_trend_rising(office, tmp_path: pytest.Path) -> None:
    seller = SellerHealth("Seller One")
    weeks = [{"orders": 10}, {"orders": 15}]
    assert seller.trend(weeks) == "rising"


def test_trend_falling(office, tmp_path: pytest.Path) -> None:
    seller = SellerHealth("Seller One")
    weeks = [{"orders": 15}, {"orders": 10}]
    assert seller.trend(weeks) == "falling"


def test_trend_stable(office, tmp_path: pytest.Path) -> None:
    seller = SellerHealth("Seller One")
    weeks = [{"orders": 10}, {"orders": 10}]
    assert seller.trend(weeks) == "stable"


def test_trend_single_week(office, tmp_path: pytest.Path) -> None:
    seller = SellerHealth("Seller One")
    weeks = [{"orders": 10}]
    assert seller.trend(weeks) == "stable"


def test_trend_empty_weeks(office, tmp_path: pytest.Path) -> None:
    seller = SellerHealth("Seller One")
    weeks: List[Dict[str, Any]] = []
    assert seller.trend(weeks) == "stable"


def test_score_with_missing_keys(office, tmp_path: pytest.Path) -> None:
    seller = SellerHealth("Seller One")
    metrics = {
        "orders": 5,
        "returns": 0,
        "cancellations": 0,
        "late_shipments": 0,
        "stockouts": 0,
        "avg_rating": 400,
        # gross missing
    }
    score, highest_factor = seller.score(metrics)
    # gross defaults to 0, so rating_score = 400*0.2=80, order_score=50 -> highest is avg_rating
    assert score == 80
    assert highest_factor == "avg_rating"


def test_score_with_negative_values(office, tmp_path: pytest.Path) -> None:
    seller = SellerHealth("Seller One")
    metrics = {
        "orders": -10,
        "returns": -5,
        "cancellations": -2,
        "late_shipments": -1,
        "stockouts": -3,
        "avg_rating": -100,
        "gross": -500000,
    }
    score, highest_factor = seller.score(metrics)
    # All component scores are clamped to 0, max_score=0, highest_factor is first in priority (avg_rating)
    assert score == 0
    assert highest_factor == "avg_rating"
