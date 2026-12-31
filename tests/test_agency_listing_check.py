from __future__ import annotations

import pytest

from office_os.agency.listing_check import (
    ScoreResult,
    score,
    size_chart_ok,
    images_ok,
)


def test_score_title_bullets_desc_keywords_photos(office, tmp_path):
    listing = {
        "title": "Cotton Kurta for Men - Comfortable Daily Wear",
        "bullets": ["100% cotton", "Machine washable", "Regular fit", "Available in 5 colors"],
        "description": "This comfortable cotton kurta is perfect for daily wear. Made from premium quality cotton fabric that is breathable and soft on skin. Features a regular fit with side slits for ease of movement. Machine washable for easy care. Available in five versatile colors to match your wardrobe.",
        "keywords": ["cotton", "kurta", "men", "daily wear", "ethnic"],
        "photos": [
            {"url": "img1.jpg", "width": 1000, "height": 1000},
            {"url": "img2.jpg", "width": 1000, "height": 1000},
            {"url": "img3.jpg", "width": 1000, "height": 1000},
        ],
    }

    result = score(listing)

    assert isinstance(result["title"], ScoreResult)
    assert result["title"].score == 100
    assert "good" in result["title"].reason.lower()

    assert isinstance(result["bullets"], ScoreResult)
    assert result["bullets"].score == 100
    assert "good" in result["bullets"].reason.lower()

    assert isinstance(result["description"], ScoreResult)
    assert result["description"].score == 100
    assert "good" in result["description"].reason.lower()

    assert isinstance(result["keywords"], ScoreResult)
    assert result["keywords"].score == 100
    assert "good" in result["keywords"].reason.lower()

    assert isinstance(result["photos"], ScoreResult)
    assert result["photos"].score == 100
    assert "good" in result["photos"].reason.lower()


def test_score_empty_listing_returns_defaults(office, tmp_path):
    result = score({})

    assert result["title"].score == 0
    assert result["title"].reason == "title missing"
    assert result["bullets"].score == 0
    assert result["bullets"].reason == "no bullets"
    assert result["description"].score == 0
    assert result["description"].reason == "description missing"
    assert result["keywords"].score == 0
    assert result["keywords"].reason == "no keywords"
    assert result["photos"].score == 0
    assert result["photos"].reason == "no photos"


def test_score_missing_fields_use_fallbacks(office, tmp_path):
    listing = {"title": "Short"}
    result = score(listing)

    assert result["title"].score == 20
    assert result["bullets"].score == 0
    assert result["description"].score == 0
    assert result["keywords"].score == 0
    assert result["photos"].score == 0


def test_size_chart_ok_sequential_sizes(office, tmp_path):
    chart = [
        {"size": "S", "measurements": {"chest": 38, "waist": 30, "length": 26}},
        {"size": "M", "measurements": {"chest": 40, "waist": 32, "length": 27}},
        {"size": "L", "measurements": {"chest": 42, "waist": 34, "length": 28}},
        {"size": "XL", "measurements": {"chest": 44, "waist": 36, "length": 29}},
    ]

    assert size_chart_ok(chart) is True


def test_size_chart_rejects_out_of_order(office, tmp_path):
    chart = [
        {"size": "M", "measurements": {"chest": 40}},
        {"size": "S", "measurements": {"chest": 38}},
    ]

    assert size_chart_ok(chart) is False


def test_images_ok_count_size_white_model(office, tmp_path):
    images = [
        {"width": 1000, "height": 1000, "white_bg": True, "is_model": False},
        {"width": 1000, "height": 1000, "white_bg": True, "is_model": True},
        {"width": 1000, "height": 1000, "white_bg": True, "is_model": False},
    ]

    assert images_ok(images) is True


def test_images_ok_rejects_too_few(office, tmp_path):
    images = [
        {"width": 1000, "height": 1000, "white_bg": True, "is_model": False},
        {"width": 1000, "height": 1000, "white_bg": True, "is_model": True},
    ]

    assert images_ok(images) is False


def test_images_ok_rejects_non_white_background(office, tmp_path):
    images = [
        {"width": 1000, "height": 1000, "white_bg": True, "is_model": False},
        {"width": 1000, "height": 1000, "white_bg": False, "is_model": True},
        {"width": 1000, "height": 1000, "white_bg": True, "is_model": False},
    ]

    assert images_ok(images) is False


def test_images_ok_exactly_five_with_one_model(office, tmp_path):
    images = [
        {"width": 800, "height": 800, "white_bg": True, "is_model": False},
        {"width": 800, "height": 800, "white_bg": True, "is_model": False},
        {"width": 800, "height": 800, "white_bg": True, "is_model": True},
        {"width": 800, "height": 800, "white_bg": True, "is_model": False},
        {"width": 800, "height": 800, "white_bg": True, "is_model": False},
    ]

    assert images_ok(images) is True


def test_title_at_minimum_length_scores_100(office, tmp_path):
    # 40 characters exactly
    title = "A" * 40
    listing = {"title": title}
    result = score(listing)
    assert result["title"].score == 100
    assert "good" in result["title"].reason.lower()
