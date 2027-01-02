"""Tests for office_os.agency.approvals_batch."""
from __future__ import annotations

import pytest

from office_os.agency.approvals_batch import (
    rows,
    warning,
    approve_many,
    _kind,
    _sentence,
    LINKEDIN_URL,
)


def test_plain_sentences():
    """Checks that action/summary words map to correct kind."""
    checks = [
        {"id": 1, "action": "post", "summary": "Post on LinkedIn", "source": "pipeline"},
        {"id": 2, "action": "pay", "summary": "Pay vendor 1000", "source": "whatsapp"},
        {"id": 3, "action": "delete", "summary": "Remove old file", "source": "pipeline"},
        {"id": 4, "action": "merge_into_main", "summary": "Merge branch to main", "source": "github"},
        {"id": 5, "action": "send", "summary": "Email client", "source": "crm"},
        {"id": 6, "action": "other", "summary": "Do something else", "source": "manual"},
    ]
    rs = rows(checks)
    kinds = [r["kind"] for r in rs]
    assert kinds == ["public_post", "money", "delete", "merge_main", "message", "other"]

    # what_happens is a plain sentence
    assert rs[0]["what_happens"] == "post: Post on LinkedIn"
    assert rs[1]["what_happens"] == "pay: Pay vendor 1000"

    # copy_open only for public_post
    assert rs[0]["copy_open"] == {
        "label": "Copy and open LinkedIn",
        "text": "Post on LinkedIn",
        "url": LINKEDIN_URL,
    }
    for r in rs[1:]:
        assert r["copy_open"] is None


def test_warning_line():
    """Verifies warning counts risky kinds or returns empty string."""
    checks = [
        {"id": 1, "action": "post", "summary": "Post A", "source": "pipeline"},
        {"id": 2, "action": "post", "summary": "Post B", "source": "pipeline"},
        {"id": 3, "action": "merge_into_main", "summary": "Merge to main", "source": "github"},
        {"id": 4, "action": "send", "summary": "Email", "source": "crm"},  # not risky
    ]
    rs = rows(checks)

    # tick risky ones
    line = warning(rs, [1, 2, 3])
    assert line == "2 public posts, 1 merge to main"

    # tick non-risky only
    line = warning(rs, [4])
    assert line == ""

    # tick none
    line = warning(rs, [])
    assert line == ""


def test_select_all():
    """Verifies approve_many approves every ticked id."""
    checks = [
        {"id": 1, "action": "post", "summary": "Post A", "source": "pipeline"},
        {"id": 2, "action": "pay", "summary": "Pay vendor", "source": "whatsapp"},
    ]
    rs = rows(checks)
    calls = []

    def decide(n, approve, owner_said, by):
        calls.append((n, approve, owner_said, by))

    result = approve_many([1, 2], rs, decide, "I approve", "owner")
    assert result == {"approved": [1, 2], "skipped": []}
    assert calls == [(1, True, "I approve", "owner"), (2, True, "I approve", "owner")]


def test_non_owner_refused():
    """Calls approve_many with by='admin', expects all skipped."""
    checks = [
        {"id": 1, "action": "post", "summary": "Post A", "source": "pipeline"},
    ]
    rs = rows(checks)
    calls = []

    def decide(n, approve, owner_said, by):
        calls.append((n, approve, owner_said, by))

    result = approve_many([1], rs, decide, "I approve", "admin")
    assert result == {"approved": [], "skipped": [1]}
    assert calls == []  # decide never called


def test_unknown_ids_skipped():
    """Passes ids not in rows, expects them in skipped list."""
    checks = [
        {"id": 1, "action": "post", "summary": "Post A", "source": "pipeline"},
    ]
    rs = rows(checks)
    calls = []

    def decide(n, approve, owner_said, by):
        calls.append((n, approve, owner_said, by))

    result = approve_many([1, 999], rs, decide, "I approve", "owner")
    assert result == {"approved": [1], "skipped": [999]}
    assert calls == [(1, True, "I approve", "owner")]


def test_decide_called_once():
    """Verifies decide(n, True, owner_said, by) called exactly once per approved id."""
    checks = [
        {"id": 1, "action": "post", "summary": "Post A", "source": "pipeline"},
        {"id": 2, "action": "pay", "summary": "Pay vendor", "source": "whatsapp"},
    ]
    rs = rows(checks)
    calls = []

    def decide(n, approve, owner_said, by):
        calls.append((n, approve, owner_said, by))

    approve_many([1, 2], rs, decide, "I approve", "owner")
    assert len(calls) == 2
    for n, approve, said, by in calls:
        assert approve is True
        assert said == "I approve"
        assert by == "owner"


def test_self_block_source_equals_by():
    """A row whose source equals 'by' is skipped (self-block)."""
    checks = [
        {"id": 1, "action": "post", "summary": "Post A", "source": "owner"},
        {"id": 2, "action": "pay", "summary": "Pay vendor", "source": "pipeline"},
    ]
    rs = rows(checks)
    calls = []

    def decide(n, approve, owner_said, by):
        calls.append((n, approve, owner_said, by))

    # by='owner' matches source of check 1
    result = approve_many([1, 2], rs, decide, "I approve", "owner")
    assert result == {"approved": [2], "skipped": [1]}
    assert calls == [(2, True, "I approve", "owner")]
