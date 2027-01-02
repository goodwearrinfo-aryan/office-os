"""Tests for the Office request form. No network, no real sleeps, no keys."""
import json

import pytest

from office_os.agency import request_form as rf


def _enable(monkeypatch):
    monkeypatch.setenv(rf.OFFICE_REQUEST_FORM, "on")


def _disable(monkeypatch):
    monkeypatch.delenv(rf.OFFICE_REQUEST_FORM, raising=False)


def test_fields_returns_copy():
    first = rf.fields()
    first[0]["name"] = "changed"
    assert rf.FIELDS[0]["name"] == "client_name"
    assert rf.fields()[0]["name"] == "client_name"


def test_fields_cover_expected_names():
    names = [f["name"] for f in rf.fields()]
    assert names == ["client_name", "service", "details", "budget_paise"]


def test_enabled_only_on(monkeypatch, office):
    _enable(monkeypatch)
    assert rf._enabled(office) is True
    monkeypatch.setenv(rf.OFFICE_REQUEST_FORM, "off")
    assert rf._enabled(office) is False
    monkeypatch.setenv(rf.OFFICE_REQUEST_FORM, "ON")
    assert rf._enabled(office) is True


def test_setting_default_when_absent(monkeypatch, office):
    monkeypatch.delenv("NO_SUCH_SETTING", raising=False)
    assert rf._setting(office, "NO_SUCH_SETTING", "fallback") == "fallback"


def test_now_callable_and_string():
    assert rf._now(lambda: "2024-01-01T00:00:00Z") == "2024-01-01T00:00:00Z"
    assert rf._now("2024-01-02T00:00:00Z") == "2024-01-02T00:00:00Z"


def test_clean_text_collapses_whitespace():
    assert rf._clean_text("  hello   world \n") == "hello world"
    assert rf._clean_text(None) == ""
    assert rf._clean_text(123) == "123"


def test_parse_budget_empty_is_none():
    assert rf._parse_budget("") == (None, None)
    assert rf._parse_budget("   ") == (None, None)


def test_parse_budget_valid_and_invalid():
    assert rf._parse_budget("500") == (500, None)
    assert rf._parse_budget("abc")[0] is None
    assert rf._parse_budget("abc")[1]
    assert rf._parse_budget("-5")[0] is None
    assert rf._parse_budget("-5")[1]


def test_draft_off_when_disabled(monkeypatch, office, tmp_path):
    _disable(monkeypatch)
    result = rf.draft({"client_name": "A", "service": "B"}, office, tmp_path, clock=lambda: "t")
    assert result["status"] == "off"
    assert result["draft"] is None
    assert result["saved_path"] is None
    assert not (tmp_path / "agency").exists()


def test_draft_needs_answers(monkeypatch, office, tmp_path):
    _enable(monkeypatch)
    result = rf.draft({"client_name": "  ", "service": ""}, office, tmp_path, clock=lambda: "t")
    assert result["status"] == "needs_answers"
    assert set(result["missing"]) == {"client_name", "service"}
    assert result["draft"] is None


def test_draft_invalid_budget(monkeypatch, office, tmp_path):
    _enable(monkeypatch)
    result = rf.draft({"client_name": "A", "service": "B", "budget_paise": "lots"}, office, tmp_path, clock=lambda: "t")
    assert result["status"] == "invalid"
    assert result["errors"]
    assert result["draft"] is None


def test_draft_ready_and_saved(monkeypatch, office, tmp_path):
    _enable(monkeypatch)
    clock = lambda: "2024-01-01T00:00:00Z"
    result = rf.draft(
        {"client_name": "  Acme  ", "service": "  Website  ", "details": "  small  ", "budget_paise": "500"},
        office, tmp_path, clock=clock,
    )
    assert result["status"] == "ready_for_owner_approval"
    job = result["draft"]
    assert job["client_name"] == "Acme"
    assert job["service"] == "Website"
    assert job["details"] == "small"
    assert job["budget_paise"] == 500
    assert job["status"] == "pending_owner_approval"
    assert job["created_at"] == "2024-01-01T00:00:00Z"
    assert job["source"] == "Office request form"
    saved = result["saved_path"]
    assert saved is not None
    assert str(tmp_path) in saved
    with open(saved, encoding="utf-8") as fh:
        assert json.load(fh) == job


def test_draft_without_state_dir_saves_nothing(monkeypatch, office):
    _enable(monkeypatch)
    result = rf.draft({"client_name": "A", "service": "B"}, office, None, clock="t")
    assert result["status"] == "ready_for_owner_approval"
    assert result["saved_path"] is None
    assert result["draft"]["budget_paise"] is None
