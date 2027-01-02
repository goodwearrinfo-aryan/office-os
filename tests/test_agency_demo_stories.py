"""Tests for office_os.agency.demo_stories."""
from __future__ import annotations

import pytest

from office_os.agency.demo_stories import (
    _tests_passed,
    _first_two_sentences,
    _goal_sentences,
    _not_yet_from_goals,
    _merge_message,
    _test_message,
    _checked_info,
    _build_markdown,
    story,
    stories,
)


@pytest.fixture
def record_done_pass() -> dict:
    """A finished job record with tests passing."""
    return {
        "title": "Add GST invoice export",
        "inputs": {
            "goal": "Export invoices in GST format. The feature is switched off by default. It waits for the owner's yes before sending.",
            "write": True,
        },
        "status": "done",
        "output": "All tests pass. Build successful.",
        "partial": {
            "files": {
                "test_invoice.py": "def test_gst_export():\n    pass\n\ndef test_invoice_number():\n    pass\n",
                "test_other.py": "def test_something_else():\n    pass\n",
            }
        },
        "pr": {"merged": False},
    }


@pytest.fixture
def record_pending() -> dict:
    """A job record with pending status."""
    return {
        "title": "Pending job",
        "inputs": {"goal": "Do something.", "write": False},
        "status": "pending",
        "output": "",
        "partial": {"files": {}},
        "pr": {},
    }


@pytest.fixture
def record_done_fail() -> dict:
    """A finished job record but tests failed."""
    return {
        "title": "Failed job",
        "inputs": {"goal": "Do something.", "write": True},
        "status": "done",
        "output": "Tests failed: some error.",
        "partial": {"files": {}},
        "pr": {},
    }


@pytest.fixture
def record_no_tests() -> dict:
    """A finished job record with no test functions."""
    return {
        "title": "No tests job",
        "inputs": {"goal": "Do something. It never does anything else.", "write": True},
        "status": "done",
        "output": "All tests pass.",
        "partial": {"files": {"test_empty.py": "# no test functions here\n"}},
        "pr": {"merged": True},
    }


def test_story_passed(record_done_pass):
    """story returns a dict with all fields when job passed."""
    result = story(record_done_pass)
    assert result is not None
    assert set(result.keys()) == {"title", "does", "not_yet", "checked", "markdown"}
    assert result["title"] == "Add GST invoice export"
    assert "tests pass" in record_done_pass["output"].lower()


def test_story_failed_status(record_pending):
    """story returns None when status is not done."""
    assert story(record_pending) is None


def test_story_failed_output(record_done_fail):
    """story returns None when output does not say tests pass."""
    assert story(record_done_fail) is None


def test_story_does_only(record_done_pass):
    """does field contains only title and first two goal sentences."""
    result = story(record_done_pass)
    does = result["does"]
    # Title and first two sentences of goal
    expected_start = "Add GST invoice export. Export invoices in GST format. The feature is switched off by default."
    assert does == expected_start


def test_story_not_yet_conditions(record_done_pass, record_no_tests):
    """not_yet contains off/switches/drafts/wait sentences and default messages."""
    result = story(record_done_pass)
    not_yet = result["not_yet"]
    # Should contain the two sentences from goal that match keywords
    assert "The feature is switched off by default." in not_yet
    assert "It waits for the owner's yes before sending." in not_yet
    # Should contain merge message (since pr.merged is False)
    assert "Not merged into Office's main version yet" in not_yet
    # Should contain test message
    assert "Tested on made-up data, not on a real business yet" in not_yet

    # For record with merged True, merge message should be absent
    result2 = story(record_no_tests)
    not_yet2 = result2["not_yet"]
    assert "Not merged into Office's main version yet" not in not_yet2
    assert "Tested on made-up data, not on a real business yet" in not_yet2
    # The goal sentence with "never does" should be included
    assert "It never does anything else." in not_yet2


def test_story_checked_count(record_done_pass, record_no_tests):
    """checked has count and names from test_ functions in partial.files."""
    result = story(record_done_pass)
    checked = result["checked"]
    assert checked["count"] == 3
    assert set(checked["names"]) == {"gst export", "invoice number", "something else"}

    result2 = story(record_no_tests)
    checked2 = result2["checked"]
    assert checked2["count"] == 0
    assert checked2["names"] == []


