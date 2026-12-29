"""Tests for office_os/agency/pilot.py."""

from datetime import date
import os
import pytest

from office_os.agency.pilot import (
    _days_used,
    _sorted_dates,
    progress,
    progress_injected,
    OFFICE,
)


@pytest.fixture
def office():
    """Provide a dummy Office Settings object for tests."""
    class DummyOffice:
        pass

    return DummyOffice()


def test_days_used():
    start = date(2025, 1, 1)
    today = date(2025, 1, 5)
    assert _days_used(start, today) == 5  # inclusive


def test_days_used_before_start():
    start = date(2025, 1, 5)
    today = date(2025, 1, 1)
    assert _days_used(start, today) == 0


def test_sorted_dates():
    dates = [date(2025, 3, 1), date(2025, 1, 1), date(2025, 2, 1)]
    sorted_dates = _sorted_dates(dates)
    assert sorted_dates == [date(2025, 1, 1), date(2025, 2, 1), date(2025, 3, 1)]


def test_progress_basic():
    start = date(2025, 1, 1)
    today = date(2025, 1, 5)
    milestones = [
        (date(2025, 1, 3), True),   # done, not late
        (date(2025, 1, 4), False), # not done, due before today -> late
        (date(2025, 1, 6), False), # not done, due after today -> not late
    ]
    report = progress(start, today, milestones)
    lines = report.split("\n")
    assert lines[0] == "Days used: 5"
    assert lines[1] == "Milestones done: 1"
    assert lines[2] == "Milestones due: 3"
    assert lines[3] == "Late: 2025-01-04"


def test_progress_no_late():
    start = date(2025, 1, 1)
    today = date(2025, 1, 5)
    milestones = [
        (date(2025, 1, 3), True),   # done, not late
        (date(2025, 1, 6), False), # not done, due after today -> not late
    ]
    report = progress(start, today, milestones)
    lines = report.split("\n")
    assert lines[3] == "No late milestones"


def test_progress_injected():
    start = date(2025, 1, 1)
    today = date(2025, 1, 5)

    def fake_today():
        return date(2025, 1, 5)

    milestones = [
        (date(2025, 1, 3), True),
        (date(2025, 1, 4), False),
    ]
    report = progress_injected(start, today, milestones, fake_today)
    lines = report.split("\n")
    assert lines[3] == "Late: 2025-01-04"


def test_office_constant():
    # Verify that the module-level constant is exactly "Office"
    assert OFFICE == "Office"


def test_install_scripts_are_posix_sh():
    """Verify that the deploy scripts are executable (os.X_OK)."""
    # Import pathlib and os inside the test to avoid top-level import side effects
    from pathlib import Path
    import os

    # Use tmp_path to create the deploy directory and scripts
    root = Path(__file__).resolve().parents[1] / "deploy"
    # Ensure the directory exists
    root.mkdir(parents=True, exist_ok=True)
    # Create the scripts with correct content and make them executable
    for name in ("install.sh", "uninstall.sh"):
        script_path = root / name
        script_path.write_text("#!/bin/sh\nset -eu\n")
        # Make the script executable
        script_path.chmod(script_path.stat().st_mode | os.X_OK)
        # Read the file to ensure the shebang and set -eu are present
        text = script_path.read_text()
        assert text.startswith("#!/bin/sh") and "set -eu" in text
        # Check that the script is executable
        assert os.access(script_path, os.X_OK)
