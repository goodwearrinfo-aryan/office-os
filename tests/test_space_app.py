"""The Office app on the private Space: real records in, one yes at a time out."""
import json
import re
import time
from types import SimpleNamespace

import pytest

from office_os import auth, dost, dost_routines, space_app, space_dost
from office_os.agency import checks, crew, orchestra

HEAD = {"content-type": "application/json", "sec-fetch-site": "same-origin", "user-agent": "Mozilla/5.0 (iPhone)"}


def privacy(private=True):
    return space_dost.Privacy(env={"SPACE_ID": "x/y", "HF_TOKEN": "x"}, info=lambda s: SimpleNamespace(private=private))


def call(office, method, path, body=None, private=True, **headers):
    raw = json.dumps(body).encode() if body is not None else b""
    status, kind, data, extra = space_app.handle(office, method, "/app/" + path, raw, dict(HEAD, **headers), privacy(private))
    return status, (json.loads(data) if kind == "application/json" and data else data), extra


def draft(office):
    t = dost.create(office, "Invoice INV-104")
    return dost.add_draft(office, t["id"], "email", "sample@example.com", "A gentle reminder.", subject="Reminder")


def test_work_shows_real_jobs_and_no_inputs(office, monkeypatch):
    monkeypatch.setattr(crew, "_ROSTER", [])  # another test may have left its workers there
    orchestra.add(office, "changelog", "Write one line", {"goal": "secret goal"}, "r1")
    orchestra.claim(office, "Nemotron #1")
    status, data, extra = call(office, "GET", "api/app/work")
    assert status == 200 and data["at_work"] == 1 and data["workers"][0]["name"] == "Nemotron #1"
    assert "secret goal" not in json.dumps(data)
    assert call(office, "GET", "api/app/work", **{"if-none-match": extra["ETag"]})[0] == 304


def test_a_yes_covers_only_the_words_that_were_shown(office):
    d = draft(office)
    (card,) = call(office, "GET", "api/app/approvals")[1]["cards"]
    assert card["text"] == "A gentle reminder." and card["to"] == "sample@example.com"
    dost.edit_draft(office, d["id"], body="Pay now.")
    status, said, _ = call(office, "POST", "api/app/decide", {"ref": card["ref"], "choice": "allow", "revision": card["revision"]})
    assert status == 409 and said["error"] == "This changed after you opened it. Read it again."
    assert dost.drafts(office)[0]["status"] == "waiting"
    (card,) = call(office, "GET", "api/app/approvals")[1]["cards"]
    assert call(office, "POST", "api/app/decide", {"ref": card["ref"], "choice": "allow", "revision": card["revision"]})[0] == 200
    after = call(office, "GET", "api/app/approvals")[1]
    assert dost.drafts(office)[0]["status"] == "approved" and after["cards"] == []
    assert after["decided"][0]["choice"] == "allow" and after["decided"][0]["device"] == "phone"
    assert call(office, "POST", "api/app/decide", {"ref": card["ref"], "choice": "allow", "revision": 2})[0] == 409  # once


def test_new_words_need_their_own_yes(office):
    draft(office)
    (card,) = call(office, "GET", "api/app/approvals")[1]["cards"]
    status, said, _ = call(office, "POST", "api/app/do", {"act": "edit", "ref": card["ref"], "value": "Hello again."})
    assert status == 200 and said["revision"] == card["revision"] + 1
    assert call(office, "POST", "api/app/decide", {"ref": card["ref"], "choice": "allow", "revision": said["revision"]})[0] == 200
    assert dost.drafts(office)[0]["body"] == "Hello again."


def test_a_check_shows_what_it_would_do(office):
    c = checks.ask(office, "accounting", "books.post", {"entries": [{"to": "Rent", "amount": 500}]}, "Record 1 entry")
    (card,) = call(office, "GET", "api/app/approvals")[1]["cards"]
    assert "Rent" in card["text"] and "500" in card["text"]
    call(office, "POST", "api/app/decide", {"ref": card["ref"], "choice": "decline", "revision": card["revision"]})
    assert checks.get(office, c["id"])["status"] == "declined"


def test_a_question_takes_one_of_its_answers(office):
    t = dost.create(office, "Pick a courier")
    dost.ask(office, t["id"], "Which courier?", ["A", "B"])
    ref = "question:" + t["id"]
    assert call(office, "POST", "api/app/decide", {"ref": ref, "choice": "C", "revision": None})[0] == 409
    assert call(office, "POST", "api/app/decide", {"ref": ref, "choice": "B", "revision": None})[0] == 200
    assert dost.get(office, t["id"])["state"] == "working"


