import io
import time
from datetime import datetime, timezone

import pytest

from office_os import api, dost, dost_api, dost_brief, think

# The fixture's brain rows are dated from the real clock, so these tests are too.
T0 = time.time()
H = datetime.fromtimestamp(T0, timezone.utc).hour
TODAY = datetime.fromtimestamp(T0, timezone.utc).date().isoformat()
ENV = {"OFFICE_DOST_TZ": "UTC", "OFFICE_DOST_QUIET": "off"}
QUIET_NOW = {"OFFICE_DOST_TZ": "UTC", "OFFICE_DOST_QUIET": f"{H}-{(H + 2) % 24}"}


def at(hours=0.0):
    return T0 + hours * 3600


def test_quiet_hours():
    q = dost_brief.quiet_hours({"OFFICE_DOST_QUIET": "22-9"})
    assert q == (22, 9)
    assert [dost_brief.is_quiet(h, q) for h in (21, 22, 3, 8, 9)] == [False, True, True, True, False]
    assert dost_brief.is_quiet(13, (12, 14)) and not dost_brief.is_quiet(14, (12, 14))
    assert dost_brief.quiet_hours({"OFFICE_DOST_QUIET": "off"}) is None
    for bad in ("22", "25-3", "9-9"):
        with pytest.raises(dost.DostError):
            dost_brief.quiet_hours({"OFFICE_DOST_QUIET": bad})
    with pytest.raises(dost.DostError):
        dost_brief.owner_tz({"OFFICE_DOST_TZ": "Mars/Base"})


def test_brief_leads_with_count_and_deadline(office):
    a = dost.create(office, "Dentist")
    dost.ask(office, a["id"], "Which day for the dentist?", ["Tue", "Thu"])
    dost.create(office, "Sign school form", whose="owner", due_on=TODAY)
    b = dost.create(office, "Refund")
    dost.block(office, b["id"], "site is down")
    c = dost.create(office, "Lease")
    dost.wait_on(office, c["id"], "Priya", "signed lease")
    out = dost_brief.brief(office, now=at(), env=ENV)
    lines = out["text"].splitlines()
    # 2 Dost asks + the fixture's pending Duet request; the due one sorts first
    assert lines[0] == "3 things need you today, and one is due today."
    assert lines[1] == ""
    assert lines[2] == "1. Sign school form: yours to do, due today"
    assert "Dentist: Which day for the dentist?" in out["text"]
    assert "Duet request #1: Paper order on market X (from trader)" in out["text"]
    assert "Stopped: Refund (site is down)." in out["text"]
    assert "Waiting on others: Lease on Priya." in out["text"]
    assert "Office: 1 run failed in the last day (Model down)" in out["text"]
    assert out["written_by"] == "code" and out["queued"] is False


def test_quiet_day(tmp_path):
    from office_os import config
    s = config.load({"HOME": str(tmp_path)})          # no brain at all
    text = dost_brief.brief(s, now=at(), env=ENV)["text"]
    assert text.startswith("Nothing needs you today.\n")
    assert "couldn't be read" in text


def test_brief_queues_once_a_day(office):
    dost.create(office, "x")
    assert dost_brief.brief(office, now=at(), queue=True, env=ENV)["queued"] is True
    assert dost_brief.brief(office, now=at(), queue=True, env=ENV)["queued"] is False
    assert dost_brief.brief(office, now=at(24), queue=True, env=ENV)["queued"] is True
    assert [m["kind"] for m in dost.outbox(office)] == ["brief", "brief"]


def test_phrasing_is_kept_only_when_every_fact_survives(office):
    t = dost.create(office, "Dentist")
    dost.ask(office, t["id"], "Tuesday 9:30 or Thursday 16:00?", ["Tue", "Thu"])

    def good(settings, text, **kw):
        assert kw["level"] == "fast"
        return {"text": text.replace("need you today", "are waiting on you today"), "model": "nemo"}

    def drops_a_fact(settings, text, **kw):
        return {"text": text.replace("9:30", "half nine"), "model": "nemo"}

    def broken(settings, text, **kw):
        raise think.ThinkError("no NIM key")

    out = dost_brief.brief(office, now=at(), phrase_it=True, env=ENV, think_fn=good)
    assert out["written_by"] == "nemo" and "are waiting on you" in out["text"]
    out = dost_brief.brief(office, now=at(), phrase_it=True, env=ENV, think_fn=drops_a_fact)
    assert out["written_by"] == "code" and "9:30" in out["text"]
    assert dost_brief.brief(office, now=at(), phrase_it=True, env=ENV, think_fn=broken)["written_by"] == "code"
    long = lambda s, t, **kw: {"text": t * 3, "model": "nemo"}  # noqa: E731
    assert dost_brief.brief(office, now=at(), phrase_it=True, env=ENV, think_fn=long)["written_by"] == "code"


