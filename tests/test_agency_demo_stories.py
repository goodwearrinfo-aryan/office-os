"""Tests for office_os.agency.demo_stories."""

import pathlib

import pytest

from office_os.agency import demo_stories


class DummySettings:
    """Minimal Settings implementation for tests."""

    def __init__(self, base_path: pathlib.Path):
        self.base_path = base_path

    def agency_root(self) -> pathlib.Path:
        return self.base_path


def test_story_basic():
    """Story should return a dict with title, does, not_yet, checked and markdown."""
    settings = DummySettings(pathlib.Path(str(pathlib.Path.cwd())))

    # Create a test file with two test functions.
    test_file = pathlib.Path(str(pathlib.Path.cwd())) / "demo_test.py"
    test_file.write_text(
        """
def test_example():
    pass

def test_other():
    pass
"""
    )

    job = {
        "title": "Demo title",
        "inputs": {"goal": "This feature is turned off. We will draft the UI later."},
        "status": "done",
        "output": "tests passed",
        "partial": {"files": ["demo_test.py"]},
        "pr": None,
        "id": 1,
    }

    result = demo_stories.story(job)
    assert result is not None
    # title and does
    assert result["title"] == "Demo title"
    assert result["does"] == "Demo title This feature is turned off. We will draft the UI later."

    # not_yet sentences
    assert result["not_yet"] == [
        "This feature is turned off.",
        "We will draft the UI later.",
    ]

    # checked: count and names of test functions
    assert result["checked"]["count"] == 2
    assert set(result["checked"]["names"]) == {"test_example", "test_other"}

    # markdown sections
    assert result["markdown"].startswith("## Demo title")
    assert "What it does" in result["markdown"]
    assert "What it does not do yet" in result["markdown"]
    assert "How it was checked" in result["markdown"]


def test_story_none_when_not_done():
    """Story should return None when the job is not finished or output does not indicate tests pass."""
    settings = DummySettings(pathlib.Path(str(pathlib.Path.cwd())))

    job = {
        "title": "Pending job",
        "inputs": {"goal": "Some goal."},
        "status": "queued",  # not done
        "output": "still running",
        "partial": {"files": []},
        "pr": None,
        "id": 2,
    }

    result = demo_stories.story(job)
    assert result is None


def test_stories_filter_and_sort():
    """stories should keep only passed jobs and order them newest first."""
    settings = DummySettings(pathlib.Path(str(pathlib.Path.cwd())))

    # Job 1: passed, id 1
    job1 = {
        "title": "Job1",
        "inputs": {"goal": "Goal1."},
        "status": "done",
        "output": "tests passed",
        "partial": {"files": []},
        "pr": None,
        "id": 1,
    }

    # Job 2: passed, id 2 (newer)
    job2 = {
        "title": "Job2",
        "inputs": {"goal": "Goal2."},
        "status": "done",
        "output": "tests passed",
        "partial": {"files": []},
        "pr": None,
        "id": 2,
    }

    # Job 3: not passed (queued), id 3 (newest)
    job3 = {
        "title": "Job3",
        "inputs": {"goal": "Goal3."},
        "status": "queued",
        "output": "",
        "partial": {"files": []},
        "pr": None,
        "id": 3,
    }

    jobs = [job1, job2, job3]
    result = demo_stories.stories(jobs)

    # Only job1 and job2 should be present, sorted by id descending (newest first)
    assert len(result) == 2
    assert result[0]["id"] == 2
    assert result[1]["id"] == 1
    assert result[0]["title"] == "Job2"
    assert result[1]["title"] == "Job1"
