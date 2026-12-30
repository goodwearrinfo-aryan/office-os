import io
import json
import sqlite3
from datetime import datetime, timezone

import pytest

from office_os import api, auth, dost, dost_api, dost_brief
from office_os import dost_routines as dr

ENV = {"OFFICE_DOST_TZ": "UTC", "OFFICE_DOST_QUIET": "off"}
KOLKATA = {"OFFICE_DOST_TZ": "Asia/Kolkata", "OFFICE_DOST_QUIET": "off"}


def ts(y, mo, d, h=0, mi=0):
    return datetime(2026, mo, d, h, mi, tzinfo=timezone.utc).timestamp() if y == 2026 else \
        datetime(y, mo, d, h, mi, tzinfo=timezone.utc).timestamp()


FRI = ts(2026, 12, 25, 10, 0)       # Friday 25 Dec 2026, 10:00 UTC


def test_schedules():
    assert dr.next_run("every 2h", FRI) == FRI + 7200
    assert dr.next_run("daily 09:00", FRI) == ts(2026, 12, 26, 9)
    assert dr.next_run("daily 11:00", FRI) == ts(2026, 12, 25, 11)
    assert dr.next_run("weekdays 09:00", FRI) == ts(2026, 12, 28, 9)          # skips the weekend
    assert dr.next_run("weekly mon 08:30", FRI) == ts(2026, 12, 28, 8, 30)
    assert dr.next_run("weekly friday 10:00", FRI) == ts(2027, 1, 1, 10)      # strictly after
    assert dr.next_run("monthly 1 09:00", FRI) == ts(2027, 1, 1, 9)
    for bad in ("every 5m", "every two hours", "daily 9am", "monthly 31 09:00", "weekly someday 09:00",
                "hourly", ""):
        with pytest.raises(dost.DostError):
            dr.parse_schedule(bad)


def test_schedules_follow_the_owners_time_zone():
    from office_os.dost_brief import owner_tz
    tz = owner_tz(KOLKATA)
    # 09:00 in Kolkata is 03:30 UTC
    assert dr.next_run("daily 09:00", FRI, tz) == ts(2026, 12, 26, 3, 30)


def test_when():
    assert dr.parse_when("in 30m", FRI) == FRI + 1800
    assert dr.parse_when("2h", FRI) == FRI + 7200
    assert dr.parse_when("09:00", FRI) == ts(2026, 12, 26, 9)
    assert dr.parse_when("2026-12-31 18:00", FRI) == ts(2026, 12, 31, 18)
    for bad in ("tomorrow", "2026-02-30 09:00", "25:00"):
        with pytest.raises(dost.DostError):
            dr.parse_when(bad, FRI)


def test_reminder_goes_once_at_its_time(office):
    t = dost.create(office, "Permit", now=FRI)
    r = dr.remind(office, "Renew the parking permit", "2h", task_id=t["id"], now=FRI, env=ENV)
    assert r["when"] == "Fri 25 Dec 12:00"
    assert dr.run_due(office, now=FRI + 3600, env=ENV)["reminders"] == []
    assert dr.run_due(office, now=FRI + 7200, env=ENV)["reminders"] == [r["id"]]
    assert dr.run_due(office, now=FRI + 7300, env=ENV)["reminders"] == []
    msgs = dost.outbox(office)
    assert [(m["kind"], m["text"], m["task_id"]) for m in msgs] == [
        ("reminder", "Reminder: Renew the parking permit", t["id"])]
    with pytest.raises(dost.DostError):
        dr.remind(office, "past", "2026-01-01 09:00", now=FRI, env=ENV)
    with pytest.raises(dost.DostError):
        dr.remind(office, "x", "1h", task_id="dt-none", now=FRI, env=ENV)
    with pytest.raises(dost.DostError):
        dr.remind(office, "too far", "400d", now=FRI, env=ENV)


def test_called_off_reminder_never_goes(office):
    r = dr.remind(office, "Call the bank", "1h", now=FRI, env=ENV)
    dr.end_reminder(office, r["id"], now=FRI)
    assert dr.run_due(office, now=FRI + 7200, env=ENV)["reminders"] == []
    assert dr.routines(office, env=ENV)["reminders"] == []
    with pytest.raises(dost.DostError):
        dr.end_reminder(office, r["id"])


