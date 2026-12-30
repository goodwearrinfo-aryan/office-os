"""Tests for the Office spend lock. No network, no real sleeping, no keys."""

from __future__ import annotations

import json

import pytest

from office_os.agency.spend_lock import (
    RECORD_NAME,
    Approval,
    CLOCK,
    SpendBlocked,
    _as_int,
    _entry,
    _private,
    find_approval,
    guard,
    is_free,
    log,
    read_log,
    record_path,
)

NOW = 1700000000


class Settings:
    """A plain Office Settings stand-in; the lock only carries it along."""

    def __init__(self, name="demo-office"):
        self.name = name


@pytest.fixture
def office():
    """Return an Office Settings object for these tests."""
    return Settings()


FREE_CALL = {"provider": "demo", "model": "demo-lite", "paid": False, "est_cost": 0}
PAID_CALL = {"provider": "demo", "model": "demo-plus", "paid": True, "est_cost": 2500}
UNKNOWN_CALL = {"provider": "demo", "model": "demo-mystery", "paid": True, "est_cost": None}


def approval(provider="demo", model="demo-plus", owner=True, granted_at=NOW - 10, expires_at=NOW + 10):
    """Build a made-up owner approval."""
    return Approval(
        provider=provider,
        model=model,
        owner=owner,
        granted_at=granted_at,
        expires_at=expires_at,
    )


def test_record_name_is_a_plain_file_name():
    assert RECORD_NAME == "spend_record.jsonl"


def test_clock_returns_whole_seconds():
    value = CLOCK()
    assert isinstance(value, int)
    assert value > 0


def test_as_int_accepts_paise_and_none():
    assert _as_int(0) == 0
    assert _as_int(2500) == 2500
    assert _as_int(None) is None


def test_as_int_rejects_other_types():
    for bad in ("2500", 25.5, True, False):
        with pytest.raises(SpendBlocked):
            _as_int(bad)


def test_is_free_only_for_free_zero_cost_calls():
    assert is_free(FREE_CALL) is True
    assert is_free(PAID_CALL) is False
    assert is_free(UNKNOWN_CALL) is False
    assert is_free({"provider": "demo", "model": "demo-lite"}) is False


def test_free_call_passes(office):
    guard(FREE_CALL, [], now=NOW)


def test_paid_call_is_blocked(office):
    with pytest.raises(SpendBlocked):
        guard(PAID_CALL, [], now=NOW)


def test_unknown_cost_call_is_blocked(office):
    with pytest.raises(SpendBlocked):
        guard(UNKNOWN_CALL, [], now=NOW)


def test_approved_call_passes(office):
    guard(PAID_CALL, [approval()], now=NOW)


def test_expired_approval_is_blocked(office):
    stale = approval(granted_at=NOW - 100, expires_at=NOW - 50)
    with pytest.raises(SpendBlocked):
        guard(PAID_CALL, [stale], now=NOW)


def test_approval_for_other_model_is_blocked(office):
    other = approval(model="demo-other")
    with pytest.raises(SpendBlocked):
        guard(PAID_CALL, [other], now=NOW)


def test_non_owner_approval_is_blocked(office):
    with pytest.raises(SpendBlocked):
        guard(PAID_CALL, [approval(owner=False)], now=NOW)


def test_find_approval_returns_live_match():
    found = find_approval(PAID_CALL, [approval()], NOW)
    assert found is not None
    assert found.model == "demo-plus"


def test_find_approval_returns_none_when_expired():
    stale = approval(granted_at=NOW - 100, expires_at=NOW)
    assert find_approval(PAID_CALL, [stale], NOW) is None


def test_guard_uses_injected_clock():
    seen = []

    def clock():
        seen.append(1)
        return NOW

    with pytest.raises(SpendBlocked):
        guard(PAID_CALL, [], clock=clock)
    assert seen == [1]


def test_guard_uses_injected_clock_when_allowed():
    seen = []

    def clock():
        seen.append(1)
        return NOW

    guard(PAID_CALL, [approval()], clock=clock)
    assert seen == [1]


def test_guard_does_not_read_clock_when_now_given():
    def clock():
        raise AssertionError("clock should not be read")

    guard(FREE_CALL, [], now=NOW, clock=clock)


def test_record_path_uses_folder_and_name(office, tmp_path):
    path = record_path(office, tmp_path)
    assert path.name == RECORD_NAME
    assert path.parent == tmp_path


def test_entry_shape():
    row = _entry(PAID_CALL, True, NOW)
    assert row == {
        "at": NOW,
        "provider": "demo",
        "model": "demo-plus",
        "paid": True,
        "est_cost": 2500,
        "allowed": True,
    }


def test_private_sets_owner_only_mode(tmp_path):
    path = tmp_path / "spend_record.jsonl"
    path.write_text("", encoding="utf-8")
    _private(path)
    assert path.stat().st_mode & 0o077 == 0


def test_log_appends_and_read_log_returns_rows(office, tmp_path):
    log(office, FREE_CALL, True, tmp_path, now=NOW)
    log(office, PAID_CALL, False, tmp_path, now=NOW + 1)
    rows = read_log(office, tmp_path)
    assert len(rows) == 2
    assert rows[0]["allowed"] is True
    assert rows[1]["allowed"] is False
    assert rows[1]["est_cost"] == 2500


def test_log_uses_injected_clock(office, tmp_path):
    seen = []

    def clock():
        seen.append(1)
        return NOW

    log(office, PAID_CALL, False, tmp_path, clock=clock)
    assert seen == [1]
    assert read_log(office, tmp_path)[0]["at"] == NOW


def test_log_writes_one_json_line_per_call(office, tmp_path):
    log(office, FREE_CALL, True, tmp_path, now=NOW)
    text = (tmp_path / RECORD_NAME).read_text(encoding="utf-8")
    assert text.endswith("\n")
    assert json.loads(text.strip())["provider"] == "demo"


def test_read_log_is_empty_without_a_file(office, tmp_path):
    assert read_log(office, tmp_path) == []


def test_log_creates_missing_folder(office, tmp_path):
    folder = tmp_path / "private"
    log(office, PAID_CALL, False, folder, now=NOW)
    assert (folder / RECORD_NAME).exists()


def test_no_key_or_personal_data_is_recorded(office, tmp_path):
    log(office, PAID_CALL, False, tmp_path, now=NOW)
    text = (tmp_path / RECORD_NAME).read_text(encoding="utf-8").lower()
    for word in ("key", "token", "secret", "password", "email", "phone"):
        assert word not in text
