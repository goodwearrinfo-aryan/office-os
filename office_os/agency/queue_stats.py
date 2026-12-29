"""Queue statistics for Office agency dashboard."""

from __future__ import annotations


def forecast(jobs: int, calls_per_day: int, calls_per_job: int) -> float:
    """Return days of waiting jobs at today's pace for the Office."""
    total_calls = jobs * calls_per_job
    return total_calls / calls_per_day


def times(jobs: list[int]) -> list[tuple[int, str]]:
    """Return each finished build's minutes and a text bar chart for the Office dashboard."""
    result: list[tuple[int, str]] = []
    for minutes in jobs:
        bar_len = min(minutes // 5, 20)
        bar = "#" * bar_len
        result.append((minutes, bar))
    return result