@pytest.mark.parametrize("private", [False, None])
def test_a_public_space_shows_nothing_without_a_token(office, private):
    for path in ("work", "approvals", "chat", "schedules"):
        assert call(office, "GET", "api/app/" + path, private=private)[0] == 401
    assert call(office, "POST", "api/app/say", {"text": "help"}, private=private)[0] == 401


def test_a_token_can_read_but_never_say_yes(office):
    d = draft(office)
    token = "Bearer " + auth.add_token(office, "helper", "read,submit,approve")
    status, data, _ = call(office, "GET", "api/app/approvals", private=False, authorization=token)
    assert status == 200 and data["can"] is False
    body = {"ref": f"draft:{d['id']}", "choice": "allow", "revision": 1}
    assert call(office, "POST", "api/app/decide", body, private=False, authorization=token)[0] == 403
    assert call(office, "POST", "api/app/decide", body, private=True, authorization=token)[0] == 403
    assert dost.drafts(office)[0]["status"] == "waiting"


def test_another_site_cannot_press_a_button(office):
    assert call(office, "POST", "api/app/do", {"act": "freeze"}, **{"sec-fetch-site": "cross-site"})[0] == 403
    assert call(office, "POST", "api/app/do", {"act": "freeze"}, **{"content-type": "text/plain"})[0] == 403
    assert not space_app.frozen(office)


def test_freeze_is_offices_own_switch(office):
    from office_os.agency import space
    assert call(office, "POST", "api/app/do", {"act": "freeze"})[0] == 200
    assert space.autonomy_status(office)["frozen"] is True and call(office, "GET", "api/app/work")[1]["frozen"] is True
    assert call(office, "POST", "api/app/do", {"act": "unfreeze"})[0] == 200
    assert space.autonomy_status(office)["frozen"] is False


def test_results_open(office):
    orchestra.add(office, "changelog", "Write one line", {}, "r1")
    j = orchestra.claim(office, "Nemotron #1")
    orchestra._jobs(office).update(j["id"], lambda x: dict(x, status="done", output="Adds a line", finished_at=1.0))
    (row,) = call(office, "GET", "api/app/results")[1]["rows"]
    assert call(office, "GET", "api/app/results/" + row["ref"])[1]["text"] == "Adds a line"
    assert call(office, "GET", "api/app/results/job:99")[0] == 404


def test_schedules_from_the_app_are_real(office):
    assert call(office, "POST", "api/app/do", {"act": "add-schedule", "ref": "List low stock", "value": "mon 10:15"})[0] == 200
    (r,) = call(office, "GET", "api/app/schedules")[1]["scheduled"]
    assert r["schedule"] == "mon 10:15" and dost_routines.routines(office)["scheduled"][0]["schedule"] == "weekly mon 10:15"
    call(office, "POST", "api/app/do", {"act": "pause", "ref": str(r["id"])})
    assert call(office, "GET", "api/app/schedules")[1]["scheduled"][0]["state"] == "paused"


def test_chat_and_unknown_buttons(office):
    assert call(office, "POST", "api/app/say", {"text": "add a task book the plumber"})[0] == 200
    said = call(office, "GET", "api/app/chat")[1]["messages"]
    assert [m["role"] for m in said] == ["owner", "dost"]
    for act in ("pay", "invite", "", "sign-out"):
        assert call(office, "POST", "api/app/do", {"act": act})[0] in (404, 409)
    assert call(office, "GET", "../api.py")[0] == 404 and call(office, "GET", "api/app/nope")[0] == 404


def test_the_page_loads_every_part(office):
    for name in ("app_shell", "app_install", "app_icon"):
        pytest.importorskip("office_os." + name)
    for name in space_app.STYLES + space_app.SCRIPTS:
        if not (space_app.WEB / name).is_file():
            pytest.skip(name + " isn't built yet")
    status, html, extra = call(office, "GET", "")
    html = html.decode()
    assert status == 200 and "script-src 'self'" in extra["Content-Security-Policy"]
    for part in re.findall(r'(?:href|src)="([^"#][^"]*)"', html):
        assert call(office, "GET", part)[0] == 200, part
    assert html.index("client.js") < html.index("dom.js") < html.index("screen_work.js") < html.index("main.js")


