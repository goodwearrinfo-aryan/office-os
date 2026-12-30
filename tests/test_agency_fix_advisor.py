"""Tests for office_os.agency.fix_advisor, using only standard library."""

import json

import pytest

from office_os.agency.fix_advisor import advise


def test_advise_with_fake_model(office, tmp_path):
    """advise returns parsed dict when model replies with valid JSON."""
    job = {
        "error": "ModuleNotFoundError: No module named 'foo'",
        "log": "Some log lines\nEnd line",
        "files": ["office/os/module.py"],
    }

    def fake_ask(prompt: str) -> str:
        return json.dumps({
            "cause": "Missing import",
            "action": "Add import statement",
            "risk": "low",
            "steps": ["Add `import foo` at top of file"],
        })

    result = advise(job, fake_ask)
    assert result == {
        "cause": "Missing import",
        "action": "Add import statement",
        "risk": "low",
        "steps": ["Add `import foo` at top of file"],
    }


def test_advise_unreadable_reply(office, tmp_path):
    """advise returns {'needs a person'} when model reply is not parseable."""
    job = {
        "error": "Something went wrong",
        "log": "",
        "files": [],
    }

    def fake_ask(prompt: str) -> str:
        return "some garbage text"

    result = advise(job, fake_ask)
    assert result == {"needs a person"}


def test_advise_empty_reply(office, tmp_path):
    """advise returns {'needs a person'} when model returns empty string."""
    job = {"error": "", "log": "", "files": []}

    def fake_ask(prompt: str) -> str:
        return ""

    result = advise(job, fake_ask)
    assert result == {"needs a person"}
