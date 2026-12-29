"""Tests for office_os.agency.spend_lock.

All clocks are injected, no network, no sleeps, no keys. Made-up
provider and model names only. Office, never crew, in any text a
person reads.
"""

import datetime as dt

import pytest

from office_os.agency.spend_lock import (
    Settings,
    SpendBlocked,
    _is_free,
    _now,
    guard,
    log,
)


@pytest.fixture
def office():
    """Provide a fresh Office Settings object for each test."""
    return Settings()


@pytest.fixture
def clock():
    """Provide an injectable clock fixed at a made-up instant."""
    fixed = dt.datetime(2024, 5, 1, 10, 0, 0, tzinfo=dt.timezone.utc)
    return lambda: fixed


def test_free_call_allowed(office, clock):
    """A free call passes without any approval."""
    call = {
        "provider": "sample-provider",
        "model": "sample-model",
        "paid": False,
        "est_cost": 0,
    }
    guard(call, lambda p, m, now: False, clock)


def test_paid_call_blocked_without_approval(office, clock):
    """A paid call with no approval raises SpendBlocked."""
    call = {
        "provider": "sample-provider",
        "model": "sample-model",
        "paid": True,
        "est_cost": 250,
    }
    with pytest.raises(SpendBlocked):
        guard(call, lambda p, m, now: False, clock)


def test_unknown_cost_call_blocked(office, clock):
    """A call with unknown cost (est_cost None) is blocked."""
    call = {
        "provider": "sample-provider",
        "model": "sample-model",
        "paid": False,
        "est_cost": None,
    }
    with pytest.raises(SpendBlocked):
        guard(call, lambda p, m, now: False, clock)


def test_approved_call_passes(office, clock):
    """A paid call with an unexpired owner approval passes."""
    call = {
        "provider": "sample-provider",
        "model": "sample-model",
        "paid": True,
        "est_cost": 250,
    }
    guard(call, lambda p, m, now: True, clock)


def test_expired_approval_blocks(office):
    """An approval that has expired at the injected now blocks the call."""
    call = {
        "provider": "sample-provider",
        "model": "sample-model",
        "paid": True,
        "est_cost": 250,
    }
    expiry = dt.datetime(2024, 4, 30, 9, 0, 0, tzinfo=dt.timezone.utc)
    now = dt.datetime(2024, 5, 1, 10, 0, 0, tzinfo=dt.timezone.utc)
    approvals = lambda p, m, t: t < expiry  # noqa: E731
    with pytest.raises(SpendBlocked):
        guard(call, approvals, lambda: now)


def test_approval_must_match_provider_and_model(office, clock):
    """An approval for a different provider or model does not pass."""
    call = {
        "provider": "sample-provider",
        "model": "sample-model",
        "paid": True,
        "est_cost": 100,
    }
    approved = {("other-provider", "sample-model")}
    with pytest.raises(SpendBlocked):
        guard(call, lambda p, m, now: (p, m) in approved, clock)


def test_is_free(office):
    """_is_free is True only for explicitly free calls."""
    assert _is_free({"paid": False, "est_cost": 0}) is True
    assert _is_free({"paid": True, "est_cost": 0}) is False
    assert _is_free({"paid": False, "est_cost": 5}) is False
    assert _is_free({}) is False


def test_now_uses_injected_clock():
    """_now returns whatever the injected clock gives."""
    fixed = dt.datetime(2024, 1, 2, 3, 4, 5, tzinfo=dt.timezone.utc)
    assert _now(lambda: fixed) == fixed


def test_log_records_outcome(office):
    """log keeps a private record via the settings sink."""
    seen = []
    office.spend_log_sink = lambda call, allowed: seen.append((call, allowed))
    call = {"provider": "sample-provider", "model": "sample-model",
            "paid": False, "est_cost": 0}
    log(office, call, True)
    assert seen == [(call, True)]


def test_log_without_sink_is_safe():
    """log does nothing when settings has no sink."""
    log(Settings(), {"provider": "p", "model": "m"}, False)
