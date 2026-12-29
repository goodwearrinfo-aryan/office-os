import datetime
from typing import Callable, List, Tuple

import pytest

from office_os.agency.weekly_demo import (
    _default_jobs,
    _default_prs,
    _inject_dependencies,
    _format_date,
    generate_script,
    week,
)


def test_week_with_no_data():
    """Generate script with no jobs or PRs."""
    now = lambda: datetime.datetime(2023, 1, 1)
    jobs = lambda start, end: []
    prs = lambda start, end: []

    result = generate_script(jobs, prs, now)
    lines = result.splitlines()

    assert lines[0] == "# Office Weekly Demo"
    assert lines[1] == ""
    assert lines[2] == "## This week:"
    assert lines[3] == "Office learned this week:"
    assert lines[4] == "- improved"
    assert lines[5] == "- stopped repeating errors"
    assert lines[6] == "- built passed after failing"
    assert lines[7] == "That's all for this week!"


def test_week_with_jobs_and_prs():
    """Generate script with jobs and PRs."""
    now = lambda: datetime.datetime(2023, 1, 1)
    jobs = lambda start, end: [("Job1", 100), ("Job2", 200)]
    prs = lambda start, end: [("PR1", True, False), ("PR2", False, True)]

    result = generate_script(jobs, prs, now)
    lines = result.splitlines()

    assert lines[0] == "# Office Weekly Demo"
    assert lines[1] == ""
    assert lines[2] == "## This week:"
    assert lines[3] == "- Job1 (took 100 seconds)"
    assert lines[4] == "- Job2 (took 200 seconds)"
    assert lines[5] == "- PR1 (merged)"
    assert lines[6] == "- PR2 (opened)"
    assert lines[7] == "Office learned this week:"
    assert lines[8] == "- improved"
    assert lines[9] == "- stopped repeating errors"
    assert lines[10] == "- built passed after failing"
    assert lines[11] == "That's all for this week!"


def test_week_with_only_prs():
    """Generate script with only PRs."""
    now = lambda: datetime.datetime(2023, 1, 1)
    jobs = lambda start, end: []
    prs = lambda start, end: [("PR1", True, False), ("PR2", False, True)]

    result = generate_script(jobs, prs, now)
    lines = result.splitlines()

    assert lines[0] == "# Office Weekly Demo"
    assert lines[1] == ""
    assert lines[2] == "## This week:"
    assert lines[3] == "- PR1 (merged)"
    assert lines[4] == "- PR2 (opened)"
    assert lines[5] == "Office learned this week:"
    assert lines[6] == "- improved"
    assert lines[7] == "- stopped repeating errors"
    assert lines[8] == "- built passed after failing"
    assert lines[9] == "That's all for this week!"


def test_week_with_many_jobs():
    """Generate script with many jobs, max 8 scenes."""
    now = lambda: datetime.datetime(2023, 1, 1)
    jobs = lambda start, end: [("Job"+str(i), i*10) for i in range(1, 15)]  # 14 jobs
    prs = lambda start, end: []

    result = generate_script(jobs, prs, now)
    lines = result.splitlines()

    assert lines[0] == "# Office Weekly Demo"
    assert lines[1] == ""
    assert lines[2] == "## This week:"
    # Should have exactly 8 job scenes
    assert lines[3] == "- Job1 (took 10 seconds)"
    assert lines[4] == "- Job2 (took 20 seconds)"
    assert lines[5] == "- Job3 (took 30 seconds)"
    assert lines[6] == "- Job4 (took 40 seconds)"
    assert lines[7] == "- Job5 (took 50 seconds)"
    assert lines[8] == "- Job6 (took 60 seconds)"
    assert lines[9] == "- Job7 (took 70 seconds)"
    assert lines[10] == "- Job8 (took 80 seconds)"
    assert lines[11] == "Office learned this week:"
    assert lines[12] == "- improved"
    assert lines[13] == "- stopped repeating errors"
    assert lines[14] == "- built passed after failing"
    assert lines[15] == "That's all for this week!"


def test_generate_script_returns_string():
    """Ensure generate_script returns a string."""
    now = lambda: datetime.datetime(2023, 1, 1)
    jobs = lambda start, end: []
    prs = lambda start, end: []

    result = generate_script(jobs, prs, now)
    assert isinstance(result, str)
    assert "# Office Weekly Demo" in result
