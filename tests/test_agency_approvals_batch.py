"""Tests for office_os.agency.approvals_batch."""
from __future__ import annotations

import pytest

from office_os.agency.approvals_batch import (
    KINDS,
    _kind_from,
    _what_happens,
    rows,
    warning,
    approve_many,
)


def test_plain_sentences() -> None:
    """what_happens returns a plain sentence ending with a period."""
    checks = [
        {"id": 1, "action": "post", "summary": "Post about new feature", "risk": "low"},
        {"id": 2, "action": "delete", "summary": "Remove old record", "risk": "high"},
    ]
    out = rows(checks)
    assert out[0]["what_happens"] == "Post about new feature."
    assert out[1]["what_happens"] == "Remove old record."


def test_kinds_categorisation() -> None:
    """Action and summary words map to the correct kind."""
    cases = [
        ("post", "Publish on LinkedIn", "public_post"),
        ("publish", "Post update", "public_post"),
        ("delete", "Remove user", "delete"),
        ("remove", "Delete file", "delete"),
        ("pay", "Spend money on ads", "money"),
        ("spend", "Pay vendor", "money"),
        ("refund", "Money back", "money"),
        ("merge_into_main", "Merge to main branch", "merge_main"),
        ("merge", "Merge to main", "merge_main"),
        ("send", "Email customer", "message"),
        ("email", "Send message", "message"),
        ("message", "Notify team", "message"),
        ("archive", "Old data", "other"),
    ]
    for action, summary, expected in cases:
        assert _kind_from(action, summary) == expected


def test_warning_line() -> None:
    """warning returns a comma-separated count of risky kinds."""
    checks = [
        {"id": 1, "action": "post", "summary": "Post A", "risk": "high"},
        {"id": 2, "action": "post", "summary": "Post B", "risk": "high"},
        {"id": 3, "action": "merge_into_main", "summary": "Merge to main", "risk": "high"},
        {"id": 4, "action": "delete", "summary": "Remove", "risk": "low"},
    ]
    r = rows(checks)
    # Only ids 1,2,3 are high risk; 4 is low risk
    line = warning(r, [1, 2, 3, 4])
    assert line == "2 public posts, 1 merge to main"

    # No risky kinds
    line2 = warning(r, [4])
    assert line2 == ""


def test_select_all() -> None:
    """approve_many processes all pending ids when all are selected."""
    checks = [
        {"id": 1, "source": "src1", "action": "post", "summary": "Post", "risk": "low"},
        {"id": 2, "source": "src2", "action": "delete", "summary": "Delete", "risk": "high"},
    ]
    r = rows(checks)
    calls = []

    def decide(n, approved, owner_said, by):
        calls.append((n, approved, owner_said, by))

    result = approve_many([1, 2], r, decide, "owner says yes", "owner")
    assert result["approved"] == [1, 2]
    assert result["skipped"] == []
    assert len(calls) == 2
    assert calls[0] == (1, True, "owner says yes", "owner")
    assert calls[1] == (2, True, "owner says yes", "owner")


def test_non_owner_refused() -> None:
    """approve_many refuses all when by is not 'owner'."""
    checks = [
        {"id": 1, "source": "src1", "action": "post", "summary": "Post", "risk": "low"},
    ]
    r = rows(checks)
    calls = []

    def decide(n, approved, owner_said, by):
        calls.append((n, approved, owner_said, by))

    result = approve_many([1], r, decide, "owner says yes", "admin")
    assert result["approved"] == []
    assert result["skipped"] == [1]
    assert calls == []


def test_unknown_ids_skipped() -> None:
    """approve_many skips ids not present in rows."""
    checks = [
        {"id": 1, "source": "src1", "action": "post", "summary": "Post", "risk": "low"},
    ]
    r = rows(checks)
    calls = []

    def decide(n, approved, owner_said, by):
        calls.append((n, approved, owner_said, by))

    result = approve_many([1, 999], r, decide, "owner says yes", "owner")
    assert result["approved"] == [1]
    assert result["skipped"] == [999]
    assert len(calls) == 1


def test_decide_called_once() -> None:
    """decide is called exactly once per approved id."""
    checks = [
        {"id": 1, "source": "src1", "action": "post", "summary": "Post", "risk": "low"},
        {"id": 2, "source": "src2", "action": "delete", "summary": "Delete", "risk": "high"},
    ]
    r = rows(checks)
    call_count = {}

    def decide(n, approved, owner_said, by):
        call_count[n] = call_count.get(n, 0) + 1

    approve_many([1, 2, 1], r, decide, "owner says yes", "owner")
    assert call_count == {1: 1, 2: 1}


def test_owner_said_parameter() -> None:
    """owner_said string flows to decide."""
    checks = [
        {"id": 1, "source": "src1", "action": "post", "summary": "Post", "risk": "low"},
    ]
    r = rows(checks)
    captured = {}

    def decide(n, approved, owner_said, by):
        captured["owner_said"] = owner_said

    approve_many([1], r, decide, "I approve this", "owner")
    assert captured["owner_said"] == "I approve this"


def test_empty_rows_returns_empty() -> None:
    """rows with empty input returns empty list."""
    assert rows([]) == []


def test_source_matching_by_prevents_self_approval() -> None:
    """A row whose source equals by is skipped."""
    checks = [
        {"id": 1, "source": "owner", "action": "post", "summary": "Post", "risk": "low"},
    ]
    r = rows(checks)
    calls = []

    def decide(n, approved, owner_said, by):
        calls.append(n)

    result = approve_many([1], r, decide, "owner says yes", "owner")
    assert result["approved"] == []
    assert result["skipped"] == [1]
    assert calls == []


def test_copy_open_for_public_post() -> None:
    """public_post rows get copy_open with label, text, and LinkedIn URL."""
    checks = [
        {"id": 1, "action": "post", "summary": "Hello LinkedIn", "risk": "low"},
    ]
    r = rows(checks)
    assert r[0]["kind"] == "public_post"
    assert r[0]["copy_open"] == {
        "label": "Copy and open LinkedIn",
        "text": "Hello LinkedIn",
        "url": "https://www.linkedin.com/feed/",
    }


def test_copy_open_none_for_other_kinds() -> None:
    """Non-public_post rows have copy_open set to None."""
    checks = [
        {"id": 1, "action": "delete", "summary": "Remove", "risk": "low"},
        {"id": 2, "action": "pay", "summary": "Spend", "risk": "high"},
    ]
    r = rows(checks)
    assert r[0]["copy_open"] is None
    assert r[1]["copy_open"] is None


def test_risky_flag_from_risk_high() -> None:
    """risky is True only when risk is high."""
    checks = [
        {"id": 1, "action": "post", "summary": "Post", "risk": "high"},
        {"id": 2, "action": "post", "summary": "Post", "risk": "medium"},
        {"id": 3, "action": "post", "summary": "Post", "risk": "low"},
    ]
    r = rows(checks)
    assert r[0]["risky"] is True
    assert r[1]["risky"] is False
    assert r[2]["risky"] is False
