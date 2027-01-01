"""Tests for office_os.agency.planner_steps."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Callable, List

import pytest

from office_os.agency.planner_steps import (
    plan_one,
    slug,
    _extract_json,
    _reaches_people,
    _default_ok_job,
)


def test_slug() -> None:
    assert slug("Hello World") == "hello-world"
    assert slug("A" * 50) == "a" * 40
    assert slug("Test 123!@#") == "test-123"


def test_extract_json() -> None:
    assert _extract_json('text [{"a":1}] more') == [{"a": 1}]
    assert _extract_json('no json') == []
    assert _extract_json('[1,2,3]') == [1, 2, 3]
    assert _extract_json('{"a":1}') == []


def test_reaches_people() -> None:
    assert _reaches_people('send email') is True
    assert _reaches_people('post to twitter') is True
    assert _reaches_people('publish article') is True
    assert _reaches_people('pay the bill') is True
    assert _reaches_people('delete file') is True
    assert _reaches_people('merge branch') is True
    assert _reaches_people('deploy app') is True
    assert _reaches_people('just work') is False


class FakeSettings:
    """Minimal Settings object for tests."""
    pass


@pytest.fixture
def office() -> FakeSettings:
    return FakeSettings()


def _make_ask(steps: List[dict]) -> Callable[[str], str]:
    def ask(prompt: str) -> str:
        return json.dumps(steps)
    return ask


def _make_check(ok: bool = True) -> Callable[[str], str]:
    def check(step_text: str) -> str:
        return "OK\n" if ok else "NO\n"
    return check


def _exists_false(path: str) -> bool:
    return False


def _long_goal(text: str) -> str:
    """Ensure goal is at least 80 characters."""
    base = f"Tests check that {text} works correctly and handles edge cases properly with full coverage."
    return base if len(base) >= 80 else base + " " + "x" * (80 - len(base))


def test_good_answer(office: FakeSettings, tmp_path: Path) -> None:
    steps = [
        {
            "key": "new-feature",
            "title": "New Feature",
            "goal": _long_goal("the new feature"),
            "write": ["office_os/agency/new_feature.py", "tests/test_new_feature.py"],
            "needs": [],
        }
    ]
    plans, problems = plan_one(
        idea={"id": "1", "title": "Idea", "text": "Do something"},
        planned=[],
        modules=["office_os/agency/existing.py"],
        ask=_make_ask(steps),
        check=_make_check(True),
        exists=_exists_false,
        ok_job=lambda step: True,
    )
    assert len(plans) == 1
    assert plans[0]["key"] == "new-feature"
    assert problems == []


def test_repeated_key(office: FakeSettings, tmp_path: Path) -> None:
    steps = [
        {
            "key": "dup-key",
            "title": "First",
            "goal": _long_goal("first step"),
            "write": ["office_os/agency/first.py", "tests/test_first.py"],
            "needs": [],
        },
        {
            "key": "dup-key",
            "title": "Second",
            "goal": _long_goal("second step"),
            "write": ["office_os/agency/second.py", "tests/test_second.py"],
            "needs": [],
        },
    ]
    plans, problems = plan_one(
        idea={"id": "1", "title": "Idea", "text": "Do something"},
        planned=["dup-key"],
        modules=[],
        ask=_make_ask(steps),
        check=_make_check(True),
        exists=_exists_false,
        ok_job=lambda step: True,
    )
    assert plans == []
    assert any("duplicate key" in p for p in problems)


def test_existing_file(office: FakeSettings, tmp_path: Path) -> None:
    (tmp_path / "office_os" / "agency").mkdir(parents=True)
    (tmp_path / "office_os" / "agency" / "exists.py").write_text("")
    (tmp_path / "tests").mkdir(parents=True)
    (tmp_path / "tests" / "test_exists.py").write_text("")

    def exists(path: str) -> bool:
        return (tmp_path / path).exists()

    steps = [
        {
            "key": "new-step",
            "title": "New Step",
            "goal": _long_goal("new step"),
            "write": ["office_os/agency/exists.py", "tests/test_exists.py"],
            "needs": [],
        }
    ]
    plans, problems = plan_one(
        idea={"id": "1", "title": "Idea", "text": "Do something"},
        planned=[],
        modules=[],
        ask=_make_ask(steps),
        check=_make_check(True),
        exists=exists,
        ok_job=lambda step: True,
    )
    assert plans == []
    assert any("file exists" in p for p in problems)


def test_shared_file(office: FakeSettings, tmp_path: Path) -> None:
    steps = [
        {
            "key": "step-one",
            "title": "Step One",
            "goal": _long_goal("step one"),
            "write": ["office_os/agency/one.py", "tests/test_one.py"],
            "needs": [],
        },
        {
            "key": "step-two",
            "title": "Step Two",
            "goal": _long_goal("step two"),
            "write": ["office_os/agency/one.py", "tests/test_two.py"],
            "needs": [],
        },
    ]
    plans, problems = plan_one(
        idea={"id": "1", "title": "Idea", "text": "Do something"},
        planned=[],
        modules=[],
        ask=_make_ask(steps),
        check=_make_check(True),
        exists=_exists_false,
        ok_job=lambda step: True,
    )
    assert len(plans) == 1
    assert plans[0]["key"] == "step-one"
    assert any("file shared" in p for p in problems)


def test_missing_need(office: FakeSettings, tmp_path: Path) -> None:
    steps = [
        {
            "key": "step-two",
            "title": "Step Two",
            "goal": _long_goal("step two"),
            "write": ["office_os/agency/two.py", "tests/test_two.py"],
            "needs": ["step-one"],
        }
    ]
    plans, problems = plan_one(
        idea={"id": "1", "title": "Idea", "text": "Do something"},
        planned=[],
        modules=[],
        ask=_make_ask(steps),
        check=_make_check(True),
        exists=_exists_false,
        ok_job=lambda step: True,
    )
    assert plans == []
    assert any("missing need" in p for p in problems)


def test_check_no(office: FakeSettings, tmp_path: Path) -> None:
    steps = [
        {
            "key": "bad-step",
            "title": "Bad Step",
            "goal": _long_goal("bad step"),
            "write": ["office_os/agency/bad.py", "tests/test_bad.py"],
            "needs": [],
        }
    ]
    plans, problems = plan_one(
        idea={"id": "1", "title": "Idea", "text": "Do something"},
        planned=[],
        modules=[],
        ask=_make_ask(steps),
        check=_make_check(False),
        exists=_exists_false,
        ok_job=lambda step: True,
    )
    assert plans == []
    assert any("check not OK" in p for p in problems)


def test_pay_no_draft(office: FakeSettings, tmp_path: Path) -> None:
    steps = [
        {
            "key": "pay-step",
            "title": "Pay Step",
            "goal": _long_goal("pay the bill"),
            "write": ["office_os/agency/pay.py", "tests/test_pay.py"],
            "needs": [],
        }
    ]
    plans, problems = plan_one(
        idea={"id": "1", "title": "Idea", "text": "Do something"},
        planned=[],
        modules=[],
        ask=_make_ask(steps),
        check=_make_check(True),
        exists=_exists_false,
        ok_job=lambda step: True,
    )
    assert plans == []
    assert any("reaches people without draft" in p for p in problems)


def test_pay_with_draft(office: FakeSettings, tmp_path: Path) -> None:
    steps = [
        {
            "key": "pay-draft",
            "title": "Pay Draft",
            "goal": _long_goal("draft pay the bill"),
            "write": ["office_os/agency/pay_draft.py", "tests/test_pay_draft.py"],
            "needs": [],
        }
    ]
    plans, problems = plan_one(
        idea={"id": "1", "title": "Idea", "text": "Do something"},
        planned=[],
        modules=[],
        ask=_make_ask(steps),
        check=_make_check(True),
        exists=_exists_false,
        ok_job=lambda step: True,
    )
    assert len(plans) == 1
    assert plans[0]["key"] == "pay-draft"
    assert problems == []


def test_broken_answer(office: FakeSettings, tmp_path: Path) -> None:
    def ask(prompt: str) -> str:
        return "no json here"
    plans, problems = plan_one(
        idea={"id": "1", "title": "Idea", "text": "Do something"},
        planned=[],
        modules=[],
        ask=ask,
        check=_make_check(True),
        exists=_exists_false,
        ok_job=lambda step: True,
    )
    assert plans == []
    assert len(problems) == 1
    assert "no JSON list in answer" in problems[0]


def test_ask_raises(office: FakeSettings, tmp_path: Path) -> None:
    def ask(prompt: str) -> str:
        raise RuntimeError("model down")
    plans, problems = plan_one(
        idea={"id": "1", "title": "Idea", "text": "Do something"},
        planned=[],
        modules=[],
        ask=ask,
        check=_make_check(True),
        exists=_exists_false,
        ok_job=lambda step: True,
    )
    assert plans == []
    assert len(problems) == 1
    assert "ask raised an exception" in problems[0]


def test_default_ok_job(office: FakeSettings, tmp_path: Path) -> None:
    """Test plan_one with a custom ok_job that returns True."""
    steps = [
        {
            "key": "ok-job-test",
            "title": "OK Job Test",
            "goal": _long_goal("ok job test"),
            "write": ["office_os/agency/ok_job.py", "tests/test_ok_job.py"],
            "needs": [],
        }
    ]
    plans, problems = plan_one(
        idea={"id": "1", "title": "Idea", "text": "Do something"},
        planned=[],
        modules=[],
        ask=_make_ask(steps),
        check=_make_check(True),
        exists=_exists_false,
        ok_job=lambda step: True,
    )
    assert len(plans) == 1
    assert plans[0]["key"] == "ok-job-test"
    assert problems == []
