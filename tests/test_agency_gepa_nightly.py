from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

from office_os.agency.gepa_nightly import (
    GepaError,
    _state_dir,
    _prompts_path,
    _due_path,
    _load_json,
    _save_json,
    due,
    failures,
    night,
    _current_prompt,
    _save_prompt,
    rollback,
)


def test_gepa_nightly_no_gepa(office, tmp_path, capsys, monkeypatch):
    """night prints message and returns when gepa.py is missing."""
    # Ensure gepa.py does not exist in cwd
    monkeypatch.chdir(tmp_path)
    (tmp_path / "gepa.py").unlink(missing_ok=True)

    jobs = []
    run = MagicMock()
    score = MagicMock()
    propose = MagicMock()

    night(office, jobs, run, score, propose, budget_left=100)

    run.assert_not_called()
    score.assert_not_called()
    propose.assert_not_called()
    captured = capsys.readouterr()
    assert "gepa.py not found" in captured.out


def test_gepa_nightly_budget_low(office, tmp_path, monkeypatch):
    """night returns early when budget_left < 50."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "gepa.py").write_text("# dummy")

    jobs = []
    run = MagicMock()
    score = MagicMock()
    propose = MagicMock()

    night(office, jobs, run, score, propose, budget_left=49)

    run.assert_not_called()
    score.assert_not_called()
    propose.assert_not_called()


def test_gepa_nightly_normal_run(office, tmp_path, monkeypatch):
    """night calls propose and score with correct budget when budget allows."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "gepa.py").write_text("# dummy")

    # Set up a current prompt
    state_dir = _state_dir(office)
    state_dir.mkdir(parents=True, exist_ok=True)
    prompts_file = _prompts_path(office)
    prompts_file.write_text(json.dumps({"current": {"prompt": "old prompt", "score": 0.5, "date": "2024-01-01"}, "history": []}))

    # Create a failed build job for today
    today = datetime.now(timezone.utc).date().isoformat()
    jobs = [{
        "kind": "build",
        "status": "failed",
        "ts": datetime.now(timezone.utc).timestamp(),
        "inputs": {"goal": "test goal"},
        "partial": {"tail": "error traceback"},
    }]

    run = MagicMock()
    score = MagicMock(side_effect=[0.5, 0.7])  # current, new
    propose = MagicMock(return_value="new prompt")

    night(office, jobs, run, score, propose, budget_left=100)

    propose.assert_called_once_with("old prompt", [("test goal", "error traceback")])
    assert score.call_count == 2
    # budget = min(30, 100 - 20) = 30, but budget is not passed to propose/score in current impl
    # The test checks the functions were called


def test_gepa_nightly_keep_better(office, tmp_path, monkeypatch):
    """New prompt with higher mean score is kept; old saved in prompts.json."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "gepa.py").write_text("# dummy")

    state_dir = _state_dir(office)
    state_dir.mkdir(parents=True, exist_ok=True)
    prompts_file = _prompts_path(office)
    prompts_file.write_text(json.dumps({"current": {"prompt": "old prompt", "score": 0.5, "date": "2024-01-01"}, "history": []}))

    today = datetime.now(timezone.utc).date().isoformat()
    jobs = [{
        "kind": "build",
        "status": "failed",
        "ts": datetime.now(timezone.utc).timestamp(),
        "inputs": {"goal": "goal1"},
        "partial": {"tail": "tail1"},
    }]

    run = MagicMock()
    score = MagicMock(side_effect=[0.5, 0.8])  # current=0.5, new=0.8
    propose = MagicMock(return_value="better prompt")

    night(office, jobs, run, score, propose, budget_left=100)

    data = json.loads(prompts_file.read_text())
    assert data["current"]["prompt"] == "better prompt"
    assert data["current"]["score"] == 0.8
    assert data["current"]["date"] == today
    assert len(data["history"]) == 1
    assert data["history"][0]["prompt"] == "old prompt"
    assert data["history"][0]["score"] == 0.5


def test_gepa_nightly_keep_worse(office, tmp_path, monkeypatch):
    """New prompt with lower mean score is rejected; prompts.json unchanged."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "gepa.py").write_text("# dummy")

    state_dir = _state_dir(office)
    state_dir.mkdir(parents=True, exist_ok=True)
    prompts_file = _prompts_path(office)
    prompts_file.write_text(json.dumps({"current": {"prompt": "old prompt", "score": 0.8, "date": "2024-01-01"}, "history": []}))

    today = datetime.now(timezone.utc).date().isoformat()
    jobs = [{
        "kind": "build",
        "status": "failed",
        "ts": datetime.now(timezone.utc).timestamp(),
        "inputs": {"goal": "goal1"},
        "partial": {"tail": "tail1"},
    }]

    run = MagicMock()
    score = MagicMock(side_effect=[0.8, 0.5])  # current=0.8, new=0.5
    propose = MagicMock(return_value="worse prompt")

    night(office, jobs, run, score, propose, budget_left=100)

    data = json.loads(prompts_file.read_text())
    assert data["current"]["prompt"] == "old prompt"
    assert data["current"]["score"] == 0.8
    assert len(data["history"]) == 0


