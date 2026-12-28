"""Dost hands longer work to Office's free crew and follows it on the task."""
import json

import pytest

from office_os import dost, dost_brief, dost_crew
from office_os.dost import DostError


class FakeCrew:
    """Stands in for office_os.agency.crew_tools: a queue of jobs with statuses."""

    def __init__(self):
        self.jobs, self.calls = {}, []

    def queue(self, settings, kind, title, goal, write):
        self.calls.append((kind, title, goal, list(write)))
        key = (kind, title, goal)
        if any(j["key"] == key for j in self.jobs.values()):
            return {"queued": False, "note": "the same job is already queued, running or done"}
        jid = len(self.jobs) + 1
        self.jobs[jid] = {"id": jid, "key": key, "kind": kind, "status": "queued", "output": "", "error": "",
                          "draft_pr": None}
        return {"queued": True, "id": jid, "kind": kind}

    def get(self, settings, job_id):
        return self.jobs.get(job_id)


GOAL = "Add a CSV export of open invoices with a test for the header row"


def test_a_build_job_waits_then_comes_back_for_him_to_look_over(office):
    crew = FakeCrew()
    t = dost.create(office, "Export open invoices")
    link = dost_crew.hand(office, t["id"], "build", GOAL, ["office_os/export.py", "tests/test_export.py"], crew=crew)
    assert crew.calls == [("build", "Export open invoices", GOAL, ["office_os/export.py", "tests/test_export.py"])]
    task = dost.get(office, t["id"])
    assert task["state"] == "waiting" and task["waiting_on"] == "Office's crew" and f"#{link['job_id']}" in task["waiting_for"]
    # nothing changed at the crew: nothing to say
    assert dost_crew.follow(office, crew=crew) == {"checked": 1, "done": 0, "failed": 0}
    crew.jobs[1]["status"] = "running"
    dost_crew.follow(office, crew=crew)
    assert dost_crew.links(office)[0]["status"] == "running"
    crew.jobs[1].update(status="done", draft_pr=88)
    assert dost_crew.follow(office, crew=crew)["done"] == 1
    task = dost.get(office, t["id"])
    assert task["state"] == "ready" and task["needs"] == "review" and "draft PR #88" in task["question"]
    lines = [u["text"] for u in task["updates"]]
    assert any("Handed to Office's crew as job #1" in x for x in lines)
    assert any("Crew job #1 finished: draft PR #88" in x for x in lines)
    assert any(m["kind"] == "needs_you" for m in dost.outbox(office))
    assert dost_crew.follow(office, crew=crew) == {"checked": 0, "done": 0, "failed": 0}  # nothing open now


def test_a_failed_plan_stops_the_task_with_the_reason(office):
    crew = FakeCrew()
    t = dost.create(office, "Plan the GST reminders")
    dost_crew.hand(office, t["id"], "plan", "A plan for GSTR-1 reminders three days before the due date", crew=crew)
    assert crew.calls[0][0] == "upgrade"                     # the crew's name for a short plan
    crew.jobs[1].update(status="failed", error="the hard model timed out")
    assert dost_crew.follow(office, crew=crew)["failed"] == 1
    task = dost.get(office, t["id"])
    assert task["state"] == "stopped" and "timed out" in task["blocked_reason"]


def test_what_a_handoff_refuses(office):
    crew = FakeCrew()
    t = dost.create(office, "Export open invoices")
    with pytest.raises(DostError):
        dost_crew.hand(office, t["id"], "build", GOAL, [], crew=crew)            # a build names its files
    with pytest.raises(DostError):
        dost_crew.hand(office, t["id"], "build", "too short", ["tests/x.py"], crew=crew)
    with pytest.raises(DostError):
        dost_crew.hand(office, t["id"], "deploy", GOAL, ["tests/x.py"], crew=crew)
    dost_crew.hand(office, t["id"], "build", GOAL, ["tests/test_export.py"], crew=crew)
    with pytest.raises(DostError, match="already has the same job"):
        dost_crew.hand(office, t["id"], "build", GOAL, ["tests/test_export.py"], crew=crew)
    done = dost.create(office, "Old work")
    dost.close(office, done["id"], "done with it")
    with pytest.raises(DostError, match="done"):
        dost_crew.hand(office, done["id"], "plan", GOAL, crew=crew)


def test_without_the_crew_installed_it_says_so_and_changes_nothing(office):
    t = dost.create(office, "Export open invoices")
    try:
        import office_os.agency.crew_tools  # noqa: F401
        pytest.skip("the crew is installed in this tree")
    except ImportError:
        pass
    with pytest.raises(DostError, match="crew isn't installed"):
        dost_crew.hand(office, t["id"], "plan", GOAL)
    assert dost.get(office, t["id"])["state"] == "working" and dost_crew.links(office) == []
    # the timer has nothing to follow and doesn't fail
    assert dost_brief._follow_crew(office, 0)["checked"] == 0


def test_the_tools_and_routes(office):
    from office_os import api
    from tests.test_api import call  # noqa: F401
    t = dost.create(office, "Export open invoices")
    status, body = api.route(office, "GET", "/api/dost/crew", {}, None)
    assert status == 200 and body == []
    status, body = api.route(office, "POST", f"/api/dost/tasks/{t['id']}/crew",
                             {}, {"kind": "plan", "goal": GOAL}, principal=None)
    assert status == 401
    names = {x.name for x in __import__("office_os.tools", fromlist=["TOOLS"]).TOOLS}
    assert {"dost_crew_hand", "dost_crew_jobs", "dost_crew_follow"} <= names


@pytest.fixture(autouse=True)
def _fresh_rate_limit(monkeypatch):
    from office_os import auth as _auth, tools as _tools
    monkeypatch.setattr(_tools, "_limiter", _auth.RateLimiter())
