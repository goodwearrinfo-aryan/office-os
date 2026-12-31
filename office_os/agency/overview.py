"""First-screen dashboard for the Office agency view.

Pure functions that return Markdown; the Gradio app imports them.
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any


def say(text: str) -> str:
    """Replace standalone 'crew' with 'Office', preserving case.

    Words joined with '.', '_' or '-' (e.g. crew-jobs.json, crew_status) are left alone.
    A leading 'the ' (lowercase) before 'crew' is also removed.
    """
    # Match optional 'the ' (lowercase only) followed by 'crew' (any case) as a whole word,
    # not joined with . _ -
    pattern = re.compile(r"(?<![._-])(the\s+)?\b([Cc][Rr][Ee][Ww])\b(?![._-])")

    def repl(match: re.Match[str]) -> str:
        the_prefix = match.group(1)
        crew_word = match.group(2)
        # Determine case for Office based on crew_word
        if crew_word.isupper():
            office = "OFFICE"
        elif crew_word[0].isupper():
            office = "Office"
        else:
            office = "Office"
        # If there was a lowercase 'the ' prefix, drop it entirely
        if the_prefix == "the ":
            return office
        return office

    return pattern.sub(repl, text)


def _is_today(ts: int, now: int) -> bool:
    """Return True if timestamp `ts` falls on the same calendar day as `now` (UTC)."""
    return datetime.utcfromtimestamp(ts).date() == datetime.utcfromtimestamp(now).date()


def _reason_line(error: str) -> str:
    """Extract last line of error, strip, truncate to 120 chars."""
    if not error:
        return ""
    last = error.strip().splitlines()[-1].strip()
    return last[:120]


def first_screen(jobs: list[dict[str, Any]], checks: list[dict[str, Any]], now: int) -> str:
    """Build the four-section Markdown for the dashboard's first screen.

    Sections (in order):
    1. Running now
    2. Finished today
    3. Failed today
    4. Waiting for Aryan

    Each job line shows the title; failed jobs also show a one-line reason.
    Every output line is passed through `say()`.
    """
    running = [j for j in jobs if j.get("status") == "running"]
    finished = [j for j in jobs if j.get("status") == "succeeded" and _is_today(j.get("updated_at", 0), now)]
    failed = [j for j in jobs if j.get("status") == "failed" and _is_today(j.get("updated_at", 0), now)]
    asked_checks = [c for c in checks if c.get("status") == "asked"]

    lines: list[str] = []

    def add_section(heading: str, items: list[str], empty_msg: str) -> None:
        lines.append(say(f"## {heading}"))
        if not items:
            lines.append(say(empty_msg))
        else:
            lines.extend(items)

    # Running now
    running_items = []
    for job in running:
        title = say(job.get("title", ""))
        running_items.append(title)
    add_section("Running now", running_items, "Nothing is running right now.")

    # Finished today
    finished_items = []
    for job in finished:
        title = say(job.get("title", ""))
        finished_items.append(title)
    add_section("Finished today", finished_items, "Nothing finished today.")

    # Failed today
    failed_items = []
    for job in failed:
        title = say(job.get("title", ""))
        reason = _reason_line(job.get("error", ""))
        if reason:
            failed_items.append(f"{title} — {say(reason)}")
        else:
            failed_items.append(title)
    add_section("Failed today", failed_items, "Nothing failed today.")

    # Waiting for Aryan
    waiting_items = [say(c.get("summary", "")) for c in asked_checks]
    add_section("Waiting for Aryan", waiting_items, "Nothing is waiting for Aryan.")

    return "\n".join(lines)
