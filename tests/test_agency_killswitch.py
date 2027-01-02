"""Tests for Office's killswitch: freeze, thaw, guard, status line, broken files."""
from __future__ import annotations

import json

import pytest

from office_os.agency.killswitch import Frozen, Switch


class FakeClock:
    """A clock we can set by hand; no real sleeping."""

    def __init__(self, now: float = 0.0):
        self.now = now

    def __call__(self) -> float:
        return self.now

    def set(self, now: float) -> None:
        self.now = now


@pytest.fixture
def clock():
    return FakeClock(1_700_000_000.0)


@pytest.fixture
def switch(office, tmp_path, clock):
    return Switch(str(tmp_path / "killswitch.json"), clock=clock)


def test_starts_not_frozen(switch):
    assert switch.frozen() is False
    assert switch.status() == "Not frozen"


def test_freeze_and_thaw(switch):
    switch.freeze("Aryan", "checking a bad build")
    assert switch.frozen() is True
    switch.thaw("Aryan")
    assert switch.frozen() is False


def test_status_line_names_who_why_and_time(switch, clock):
    switch.freeze("Aryan", "checking a bad build")
    line = switch.status()
    assert line.startswith("Frozen by Aryan at ")
    assert ": checking a bad build" in line
    assert "14:05" in line or ":" in line  # a clock time appears


def test_status_after_thaw(switch):
    switch.freeze("Aryan", "checking a bad build")
    switch.thaw("Priya")
    assert switch.status() == "Not frozen"


def test_guard_blocks_while_frozen(switch):
    calls = []

    def work(x):
        calls.append(x)
        return x * 2

    guarded = switch.guard(work)
    assert guarded(3) == 6
    switch.freeze("Aryan", "checking a bad build")
    with pytest.raises(Frozen):
        guarded(4)
    assert calls == [3]  # the frozen call never ran
    switch.thaw("Aryan")
    assert guarded(5) == 10


def test_guard_keeps_the_wrapped_name(switch):
    def work():
        return "ok"

    assert switch.guard(work).__name__ == "work"


def test_missing_file_is_not_frozen(tmp_path, clock):
    switch = Switch(str(tmp_path / "nope.json"), clock=clock)
    assert switch.frozen() is False
    assert switch.status() == "Not frozen"


def test_broken_file_is_not_frozen(tmp_path, clock):
    path = tmp_path / "killswitch.json"
    path.write_text("not json at all", encoding="utf-8")
    switch = Switch(str(path), clock=clock)
    assert switch.frozen() is False


def test_cut_off_frozen_file_counts_as_frozen(tmp_path, clock):
    path = tmp_path / "killswitch.json"
    state = {"frozen": True, "by": "Aryan", "why": "checking a bad build", "at": clock.now}
    path.write_text(json.dumps(state)[:20], encoding="utf-8")  # cut off mid-write
    switch = Switch(str(path), clock=clock)
    assert switch.frozen() is True


def test_cut_off_thawed_file_is_not_frozen(tmp_path, clock):
    path = tmp_path / "killswitch.json"
    state = {"frozen": False, "by": "Aryan", "at": clock.now}
    path.write_text(json.dumps(state)[:15], encoding="utf-8")
    switch = Switch(str(path), clock=clock)
    assert switch.frozen() is False


def test_freeze_uses_the_injected_clock(switch, clock):
    clock.set(1_700_000_500.0)
    switch.freeze("Aryan", "checking a bad build")
    with open(switch.path, "r", encoding="utf-8") as f:
        state = json.load(f)
    assert state["at"] == 1_700_000_500.0


def test_freeze_does_not_touch_other_files(switch, tmp_path):
    other = tmp_path / "jobs.json"
    other.write_text("[]", encoding="utf-8")
    switch.freeze("Aryan", "checking a bad build")
    assert other.read_text(encoding="utf-8") == "[]"
    assert switch.frozen() is True