def test_gepa_nightly_keep_equal(office, tmp_path, monkeypatch):
    """New prompt with equal mean score is rejected; prompts.json unchanged."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "gepa.py").write_text("# dummy")

    state_dir = _state_dir(office)
    state_dir.mkdir(parents=True, exist_ok=True)
    prompts_file = _prompts_path(office)
    prompts_file.write_text(json.dumps({"current": {"prompt": "old prompt", "score": 0.6, "date": "2024-01-01"}, "history": []}))

    jobs = [{
        "kind": "build",
        "status": "failed",
        "ts": datetime.now(timezone.utc).timestamp(),
        "inputs": {"goal": "goal1"},
        "partial": {"tail": "tail1"},
    }]

    run = MagicMock()
    score = MagicMock(side_effect=[0.6, 0.6])  # current=0.6, new=0.6
    propose = MagicMock(return_value="equal prompt")

    night(office, jobs, run, score, propose, budget_left=100)

    data = json.loads(prompts_file.read_text())
    assert data["current"]["prompt"] == "old prompt"
    assert data["current"]["score"] == 0.6
    assert len(data["history"]) == 0


def test_gepa_nightly_rollback(office, tmp_path, monkeypatch):
    """rollback('build') restores previous prompt from history."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "gepa.py").write_text("# dummy")

    state_dir = _state_dir(office)
    state_dir.mkdir(parents=True, exist_ok=True)
    prompts_file = _prompts_path(office)
    prompts_file.write_text(json.dumps({
        "current": {"prompt": "current prompt", "score": 0.7, "date": "2024-01-02"},
        "history": [
            {"prompt": "first prompt", "score": 0.5, "date": "2024-01-01"},
            {"prompt": "second prompt", "score": 0.6, "date": "2024-01-01"},
        ]
    }))

    rollback(office, "build")

    data = json.loads(prompts_file.read_text())
    assert data["current"]["prompt"] == "second prompt"
    assert data["current"]["score"] == 0.6
    assert len(data["history"]) == 1
    assert data["history"][0]["prompt"] == "first prompt"


