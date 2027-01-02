"""Review aggregation for Office."""

from collections import defaultdict
from statistics import mean

TOPICS = ("fit", "fabric", "colour", "delivery", "price")
QUOTES_PER_TOPIC = 2


def _topic_of(review):
    """Return the review's topic if it is a known topic, else None."""
    return review.get("topic") if review.get("topic") in TOPICS else None


def _average(numbers):
    """Return the average of numbers, or 0.0 if empty."""
    return mean(numbers) if numbers else 0.0


def _quotes_for(reviews):
    """Return up to QUOTES_PER_TOPIC quotes, ordered by rating lowest first."""
    sorted_reviews = sorted(reviews, key=lambda r: r["rating"])
    return [r["text"] for r in sorted_reviews[:QUOTES_PER_TOPIC]]


def summary(reviews):
    """Group reviews by topic, worst average rating first.

    Returns a list of topic summaries sorted by average rating ascending.
    Each summary dict has keys: topic, count, average_rating, quotes.
    """
    grouped = defaultdict(list)
    for review in reviews:
        topic = _topic_of(review)
        if topic is not None:
            grouped[topic].append(review)

    summaries = []
    for topic, items in grouped.items():
        ratings = [r["rating"] for r in items]
        summaries.append(
            {
                "topic": topic,
                "count": len(items),
                "average_rating": _average(ratings),
                "quotes": _quotes_for(items),
            }
        )

    # Sort by average rating worst first (lowest first)
    summaries.sort(key=lambda s: s["average_rating"])
    return summaries
