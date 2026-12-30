"""Tests for the client portal: isolation, token check, empty state."""
import pytest

from office_os.agency import client_portal as cp


@pytest.fixture
def portal_on(monkeypatch):
    monkeypatch.setenv("OFFICE_CLIENT_PORTAL", "on")


def test_view_shows_only_own_jobs_and_reports(portal_on):
    client = {"tenant": "acme"}
    jobs = [
        {"tenant": "acme", "title": "Invoice run", "status": "done", "finished": "2024-05-01"},
        {"tenant": "other", "title": "Other secret job", "status": "done", "finished": "2024-05-02"},
    ]
    reports = [
        {"tenant": "acme", "title": "Monthly report", "status": "ready", "finished": "2024-05-03"},
        {"tenant": "other", "title": "Other secret report", "status": "ready", "finished": "2024-05-04"},
    ]
    v = cp.view(client, jobs, reports)
    assert v["enabled"] is True
    assert [j["title"] for j in v["jobs"]] == ["Invoice run"]
    assert [r["title"] for r in v["reports"]] == ["Monthly report"]
    assert "Other secret" not in str(v)


def test_view_switched_off_returns_empty(monkeypatch):
    monkeypatch.setenv("OFFICE_CLIENT_PORTAL", "off")
    v = cp.view({"tenant": "acme"}, [{"tenant": "acme", "title": "X"}], [])
    assert v["enabled"] is False
    assert v["jobs"] == [] and v["reports"] == []


def test_token_ok_refuses_wrong_token(portal_on):
    client = {"tenant": "acme"}
    tokens = {"acme": "correct-token"}
    assert cp.token_ok(client, "wrong-token", tokens) is False
    assert cp.token_ok(client, "correct-token", tokens) is True
    assert cp.token_ok(client, "correct-token", {"other": "correct-token"}) is False


def test_token_ok_switched_off_refuses(monkeypatch):
    monkeypatch.setenv("OFFICE_CLIENT_PORTAL", "off")
    assert cp.token_ok({"tenant": "acme"}, "t", {"acme": "t"}) is False


def test_empty_view_has_empty_state_line(portal_on):
    v = cp.view({"tenant": "acme"}, [], [])
    text = cp.page(v)
    assert cp.EMPTY_STATE in text


def test_page_lists_own_items(portal_on):
    client = {"tenant": "acme"}
    jobs = [{"tenant": "acme", "title": "Invoice run", "status": "done", "finished": "2024-05-01"}]
    text = cp.page(cp.view(client, jobs, []))
    assert "Invoice run" in text
    assert "done" in text


def test_prepare_draft_is_draft_only(portal_on):
    d = cp.prepare_draft({"tenant": "acme"}, "approval", "send summary")
    assert d["status"] == "draft"
    assert d["approval_required"] is True
    assert d["sent"] is False


def test_prepare_draft_switched_off_returns_none(monkeypatch):
    monkeypatch.setenv("OFFICE_CLIENT_PORTAL", "off")
    assert cp.prepare_draft({"tenant": "acme"}, "approval") is None


def test_tenant_of_and_item_helpers():
    assert cp._tenant_of({"tenant": "acme"}) == "acme"
    assert cp._item({"title": "T", "status": "S", "finished_date": "2024-01-01"})["finished"] == "2024-01-01"