def test_checkin_only_speaks_of_news(office):
    t = dost.create(office, "Dentist")
    dost.ask(office, t["id"], "Which day?", ["Tue", "Thu"])
    first = dost_brief.checkin(office, now=at(), env=ENV)
    # the Dost question, plus the fixture's Duet request and failed brain run
    assert first["queued"] and first["text"].startswith("3 new things since the last check-in.")
    assert "Dentist: Which day?" in first["text"]
    again = dost_brief.checkin(office, now=at(0.5), env=ENV)
    assert again["new"] == [] and not again["queued"]
    dost.note(office, t["id"], "a note doesn't change the question")
    assert dost_brief.checkin(office, now=at(0.6), env=ENV)["new"] == []
    u = dost.create(office, "Refund")
    dost.block(office, u["id"], "site is down")
    news = dost_brief.checkin(office, now=at(0.7), env=ENV)
    assert news["new"] == ["Stopped: Refund (site is down)"]
    assert [m["kind"] for m in dost.outbox(office)].count("check_in") == 2


def test_checkin_holds_news_through_quiet_hours(office):
    t = dost.create(office, "Late question")
    dost.ask(office, t["id"], "Ok to go?")
    night = dost_brief.checkin(office, now=at(), env=QUIET_NOW)
    assert night["quiet"] and not night["queued"] and "Late question: Ok to go?" in night["new"]
    morning = dost_brief.checkin(office, now=at(3), env=QUIET_NOW)
    assert morning["queued"] and "Late question: Ok to go?" in morning["new"]


def test_tick_sends_the_brief_once_then_check_ins(office):
    t = dost.create(office, "Dentist")
    dost.ask(office, t["id"], "Which day?")
    hour = (H + 3) % 24
    early = dost_brief.tick(office, now=at(), env=QUIET_NOW, brief_hour=0)   # quiet now
    assert early["brief"] is None and early["checkin"]["quiet"]
    first = dost_brief.tick(office, now=at(3), env=QUIET_NOW, brief_hour=hour)
    assert first["brief"]["queued"] and first["checkin"] is None
    later = dost_brief.tick(office, now=at(4), env=QUIET_NOW, brief_hour=hour)  # brief items count as seen
    assert later["brief"] is None and later["checkin"]["new"] == []
    kinds = [m["kind"] for m in dost.outbox(office)]
    assert kinds.count("brief") == 1 and "check_in" not in kinds


def test_plist():
    text = dost_brief.plist("/usr/bin/python3", 120, 8)
    assert "<integer>7200</integer>" in text and "<string>8</string>" in text and "dost" in text
    with pytest.raises(dost.DostError):
        dost_brief.plist("/usr/bin/python3", 5)


def test_surfaces(office, monkeypatch):
    monkeypatch.setenv("OFFICE_DOST_QUIET", "off")
    st, b = api.route(office, "GET", "/api/dost/brief", {}, None)
    assert st == 200 and b["text"].startswith("1 thing needs you today")
    from office_os import auth
    bot = auth.Principal("dost-bot", frozenset({auth.READ, auth.SUBMIT}), "http")
    st, c = api.route(office, "POST", "/api/dost/checkin", {}, {}, bot)
    assert st == 200 and c["queued"]
    out = io.StringIO()
    assert dost_api.cli(office, ["brief"], out) == 0 and "Duet request #1" in out.getvalue()
    out = io.StringIO()
    assert dost_api.cli(office, ["checkin"], out) == 0
    assert out.getvalue() == "Nothing new since the last check-in.\n"
    out = io.StringIO()
    assert dost_api.cli(office, ["checkin-plist", "--every", "60"], out) == 0 and "3600" in out.getvalue()


@pytest.fixture(autouse=True)
def _fresh_rate_limit(monkeypatch):
    # tools.call allows 30 acting calls a minute per caller name; these tests share names.
    from office_os import auth as _auth, tools as _tools
    monkeypatch.setattr(_tools, "_limiter", _auth.RateLimiter())


def test_tick_follows_the_brain_and_sends_the_weekly_review(office):
    import sqlite3
    t = dost.create(office, "Audit the screener", to_brain=True)
    conn = sqlite3.connect(office.brain_db)
    conn.execute("INSERT INTO tasks(task_id,title,body,category,status,created_at,updated_at,result)"
                 " VALUES('b-7','Audit the screener',?,'audit','DONE',1,2,'All filters pass')",
                 (f"x [dost {t['id']}]",))
    conn.commit()
    conn.close()
    sunday_evening = datetime(2026, 12, 27, 18, 30, tzinfo=timezone.utc).timestamp()
    env = {"OFFICE_DOST_TZ": "UTC", "OFFICE_DOST_QUIET": "off"}
    out = dost_brief.tick(office, now=sunday_evening, env=env, brief_hour=23)
    assert out["office"]["changed"][0]["status"] == "DONE"
    assert dost.get(office, t["id"])["proposed_done"]
    assert out["review"]["queued"] is True
    again = dost_brief.tick(office, now=sunday_evening + 600, env=env, brief_hour=23)
    assert again["review"] is None and again["office"]["changed"] == []
    monday = sunday_evening + 86400
    assert dost_brief.tick(office, now=monday, env=env, brief_hour=23)["review"] is None
    assert [m["kind"] for m in dost.outbox(office)].count("review") == 1


def test_review_time_setting():
    assert dost_brief.review_time({}) == (6, 18)
    assert dost_brief.review_time({"OFFICE_DOST_REVIEW": "Friday 17"}) == (4, 17)
    assert dost_brief.review_time({"OFFICE_DOST_REVIEW": "off"}) is None
    with pytest.raises(dost.DostError):
        dost_brief.review_time({"OFFICE_DOST_REVIEW": "someday 9"})
