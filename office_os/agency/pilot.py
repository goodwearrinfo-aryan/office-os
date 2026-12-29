"""Office automation pilot for small Indian businesses.

Provides progress calculation and reporting for agency milestones.
"""

from __future__ import annotations

import datetime
from datetime import date
from typing import Iterable, List, Tuple


def _days_used(start: date, today: date) -> int:
    """Return the number of days from *start* up to and including *today*.

    If *today* is earlier than *start*, returns 0.
    """
    if today < start:
        return 0
    return (today - start).days + 1


def _sorted_dates(dates: Iterable[date]) -> List[date]:
    """Return a sorted list of dates."""
    return sorted(dates)


def progress(start: date, today: date, milestones: Iterable[Tuple[date, bool]]) -> str:
    """Calculate progress report for *milestones*.

    The report consists of four lines:
    1. Days used: <int>
    2. Milestones done: <int>
    3. Milestones due: <int>
    4. Late milestones or "No late milestones"

    *milestones* is an iterable of (due_date, is_done) tuples.
    """
    milestones_list = list(milestones)
    days_used = _days_used(start, today)

    done_count = sum(1 for _, done in milestones_list if done)
    due_count = len(milestones_list)

    # Collect due dates that are late: not done and due before today
    late_dates = [
        due_date
        for due_date, done in milestones_list
        if not done and due_date < today
    ]
    late_dates_sorted = _sorted_dates(late_dates)

    if late_dates_sorted:
        late_str = ", ".join(d.isoformat() for d in late_dates_sorted)
        late_line = f"Late: {late_str}"
    else:
        late_line = "No late milestones"

    lines = [
        f"Days used: {days_used}",
        f"Milestones done: {done_count}",
        f"Milestones due: {due_count}",
        late_line,
    ]
    return "\n".join(lines)


def progress_injected(
    start: date,
    today: date,
    milestones: Iterable[Tuple[date, bool]],
    today_callable: callable,
) -> str:
    """Inject *today* date via *today_callable* for testability.

    The function behaves like :func:`progress` but uses the date returned by
    *today_callable* instead of the real current date.
    """
    injected_today = today_callable()
    return progress(start, injected_today, milestones)


# The following constants are used only for documentation and not by the code.
OFFICE = "Office"
# Never use "crew" in any user-facing text.
