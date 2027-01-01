"""Tests for standing approvals."""
from __future__ import annotations

import json
import pytest

from office_os.agency.standing_approvals import (
    SMALL,
    NEVER,
    StandingApprovalError,
    switch,
    kinds,
    may_auto,
    auto,
    undo,
    _log_path,
)


def test_owner_only_switch(tmp_path, office):
    """Only the owner can switch a kind on or off."""
    path = tmp_path / "standing.json"
    # owner can switch on
    switch(path, "retry_build", True, "owner")
    assert kinds(path) == ["retry_build"]
    # worker cannot switch on
    with pytest.raises(StandingApprovalError):
        switch(path, "requeue_build", True, "worker")
    # worker cannot switch off
    with pytest.raises(StandingApprovalError):
        switch(path, "retry_build", False, "worker")
    # owner can switch off
    switch(path, "retry_build", False, "owner")
    assert kinds(path) == []


def test_never_kind_refused(tmp_path, office):
    """Kinds containing a NEVER word are refused."""
    path = tmp_path / "standing.json"
    for never_word in NEVER:
        with pytest.raises(StandingApprovalError):
            switch(path, never_word, True, "owner")
        # also test compound names containing the word
        with pytest.raises(StandingApprovalError):
            switch(path, f"custom_{never_word}_action", True, "owner")


def test_outside_small_refused(tmp_path, office):
    """Kinds not in SMALL are refused."""
    path = tmp_path / "standing.json"
    with pytest.raises(StandingApprovalError):
        switch(path, "custom_kind", True, "owner")
    with pytest.raises(StandingApprovalError):
        switch(path, "merge_into_main", True, "owner")  # in NEVER but also not in SMALL
    # valid SMALL kinds work
    for kind in SMALL:
        switch(path, kind, True, "owner")
    assert set(kinds(path)) == set(SMALL)


def test_worker_cant_approve_own(tmp_path, office):
    """A worker cannot approve its own item via standing approval."""
    path = tmp_path / "standing.json"
    switch(path, "retry_build", True, "owner")
    check = {
        "id": 1,
        "action": "retry_build",
        "summary": "retry build",
        "source": "office",  # same as the approving worker ('office')
    }
    assert may_auto(check, path) is False
    decide_called = []
    def fake_decide(n, approve, reason, actor):
        decide_called.append((n, approve, reason, actor))
    auto(check, path, fake_decide, 1234567890)
    assert decide_called == []


def test_auto_logs_and_undo(tmp_path, office):
    """Auto approves, logs entry, and undo works."""
    path = tmp_path / "standing.json"
    switch(path, "retry_build", True, "owner")
    check = {
        "id": 42,
        "action": "retry_build",
        "summary": "retry build now",
        "source": "pipeline:lead-followup",
    }
    assert may_auto(check, path) is True
    decide_called = []
    def fake_decide(n, approve, reason, actor):
        decide_called.append((n, approve, reason, actor))
    now = 1000000000
    auto(check, path, fake_decide, now)
    assert decide_called == [(42, True, "standing approval", "office")]
    # verify log entry
    log_file = _log_path(path)
    assert log_file.exists()
    with log_file.open() as f:
        log = json.load(f)
    assert len(log) == 1
    entry = log[0]
    assert entry["id"] == 42
    assert entry["kind"] == "retry_build"
    assert entry["at"] == now
    assert entry["undo"] is True
    # undo
    undo_called = []
    def fake_undo(n):
        undo_called.append(n)
    undo(path, 42, fake_undo)
    assert undo_called == [42]
    # log entry should now have undo=False
    with log_file.open() as f:
        log = json.load(f)
    assert log[0]["undo"] is False
    # undo again should raise
    with pytest.raises(StandingApprovalError):
        undo(path, 42, fake_undo)


def test_switching_off_stops_auto(tmp_path, office):
    """Switching off a kind stops auto approval."""
    path = tmp_path / "standing.json"
    switch(path, "retry_build", True, "owner")
    check = {
        "id": 99,
        "action": "retry_build",
        "summary": "retry build",
        "source": "pipeline:lead-followup",
    }
    assert may_auto(check, path) is True
    decide_called = []
    def fake_decide(n, approve, reason, actor):
        decide_called.append((n, approve, reason, actor))
    auto(check, path, fake_decide, 1000)
    assert decide_called == [(99, True, "standing approval", "office")]
    # switch off
    switch(path, "retry_build", False, "owner")
    assert may_auto(check, path) is False
    decide_called.clear()
    auto(check, path, fake_decide, 2000)
    assert decide_called == []