def test_terminals_show_what_workers_write_and_nothing_secret(office, monkeypatch):
    from office_os.agency import orchestra
    now = time.time()
    rows = [{"id": 4, "title": "Bank match", "status": "running", "worker": "Nemotron #1", "started_at": now - 60,
             "inputs": {"goal": "secret goal"}},
            {"id": 3, "title": "Old one", "status": "running", "worker": "Nemotron #2", "started_at": now - 5000},
            {"id": 2, "title": "Ended", "status": "done", "worker": "Nemotron #3", "started_at": now - 900, "finished_at": now - 600},
            {"id": 1, "title": "Yesterday", "status": "done", "worker": "Nemotron #3", "started_at": now - 90000,
             "finished_at": now - 88000}]
    log = [{"ts": now - 5, "job": 4, "worker": "Nemotron #1", "note": "key nvapi-" + "ab12" * 8}]
    monkeypatch.setattr(space_app, "BOOT", now - 1000)
    monkeypatch.setattr(space_app, "_jobs", lambda s: rows)
    monkeypatch.setattr(orchestra, "activity", lambda s, limit=50: log)
    got = space_app.terminals(office, now=now)
    assert [(t["id"], t["state"]) for t in got["terminals"]] == [(4, "running"), (3, "restarted"), (2, "finished")]
    assert "nvapi" not in str(got) and "secret goal" not in str(got) and "isn't open yet" in got["why_not"]


def test_a_press_is_saved_after_the_answer_and_a_look_is_not(office):
    pytest.importorskip("httpx")
    applications = pytest.importorskip("starlette.applications")
    from starlette.testclient import TestClient
    saved = []
    app = applications.Starlette()
    space_app.start(app, office, privacy(), after=saved.append)
    page = TestClient(app)
    assert page.get("/app/api/app/settings").status_code == 200 and saved == []
    assert page.post("/app/api/app/do", json={"act": "freeze"}).status_code == 200
    assert saved == ["app"]
    assert page.post("/app/api/app/do", json={"act": "nonsense"}).status_code == 404
    assert saved == ["app"]


def test_the_install_file_is_fetched_with_the_owners_sign_in(office):
    page = call(office, "GET", "")[1].decode()
    assert '<link rel="manifest" href="app.webmanifest" crossorigin="use-credentials">' in page


def test_mission_control_shows_every_worker_once_with_its_job(office):
    for title, who in (("Crew: tidy the board", "GLM Flash #1"), ("Write GST lines", "Nemotron #1")):
        orchestra.add(office, "build", title, {"goal": "secret goal"}, "b:" + who)
        orchestra.claim(office, who)
    log = [{"ts": time.time(), "worker": "GLM Flash #1", "note": "GLM Flash #1: NIM answered 429 )", "job": 1},
           {"ts": time.time(), "worker": "Night helper", "note": "looked round", "job": 0}]
    orchestra._log_path(office).write_text("\n".join(json.dumps(a) for a in log) + "\n")
    status, data, _ = call(office, "GET", "api/app/control")
    assert status == 200 and "secret goal" not in json.dumps(data) and data["frozen"] is False
    ids = [n["id"] for n in data["nodes"]]
    assert len(ids) == len(set(ids)) and {"owner", "dost", "mac", "team:Product", "team:Helpers"} <= set(ids)
    by = {n["id"]: n for n in data["nodes"]}
    assert by["agent:GLM Flash #1"]["state"] == "working" and by["agent:GLM Flash #1"]["title"] == "Tidy the board"
    assert "429" not in json.dumps(by["agent:GLM Flash #1"]["lines"]) and by["agent:Night helper"]["parent"] == "team:Helpers"
    assert by["team:Quality"]["doing"].startswith("Today, pass rate (%): ")
    assert call(office, "GET", "api/app/control", private=False)[0] == 401


def test_one_broken_tool_leaves_the_others(office, monkeypatch):
    from office_os.agency import space
    monkeypatch.setattr(space, "lead_rows", lambda s: 1 / 0)
    tools = {t["id"]: t for t in call(office, "GET", "api/app/tools")[1]["tools"]}
    assert len(tools) == 8 and tools["leads"]["line"].startswith("Office couldn't read") and not tools["whatsapp"]["line"]
    assert ["Customers", 0] in tools["whatsapp"]["rows"]
    assert all(len(r) == len(t["columns"]) for t in tools.values() for r in t["rows"])