def test_scheduled_task_adds_a_dost_task_each_run(office):
    r = dr.add_routine(office, "Weekly repo health", "weekly mon 09:00", "Check CI on every repo",
                       to_brain=True, category="audit", ends_on="2027-01-08", now=FRI, env=ENV)
    assert r["next_run"] == ts(2026, 12, 28, 9) and r["state"] == "active"
    assert dr.run_due(office, now=ts(2026, 12, 27, 9), env=ENV)["ran"] == []
    out = dr.run_due(office, now=ts(2026, 12, 28, 9, 1), env=ENV)
    assert len(out["ran"]) == 1 and out["ran"][0]["result"].startswith("added dt-")
    board = dost.board(office)
    assert [t["title"] for t in board["working"]] == ["Weekly repo health"]
    assert len(list(office.brain_inbox.glob("*.md"))) == 1
    # a missed week runs once, not twice
    later = dr.run_due(office, now=ts(2027, 1, 6, 12), env=ENV)
    assert len(later["ran"]) == 1
    # past its end date it ends instead of running
    ended = dr.run_due(office, now=ts(2027, 1, 11, 9, 1), env=ENV)
    assert ended["ended"] == [r["id"]] and ended["ran"] == []
    listed = dr.routines(office, include_ended=True, env=ENV)["scheduled"][0]
    assert listed["state"] == "ended" and listed["runs"] == 2 and listed["next"] is None


def test_pause_resume_end(office):
    r = dr.add_routine(office, "Hourly", "every 1h", "look", now=FRI, env=ENV)
    p = dr.set_routine_state(office, r["id"], "pause", now=FRI, env=ENV)
    assert p["state"] == "paused"
    assert dr.run_due(office, now=FRI + 7200, env=ENV)["ran"] == []
    a = dr.set_routine_state(office, r["id"], "resume", now=FRI + 7200, env=ENV)
    assert a["state"] == "active" and a["next_run"] == FRI + 3 * 3600
    dr.set_routine_state(office, r["id"], "end", now=FRI + 7200, env=ENV)
    with pytest.raises(dost.DostError):
        dr.set_routine_state(office, r["id"], "resume", env=ENV)
    assert dr.routines(office, env=ENV)["scheduled"] == []
    assert len(dr.routines(office, include_ended=True, env=ENV)["scheduled"]) == 1


def test_watch_on_a_dost_task_tells_once_then_ends(office):
    t = dost.create(office, "Lease", now=FRI)
    w = dr.add_watch(office, "Lease signed", "dost_task", t["id"], "done", "every 30m", now=FRI, env=ENV)
    assert dr.run_due(office, now=FRI + 1800, env=ENV)["watches_met"] == []
    dost.propose_done(office, t["id"], "signed copy in the folder", now=FRI + 1900)
    dost.close(office, t["id"], "yes, done", now=FRI + 2000)
    met = dr.run_due(office, now=FRI + 3600, env=ENV)["watches_met"]
    assert met == [{"id": w["id"], "what": "Lease is now done"}]
    assert dr.run_due(office, now=FRI + 9000, env=ENV)["watches_met"] == []
    assert [m["text"] for m in dost.outbox(office) if m["kind"] == "watch"] == ["Lease signed: Lease is now done"]
    with pytest.raises(dost.DostError):
        dr.add_watch(office, "x", "dost_task", "dt-none", "done", env=ENV)
    with pytest.raises(dost.DostError):
        dr.add_watch(office, "x", "dost_task", t["id"], "sold", env=ENV)


def test_watch_on_the_brain_reads_only(office):
    w = dr.add_watch(office, "Screener audit", "brain_task", "screener audit", "done", now=FRI, env=ENV)
    assert w["watch_until"] == "DONE"
    assert dr.run_due(office, now=FRI + 1800, env=ENV)["watches_met"] == []
    conn = sqlite3.connect(office.brain_db)
    conn.execute("INSERT INTO tasks(task_id,title,body,category,status,created_at,updated_at)"
                 " VALUES('b-9','Screener audit','x','audit','DONE',1,2)")
    conn.commit()
    conn.close()
    before = office.brain_db.read_bytes()
    met = dr.run_due(office, now=FRI + 3600, env=ENV)["watches_met"]
    assert met and "b-9" in met[0]["what"]
    assert office.brain_db.read_bytes() == before


