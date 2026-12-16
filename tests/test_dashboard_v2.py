"""PR 8: audit endpoint, dashboard panels, reads need a token beyond loopback."""
import dataclasses
import json

from office_os import api, auth, tools
from tests.test_api import call, live  # noqa: F401


def test_audit_route(office):
    writer = auth.Principal("phone", frozenset({auth.READ, auth.SUBMIT}), "http")
    tools.call(office, "submit_mini_task", {"prompt": "hello"}, writer)
    status, body = api.route(office, "GET", "/api/audit", {"limit": "5"}, None)
    assert status == 200 and body[0]["tool"] == "submit_mini_task" and body[0]["who"] == "phone"
    status, body = api.route(office, "GET", "/api/audit", {"tool": "office_health"}, None)
    assert status == 200 and body == []
    assert api.route(office, "GET", "/api/audit", {"limit": "abc"}, None)[0] == 400


def test_dashboard_has_new_panels():
    html = api._dashboard_html().decode()
    for needle in ('id="approvals"', 'id="rules"', 'id="audit"', 'id="token-form"',
                   "/api/approvals", "/api/rules", "/api/audit", "sessionStorage"):
        assert needle in html
    assert "innerHTML" not in html  # text only, nothing from the brain is run as markup


def test_loopback_reads_stay_open(office, live):  # noqa: F811
    base = live(office)
    assert call(base + "/api/audit")[0] == 200
    assert call(base + "/api/rules")[0] == 200


def test_reads_need_token_beyond_loopback(office, live):  # noqa: F811
    reader = auth.add_token(office, "reader", "read")
    submitter = auth.add_token(office, "bot", "submit")  # submit implies read
    base = live(dataclasses.replace(office, host="0.0.0.0"))
    status, _, headers = call(base + "/api/health")
    assert status == 401 and "Bearer" in headers["WWW-Authenticate"]
    assert call(base + "/api/health", headers={"Authorization": "Bearer oos_wrong"})[0] == 401
    status, body, _ = call(base + "/api/health", headers={"Authorization": "Bearer " + reader})
    assert status == 200 and json.loads(body)["service"] == "office-os"
    assert call(base + "/api/rules", headers={"Authorization": "Bearer " + submitter})[0] == 200
    # the page and the liveness probe stay reachable so the token form can show
    assert call(base + "/")[0] == 200
    assert call(base + "/healthz")[0] == 200
    # reads made with a token are logged under its name
    who = {e["who"] for e in api.route(office, "GET", "/api/audit", {}, None)[1]}
    assert "reader" in who
