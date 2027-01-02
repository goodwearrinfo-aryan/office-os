import dataclasses
import json

import pytest

from office_os import api, auth, dost, dost_routines
from tests.test_api import call, live  # noqa: F401


def test_dashboard_shows_dosts_tasks_read_only():
    html = api._dashboard_html().decode()
    for needle in ('id="dost-ready"', 'id="dost-drafts"', 'id="dost-tasks"', 'id="dost-routines"',
                   'id="dost-brief"', "/api/dost/board", "/api/dost/drafts?status=waiting",
                   "/api/dost/routines", "/api/dost/brief"):
        assert needle in html, needle
    assert "innerHTML" not in html               # page text from Dost is never run as markup
    assert "/api/dost/drafts/" not in html       # no approve or decline buttons on the page


def test_dost_reads_need_a_token_beyond_loopback(office, live):  # noqa: F811
    t = dost.create(office, "Reply to Sam")
    dost.add_draft(office, t["id"], "email", "sam@example.com", "See you at 3.")
    dost_routines.remind(office, "Call the bank", "2h")
    reader = auth.add_token(office, "reader", "read")
    base = live(dataclasses.replace(office, host="0.0.0.0"))
    for path in ("/api/dost/board", "/api/dost/drafts?status=waiting", "/api/dost/routines", "/api/dost/brief"):
        assert call(base + path)[0] == 401, path
        status, body, _ = call(base + path, headers={"Authorization": "Bearer " + reader})
        assert status == 200, path
    status, body, _ = call(base + "/api/dost/board", headers={"Authorization": "Bearer " + reader})
    assert json.loads(body)["ready"][0]["title"] == "Reply to Sam"
    # a read token can't approve
    status, _, _ = call(base + "/api/dost/drafts/1/approve", "POST", {"owner_said": "yes send"},
                        headers={"Authorization": "Bearer " + reader})
    assert status == 403


@pytest.fixture(autouse=True)
def _fresh_rate_limit(monkeypatch):
    # tools.call allows 30 acting calls a minute per caller name; these tests share names.
    from office_os import auth as _auth, tools as _tools
    monkeypatch.setattr(_tools, "_limiter", _auth.RateLimiter())
