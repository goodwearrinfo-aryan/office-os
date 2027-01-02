"""Tests for office_os.agency.goal_plan."""
from __future__ import annotations

import pytest

from office_os.agency.goal_plan import (
    Task,
    PlanError,
    parse,
    check_plan,
    plan,
)


def test_good_plan(office, tmp_path) -> None:
    """A valid plan with 2-12 tasks, proper keys, and no shared files without needs."""
    def ask_fake(messages):
        return '''
        {
            "tasks": [
                {"key": "task-one", "title": "First", "goal": "Goal", "team": "A", "needs": [], "files": ["a.txt"]},
                {"key": "task-two", "title": "Second", "goal": "Goal", "team": "B", "needs": ["task-one"], "files": ["b.txt"]}
            ]
        }
        '''
    tasks = plan("Goal", ask_fake, most=12)
    assert len(tasks) == 2
    assert tasks[0].key == "task-one"
    assert tasks[1].key == "task-two"
    assert tasks[1].needs == ("task-one",)
    assert check_plan(tasks) == []


def test_circle_then_good(office, tmp_path) -> None:
    """First answer has a circle, second answer is valid and accepted."""
    calls = []

    def ask_fake(messages):
        calls.append(messages)
        if len(calls) == 1:
            # circular: task-a needs task-b, task-b needs task-a
            return '''
            {
                "tasks": [
                    {"key": "task-a", "title": "A", "goal": "Goal", "team": "", "needs": ["task-b"], "files": []},
                    {"key": "task-b", "title": "B", "goal": "Goal", "team": "", "needs": ["task-a"], "files": []}
                ]
            }
            '''
        else:
            # valid second answer
            return '''
            {
                "tasks": [
                    {"key": "task-a", "title": "A", "goal": "Goal", "team": "", "needs": [], "files": []},
                    {"key": "task-b", "title": "B", "goal": "Goal", "team": "", "needs": ["task-a"], "files": []}
                ]
            }
            '''

    tasks = plan("Goal", ask_fake, most=12)
    assert len(tasks) == 2
    assert tasks[0].key == "task-a"
    assert tasks[1].needs == ("task-a",)
    assert check_plan(tasks) == []


def test_two_bad_answers(office, tmp_path) -> None:
    """Two consecutive invalid answers raise PlanError with the problems."""
    def ask_fake(messages):
        # always return a plan with duplicate keys
        return '''
        {
            "tasks": [
                {"key": "task-one", "title": "First", "goal": "Goal", "team": "", "needs": [], "files": []},
                {"key": "task-one", "title": "Second", "goal": "Goal", "team": "", "needs": [], "files": []}
            ]
        }
        '''

    with pytest.raises(PlanError) as exc:
        plan("Goal", ask_fake, most=12)
    assert "duplicate key" in str(exc.value)


def test_bad_key(office, tmp_path) -> None:
    """check_plan flags keys with uppercase or spaces (fails regex)."""
    tasks = [
        Task(key="Task-One", title="First", goal="Goal", parent="Goal"),
        Task(key="task two", title="Second", goal="Goal", parent="Goal"),
    ]
    problems = check_plan(tasks)
    assert any("bad key: Task-One" in p for p in problems)
    assert any("bad key: task two" in p for p in problems)


def test_unknown_need(office, tmp_path) -> None:
    """check_plan flags a need key not present in the task list."""
    tasks = [
        Task(key="task-a", title="A", goal="Goal", needs=("task-b",), parent="Goal"),
        Task(key="task-c", title="C", goal="Goal", parent="Goal"),
    ]
    problems = check_plan(tasks)
    assert any("unknown need: task-b" in p for p in problems)


def test_shared_file_no_needs(office, tmp_path) -> None:
    """check_plan flags two tasks sharing a file with no dependency between them."""
    tasks = [
        Task(key="task-a", title="A", goal="Goal", files=("shared.txt",), parent="Goal"),
        Task(key="task-b", title="B", goal="Goal", files=("shared.txt",), parent="Goal"),
    ]
    problems = check_plan(tasks)
    assert any("shared file without needs: shared.txt" in p for p in problems)


def test_shared_file_with_needs(office, tmp_path) -> None:
    """check_plan allows shared file if one task needs the other."""
    tasks = [
        Task(key="task-a", title="A", goal="Goal", files=("shared.txt",), parent="Goal"),
        Task(key="task-b", title="B", goal="Goal", needs=("task-a",), files=("shared.txt",), parent="Goal"),
    ]
    problems = check_plan(tasks)
    assert not any("shared file without needs" in p for p in problems)


def test_parse_ignores_text(office, tmp_path) -> None:
    """parse extracts tasks from the first JSON object, ignoring surrounding text."""
    text = 'Some intro text\n{"tasks": [{"key": "task-one", "title": "First", "goal": "Goal", "team": "", "needs": [], "files": []}]}\nMore text'
    tasks = parse(text, "Goal")
    assert len(tasks) == 1
    assert tasks[0].key == "task-one"
    assert tasks[0].parent == "Goal"


def test_parse_bad_shape(office, tmp_path) -> None:
    """parse returns [] when text has no JSON or wrong structure."""
    assert parse("no json here", "Goal") == []
    assert parse('{"tasks": "not a list"}', "Goal") == []
    assert parse('{"tasks": [{"key": "task-one"}]}', "Goal") == []  # missing required fields
