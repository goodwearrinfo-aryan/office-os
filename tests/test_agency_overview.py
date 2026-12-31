"""Tests for office_os.agency.overview."""
from __future__ import annotations

import pytest

from office_os.agency.overview import (
    say,
    _is_today,
    _reason_line,
    first_screen,
)


def test_say_replacements() -> None:
    assert say("the crew is building") == "Office is building"
    assert say("the crew's jobs") == "Office's jobs"
    assert say("Crew") == "Office"
    assert say("CREW") == "OFFICE"
    # joined identifiers stay unchanged
    assert say("crew-jobs.json") == "crew-jobs.json"
    assert say("crew_status") == "crew_status"
    assert say("crew.jobs") == "crew.jobs"
    # mixed case with leading 'The'
    assert say("The Crew is here") == "The Office is here"


def test_say_no_crew_own_output() -> None:
    # After replacement, the word 'crew' (case-insensitive) should not appear as a standalone word
    outputs = [
        say("the crew is building"),
        say("the crew's jobs"),
        say("Crew"),
        say("CREW"),
        say("The Crew is here"),
    ]
    for out in outputs:
        # Split by non-word characters to check standalone words
        words = [w for w in out.split() if w.isalpha()]
        assert "crew" not in [w.lower() for w in words]


def test_is_today() -> None:
    # fixed timestamps: 2024-01-15 12:00:00 UTC and 2024-01-16 12:00:00 UTC
    day1 = 1705320000
    day2 = 1705406400
    assert _is_today(day1, day1) is True
    assert _is_today(day1, day2) is False
    assert _is_today(day2, day1) is False


def test_reason_line() -> None:
    # single line
    assert _reason_line("something went wrong") == "something went wrong"
    # multi-line traceback, last line taken
    tb = "Traceback (most recent call last):\n  File \"x.py\", line 1\nValueError: bad value"
    assert _reason_line(tb) == "ValueError: bad value"
    # truncation at 120 chars
    long = "x" * 150
    assert len(_reason_line(long)) == 120
    # empty string
    assert _reason_line("") == ""


def test_first_screen_renders_running_section() -> None:
    now = 1705320000  # 2024-01-15 12:00:00 UTC
    jobs = [
        {
            "id": 1,
            "kind": "pipeline",
            "title": "Build report",
            "status": "running",
            "model": "gpt-4",
            "error": "",
            "updated_at": now,
        },
        {
            "id": 2,
            "kind": "pipeline",
            "title": "Send invoice",
            "status": "succeeded",
            "model": "gpt-4",
            "error": "",
            "updated_at": now,
        },
    ]
    checks = []
    md = first_screen(jobs, checks, now)
    assert "## Running now" in md
    assert "Build report" in md
    # headings show titles, not ids/kinds
    assert "1" not in md
    assert "pipeline" not in md


def test_first_screen_renders_finished_failed() -> None:
    now = 1705320000
    jobs = [
        {
            "id": 2,
            "kind": "pipeline",
            "title": "Send invoice",
            "status": "succeeded",
            "model": "gpt-4",
            "error": "",
            "updated_at": now,
        },
        {
            "id": 3,
            "kind": "pipeline",
            "title": "Fetch data",
            "status": "failed",
            "model": "gpt-4",
            "error": "Traceback (most recent call last):\n  File \"x.py\", line 1\nConnectionError: timeout",
            "updated_at": now,
        },
    ]
    checks = []
    md = first_screen(jobs, checks, now)
    assert "## Finished today" in md
    assert "Send invoice" in md
    assert "## Failed today" in md
    assert "Fetch data" in md
    # failed reason is last line of error, truncated to 120
    assert "ConnectionError: timeout" in md
    # ensure traceback lines not present
    assert "File \"x.py\"" not in md


def test_first_screen_empty_states() -> None:
    now = 1705320000
    md = first_screen([], [], now)
    assert "Nothing is running right now." in md
    assert "Nothing finished today." in md
    assert "Nothing failed today." in md
    assert "Nothing is waiting for Aryan." in md


def test_first_screen_waiting_for_aryan() -> None:
    now = 1705320000
    checks = [
        {"id": 10, "summary": "Approve payment", "status": "asked"},
        {"id": 11, "summary": "Review contract", "status": "done"},
    ]
    md = first_screen([], checks, now)
    assert "## Waiting for Aryan" in md
    assert "Approve payment" in md
    assert "Review contract" not in md
    assert "Nothing is waiting for Aryan." not in md


def test_traceback_cut_to_last_line() -> None:
    now = 1705320000
    long_error = "Traceback (most recent call last):\n" + "\n".join([f"  File \"f{i}.py\", line {i}" for i in range(20)]) + "\nValueError: something very long " + "x" * 100
    jobs = [
        {
            "id": 1,
            "kind": "pipeline",
            "title": "Bad job",
            "status": "failed",
            "model": "gpt-4",
            "error": long_error,
            "updated_at": now,
        }
    ]
    md = first_screen(jobs, [], now)
    # only last line, truncated to 120
    last_line = long_error.strip().splitlines()[-1].strip()[:120]
    assert last_line in md
    # ensure no earlier traceback lines appear
    assert "File \"f0.py\"" not in md


def test_first_screen_ids_not_in_headings() -> None:
    now = 1705320000
    jobs = [
        {
            "id": 42,
            "kind": "pipeline",
            "title": "Real title",
            "status": "running",
            "model": "gpt-4",
            "error": "",
            "updated_at": now,
        }
    ]
    md = first_screen(jobs, [], now)
    # heading shows title, not id or kind
    assert "Real title" in md
    assert "42" not in md
    assert "pipeline" not in md
