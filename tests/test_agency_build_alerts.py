"""Tests for office_os.agency.build_alerts."""

import os
import time
from unittest.mock import Mock

import pytest

from office_os.agency.build_alerts import (
    Alert,
    _enabled,
    alert_text,
    build_alerts,
    due,
    on_reply,
)


def test_build_alerts_no_jobs(monkeypatch):
    """Empty job list returns no alerts."""
    monkeypatch.setenv("OFFICE_BUILD_ALERTS", "on")
    now = time.time()
    send = Mock()
    alerts = build_alerts([], now, send)
    assert alerts == []


def test_build_alerts_no_alerts(monkeypatch):
    """Already-sent builds produce no new alerts."""
    monkeypatch.setenv("OFFICE_BUILD_ALERTS", "on")
    now = time.time()
    job = {
        "id": "1",
        "status": "failed",
        "name": "Build A",
        "test": "test_foo",
        "error": "AssertionError",
        "timestamp": now - 100,
    }
    sent = {"1": now - 50}
    send = Mock()
    alerts = build_alerts([job], now, send, sent=sent)
    assert alerts == []


def test_build_alerts_new_failure_creates_alert(monkeypatch):
    """A single unsent failed build produces a two-line alert."""
    monkeypatch.setenv("OFFICE_BUILD_ALERTS", "on")
    now = time.time()
    job = {
        "id": "1",
        "status": "failed",
        "name": "Build A",
        "test": "test_foo",
        "error": "AssertionError",
        "timestamp": now - 100,
    }
    send = Mock()
    alerts = build_alerts([job], now, send)
    assert len(alerts) == 1
    alert = alerts[0]
    assert isinstance(alert, Alert)
    assert alert.job_id == "1"
    assert alert.text == "Build failed: Build A\nFirst failing test: test_foo"
    assert alert.error_hint == "AssertionError"


def test_build_alerts_rate_limit(monkeypatch):
    """At most 3 alerts per hour."""
    monkeypatch.setenv("OFFICE_BUILD_ALERTS", "on")
    now = time.time()
    # 4 failed jobs, all unsent
    jobs = [
        {
            "id": str(i),
            "status": "failed",
            "name": f"Build {i}",
            "test": f"test_{i}",
            "error": "err",
            "timestamp": now - i * 10,
        }
        for i in range(1, 5)
    ]
    send = Mock()
    alerts = build_alerts(jobs, now, send)
    assert len(alerts) == 3


def test_build_alerts_reply_fix(monkeypatch):
    """'fix it' requeues the most recent failed build with its error as hint."""
    monkeypatch.setenv("OFFICE_BUILD_ALERTS", "on")
    now = time.time()
    jobs = [
        {
            "id": "1",
            "status": "failed",
            "name": "Build A",
            "test": "test_a",
            "error": "Error A",
            "timestamp": now - 200,
        },
        {
            "id": "2",
            "status": "failed",
            "name": "Build B",
            "test": "test_b",
            "error": "Error B",
            "timestamp": now - 100,
        },
    ]
    action = on_reply("fix it", jobs)
    assert action == {"action": "requeue", "job_id": "2", "hint": "Error B"}

    action = on_reply("fix 1", jobs)
    assert action == {"action": "requeue", "job_id": "2", "hint": "Error B"}

    action = on_reply("fix 2", jobs)
    assert action == {"action": "requeue", "job_id": "1", "hint": "Error A"}


def test_build_alerts_reply_skip(monkeypatch):
    """'skip' returns skip action."""
    monkeypatch.setenv("OFFICE_BUILD_ALERTS", "on")
    jobs = [{"id": "1", "status": "failed", "error": "err"}]
    action = on_reply("skip", jobs)
    assert action == {"action": "skip"}


def test_build_alerts_reply_other(monkeypatch):
    """Any other text returns None."""
    monkeypatch.setenv("OFFICE_BUILD_ALERTS", "on")
    jobs = [{"id": "1", "status": "failed", "error": "err"}]
    assert on_reply("hello", jobs) is None
    assert on_reply("fix", jobs) is None
    assert on_reply("fix abc", jobs) is None
    assert on_reply("", jobs) is None


def test_build_alerts_off_disabled(monkeypatch):
    """When OFFICE_BUILD_ALERTS=off, no alerts are generated."""
    monkeypatch.setenv("OFFICE_BUILD_ALERTS", "off")
    now = time.time()
    job = {
        "id": "1",
        "status": "failed",
        "name": "Build A",
        "test": "test_foo",
        "error": "AssertionError",
        "timestamp": now - 100,
    }
    send = Mock()
    alerts = build_alerts([job], now, send)
    assert alerts == []
    send.assert_not_called()

    # due() also returns empty
    assert due([job], {}, now) == []

    # on_reply returns None
    assert on_reply("fix it", [job]) is None


def test_alert_text_format():
    """alert_text produces two lines with build name and test name."""
    job = {"name": "My Build", "test": "test_something"}
    text = alert_text(job)
    lines = text.split("\n")
    assert len(lines) == 2
    assert lines[0] == "Build failed: My Build"
    assert lines[1] == "First failing test: test_something"


def test_due_respects_hourly_limit(monkeypatch):
    """due() respects the 3-per-hour limit based on sent timestamps."""
    monkeypatch.setenv("OFFICE_BUILD_ALERTS", "on")
    now = 10000.0
    # 3 sent in the last hour
    sent = {"a": now - 100, "b": now - 200, "c": now - 300}
    jobs = [
        {"id": "d", "status": "failed", "timestamp": now - 10},
        {"id": "e", "status": "failed", "timestamp": now - 20},
    ]
    assert due(jobs, sent, now) == []

    # 2 sent in last hour -> 1 slot left
    sent = {"a": now - 100, "b": now - 200}
    result = due(jobs, sent, now)
    assert len(result) == 1
    assert result[0]["id"] == "d"  # most recent first

    # sent older than an hour don't count
    sent = {"a": now - 4000}
    result = due(jobs, sent, now)
    assert len(result) == 2


def test_due_only_failed_jobs(monkeypatch):
    """due() only returns failed jobs."""
    monkeypatch.setenv("OFFICE_BUILD_ALERTS", "on")
    now = time.time()
    jobs = [
        {"id": "1", "status": "failed", "timestamp": now},
        {"id": "2", "status": "success", "timestamp": now},
        {"id": "3", "status": "running", "timestamp": now},
    ]
    result = due(jobs, {}, now)
    assert len(result) == 1
    assert result[0]["id"] == "1"


def test_enabled_checks_env(monkeypatch):
    """_enabled reads OFFICE_BUILD_ALERTS."""
    monkeypatch.setenv("OFFICE_BUILD_ALERTS", "on")
    assert _enabled() is True
    monkeypatch.setenv("OFFICE_BUILD_ALERTS", "off")
    assert _enabled() is False
    monkeypatch.setenv("OFFICE_BUILD_ALERTS", "ON")
    assert _enabled() is True
    monkeypatch.delenv("OFFICE_BUILD_ALERTS", raising=False)
    assert _enabled() is False
