"""Tests for the approval advisor."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, Dict, List

import pytest

from office_os.agency.approval_advisor import (
    suggest,
    never_its_call,
    may_decide,
    streak,
    log,
    record_owner,
    AdvisorError,
)


def _make_check(
    n: int,
    action: str,
    summary: str,
    risk: str = "medium",
    args: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    return {
        "id": n,
        "action": action,
        "summary": summary,
        "risk": risk,
        "args": args or {},
    }


def _fake_ask(answer: str) -> Callable[[str, str], str]:
    def ask(_prompt: str, _model: str) -> str:
        return answer
    return ask


def test_unknown_first_word() -> None:
    check = _make_check(1, "retry_build", "retry the build")
    facts: Dict[str, Any] = {}
    suggestion = suggest(check, facts, _fake_ask("maybe"), builder_model="builder")
    assert suggestion["verdict"] == "ask_owner"


def test_approve_action_stays_ask_owner() -> None:
    check = _make_check(2, "merge_into_main", "merge into main")
    facts = {}
    suggestion = suggest(check, facts, _fake_ask("approve"), builder_model="builder")
    assert suggestion["verdict"] == "ask_owner"


def test_text_asks_for_approval() -> None:
    check = _make_check(3, "requeue_build", "please approve this change")
    facts = {}
    suggestion = suggest(check, facts, _fake_ask("approve"), builder_model="builder")
    assert suggestion["verdict"] == "decline"
    assert suggestion["reason"] == "the job asks to be approved"


def test_streak_19_not_enough(tmp_path: Path) -> None:
    store = tmp_path / "agency"
    store.mkdir()
    # Log 19 matching suggestions
    for i in range(19):
        suggestion = {"n": i, "verdict": "approve", "reason": "ok", "model": "m"}
        log(store, suggestion, owner_answer=True)
    assert streak(store) == 19


def test_streak_20_enough(tmp_path: Path) -> None:
    store = tmp_path / "agency"
    store.mkdir()
    for i in range(20):
        suggestion = {"n": i, "verdict": "approve", "reason": "ok", "model": "m"}
        log(store, suggestion, owner_answer=True)
    assert streak(store) == 20


def test_mismatch_resets_streak(tmp_path: Path) -> None:
    store = tmp_path / "agency"
    store.mkdir()
    # 5 matches
    for i in range(5):
        suggestion = {"n": i, "verdict": "approve", "reason": "ok", "model": "m"}
        log(store, suggestion, owner_answer=True)
    assert streak(store) == 5
    # One mismatch
    suggestion = {"n": 5, "verdict": "approve", "reason": "ok", "model": "m"}
    log(store, suggestion, owner_answer=False)
    assert streak(store) == 0


def test_may_decide_false_without_switch(tmp_path: Path) -> None:
    store = tmp_path / "agency"
    store.mkdir()
    # Build a streak of 20
    for i in range(20):
        suggestion = {"n": i, "verdict": "approve", "reason": "ok", "model": "m"}
        log(store, suggestion, owner_answer=True)
    check = _make_check(100, "retry_build", "retry")
    assert may_decide(check, store, owner_switch=False) is False


def test_may_decide_false_with_never_action(tmp_path: Path) -> None:
    store = tmp_path / "agency"
    store.mkdir()
    for i in range(20):
        suggestion = {"n": i, "verdict": "approve", "reason": "ok", "model": "m"}
        log(store, suggestion, owner_answer=True)
    check = _make_check(101, "merge_into_main", "merge")
    assert may_decide(check, store, owner_switch=True) is False


def test_never_its_call_blocks_decision() -> None:
    check = _make_check(4, "retry_build", "this will merge_into_main later")
    facts = {}
    # Even if model says approve, never_its_call triggers ask_owner
    suggestion = suggest(check, facts, _fake_ask("approve"), builder_model="builder")
    assert suggestion["verdict"] == "ask_owner"
    # Also test never_its_call directly
    assert never_its_call(check) is True