def test_watch_on_a_mini_answer(office):
    w = dr.add_watch(office, "Summary back", "mini_result", "mini-abc123", now=FRI, env=ENV)
    assert dr.run_due(office, now=FRI + 1800, env=ENV)["watches_met"] == []
    office.mini_outbox.mkdir(parents=True, exist_ok=True)
    (office.mini_outbox / "mini-abc123.json").write_text(json.dumps({"status": "done", "answer": "ok"}))
    assert dr.run_due(office, now=FRI + 3600, env=ENV)["watches_met"][0]["id"] == w["id"]


def test_active_cap(office, monkeypatch):
    monkeypatch.setattr(dr, "MAX_ACTIVE", 2)
    dr.add_routine(office, "a", "every 1h", "x", now=FRI, env=ENV)
    dr.add_routine(office, "b", "every 1h", "x", now=FRI, env=ENV)
    with pytest.raises(dost.DostError):
        dr.add_routine(office, "c", "every 1h", "x", now=FRI, env=ENV)


def test_tick_runs_what_is_due_first(office):
    dr.remind(office, "Stand up and stretch", "30m", now=FRI, env=ENV)
    out = dost_brief.tick(office, now=FRI + 3600, env=ENV, brief_hour=23)
    assert out["due"]["reminders"] == [1]


def test_surfaces(office, monkeypatch):
    monkeypatch.setenv("OFFICE_DOST_TZ", "UTC")
    bot = auth.Principal("dost-bot", frozenset({auth.READ, auth.SUBMIT}), "http")
    st, r = api.route(office, "POST", "/api/dost/routines", {},
                      {"name": "Daily brief prep", "schedule": "daily 08:00", "prompt": "Gather"}, bot)
    assert st == 200 and r["kind"] == "routine"
    st, w = api.route(office, "POST", "/api/dost/watches", {},
                      {"name": "Audit done", "kind": "brain_task", "target": "audit"}, bot)
    assert st == 200 and w["watch_until"] == "DONE"
    st, rem = api.route(office, "POST", "/api/dost/reminders", {}, {"text": "Call mom", "when": "2h"}, bot)
    assert st == 200
    assert api.route(office, "POST", f"/api/dost/routines/{r['id']}/pause", {}, {}, bot)[1]["state"] == "paused"
    assert api.route(office, "POST", f"/api/dost/reminders/{rem['id']}/end", {}, {}, bot)[0] == 200
    listing = api.route(office, "GET", "/api/dost/routines", {}, None)[1]
    assert len(listing["scheduled"]) == 1 and len(listing["watches"]) == 1 and listing["reminders"] == []
    assert api.route(office, "POST", "/api/dost/run-due", {}, {}, bot)[0] == 200
    assert api.route(office, "POST", "/api/dost/routines", {},
                     {"name": "x", "schedule": "every 1m", "prompt": "y"}, bot)[0] == 400
    out = io.StringIO()
    assert dost_api.cli(office, ["remind", "Water the plants", "in 1h"], out) == 0
    assert out.getvalue().startswith("Reminder #2 set for ")
    out = io.StringIO()
    assert dost_api.cli(office, ["routine-add", "Weekly review", "weekly sun 18:00", "Review the week"], out) == 0
    out = io.StringIO()
    assert dost_api.cli(office, ["routines"], out) == 0
    text = out.getvalue()
    assert "Weekly review" in text and "Water the plants" in text and "Audit done" in text
    out = io.StringIO()
    assert dost_api.cli(office, ["routine", "end", str(r["id"])], out) == 0 and "ended" in out.getvalue()
    assert dost_api.cli(office, ["routine-add", "x", "sometimes", "y"], io.StringIO()) == 2


@pytest.fixture(autouse=True)
def _fresh_rate_limit(monkeypatch):
    # tools.call allows 30 acting calls a minute per caller name; these tests share names.
    from office_os import auth as _auth, tools as _tools
    monkeypatch.setattr(_tools, "_limiter", _auth.RateLimiter())
