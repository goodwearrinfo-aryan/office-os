"""Tests for office_os/agency/reviews.py"""

import pytest

from office_os.agency.reviews import summary


@pytest.fixture
def office():
    """Office settings fixture, never a dict."""
    return {}


def test_summary_groups_and_averages(office):
    reviews = [
        {"topic": "fit", "rating": 5, "text": "fits well"},
        {"topic": "fit", "rating": 3, "text": "too tight"},
        {"topic": "fabric", "rating": 4, "text": "soft fabric"},
    ]
    result = summary(reviews)
    assert len(result) == 2
    assert result[0]["topic"] == "fit"
    assert result[0]["count"] == 2
    assert result[0]["average_rating"] == 4.0
    assert result[0]["quotes"] == ["too tight", "fits well"]
    assert result[1]["topic"] == "fabric"
    assert result[1]["count"] == 1
    assert result[1]["average_rating"] == 4.0
    assert result[1]["quotes"] == ["soft fabric"]


def test_summary_empty_reviews(office):
    result = summary([])
    assert result == []


def test_summary_unknown_topic(office):
    reviews = [
        {"topic": "style", "rating": 5, "text": "nice style"},
        {"topic": "fit", "rating": 3, "text": "too tight"},
    ]
    result = summary(reviews)
    assert len(result) == 1
    assert result[0]["topic"] == "fit"


def test_summary_sorting_worst_first(office):
    reviews = [
        {"topic": "fit", "rating": 5, "text": "fits well"},
        {"topic": "fabric", "rating": 2, "text": "rough fabric"},
    ]
    result = summary(reviews)
    assert result[0]["topic"] == "fabric"
    assert result[0]["average_rating"] == 2.0
    assert result[1]["topic"] == "fit"
    assert result[1]["average_rating"] == 5.0


def test_summary_quotes_ordered_by_rating(office):
    reviews = [
        {"topic": "fit", "rating": 5, "text": "fits well"},
        {"topic": "fit", "rating": 1, "text": "hates it"},
        {"topic": "fit", "rating": 3, "text": "okay fit"},
    ]
    result = summary(reviews)
    assert result[0]["quotes"] == ["hates it", "okay fit"]


def test_summary_all_topics(office, tmp_path):
    reviews = [
        {"topic": t, "rating": 3, "text": f"{t} review"}
        for t in ("fit", "fabric", "colour", "delivery", "price")
    ]
    result = summary(reviews)
    assert len(result) == 5
    # worst average rating first (all 3.0, so order by first appearance or stable sort)
    topics_order = [s["topic"] for s in result]
    assert set(topics_order) == {"fit", "fabric", "colour", "delivery", "price"}
