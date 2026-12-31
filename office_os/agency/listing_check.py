from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ScoreResult:
    score: int
    reason: str


class ListingError(RuntimeError):
    pass


class SizeChartError(RuntimeError):
    pass


class ImagesError(RuntimeError):
    pass


def _score_title(title: Any) -> ScoreResult:
    if not title:
        return ScoreResult(0, "title missing")
    if not isinstance(title, str):
        return ScoreResult(0, "title not a string")
    length = len(title.strip())
    if length == 0:
        return ScoreResult(0, "title missing")
    if length < 10:
        return ScoreResult(20, "title too short")
    if length > 200:
        return ScoreResult(60, "title too long")
    if length >= 40:
        return ScoreResult(100, "title good length")
    return ScoreResult(50, "title acceptable")


def _score_bullets(bullets: Any) -> ScoreResult:
    if not bullets:
        return ScoreResult(0, "no bullets")
    if not isinstance(bullets, (list, tuple)):
        return ScoreResult(0, "bullets not a list")
    count = len(bullets)
    if count == 0:
        return ScoreResult(0, "no bullets")
    if count < 3:
        return ScoreResult(40, "too few bullets")
    if count > 10:
        return ScoreResult(70, "too many bullets")
    return ScoreResult(100, "good bullet count")


def _score_description(description: Any) -> ScoreResult:
    if not description:
        return ScoreResult(0, "description missing")
    if not isinstance(description, str):
        return ScoreResult(0, "description not a string")
    length = len(description.strip())
    if length == 0:
        return ScoreResult(0, "description missing")
    if length < 50:
        return ScoreResult(30, "description too short")
    if length > 2000:
        return ScoreResult(70, "description too long")
    if length >= 200:
        return ScoreResult(100, "good description length")
    return ScoreResult(60, "description acceptable")


def _score_keywords(keywords: Any) -> ScoreResult:
    if not keywords:
        return ScoreResult(0, "no keywords")
    if not isinstance(keywords, (list, tuple)):
        return ScoreResult(0, "keywords not a list")
    count = len(keywords)
    if count == 0:
        return ScoreResult(0, "no keywords")
    if count < 3:
        return ScoreResult(40, "too few keywords")
    if count > 20:
        return ScoreResult(70, "too many keywords")
    return ScoreResult(100, "good keyword count")


def _score_photos(photos: Any) -> ScoreResult:
    if not photos:
        return ScoreResult(0, "no photos")
    if not isinstance(photos, (list, tuple)):
        return ScoreResult(0, "photos not a list")
    count = len(photos)
    if count == 0:
        return ScoreResult(0, "no photos")
    if count < 3:
        return ScoreResult(40, "too few photos")
    if count > 10:
        return ScoreResult(70, "too many photos")
    return ScoreResult(100, "good photo count")


def score(listing: Any) -> dict[str, ScoreResult]:
    if not listing or not isinstance(listing, dict):
        return {
            "title": ScoreResult(0, "title missing"),
            "bullets": ScoreResult(0, "no bullets"),
            "description": ScoreResult(0, "description missing"),
            "keywords": ScoreResult(0, "no keywords"),
            "photos": ScoreResult(0, "no photos"),
        }

    return {
        "title": _score_title(listing.get("title")),
        "bullets": _score_bullets(listing.get("bullets")),
        "description": _score_description(listing.get("description")),
        "keywords": _score_keywords(listing.get("keywords")),
        "photos": _score_photos(listing.get("photos")),
    }


def _size_to_order(size: Any) -> tuple[int, str]:
    if isinstance(size, (int, float)):
        return (int(size), str(size))
    if isinstance(size, str):
        size_upper = size.upper().strip()
        order_map = {
            "XS": 0, "S": 1, "M": 2, "L": 3, "XL": 4, "XXL": 5, "XXXL": 6,
            "2XL": 4, "3XL": 5, "4XL": 6,
        }
        if size_upper in order_map:
            return (order_map[size_upper], size_upper)
        try:
            return (int(size_upper), size_upper)
        except ValueError:
            return (999, size_upper)
    return (999, str(size))


def _measurements_sensible(measurements: Any) -> bool:
    if not isinstance(measurements, dict):
        return False
    for key, value in measurements.items():
        if not isinstance(value, (int, float)):
            return False
        if value <= 0:
            return False
        if value > 500:
            return False
    return True


def size_chart_ok(chart: Any) -> bool:
    if not chart or not isinstance(chart, (list, tuple)):
        return False
    if len(chart) == 0:
        return False

    prev_order = -1
    for item in chart:
        if not isinstance(item, dict):
            return False
        if "size" not in item or "measurements" not in item:
            return False

        order, _ = _size_to_order(item["size"])
        if order <= prev_order:
            return False
        prev_order = order

        if not _measurements_sensible(item["measurements"]):
            return False

    return True


def images_ok(images: Any) -> bool:
    if not images or not isinstance(images, (list, tuple)):
        return False
    if len(images) < 3:
        return False

    has_model = False
    for img in images:
        if not isinstance(img, dict):
            return False
        width = img.get("width")
        height = img.get("height")
        white_bg = img.get("white_bg")
        is_model = img.get("is_model")

        if not isinstance(width, int) or not isinstance(height, int):
            return False
        if width <= 0 or height <= 0:
            return False
        if width < 500 or height < 500:
            return False
        if white_bg is not True:
            return False
        if is_model is True:
            has_model = True

    return has_model
