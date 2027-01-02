"""Tests for standing_approvals module."""
from __future__ import annotations

import pytest

from office_os.agency.standing_approvals import (
    SMALL,
    NEVER,
    StandingError,
    _contains_never,
    switch,
    kinds,
    may_auto,
    auto,
    undo,
)


def test_switch_owner_only(tmp_path):
    path = tmp_path / "standing.json"
    kind = "retry_build"

    # worker cannot switch
    with pytest.raises(StandingError, match="only the owner can switch"):
        switch(str(path), kind, True, "worker")

    # owner can switch on
    switch(str(path), kind, True, "owner")
    assert kinds(str(path)) == [kind]

    # owner can switch off
    switch(str(path), kind, False, "owner")
    assert kinds(str(path)) == []


def test_switch_never_refused(tmp_path):
    path = tmp_path / "standing.json"
    # kind contains a NEVER word
    bad_kind = "merge_into_main"  # contains "merge_into_main" which is in NEVER
    with pytest.raises(StandingError, match="forbidden word"):
        switch(str(path), bad_kind, True, "owner")

    # another NEVER word inside
    bad_kind2 = "publish_build"
    with pytest.raises(StandingError, match="forbidden word"):
        switch(str(path), bad_kind2, True, "owner")


def test_switch_small_only(tmp_path):
    path = tmp_path / "standing.json"
    # kind not in SMALL
    with pytest.raises(StandingError, match="not a small standing approval"):
        switch(str(path), "deploy", True, "owner")

    # SMALL kinds work
    for k in SMALL:
        switch(str(path), k, True, "owner")
    assert set(kinds(str(path))) == set(SMALL)


def test_may_auto_own_item_false(tmp_path):
    path = tmp_path / "standing.json"
    kind = "retry_build"
    switch(str(path), kind, True, "owner")

    check = {"id": 1, "action": kind, "summary": "retry build", "source": "office"}
    assert may_auto(check, str(path)) is False

    # different source -> True
    check["source"] = "pipeline:ci"
    assert may_auto(check, str(path)) is True


def test_may_auto_never_word_false(tmp_path):
    path = tmp_path / "standing.json"
    kind = "rerun_tests"
    switch(str(path), kind, True, "owner")

    # NEVER word in action
    check = {"id": 1, "action": "publish_tests", "summary": "rerun tests", "source": "pipeline"}
    assert may_auto(check, str(path)) is False

    # NEVER word in summary
    check = {"id": 2, "action": kind, "summary": "publish results", "source": "pipeline"}
    assert may_auto(check, str(path)) is False

    # clean -> True
    check = {"id": 3, "action": kind, "summary": "rerun tests", "source": "pipeline"}
    assert may_auto(check, str(path)) is True


def test_auto_logs_and_undo(tmp_path):
    path = tmp_path / "standing.json"
    kind = "requeue_build"
    switch(str(path), kind, True, "owner")

    check = {"id": 42, "action": kind, "summary": "requeue build", "source": "pipeline"}
    decided = {}

    def decide(n, approve, reason, who):
        decided["n"] = n
        decided["approve"] = approve
        decided["reason"] = reason
        decided["who"] = who

    now = 1_700_000_000
    entry = auto(check, str(path), decide, now)

    assert entry == {"id": 42, "kind": kind, "at": now, "undo": True}
    assert decided == {"n": 42, "approve": True, "reason": "standing approval", "who": "office"}

    # undo
    undone = {}

    def undo_fn(n):
        undone["n"] = n

    undo(str(path), 42, undo_fn)
    assert undone == {"n": 42}

    # log entry marked undone
    import json
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    assert data["log"][0]["undo"] is False


def test_auto_stops_when_switched_off(tmp_path):
    path = tmp_path / "standing.json"
    kind = "merge_into_build_branch"
    switch(str(path), kind, True, "owner")

    check = {"id": 5, "action": kind, "summary": "merge into build branch", "source": "pipeline"}
    assert may_auto(check, str(path)) is True

    # switch off
    switch(str(path), kind, False, "owner")
    assert may_auto(check, str(path)) is False

    # auto should raise
    with pytest.raises(StandingError, match="does not qualify"):
        auto(check, str(path), lambda *a: None, 0)


def test_contains_never_helper():
    assert _contains_never("publish this") is True
    assert _contains_never("send money") is True
    assert _contains_never("merge_into_main") is True
    assert _contains_never("retry_build") is False
    assert _contains_never("") is False
    assert _contains_never("PAY now") is True  # case-insensitive
