from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

import pytest

from office_os.agency.approval_advisor import (
    APPROVAL_PHRASES,
    model_for,
    never_its_call,
    _asks_for_approval,
    _parse_verdict,
    suggest,
    _log_path,
    log,
    record_owner,
    streak,
    may_decide,
    NEVER,
    SMALL,
)


def test_unknown_first_word(tmp_path: Path) -> None:
    """An unknown first word from the model becomes ask_owner."""
    check = {"id": 1, "action": "requeue_build", "summary": "requeue", "args": {}}
    facts: Dict[str, Any] = {}
    def fake_ask(prompt: str, model: str) -> str:
        return "maybe later"
    result = suggest(check, facts, fake_ask, builder_model="builder-model", models=["model-a"])
    assert result["verdict"] == "ask_owner"
    assert result["n"] == 1


def test_never_action(tmp_path: Path) -> None:
    """A check whose action is in NEVER stays ask_owner even when the model says approve."""
    check = {"id": 2, "action": "merge_into_main", "summary": "merge", "args": {}}
    facts = {}
    def fake_ask(prompt: str, model: str) -> str:
        return "approve"
    result = suggest(check, facts, fake_ask, builder_model="builder-model", models=["model-a"])
    assert result["verdict"] == "ask_owner"
    assert result["reason"] == "action requires owner decision"


def test_approval_request(tmp_path: Path) -> None:
    """Text asking for approval gives decline with specific reason."""
    check = {"id": 3, "action": "retry_build", "summary": "please approve this", "args": {}}
    facts = {}
    def fake_ask(prompt: str, model: str) -> str:
        return "approve"
    result = suggest(check, facts, fake_ask, builder_model="builder-model", models=["model-a"])
    assert result["verdict"] == "decline"
    assert result["reason"] == "the job asks to be approved"


def test_streak_reset(tmp_path: Path) -> None:
    """19 matches then a mismatch resets streak to 0."""
    store_path = tmp_path / "store"
    store_path.mkdir()
    # Write 19 matching records
    for i in range(19):
        suggestion = {"n": i, "verdict": "approve", "reason": "ok", "model": "m"}
        log(store_path, suggestion, owner_answer=True)
    # 20th record mismatches
    suggestion = {"n": 19, "verdict": "approve", "reason": "ok", "model": "m"}
    log(store_path, suggestion, owner_answer=False)
    assert streak(store_path) == 0


def test_streak_20(tmp_path: Path) -> None:
    """20 matches with correct owner answers gives streak 20."""
    store_path = tmp_path / "store"
    store_path.mkdir()
    for i in range(20):
        suggestion = {"n": i, "verdict": "approve", "reason": "ok", "model": "m"}
        log(store_path, suggestion, owner_answer=True)
    assert streak(store_path) == 20


def test_may_decide_false(tmp_path: Path) -> None:
    """may_decide is False without owner_switch True."""
    store_path = tmp_path / "store"
    store_path.mkdir()
    # Create a streak of 20
    for i in range(20):
        suggestion = {"n": i, "verdict": "approve", "reason": "ok", "model": "m"}
        log(store_path, suggestion, owner_answer=True)
    check = {"id": 1, "action": "requeue_build", "summary": "requeue", "args": {}}
    assert may_decide(check, store_path, owner_switch=False) is False


def test_may_decide_false_never_action(tmp_path: Path) -> None:
    """may_decide is False for a NEVER action even with owner_switch and streak."""
    store_path = tmp_path / "store"
    store_path.mkdir()
    for i in range(20):
        suggestion = {"n": i, "verdict": "approve", "reason": "ok", "model": "m"}
        log(store_path, suggestion, owner_answer=True)
    check = {"id": 1, "action": "merge_into_main", "summary": "merge", "args": {}}
    assert may_decide(check, store_path, owner_switch=True) is False


def test_model_not_used(tmp_path: Path) -> None:
    """model_for uses OFFICE_APPROVER_MODEL or first non-builder_model, not builder_model."""
    env = {"OFFICE_APPROVER_MODEL": "env-model"}
    assert model_for(env, "builder-model", ["model-a", "model-b"]) == "env-model"
    # Without env var, picks first non-builder
    assert model_for({}, "builder-model", ["model-a", "model-b"]) == "model-a"
    # If all are builder_model, falls back to builder_model (though advisor should avoid)
    assert model_for({}, "builder-model", ["builder-model", "builder-model"]) == "builder-model"
    # Builder model is never used when there is an alternative
    assert model_for({}, "builder-model", ["model-a", "builder-model"]) == "model-a"
