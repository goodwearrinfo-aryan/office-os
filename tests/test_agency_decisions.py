import time
import pytest

from office_os.agency.decisions import (
    DecisionError,
    record,
    entries,
    correct,
    delete,
    page_rows,
)


class FakeClock:
    def __init__(self, start=0.0):
        self.now = start

    def time(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


def test_record_and_view(office, monkeypatch):
    clock = FakeClock(1000.0)
    monkeypatch.setattr(time, "time", clock.time)

    entry = record(office, "invoice", "approve", "good job", "client123")
    assert entry["id"] == 1
    assert entry["kind"] == "invoice"
    assert entry["choice"] == "approve"
    assert entry["reason"] == "good job"
    assert entry["job"] == "client123"
    assert entry["at"] == 1000.0

    all_entries = entries(office)
    assert len(all_entries) == 1
    assert all_entries[0]["id"] == 1

    rows = page_rows(office)
    assert len(rows) == 1
    when, kind, choice, reason = rows[0]
    assert when == 1000.0
    assert kind == "invoice"
    assert choice == "approve"
    assert reason == "good job"


def test_correct_and_delete(office, monkeypatch):
    clock = FakeClock(2000.0)
    monkeypatch.setattr(time, "time", clock.time)

    e1 = record(office, "quote", "decline", "too expensive")
    e2 = record(office, "quote", "approve", "acceptable")
    assert e1["id"] == 1
    assert e2["id"] == 2

    corrected = correct(office, e1["id"], choice="approve", reason="now ok")
    assert corrected["id"] == 1
    assert corrected["choice"] == "approve"
    assert corrected["reason"] == "now ok"

    delete(office, e2["id"])

    remaining = entries(office)
    assert len(remaining) == 1
    assert remaining[0]["id"] == 1

    rows = page_rows(office)
    assert len(rows) == 1
    when, kind, choice, reason = rows[0]
    assert kind == "quote"
    assert choice == "approve"
    assert reason == "now ok"


def test_inside_repo_refusal(tmp_path, monkeypatch):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    (repo_root / ".git").mkdir()

    class DummySettings:
        def __init__(self, state):
            self.state = state

    settings = DummySettings(repo_root)

    with pytest.raises(DecisionError, match="state folder is inside a repository"):
        record(settings, "test", "approve", "reason")
    with pytest.raises(DecisionError, match="state folder is inside a repository"):
        entries(settings)
    with pytest.raises(DecisionError, match="state folder is inside a repository"):
        correct(settings, 1, choice="approve")
    with pytest.raises(DecisionError, match="state folder is inside a repository"):
        delete(settings, 1)
    with pytest.raises(DecisionError, match="state folder is inside a repository"):
        page_rows(settings)


def test_reason_cutoff(office, monkeypatch):
    clock = FakeClock(3000.0)
    monkeypatch.setattr(time, "time", clock.time)

    long_reason = "a" * 600
    record(office, "test", "approve", long_reason, "job")

    rows = entries(office)
    assert len(rows) == 1
    reason = rows[0]["reason"]
    assert len(reason) == 500
    assert reason == long_reason[:500]


def test_state_folder_outside_repo(office, monkeypatch):
    clock = FakeClock(4000.0)
    monkeypatch.setattr(time, "time", clock.time)

    entry = record(office, "meeting", "decline", "schedule conflict")
    assert entry["choice"] == "decline"

    rows = entries(office)
    assert len(rows) == 1
    assert rows[0]["id"] == entry["id"]

    corrected = correct(office, entry["id"], choice="approve", reason="confirmed")
    assert corrected["choice"] == "approve"
    assert corrected["reason"] == "confirmed"

    delete(office, entry["id"])
    assert entries(office) == []


def test_entries_with_none_kind(office, monkeypatch):
    clock = FakeClock(5000.0)
    monkeypatch.setattr(time, "time", clock.time)

    record(office, "typeA", "approve", "first")
    record(office, "typeB", "decline", "second")
    record(office, "typeA", "approve", "third")

    all_rows = entries(office, kind=None)
    assert len(all_rows) == 3

    typeA_rows = entries(office, kind="typeA")
    assert len(typeA_rows) == 2
    for r in typeA_rows:
        assert r["kind"] == "typeA"


def test_page_rows_empty(office):
    rows = page_rows(office)
    assert rows == []


def test_page_rows_multiple(office, monkeypatch):
    clock = FakeClock(6000.0)
    monkeypatch.setattr(time, "time", clock.time)

    record(office, "A", "approve", "r1")
    clock.advance(10)
    record(office, "B", "decline", "r2")
    clock.advance(10)
    record(office, "C", "change", "r3")

    rows = page_rows(office)
    assert len(rows) == 3
    assert rows[0] == (6000.0, "A", "approve", "r1")
    assert rows[1] == (6010.0, "B", "decline", "r2")
    assert rows[2] == (6020.0, "C", "change", "r3")


def test_record_with_none_values(office, monkeypatch):
    clock = FakeClock(7000.0)
    monkeypatch.setattr(time, "time", clock.time)

    entry = record(office, None, None, None, None)
    assert entry["kind"] == ""
    assert entry["choice"] == ""
    assert entry["reason"] == ""
    assert entry["job"] == ""
    assert entry["at"] == 7000.0


def test_correct_with_none_choice_reason(office, monkeypatch):
    clock = FakeClock(8000.0)
    monkeypatch.setattr(time, "time", clock.time)

    entry = record(office, "kind", "approve", "original reason")
    corrected = correct(office, entry["id"], choice=None, reason=None)
    assert corrected["choice"] == "approve"
    assert corrected["reason"] == "original reason"


def test_delete_nonexistent(office):
    with pytest.raises(DecisionError, match="no decision #999"):
        delete(office, 999)
