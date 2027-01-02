"""Tests for office_os.agency.uptime."""

import os
from datetime import datetime, timedelta

import pytest

from office_os.agency.uptime import (
    Alerts,
    _alerts_enabled,
    _HISTORY_WINDOW,
    _SILENCE_THRESHOLD,
    check,
    history,
    record_alert,
)


def test_check_silent_parts() -> None:
    """check returns parts silent >10min with correct since time."""
    now = datetime(2024, 1, 1, 12, 0, 0)
    pings = {
        "dashboard": {"at": now - timedelta(minutes=15)},
        "worker": {"at": now - timedelta(minutes=5)},
        "model_gateway": {"at": now - timedelta(minutes=20)},
        "missing_at": {"what": "model_gateway"},
        "future": {"at": now + timedelta(minutes=5)},
    }
    silent = check(pings, now)
    assert len(silent) == 2
    parts = {part for part, _ in silent}
    assert parts == {"dashboard", "model_gateway"}
    for part, since in silent:
        expected_since = pings[part]["at"] + _SILENCE_THRESHOLD
        assert since == expected_since


def test_history_uptime() -> None:
    """history returns uptime percent per part for last 7 days."""
    now = datetime.now()
    results = [
        {"when": now - timedelta(days=0), "silent": ["dashboard"]},
        {"when": now - timedelta(days=1), "silent": ["worker"]},
        {"when": now - timedelta(days=2), "silent": []},
        {"when": now - timedelta(days=3), "silent": ["dashboard", "worker"]},
        {"when": now - timedelta(days=4), "silent": ["model_gateway"]},
        {"when": now - timedelta(days=5), "silent": []},
        {"when": now - timedelta(days=6), "silent": ["dashboard"]},
        {"when": now - timedelta(days=8), "silent": ["worker"]},  # outside window
    ]
    uptime = history(results)
    # 7 relevant results (days 0-6)
    # dashboard silent on days 0,3,6 -> 3/7 silent -> 4/7 up = 57.14%
    # worker silent on days 1,3 -> 2/7 silent -> 5/7 up = 71.43%
    # model_gateway silent on day 4 -> 1/7 silent -> 6/7 up = 85.71%
    assert uptime["dashboard"] == round((4 / 7) * 100, 2)
    assert uptime["worker"] == round((5 / 7) * 100, 2)
    assert uptime["model_gateway"] == round((6 / 7) * 100, 2)


def test_alerts_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    """Alerts stays empty when OFFICE_UPTIME_ALERTS != 'on'."""
    monkeypatch.delenv("OFFICE_UPTIME_ALERTS", raising=False)
    Alerts.clear()
    record_alert("dashboard", datetime.now())
    assert Alerts == []

    monkeypatch.setenv("OFFICE_UPTIME_ALERTS", "off")
    Alerts.clear()
    record_alert("worker", datetime.now())
    assert Alerts == []


def test_alerts_enabled_prepares_draft(monkeypatch: pytest.MonkeyPatch) -> None:
    """Alerts contains draft when OFFICE_UPTIME_ALERTS='on' and check finds silent parts."""
    monkeypatch.setenv("OFFICE_UPTIME_ALERTS", "on")
    Alerts.clear()
    since = datetime(2024, 1, 1, 12, 0, 0)
    record_alert("dashboard", since)
    assert len(Alerts) == 1
    draft = Alerts[0]
    assert draft["part"] == "dashboard"
    assert draft["since"] == since.isoformat()
    assert draft["status"] == "draft"
    assert "Office part dashboard has been silent since" in draft["message"]


def test_send_injected(monkeypatch: pytest.MonkeyPatch) -> None:
    """send() called with draft alert when OFFICE_UPTIME_ALERTS='on'."""
    monkeypatch.setenv("OFFICE_UPTIME_ALERTS", "on")
    Alerts.clear()
    sent = []

    def send(draft: dict) -> None:
        sent.append(draft)

    since = datetime(2024, 1, 1, 12, 0, 0)
    record_alert("worker", since, send=send)
    assert len(sent) == 1
    assert sent[0]["part"] == "worker"

    # send raises exception -> should not propagate
    def bad_send(_: dict) -> None:
        raise RuntimeError("network down")

    Alerts.clear()
    record_alert("model_gateway", since, send=bad_send)
    assert len(Alerts) == 1  # draft still recorded
    assert Alerts[0]["part"] == "model_gateway"


def test_alerts_toggle_during_test(monkeypatch: pytest.MonkeyPatch) -> None:
    """OFFICE_UPTIME_ALERTS set to 'on' then 'off' during test."""
    monkeypatch.setenv("OFFICE_UPTIME_ALERTS", "on")
    Alerts.clear()
    since = datetime(2024, 1, 1, 12, 0, 0)
    record_alert("dashboard", since)
    assert len(Alerts) == 1

    monkeypatch.setenv("OFFICE_UPTIME_ALERTS", "off")
    record_alert("worker", since)
    assert len(Alerts) == 1  # no new draft added

    monkeypatch.setenv("OFFICE_UPTIME_ALERTS", "on")
    record_alert("model_gateway", since)
    assert len(Alerts) == 2