def test_story_markdown_format(record_done_pass):
    """markdown has ## title and three sections."""
    result = story(record_done_pass)
    md = result["markdown"]
    lines = md.splitlines()
    assert lines[0] == "## Add GST invoice export"
    # Find section headers
    assert "### What it does" in lines
    assert "### What it does not do yet" in lines
    assert "### How it was checked" in lines
    # Check that does content appears
    assert "Add GST invoice export. Export invoices in GST format. The feature is switched off by default." in md
    # Check that not_yet items appear as bullet points
    assert "- The feature is switched off by default." in md
    assert "- It waits for the owner's yes before sending." in md
    assert "- Not merged into Office's main version yet" in md
    assert "- Tested on made-up data, not on a real business yet" in md
    # Check checked section
    assert "- 3 test function(s)" in md
    assert "  - gst export" in md
    assert "  - invoice number" in md
    assert "  - something else" in md


def test_stories_newest_first():
    """stories returns passed jobs newest first."""
    # Create records with timestamps
    rec1 = {
        "title": "Job 1",
        "inputs": {"goal": "Goal 1.", "write": True},
        "status": "done",
        "output": "tests pass",
        "partial": {"files": {}},
        "pr": {},
        "ts": 1000.0,
    }
    rec2 = {
        "title": "Job 2",
        "inputs": {"goal": "Goal 2.", "write": True},
        "status": "done",
        "output": "tests pass",
        "partial": {"files": {}},
        "pr": {},
        "ts": 2000.0,
    }
    rec3 = {
        "title": "Job 3",
        "inputs": {"goal": "Goal 3.", "write": True},
        "status": "pending",
        "output": "",
        "partial": {"files": {}},
        "pr": {},
        "ts": 3000.0,
    }
    records = [rec1, rec2, rec3]
    result = stories(records)
    # Only rec1 and rec2 pass, rec3 is pending
    assert len(result) == 2
    # Newest first: rec2 (ts=2000) then rec1 (ts=1000)
    assert result[0]["title"] == "Job 2"
    assert result[1]["title"] == "Job 1"


# Helper function tests
def test_tests_passed():
    assert _tests_passed({"status": "done", "output": "tests pass"}) is True
    assert _tests_passed({"status": "done", "output": "Tests PASS"}) is True
    assert _tests_passed({"status": "pending", "output": "tests pass"}) is False
    assert _tests_passed({"status": "done", "output": "tests failed"}) is False


def test_first_two_sentences():
    assert _first_two_sentences("") == ""
    assert _first_two_sentences("One.") == "One."
    assert _first_two_sentences("One. Two.") == "One. Two."
    assert _first_two_sentences("One. Two. Three.") == "One. Two."
    assert _first_two_sentences("One? Two! Three.") == "One? Two!"


def test_goal_sentences(record_done_pass):
    sentences = _goal_sentences(record_done_pass)
    assert sentences == [
        "Export invoices in GST format.",
        "The feature is switched off by default.",
        "It waits for the owner's yes before sending.",
    ]


def test_not_yet_from_goals(record_done_pass):
    items = _not_yet_from_goals(record_done_pass)
    assert items == [
        "The feature is switched off by default.",
        "It waits for the owner's yes before sending.",
    ]


def test_merge_message():
    assert _merge_message({"pr": {"merged": True}}) is None
    assert _merge_message({"pr": {"merged": False}}) == "Not merged into Office's main version yet"
    assert _merge_message({}) == "Not merged into Office's main version yet"


def test_test_message():
    assert _test_message() == "Tested on made-up data, not on a real business yet"


def test_checked_info():
    files = {
        "test_a.py": "def test_foo_bar():\n    pass\n",
        "test_b.py": "def test_baz():\n    pass\n",
    }
    info = _checked_info({"partial": {"files": files}})
    assert info["count"] == 2
    assert set(info["names"]) == {"foo bar", "baz"}


def test_build_markdown():
    md = _build_markdown("Title", "Does something.", ["Not yet 1", "Not yet 2"], {"count": 2, "names": ["foo", "bar"]})
    assert md.startswith("## Title")
    assert "### What it does" in md
    assert "Does something." in md
    assert "### What it does not do yet" in md
    assert "- Not yet 1" in md
    assert "- Not yet 2" in md
    assert "### How it was checked" in md
    assert "- 2 test function(s)" in md
    assert "  - foo" in md
    assert "  - bar" in md
