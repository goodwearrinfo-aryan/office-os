"""Tests for office_os/agency/demo_stories.py"""
from __future__ import annotations

import pytest

from office_os.agency.demo_stories import story, stories


@pytest.fixture
def office():
    """Office settings object (placeholder for pytest fixture compatibility)."""
    return None


def test_story_pass(office):
    """Story from a job that passes all checks."""
    job = {
        "title": "Invoice reminder",
        "inputs": {
            "goal": "Send a polite payment reminder to the client. Include the invoice number and amount exactly.",
        },
        "status": "done",
        "output": "The build completed successfully. All tests pass.",
        "partial": {
            "files": {
                "reminder.py": "def test_foo(): pass\n\ndef test_bar(): pass",
            }
        },
        "pr": {},
    }
    result = story(job)
    assert result is not None
    assert result["title"] == "Invoice reminder"
    assert "Invoice reminder. Send a polite payment reminder" in result["does"]
    assert "Not merged into Office's main version yet" in result["not_yet"]
    assert "Tested on made-up data, not on a real business yet" in result["not_yet"]
    assert result["checked"]["count"] == 2
    assert "test foo" in result["checked"]["names"]
    assert "test bar" in result["checked"]["names"]
    assert result["markdown"].startswith("## Invoice reminder")
    assert "What it does" in result["markdown"]
    assert "What it does not do yet" in result["markdown"]
    assert "How it was checked" in result["markdown"]


def test_story_fail_status(office):
    """Story returns None when job status is not done."""
    job = {
        "title": "Invoice reminder",
        "inputs": {"goal": "Send a reminder"},
        "status": "pending",
        "output": "All tests pass.",
        "partial": {"files": {}},
        "pr": {},
    }
    assert story(job) is None


def test_story_fail_output(office):
    """Story returns None when output does not say tests pass."""
    job = {
        "title": "Invoice reminder",
        "inputs": {"goal": "Send a reminder"},
        "status": "done",
        "output": "The build completed successfully.",
        "partial": {"files": {}},
        "pr": {},
    }
    assert story(job) is None


def test_stories_order(office):
    """stories returns newer job first."""
    jobs = [
        {
            "title": "Old job",
            "inputs": {"goal": "Do something"},
            "status": "done",
            "output": "All tests pass.",
            "partial": {"files": {}},
            "pr": {},
            "created": 100,
        },
        {
            "title": "New job",
            "inputs": {"goal": "Do something else"},
            "status": "done",
            "output": "All tests pass.",
            "partial": {"files": {}},
            "pr": {},
            "created": 200,
        },
    ]
    result = stories(jobs)
    assert len(result) == 2
    assert result[0]["title"] == "New job"
    assert result[1]["title"] == "Old job"


def test_story_no_tests(office):
    """Story with no test functions results in checked count 0 and empty names."""
    job = {
        "title": "No tests job",
        "inputs": {"goal": "Do something"},
        "status": "done",
        "output": "All tests pass.",
        "partial": {"files": {"reminder.py": "def main(): pass"}},
        "pr": {},
    }
    result = story(job)
    assert result is not None
    assert result["checked"]["count"] == 0
    assert result["checked"]["names"] == []
