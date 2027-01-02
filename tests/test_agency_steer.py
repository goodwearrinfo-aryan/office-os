"""What the owner tells the workers: freeze one, a note, a lesson, next, again, stop. No network, no model."""
import io
import json
import tarfile
from types import SimpleNamespace

import pytest

from office_os import space_app, space_dost
from office_os.agency import autonomy, builder, orchestra, steer

HEAD = {"content-type": "application/json", "sec-fetch-site": "same-origin", "user-agent": "Mozilla/5.0 (iPhone)"}


def call(office, method, path, body=None):
    privacy = space_dost.Privacy(env={"SPACE_ID": "x/y", "HF_TOKEN": "x"}, info=lambda s: SimpleNamespace(private=True))
    got = space_app.handle(office, method, "/app/api/app/" + path, json.dumps(body).encode() if body else b"", HEAD, privacy)
    return got[0], json.loads(got[2])


def press(office, act, ref, value=None):
    return call(office, "POST", "do", {"act": act, "ref": ref, "value": value})


def add(office, key="qr-code", title="A build"):
    return orchestra.add(office, "build", title, {"goal": "Write it", "write": ["office_os/x.py"], "branch": key}, f"build:{key}:v1")


def test_a_frozen_worker_or_team_takes_no_new_job(office):
    job = add(office)
    team = steer.company.team_of(job)
    steer.set_paused(office, "worker:Nemotron #1", True)
    assert orchestra.claim(office, "Nemotron #1") is None and steer.paused(office) == ["worker:Nemotron #1"]
    steer.set_paused(office, f"team:{team}", True)
    assert orchestra.claim(office, "GLM Flash #1") is None
    steer.set_paused(office, f"team:{team}", False)
    assert orchestra.claim(office, "GLM Flash #1")["id"] == job["id"]
    for bad in ("team:Nobody", "everyone"):
        with pytest.raises(steer.SteerError):
            steer.set_paused(office, bad, True)


def test_next_again_and_stop(office):
    one, two = add(office, "one"), add(office, "two")
    assert press(office, "first", two["id"])[0] == 200
    assert orchestra.claim(office, "w")["id"] == two["id"]
    assert press(office, "first", two["id"])[0] == 409 and press(office, "stop-job", one["id"])[0] == 409   # one waits, two runs
    assert press(office, "stop-job", two["id"])[0] == 200
    with pytest.raises(steer.Stopped):
        steer.check(office, two["id"])
    store = orchestra._jobs(office)
    store.update(two["id"], lambda j: dict(j, status="failed", error=steer.STOPPED, partial={"files": {"office_os/x.py": "x = 1"}, "tail": "AssertionError"}))
    assert autonomy.ideas(store.all(), [], []) == []           # Office doesn't restart what the owner stopped
    assert press(office, "again", two["id"])[0] == 200
    back = next(j for j in store.all() if j["id"] == two["id"])
    assert back["status"] == "queued" and not back["stop"] and back["partial"]["files"]
    steer.check(office, two["id"])
    assert press(office, "again", 999)[0] == 409


def test_a_worker_reads_the_owners_words_and_stops_when_asked(office, tmp_path):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        info = tarfile.TarInfo("office-os-abc/office_os/a.py")
        info.size = 6
        tar.addfile(info, io.BytesIO(b"x = 1\n"))
    add(office)
    job = orchestra.claim(office, "Nemotron #1")
    press(office, "tell", job["id"], "Use the word bill, not invoice")
    press(office, "lesson", job["id"], "Keep functions short")
    asked = []

    class Brain:
        models, key = {"hard": "glm"}, ""

        def chat(self, messages, **_):
            asked.append(messages[-1]["content"])
            press(office, "stop-job", job["id"])
            return "=== FILE: office_os/x.py ===\nx = 1\n=== END FILE ==="
    done = builder.run_build(office, Brain(), job, "Nemotron #1", env={"OFFICE_BUILD_PLAN": "0"}, get=lambda url: out.getvalue(),
                             run=lambda *a, **k: SimpleNamespace(returncode=1, stdout="FAILED tests/test_x.py::test_x", stderr=""))
    assert "Use the word bill, not invoice" in asked[0] and "Keep functions short" in asked[0]
    assert done["status"] == "failed" and done["error"] == steer.STOPPED and done["partial"]["files"]["office_os/x.py"] == "x = 1\n"
    assert len(asked) == 1                                       # no second question after Stop
    assert press(office, "tell", job["id"], "")[0] == 409 and press(office, "tell", job["id"], "nvapi-" + "a" * 30)[0] == 409


def test_a_team_and_a_worker_up_close(office):
    job = add(office, title="Crew: a build")
    team = steer.company.team_of(job)
    orchestra.claim(office, "Nemotron #1")
    orchestra.log(office, job, "running", "tests fail after try 1: 2 failed, 40 passed")
    status, got = call(office, "GET", f"team/{team}")
    assert status == 200 and got["worker"] is None and got["team"]["team"] == team and "goal" in got["team"]
    assert press(office, "goal", team, "12")[0] == 200 and press(office, "goal", team, "-1")[0] == 409
    got = call(office, "GET", f"team/{team}")[1]["team"]
    assert got["goal"]["target"] == 12 and got["goal"]["yours"]
    home = next(t["team"] for t in steer.company.org(["Nemotron #1"]) if "Nemotron #1" in t["workers"])
    assert press(office, "pause", "worker:Nemotron #1")[0] == 200
    got = call(office, "GET", f"team/{home}/Nemotron #1")[1]
    assert got["worker"]["busy"] and got["worker"]["tests"] == {"passed": 40, "failed": 2} and "Crew" not in got["worker"]["title"]
    assert next(w for w in got["team"]["workers"] if w["name"] == "Nemotron #1")["paused"]
    assert call(office, "GET", "team/Nobody")[0] == 404 and call(office, "GET", f"team/{home}/Nobody")[0] == 404
