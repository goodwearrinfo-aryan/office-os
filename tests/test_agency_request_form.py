"""Tests for office_os/agency/request_form.py."""

from __future__ import annotations

import pytest
from datetime import date
from pathlib import PosixPath

# The Settings class and functions are imported from the module under test.
from office_os.agency import request_form


@pytest.fixture
def office():
    """Provide a default Settings instance for tests."""
    return request_form.Settings(
        request_form_enabled=False,  # default; individual tests can enable it
        # other settings can be added here later
    )


def test_draft_returns_none_when_disabled(office):
    """When the form is disabled, draft must return None regardless of answers."""
    # Settings objects are frozen; create a new instance with the desired flag.
    disabled_office = request_form.Settings(request_form_enabled=False)
    answers = {
        "agency_name": "Test Agency",
        "contact_name": "John Doe",
        "contact_phone": "1234567890",
        "service_type": "Cleaning",
        "service_date": "2025-01-01",
    }
    assert request_form.draft(answers, disabled_office) is None


def test_draft_returns_none_when_missing_required(office):
    """Draft returns None if any required field is missing or empty."""
    enabled_office = request_form.Settings(request_form_enabled=True)
    # Missing 'agency_name' and empty 'contact_phone'
    answers = {
        "agency_name": "",
        "contact_name": "John Doe",
        "contact_phone": "",
        "service_type": "Cleaning",
        "service_date": "2025-01-01",
    }
    assert request_form.draft(answers, enabled_office) is None


def test_draft_returns_none_when_non_required_missing(office):
    """Draft returns None only if required fields are present; non‑required fields can be omitted."""
    enabled_office = request_form.Settings(request_form_enabled=True)
    answers = {
        "agency_name": "Test Agency",
        "contact_name": "John Doe",
        "contact_phone": "1234567890",
        "service_type": "Cleaning",
        "service_date": "2025-01-01",
        # 'notes' is optional and omitted – should be fine
    }
    result = request_form.draft(answers, enabled_office)
    assert result is not None
    # Verify that the optional field gets the default value
    assert result["notes"] == ""


def test_draft_includes_defaults_for_missing_non_required(office):
    """When a non‑required field is missing, its default should be used in the draft."""
    enabled_office = request_form.Settings(request_form_enabled=True)
    answers = {
        "agency_name": "Test Agency",
        "contact_name": "John Doe",
        "contact_phone": "1234567890",
        "service_type": "Cleaning",
        "service_date": "2025-01-01",
    }
    result = request_form.draft(answers, enabled_office)
    assert result is not None
    # Verify that the optional field gets the default value
    assert result["notes"] == ""


def test_draft_returns_full_data_when_all_provided(office):
    """When all fields (including optional) are supplied, draft returns them unchanged."""
    enabled_office = request_form.Settings(request_form_enabled=True)
    answers = {
        "agency_name": "Test Agency",
        "contact_name": "John Doe",
        "contact_phone": "1234567890",
        "service_type": "Cleaning",
        "service_date": "2025-01-01",
        "notes": "Urgent request",
    }
    result = request_form.draft(answers, enabled_office)
    assert result is not None
    assert result == answers  # no defaults applied because all keys present


def test_draft_uses_defaults_for_missing_non_required_fields(office):
    """Missing non‑required fields should be filled with their defaults."""
    enabled_office = request_form.Settings(request_form_enabled=True)
    answers = {
        "agency_name": "Test Agency",
        "contact_name": "John Doe",
        "contact_phone": "1234567890",
        "service_type": "Cleaning",
        "service_date": "2025-01-01",
    }
    result = request_form.draft(answers, enabled_office)
    assert result is not None
    # Verify defaults are applied only for non‑required fields
    assert result["agency_name"] == "Test Agency"
    assert result["contact_name"] == "John Doe"
    assert result["contact_phone"] == "1234567890"
    assert result["service_type"] == "Cleaning"
    assert result["service_date"] == "2025-01-01"
    assert result["notes"] == ""  # default for optional field


def test_draft_allows_empty_string_for_non_required(office):
    """An empty string for a non‑required field should be accepted and passed through."""
    enabled_office = request_form.Settings(request_form_enabled=True)
    answers = {
        "agency_name": "Test Agency",
        "contact_name": "John Doe",
        "contact_phone": "1234567890",
        "service_type": "Cleaning",
        "service_date": "2025-01-01",
        "notes": "",  # explicit empty string – still valid
    }
    result = request_form.draft(answers, enabled_office)
    assert result is not None
    assert result["notes"] == ""


# Additional sanity checks (optional, but keep them simple)

def test_field_definitions_consistency():
    """Ensure the internal field list matches expectations used in draft."""
    fields_list = request_form._field_definitions()
    required_names = {"agency_name", "contact_name", "contact_phone", "service_type", "service_date"}
    optional_names = {"notes"}
    all_names = {f["name"] for f in fields_list}
    assert required_names.issubset(all_names)
    assert optional_names.issubset(all_names)
    # Every field should have the expected keys
    for f in fields_list:
        assert "name" in f
        assert "label" in f
        assert "required" in f
        assert "default" in f

if __name__ == "__main__":
    # Allow running the tests directly for quick sanity check
    pytest.main([__file__])
