"""What a customer meets on a clean install: clear errors, working approvals, readable reports."""
import dataclasses
import json
import sys
from pathlib import Path

import pytest

from office_os import api, auth, config, doctor, status
from office_os.brain import BrainReader, BrainUnavailable
from tests.test_api import call, live  # noqa: F401

# Stands in for the brain's own CLI: `duet.py approve|decline ID NOTE`.
FAKE_DUET = '''
import sqlite3, sys, time
verb, n, note = sys.argv[1:4]
c = sqlite3.connect(DB)
c.execute("UPDATE approvals SET status=?, note=?, decided_at=? WHERE id=? AND status='PENDING'",
          ({"approve": "APPROVED", "decline": "DECLINED"}[verb], note, time.time(), int(n)))
c.commit()
'''


@pytest.fixture
def decidable(office, tmp_path):
    cli = tmp_path / "duet.py"
    cli.write_text(FAKE_DUET.replace("DB)", repr(str(office.brain_db)) + ")", 1))
    return dataclasses.replace(office, duet_cli=cli, duet_python=sys.executable)


def _pending(s):
    return BrainReader(s.brain_db).pending_approvals()[0]["id"]


@pytest.mark.parametrize("verb,want", [("approve", "APPROVED"), ("decline", "DECLINED")])
def test_dashboard_can_decide_a_request(decidable, live, verb, want):  # noqa: F811
    n, owner = _pending(decidable), auth.add_token(decidable, "owner", "approve")
    head = {"Authorization": "Bearer " + owner}
    url = f"{live(decidable)}/api/approvals/{n}/{verb}"
    code, body, _ = call(url, "POST", {}, headers=head)
    assert code == 400 and b"own words" in body                   # words are required
    code, body, _ = call(url, "POST", {"owner_said": "yes, my call"}, headers=head)
    assert code == 200 and json.loads(body)["status"] == want
    code, body, _ = call(url, "POST", {"owner_said": "again"}, headers=head)
    assert code == 400 and b"already" in body                     # decided once


def test_deciding_needs_the_approve_scope(decidable, live):  # noqa: F811
    n, base = _pending(decidable), live(decidable)
    submit = auth.add_token(decidable, "bot", "submit")
    url = f"{base}/api/approvals/{n}/approve"
    assert call(url, "POST", {"owner_said": "yes"})[0] == 401
    assert call(url, "POST", {"owner_said": "yes"}, headers={"Authorization": "Bearer " + submit})[0] == 403
    assert _pending(decidable) == n
    assert api.route(decidable, "POST", f"/api/approvals/{n}/erase", {}, {}, auth.Principal(
        "o", frozenset({auth.APPROVE}), "http"))[0] == 404


def _task_with_result(office, result):
    import sqlite3
    with sqlite3.connect(office.brain_db) as c:
        c.execute("UPDATE tasks SET result=? WHERE task_id='t-done'", (result,))
    return api.route(office, "GET", "/api/tasks/t-done", {}, None)[1]


def test_task_shows_what_the_agent_wrote(office):
    day = office.reports / "fix-2026-12-30"
    day.mkdir(parents=True)
    (day / "fix-1.md").write_text("# Fix\nRenew the login.")
    assert "Renew the login" in _task_with_result(office, f"report:{day / 'fix-1.md'}")["report_text"]
    # the same folder mounted under another path, as in a container
    assert "Renew" in _task_with_result(office, "report:/data/reports/fix-2026-12-30/fix-1.md")["report_text"]


def test_a_report_path_cannot_leave_the_reports_folder(office, tmp_path):
    office.reports.mkdir(parents=True, exist_ok=True)
    secret = tmp_path / "secret.md"
    secret.write_text("private")
    (office.reports / "link.md").symlink_to(secret)
    for bad in (secret, office.reports / ".." / ".." / "secret.md", office.reports / "link.md",
                "/etc/passwd", "../../secret.md", "", "\0"):
        assert "report_text" not in _task_with_result(office, f"report:{bad}"), bad
    assert "report_text" not in _task_with_result(office, "done, nothing to report")


def test_files_of_another_user_give_a_reason_not_a_crash(office, monkeypatch):
    real = Path.is_file

    def denied(self, **kw):
        if self == office.brain_db:
            raise PermissionError(13, "Permission denied")
        return real(self, **kw)
    monkeypatch.setattr(Path, "is_file", denied)
    with pytest.raises(BrainUnavailable, match="same user as the brain"):
        BrainReader(office.brain_db).task_counts()
    row = next(c for c in status.health(office)["checks"] if c["name"] == "brain_db")
    assert row["ok"] is False and "same user" in row["reason"]
    row = next(c for c in doctor.run(office, check_port=False)["checks"] if c["name"] == "brain_db")
    assert row["level"] == "fail" and "same user" in row["detail"]


def test_no_mini_worker_is_not_a_fault(office, tmp_path):
    h = status.health(dataclasses.replace(office, mini_root=tmp_path / "none"))
    assert h["mini_installed"] is False and "mini_worker" not in {c["name"] for c in h["checks"]}
    office.mini_inbox.mkdir(parents=True, exist_ok=True)
    h = status.health(office)
    assert h["mini_installed"] and "mini_worker" in {c["name"] for c in h["checks"]}


def test_doctor_accepts_single_sign_on_beyond_loopback(office):
    level = lambda s: next(c["level"] for c in doctor.run(s, check_port=False)["checks"] if c["name"] == "host")  # noqa: E731
    exposed = dataclasses.replace(office, host="0.0.0.0")
    assert level(exposed) == "fail"
    assert level(dataclasses.replace(exposed, sso=config.SSOConfig(secret="s" * 40))) == "warn"


def test_unreadable_sso_secret_names_the_right_setting(tmp_path):
    with pytest.raises(ValueError, match="OFFICE_OS_SSO_SECRET_FILE"):
        config.load({"HOME": str(tmp_path), "OFFICE_OS_SSO": "proxy",
                     "OFFICE_OS_SSO_SECRET_FILE": str(tmp_path / "missing")})


def test_pages_keep_words_someone_is_typing():
    from office_os.agency import web
    for html in (api._dashboard_html().decode(), web.page().decode()):
        assert "if (!typing()) refresh();" in html
