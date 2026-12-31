"""Tests for office_os.agency.build_rates_card."""
from __future__ import annotations

import pytest

from office_os.agency.build_rates_card import card, compare


def test_card_no_builds(office) -> None:
    """Zero finished builds shows the empty message."""
    rates = {
        "finished": 0,
        "passed": 0,
        "first_try": 0,
        "pass_rate": 0,
        "first_try_rate": 0,
        "by_how": {"first_try": 0, "fix_1": 0, "kept_files": 0, "swarm": 0},
    }
    assert card(rates) == "No builds finished yet."


def test_card_with_builds(office) -> None:
    """Headline plus one line per pass type with non-zero counts."""
    rates = {
        "finished": 7,
        "passed": 4,
        "first_try": 2,
        "pass_rate": 57,
        "first_try_rate": 29,
        "by_how": {"first_try": 2, "fix_1": 1, "kept_files": 1, "swarm": 0},
    }
    out = card(rates)
    lines = out.splitlines()
    assert lines[0] == "Builds today: 4 of 7 passed, 2 on the first try"
    assert lines[1] == "first try: 2"
    assert lines[2] == "fix 1: 1"
    assert lines[3] == "kept files: 1"
    # swarm is zero so it should not appear
    assert len(lines) == 4


def test_card_all_first_try(office) -> None:
    """When all passes are first try, only that line appears."""
    rates = {
        "finished": 5,
        "passed": 5,
        "first_try": 5,
        "pass_rate": 100,
        "first_try_rate": 100,
        "by_how": {"first_try": 5, "fix_1": 0, "kept_files": 0, "swarm": 0},
    }
    out = card(rates)
    lines = out.splitlines()
    assert lines[0] == "Builds today: 5 of 5 passed, 5 on the first try"
    assert lines[1] == "first try: 5"
    assert len(lines) == 2


def test_compare_improvement(office) -> None:
    """Both rates improve: positive pp changes."""
    before = {"first_try_rate": 50, "pass_rate": 70}
    after = {"first_try_rate": 60, "pass_rate": 80}
    assert compare(before, after) == "first_try +10pp, overall +10pp"


def test_compare_decline(office) -> None:
    """Both rates decline: negative pp changes."""
    before = {"first_try_rate": 70, "pass_rate": 80}
    after = {"first_try_rate": 50, "pass_rate": 60}
    assert compare(before, after) == "first_try -20pp, overall -20pp"


def test_compare_mixed(office) -> None:
    """Rates move in opposite directions."""
    before = {"first_try_rate": 80, "pass_rate": 70}
    after = {"first_try_rate": 60, "pass_rate": 80}
    assert compare(before, after) == "first_try -20pp, overall +10pp"


def test_compare_no_change(office) -> None:
    """Zero change shows +0pp."""
    before = {"first_try_rate": 50, "pass_rate": 50}
    after = {"first_try_rate": 50, "pass_rate": 50}
    assert compare(before, after) == "first_try +0pp, overall +0pp"