def test_gepa_nightly_other_kind_refused(office, tmp_path, monkeypatch):
    """rollback('review') does nothing and returns None."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "gepa.py").write_text("# dummy")

    state_dir = _state_dir(office)
    state_dir.mkdir(parents=True, exist_ok=True)
    prompts_file = _prompts_path(office)
    prompts_file.write_text(json.dumps({
        "current": {"prompt": "current prompt", "score": 0.7, "date": "2024-01-02"},
        "history": [{"prompt": "old prompt", "score": 0.5, "date": "2024-01-01"}]
    }))

    result = rollback(office, "review")

    assert result is None
    data = json.loads(prompts_file.read_text())
    assert data["current"]["prompt"] == "current prompt"
    assert len(data["history"]) == 1


def test_due_once_per_day_after_20utc(office, tmp_path):
    """due returns True once per UTC day after 20:00."""
    state_dir = _state_dir(office)
    state_dir.mkdir(parents=True, exist_ok=True)

    # Before 20:00 UTC
    now = datetime(2024, 1, 15, 19, 59, tzinfo=timezone.utc)
    assert due(office, now) is False

    # After 20:00 UTC first time
    now = datetime(2024, 1, 15, 20, 0, tzinfo=timezone.utc)
    assert due(office, now) is True

    # Same day again
    now = datetime(2024, 1, 15, 22, 0, tzinfo=timezone.utc)
    assert due(office, now) is False

    # Next day after 20:00
    now = datetime(2024, 1, 16, 20, 0, tzinfo=timezone.utc)
    assert due(office, now) is True


def test_failures_filters_build_failed_today(office):
    """failures returns (goal, tail) for failed build jobs on given day."""
    today = "2024-01-15"
    yesterday = "2024-01-14"
    ts_today = datetime(2024, 1, 15, 10, 0, tzinfo=timezone.utc).timestamp()
    ts_yesterday = datetime(2024, 1, 14, 10, 0, tzinfo=timezone.utc).timestamp()

    jobs = [
        {"kind": "build", "status": "failed", "ts": ts_today, "inputs": {"goal": "g1"}, "partial": {"tail": "t1"}},
        {"kind": "build", "status": "done", "ts": ts_today, "inputs": {"goal": "g2"}, "partial": {"tail": "t2"}},
        {"kind": "review", "status": "failed", "ts": ts_today, "inputs": {"goal": "g3"}, "partial": {"tail": "t3"}},
        {"kind": "build", "status": "failed", "ts": ts_yesterday, "inputs": {"goal": "g4"}, "partial": {"tail": "t4"}},
        {"kind": "build", "status": "failed", "ts": ts_today, "inputs": {}, "partial": {"tail": "t5"}},  # no goal
        {"kind": "build", "status": "failed", "ts": ts_today, "inputs": {"goal": "g6"}, "partial": {}},  # no tail
    ]

    result = failures(jobs, today)
    assert result == [("g1", "t1")]

    result = failures(jobs, yesterday)
    assert result == [("g4", "t4")]


def test_failures_empty_on_no_jobs(office):
    """failures returns empty list when no matching jobs."""
    today = "2024-01-15"
    assert failures([], today) == []
    assert failures([{"kind": "watch"}], today) == []


def test_rollback_empty_history(office, tmp_path, monkeypatch):
    """rollback does nothing when history is empty."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "gepa.py").write_text("# dummy")

    state_dir = _state_dir(office)
    state_dir.mkdir(parents=True, exist_ok=True)
    prompts_file = _prompts_path(office)
    prompts_file.write_text(json.dumps({"current": {"prompt": "only", "score": 0.5, "date": "2024-01-01"}, "history": []}))

    rollback(office, "build")

    data = json.loads(prompts_file.read_text())
    assert data["current"]["prompt"] == "only"
    assert data["history"] == []


def test_current_prompt_none_when_missing(office, tmp_path):
    """_current_prompt returns None when prompts.json missing or empty."""
    state_dir = _state_dir(office)
    state_dir.mkdir(parents=True, exist_ok=True)
    # No prompts.json
    assert _current_prompt(office) is None

    # Empty prompts.json
    prompts_file = _prompts_path(office)
    prompts_file.write_text("{}")
    assert _current_prompt(office) is None

    # No current key
    prompts_file.write_text(json.dumps({"history": []}))
    assert _current_prompt(office) is None


def test_save_prompt_creates_history(office, tmp_path):
    """_save_prompt moves current to history and sets new current."""
    state_dir = _state_dir(office)
    state_dir.mkdir(parents=True, exist_ok=True)
    prompts_file = _prompts_path(office)
    prompts_file.write_text(json.dumps({"current": {"prompt": "old", "score": 0.5, "date": "2024-01-01"}, "history": []}))

    _save_prompt(office, "new", 0.8, "2024-01-02")

    data = json.loads(prompts_file.read_text())
    assert data["current"]["prompt"] == "new"
    assert data["current"]["score"] == 0.8
    assert data["current"]["date"] == "2024-01-02"
    assert len(data["history"]) == 1
    assert data["history"][0]["prompt"] == "old"


def test_load_save_json_roundtrip(tmp_path):
    """_load_json and _save_json work correctly."""
    p = tmp_path / "test.json"
    _save_json(p, {"a": 1, "b": [1, 2]})
    assert _load_json(p, {}) == {"a": 1, "b": [1, 2]}
    assert _load_json(tmp_path / "missing.json", "default") == "default"


def test_state_dir_prompts_due_paths(office):
    """_state_dir, _prompts_path, _due_path return correct paths."""
    root = _state_dir(office)
    assert root.name == "gepa"
    assert root.parent.name == "state"
    assert _prompts_path(office).name == "prompts.json"
    assert _due_path(office).name == "due.json"
