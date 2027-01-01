"""Tests for office_os.agency.build_rates_card."""
from __future__ import annotations

import pytest

from office_os.agency.build_rates_card import card, compare


def test_card_no_builds() -> None:
    assert card({}) == "No builds finished yet."


def test_card_with_builds() -> None:
    rates = {
        "finished": 7,
        "passed": 10,
        "first_try": 4,
        "pass_rate": 100,
        "first_try_rate": 40,
        "by_how": {"first_try": 4, "fix_1": 2, "kept_files": 1, "swarm": 3},
    }
    out = card(rates)
    lines = out.splitlines()
    assert lines[0] == "Builds today: 7 of 10 passed, 4 on the first try"
    assert "first try: 4" in lines
    assert "fix 1: 2" in lines
    assert "kept files: 1" in lines
    assert "swarm: 3" in lines


def test_card_omits_zero_reasons() -> None:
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
    assert len(lines) == 2  # headline + first try only
    assert "first try: 5" in lines[1]


def test_compare_improvement() -> None:
    before = {"first_try_rate": 30, "pass_rate": 60}
    after = {"first_try_rate": 40, "pass_rate": 70}
    assert compare(before, after) == "first_try up 10pp, overall up 10pp"


def test_compare_decline() -> None:
    before = {"first_try_rate": 50, "pass_rate": 80}
    after = {"first_try_rate": 40, "pass_rate": 70}
    assert compare(before, after) == "first_try down 10pp, overall down 10pp"


def test_compare_unchanged() -> None:
    before = {"first_try_rate": 40, "pass_rate": 70}
    after = {"first_try_rate": 40, "pass_rate": 70}
    assert compare(before, after) == "first_try unchanged, overall unchanged"


def test_compare_mixed() -> None:
    before = {"first_try_rate": 30, "pass_rate": 70}
    after = {"first_try_rate": 40, "pass_rate": 60}
    assert compare(before, after) == "first_try up 10pp, overall down 10pp"


def test_compare_missing_keys_defaults_to_zero() -> None:
    before = {}
    after = {"first_try_rate": 10, "pass_rate": 20}
    assert compare(before, after) == "first_try up 10pp, overall up 20pp"
