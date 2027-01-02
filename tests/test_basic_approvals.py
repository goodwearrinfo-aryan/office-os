from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest

from office_os.basic.approvals import Queue


def _fixed_clock(start: datetime):
    """Return a callable that yields the same datetime each call."""
    return lambda: start


def _incrementing_clock(start: datetime):
    """Return a callable that yields increasing datetimes."""
    current = start

    def next_time():
        nonlocal current
        result = current
        current = datetime(
            current.year,
            current.month,
            current.day,
            current.hour,
            current.minute,
            current.second + 1,
        )
        return result

    return next_time


def test_ask_twice_same_returns_existing(tmp_path: Path, office):
    """Asking twice with same agent/action/summary returns the same waiting item."""
    queue_file = tmp_path / "approvals.json"
    clock = _fixed_clock(datetime(2024, 1, 15, 10, 0, 0))
    q = Queue(queue_file)

    item1 = q.ask("alice", "pay", "Pay vendor 50000", clock)
    item2 = q.ask("alice", "pay", "Pay vendor 50000", clock)

    assert item1["id"] == item2["id"]
    assert item1["agent"] == "alice"
    assert item1["action"] == "pay"
    assert item1["summary"] == "Pay vendor 50000"
    assert item1["status"] == "waiting"
    assert item1["asked_at"] == clock().isoformat()

    waiting = q.waiting()
    assert len(waiting) == 1
    assert waiting[0]["id"] == item1["id"]


def test_only_owner_can_decide(tmp_path: Path, office):
    """Only 'owner' can decide; any other 'by' raises ValueError."""
    queue_file = tmp_path / "approvals.json"
    clock = _incrementing_clock(datetime(2024, 1, 15, 10, 0, 0))
    q = Queue(queue_file)

    item = q.ask("bob", "refund", "Refund customer 20000", clock)

    with pytest.raises(ValueError) as exc:
        q.decide(item["id"], True, "manager", clock)
    assert "only owner may decide" in str(exc.value).lower()

    with pytest.raises(ValueError) as exc:
        q.decide(item["id"], False, "alice", clock)
    assert "only owner may decide" in str(exc.value).lower()

    # owner can decide
    decided = q.decide(item["id"], True, "owner", clock)
    assert decided["status"] == "approved"
    assert decided["decided_by"] == "owner"


def test_agent_cannot_approve_own_step(tmp_path: Path, office):
    """An agent cannot approve its own step; raises ValueError."""
    queue_file = tmp_path / "approvals.json"
    clock = _incrementing_clock(datetime(2024, 1, 15, 10, 0, 0))
    q = Queue(queue_file)

    item = q.ask("charlie", "purchase", "Buy laptop 8000000", clock)

    with pytest.raises(ValueError) as exc:
        q.decide(item["id"], True, "charlie", clock)
    assert "agent cannot approve own step" in str(exc.value).lower()


def test_decide_many_skips_unknown(tmp_path: Path, office):
    """decide_many ignores ids not in the current waiting list."""
    queue_file = tmp_path / "approvals.json"
    clock = _incrementing_clock(datetime(2024, 1, 15, 10, 0, 0))
    q = Queue(queue_file)

    item = q.ask("dave", "transfer", "Transfer 100000 to savings", clock)

    result = q.decide_many([99, item["id"], 100], True, "owner", clock)

    assert len(result["done"]) == 1
    assert result["done"][0]["id"] == item["id"]
    assert result["done"][0]["status"] == "approved"
    assert result["skipped"] == [99, 100]


def test_file_survives_reload(tmp_path: Path, office):
    """After asking, reloading the Queue from the same file preserves waiting items."""
    queue_file = tmp_path / "approvals.json"
    clock = _incrementing_clock(datetime(2024, 1, 15, 10, 0, 0))

    q1 = Queue(queue_file)
    item = q1.ask("eve", "withdraw", "Withdraw 50000 from atm", clock)

    q2 = Queue(queue_file)
    waiting = q2.waiting()

    assert len(waiting) == 1
    assert waiting[0]["id"] == item["id"]
    assert waiting[0]["agent"] == "eve"
    assert waiting[0]["action"] == "withdraw"
    assert waiting[0]["summary"] == "Withdraw 50000 from atm"
    assert waiting[0]["status"] == "waiting"
