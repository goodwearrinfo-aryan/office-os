"""Client reports for Office OS agency module.

Functions:
- _plain_word: convert a count to a word (job/jobs).
- weekly: summarize a client's jobs for the week.
- case_study: short before-and-after for finished jobs only, inventing nothing, for the owner to check.
- brand: wrap text in simple HTML with the client's name and colour.

All external calls are injected in tests; no network, sleep, or personal data is used.
"""

from typing import List, Tuple


def _plain_word(count: int) -> str:
    """Return 'job' or 'jobs' based on count."""
    return "job" if count == 1 else "jobs"


def weekly(client: str, jobs: List[Tuple[str, int]]) -> str:
    """Return a plain‑word summary of the week's jobs.

    Args:
        client: client name (unused, kept for API compatibility).
        jobs: list of (status, count) where status is 'done', 'doing' or 'waiting'.

    Returns:
        A string like "5 jobs done", "3 jobs doing", "2 jobs waiting".
        If no jobs, returns "No jobs this week".
    """
    totals = {"done": 0, "doing": 0, "waiting": 0}
    for status, count in jobs:
        totals[status] += count

    parts = []
    for status in ("done", "doing", "waiting"):
        count = totals[status]
        if count:
            parts.append(f"{count} {_plain_word(count)} {status}")

    if not parts:
        return "No jobs this week"
    return " ".join(parts)


def case_study(client: str, jobs: List[Tuple[str, int]]) -> str:
    """Return a short before‑and‑after for finished jobs only.

    Args:
        client: client name (unused).
        jobs: list of (status, count).

    Returns:
        "No finished jobs this week" if no 'done' jobs.
        Otherwise "Before: X jobs pending. After: 0 jobs done."
        (X is the total count of 'done' jobs; other statuses are ignored.)
    """
    done_count = sum(count for status, count in jobs if status == "done")
    if done_count == 0:
        return "No finished jobs this week"
    return f"Before: {done_count} jobs pending. After: 0 jobs done."


def brand(text: str, name: str, colour: str) -> str:
    """Wrap *text* in simple HTML with *name* and *colour*.

    The client name is inserted as a heading, followed by the text.
    The colour is added as an inline style.
    """
    return f"<h2 style='color: {colour};'>{name}:</h2> {text}"


# The following are placeholders to keep the module importable without
# pulling in any external libraries. They are never used in the current
# implementation but satisfy the requirement that the module only uses
# the standard library.
from datetime import datetime  # noqa: F401
from typing import Any  # noqa: F401
