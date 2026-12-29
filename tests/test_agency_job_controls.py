"""Tests for office_os agency job control helpers."""

import os
import pytest
from office_os.agency.job_controls import (
    ready,
    pause,
    resume,
    claimable,
    _state_path,
)


@pytest.fixture
def office(tmp_path, monkeypatch):
    """Create a Settings object for the tests."""
    class Settings:
        def __init__(self, state_dir):
            self.state_dir = state_dir

    return Settings(state_dir=tmp_path)


def test_ready_true_when_all_deps_done(office):
    jobs = [
        {"id": "a", "done": True},
        {"id": "b", "done": True},
    ]
    job = {"id": "c", "after": ["a", "b"]}

    assert ready(job, jobs) is True


def test_ready_false_when_dep_not_done(office):
    jobs = [
        {"id": "a", "done": False},
        {"id": "b", "done": True},
    ]
    job = {"id": "c", "after": ["a", "b"]}

    assert ready(job, jobs) is False


def test_ready_true_when_no_after(office):
    jobs = [{"id": "a", "done": False}]
    job = {"id": "b"}

    assert ready(job, jobs) is True


def test_ready_true_when_after_is_none(office):
    jobs = [{"id": "a", "done": True}]
    job = {"id": "b", "after": None}

    assert ready(job, jobs) is True


def test_ready_true_when_after_is_empty(office):
    jobs = [{"id": "a", "done": True}]
    job = {"id": "b", "after": []}

    assert ready(job, jobs) is True


def test_ready_false_when_dependency_missing(office):
    jobs = [{"id": "a", "done": True}]
    job = {"id": "b", "after": ["missing"]}

    assert ready(job, jobs) is False


def test_pause_creates_file(office):
    job_id = "job1"
    why = "temporary hold"

    pause(office, job_id, why)

    pause_file = os.path.join(_state_path(office), f"{job_id}.pause")
    assert os.path.isfile(pause_file)

    with open(pause_file, "r", encoding="utf-8") as f:
        assert f.read() == why


def test_resume_removes_file(office):
    job_id = "job2"

    # create pause file
    pause(office, job_id, "why")
    pause_file = os.path.join(_state_path(office), f"{job_id}.pause")
    assert os.path.isfile(pause_file)

    # remove it
    resume(office, job_id)
    assert not os.path.isfile(pause_file)


def test_resume_noop_when_no_file(office):
    job_id = "job3"

    # no pause file should exist
    assert not os.path.isfile(os.path.join(_state_path(office), f"{job_id}.pause"))

    # call should be a no‑op, not raise
    resume(office, job_id)
    assert not os.path.isfile(os.path.join(_state_path(office), f"{job_id}.pause"))


def test_claimable_includes_not_done_not_paused(office):
    jobs = [
        {"id": "job1", "done": False},
        {"id": "job2", "done": False},
        {"id": "job3", "done": True},
    ]

    claimable_ids = claimable(jobs, office)
    # all non‑done jobs should be claimable
    assert set(claimable_ids) == {"job1", "job2"}


def test_claimable_excludes_paused(office):
    # pause job2
    pause(office, "job2", "on hold")
    jobs = [
        {"id": "job1", "done": True},
        {"id": "job2", "done": False},
        {"id": "job3", "done": False},
    ]

    claimable_ids = claimable(jobs, office)
    # job1 is done → excluded, job2 is paused → excluded, job3 should be claimable
    assert "job3" in claimable_ids
    assert "job1" not in claimable_ids
    assert "job2" not in claimable_ids


def test_claimable_excludes_done(office):
    jobs = [
        {"id": "job1", "done": True},
        {"id": "job2", "done": False},
    ]

    claimable_ids = claimable(jobs, office)
    assert "job2" in claimable_ids
    assert "job1" not in claimable_ids


def test_claimable_empty_jobs(office):
    jobs = []
    claimable_ids = claimable(jobs, office)
    assert claimable_ids == []


def test_claimable_with_pause_multiple(office):
    # pause several jobs
    pause(office, "p1", "reason1")
    pause(office, "p2", "reason2")
    jobs = [
        {"id": "p1", "done": False},
        {"id": "p2", "done": False},
        {"id": "active", "done": False},
        {"id": "finished", "done": True},
    ]

    claimable_ids = claimable(jobs, office)
    assert "active" in claimable_ids
    assert "finished" not in claimable_ids
    assert "p1" not in claimable_ids
    assert "p2" not in claimable_ids


def test_ready_with_missing_after(office):
    jobs = [{"id": "a", "done": True}]
    job = {"id": "b"}  # no after key

    assert ready(job, jobs) is True


def test_ready_with_empty_after(office):
    jobs = [{"id": "a", "done": True}]
    job = {"id": "b", "after": []}

    assert ready(job, jobs) is True


def test_ready_with_none_after(office):
    jobs = [{"id": "a", "done": True}]
    job = {"id": "b", "after": None}

    assert ready(job, jobs) is True


def test_pause_overwrites_existing_file(office):
    job_id = "job4"
    why1 = "first"
    why2 = "second"

    pause(office, job_id, why1)
    assert open(os.path.join(_state_path(office), f"{job_id}.pause"), "r").read() == why1

    pause(office, job_id, why2)
    assert open(os.path.join(_state_path(office), f"{job_id}.pause"), "r").read() == why2


def test_resume_multiple_jobs(office):
    ids = ["x", "y", "z"]
    for i in ids:
        pause(office, i, f"pause{i}")

    for i in ids:
        resume(office, i)

    for i in ids:
        assert not os.path.isfile(os.path.join(_state_path(office), f"{i}.pause"))


def test_claimable_with_blocked_state(office):
    # create a pause file manually to simulate a blocked job
    blocked_id = "blocked"
    pause(office, blocked_id, "manual block")
    jobs = [
        {"id": "blocked", "done": False},
        {"id": "ready", "done": False},
    ]

    claimable_ids = claimable(jobs, office)
    assert "ready" in claimable_ids
    assert "blocked" not in claimable_ids
