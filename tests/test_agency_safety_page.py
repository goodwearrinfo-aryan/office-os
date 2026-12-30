"""Tests for office_os/agency/safety_page.py."""

from __future__ import annotations

import builtins
from datetime import datetime, timedelta
from typing import Callable, Dict

import pytest

from office_os.agency import safety_page


# Fixtures ---------------------------------------------------------------

@pytest.fixture
def office():
    """A minimal Office Settings object for tests."""
    class Settings:
        pass

    return Settings()


# Helper -----------------------------------------------------------------

def make_status(
    kill_switch: str = "ok",
    spend_lock: str = "ok",
    auto_merge_switch: str = "ok",
    daily_call_cap: str = "ok",
    backup_age: str = "ok",
    last_secret_scan: str = "ok",
) -> Dict[str, str]:
    """Return a dict mapping safeguard names to their status strings."""
    return {
        "kill_switch": kill_switch,
        "spend_lock": spend_lock,
        "auto_merge_switch": auto_merge_switch,
        "daily_call_cap": daily_call_cap,
        "backup_age": backup_age,
        "last_secret_scan": last_secret_scan,
    }


# Tests ------------------------------------------------------------------

def test_all_ok(office):
    """All safeguards are 'ok' → all green."""
    parts = make_status()
    md = safety_page.status(parts)
    assert "# Safety Summary" in md
    for part in ["kill_switch", "spend_lock", "auto_merge_switch", "daily_call_cap", "backup_age", "last_secret_scan"]:
        assert f"- {part}: green" in md


def test_mixed_statuses(office):
    """Mixed statuses produce the correct colour words."""
    parts = make_status(
        kill_switch="ok",
        spend_lock="warning",
        auto_merge_switch="critical",
        daily_call_cap="ok",
        backup_age="warning",
        last_secret_scan="ok",
    )
    md = safety_page.status(parts)
    assert f"- kill_switch: green" in md
    assert f"- spend_lock: amber" in md
    assert f"- auto_merge_switch: red" in md
    assert f"- daily_call_cap: green" in md
    assert f"- backup_age: amber" in md
    assert f"- last_secret_scan: green" in md


def test_missing_parts_show_unknown(office):
    """If a part is missing, its status is 'unknown' and colour is 'unknown'."""
    parts = make_status(kill_switch="ok", spend_lock="ok", auto_merge_switch="ok", daily_call_cap="ok", backup_age="ok")
    # Remove one part deliberately
    parts.pop("last_secret_scan")
    md = safety_page.status(parts)
    assert f"- last_secret_scan: unknown" in md


def test_color_for_status():
    """Direct test of the colour mapping helper."""
    assert safety_page._color_for_status("ok") == "green"
    assert safety_page._color_for_status("warning") == "amber"
    assert safety_page._color_for_status("critical") == "red"
    assert safety_page._color_for_status("anything_else") == "unknown"


def test_timestamp_injection_not_needed():
    """The function does not use any injected clock; this test ensures no hidden timing dependency."""
    # No clock is used in the implementation, so just call it.
    parts = make_status()
    md = safety_page.status(parts)
    # The output must be deterministic.
    expected_lines = [
        "# Safety Summary",
        "- kill_switch: green",
        "- spend_lock: green",
        "- auto_merge_switch: green",
        "- daily_call_cap: green",
        "- backup_age: green",
        "- last_secret_scan: green",
    ]
    for line in expected_lines:
        assert line in md
