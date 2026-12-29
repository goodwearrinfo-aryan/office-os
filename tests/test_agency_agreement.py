"""Tests for office_os/agency/agreement.py."""

import pytest
from office_os.agency.agreement import checklist


def test_checklist_includes_disclaimer(office):
    """The checklist must always end with the disclaimer."""
    items = checklist(office)
    assert items[-1] == "Not legal advice"


def test_checklist_items_are_correct(office):
    """The checklist should contain the expected items in order."""
    expected = [
        "Scope of work",
        "Data handling",
        "Who owns the code",
        "Approvals",
        "Support hours",
        "Ending the pilot",
        "Not legal advice",
    ]
    assert checklist(office) == expected
