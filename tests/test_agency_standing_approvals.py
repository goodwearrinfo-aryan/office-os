"""Tests for standing approvals: switching, auto-approving and undoing."""
from __future__ import annotations

import pytest

from office_os.agency.standing_approvals import (
    StandingApprovalError, switch, kinds, may_auto, auto, undo)


def _check(action="merge_into_build_branch", summary="no NEVER word", source="other", n=1):
    return {"id": n, "action": action, "summary": summary, "source": source}


def test_only_the_owner_can_switch(tmp_path):
    path = str(tmp_path / "standing.json")
    switch(path, "merge_into_build_branch", True, "owner")
    assert kinds(path) == ["merge_into_build_branch"]
    with pytest.raises(StandingApprovalError):
        switch(path, "requeue_build", True, "worker")
    assert kinds(path) == ["merge_into_build_branch"]


def test_a_never_kind_is_refused(tmp_path):
    path = str(tmp_path / "standing.json")
    with pytest.raises(StandingApprovalError):
        switch(path, "publish", True, "owner")
    with pytest.raises(StandingApprovalError):
        switch(path, "merge_into_main", True, "owner")
    assert kinds(path) == []


def test_a_kind_outside_small_is_refused(tmp_path):
    path = str(tmp_path / "standing.json")
    with pytest.raises(StandingApprovalError):
        switch(path, "deploy_to_staging", True, "owner")
    assert kinds(path) == []


def test_a_worker_cannot_approve_its_own_item(tmp_path):
    path = str(tmp_path / "standing.json")
    switch(path, "merge_into_build_branch", True, "owner")
    assert may_auto(_check(source="other"), path) is True
    assert may_auto(_check(source="office"), path) is False


def test_auto_logs_the_approval(tmp_path):
    path = str(tmp_path / "standing.json")
    switch(path, "merge_into_build_branch", True, "owner")
    calls = []
    auto(_check(n=7), path, lambda n, t, k, o: calls.append((n, t, k, o)),
         now=lambda: 1000.0)
    assert calls == [(7, True, "standing approval", "office")]
    data = undo.__globals__["_load"](path)
    assert data["log"] == [{"id": 7, "kind": "merge_into_build_branch",
                            "at": 1000.0, "undo": False}]


def test_undo_marks_the_approval_undone(tmp_path):
    path = str(tmp_path / "standing.json")
    switch(path, "merge_into_build_branch", True, "owner")
    auto(_check(n=3), path, lambda n, t, k, o: None, now=lambda: 5.0)
    undone = []
    undo(path, 3, lambda n: undone.append(n))
    assert undone == [3]
    data = undo.__globals__["_load"](path)
    assert data["log"][0]["undo"] is True
    with pytest.raises(StandingApprovalError):
        undo(path, 3, lambda n: None)


def test_switching_off_stops_auto(tmp_path):
    path = str(tmp_path / "standing.json")
    switch(path, "merge_into_build_branch", True, "owner")
    assert may_auto(_check(), path) is True
    switch(path, "merge_into_build_branch", False, "owner")
    assert may_auto(_check(), path) is False
    with pytest.raises(StandingApprovalError):
        auto(_check(), path, lambda n, t, k, o: None)


def test_auto_refuses_a_never_word_in_the_summary(tmp_path):
    path = str(tmp_path / "standing.json")
    switch(path, "merge_into_build_branch", True, "owner")
    assert may_auto(_check(summary="please publish this"), path) is False
    with pytest.raises(StandingApprovalError):
        auto(_check(summary="please publish this"), path,
             lambda n, t, k, o: None)
