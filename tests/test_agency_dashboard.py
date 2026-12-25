import time
from http import HTTPStatus

import pytest

from office_os import api, auth
from office_os.agency import checks, comparison, releases

OWNER = auth.Principal("aryan", frozenset({"read", "submit", "approve"}), "http")
READER = auth.Principal("viewer", frozenset({"read"}), "http")


def test_dashboard_decides_check_with_words(office):
    c = checks.ask(office, "whatsapp", "whatsapp.send", {"to": "91999", "text": "hi"}, "Reply hi", risk="low")
    status, out = api.route(office, "GET", "/api/agency/checks", {}, None, OWNER)
    assert status == HTTPStatus.OK and out[0]["status"] == "pending"
    status, out = api.route(office, "POST", f"/api/agency/checks/{c['id']}/approve", {}, {}, OWNER)
    assert status == HTTPStatus.CONFLICT and "owner_said" in out["error"]
    status, out = api.route(office, "POST", f"/api/agency/checks/{c['id']}/approve", {},
                            {"owner_said": "yes, send it"}, READER)
    assert status == HTTPStatus.FORBIDDEN
    status, out = api.route(office, "POST", f"/api/agency/checks/{c['id']}/approve", {},
                            {"owner_said": "yes, send it"}, OWNER)
    assert status == HTTPStatus.OK and out["status"] == "approved"
    assert out["owner_said"] == "yes, send it" and out["decided_by"] == "aryan"
    status, out = api.route(office, "POST", f"/api/agency/checks/{c['id']}/decline", {},
                            {"owner_said": "no"}, OWNER)
    assert status == HTTPStatus.CONFLICT  # already decided


def test_check_runs_once_and_expires(office):
    c = checks.ask(office, "t", "x.do", {}, "Do x")
    checks.decide(office, c["id"], True, "go ahead", "aryan")
    checks.claim(office, c["id"])
    with pytest.raises(checks.CheckError):
        checks.claim(office, c["id"])  # a second worker can't run it again
    old = checks.ask(office, "t", "x.do", {}, "Do y", ttl=-1)
    assert checks.get(office, old["id"])["status"] == "expired"
    with pytest.raises(checks.CheckError):
        checks.decide(office, old["id"], True, "yes", "aryan")


def test_same_ref_is_asked_once(office):
    a = checks.ask(office, "wa", "whatsapp.send", {}, "Reply", ref="msg-1")
    b = checks.ask(office, "wa", "whatsapp.send", {}, "Reply", ref="msg-1")
    assert a["id"] == b["id"] and len(checks.listing(office)) == 1


def test_release_gate_order(office):
    r = releases.register(office, "whatsapp", "abc123")
    with pytest.raises(releases.ReleaseError):
        releases.decide(office, r["id"], True, "ship it", "aryan")  # not verified yet
    with pytest.raises(releases.ReleaseError):
        releases.verify(office, r["id"], {"passed": 3, "failed": 1}, {})
    behind = comparison.score("whatsapp", [])  # nothing proven yet, so not ahead
    assert not behind["ahead"]
    releases.verify(office, r["id"], {"passed": 9, "failed": 0}, behind)
    with pytest.raises(releases.ReleaseError, match="isn't ahead"):
        releases.decide(office, r["id"], True, "ship it", "aryan")
    with pytest.raises(releases.ReleaseError):
        releases.mark_deployed(office, r["id"], "oracle-vm", "aryan")
    assert not releases.may_deploy(office, r["id"])
    out = releases.decide(office, r["id"], True, "ship it anyway", "aryan", override=True)
    assert out["status"] == "approved" and releases.may_deploy(office, r["id"])
    out = releases.mark_deployed(office, r["id"], "oracle-vm", "aryan")
    assert out["status"] == "deployed" and [h["status"] for h in out["history"]] == [
        "built", "verified", "approved", "deployed"]


def test_ahead_release_approves_without_override(office, monkeypatch):
    monkeypatch.setitem(comparison.THEIRS, "dashboard", {"approve_tool_calls": ("x", "y")})
    comp = comparison.score("dashboard", comparison.evidence_tests("dashboard"))
    assert comp["ahead"]
    r = releases.register(office, "dashboard", "abc")
    releases.verify(office, r["id"], {"passed": 3, "failed": 0}, comp)
    status, out = api.route(office, "POST", f"/api/agency/releases/{r['id']}/approve", {},
                            {"owner_said": "looks good"}, OWNER)
    assert status == HTTPStatus.OK and out["status"] == "approved"


def test_comparison_needs_passing_evidence():
    out = comparison.score("pipelines", [])
    assert not out["ahead"] and out["unproven"]
    assert {u["test"] for u in out["unproven"]} == set(comparison.evidence_tests("pipelines"))


def test_agency_page_and_brain_route(office):
    from office_os.agency import web
    assert b"Approvals and deploys" in web.page()
    status, out = api.route(office, "GET", "/api/agency/brain", {}, None, OWNER)
    assert status == HTTPStatus.OK and out["calls"] == 0
