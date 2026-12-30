"""Dost on the Hugging Face Space: routes, who is talking, the brain and keeping its data."""
import json
from types import SimpleNamespace

import pytest

from office_os import dost, dost_chat, space_dost, think


class Info:
    def __init__(self, private):
        self.private, self.asked = private, 0

    def __call__(self, space):
        self.asked += 1
        if self.private is None:
            raise OSError("hub down")
        return SimpleNamespace(private=self.private)


def privacy(private, clock=lambda: 1000.0):
    return space_dost.Privacy(env={"SPACE_ID": "aryan/office", "HF_TOKEN": "x"}, info=Info(private), clock=clock)


def call(office, method, path, body=None, priv=None, auth=None, query=None):
    raw = json.dumps(body).encode() if body is not None else b""
    status, kind, data = space_dost.handle(office, method, path, query or {}, raw, auth, priv or privacy(True))
    return status, kind, data


def test_the_page_and_its_app_files_are_served(office):
    status, kind, data = call(office, "GET", "/dost")
    assert status == 200 and kind.startswith("text/html") and b"<title>Dost</title>" in data
    assert call(office, "GET", "/dost/app.webmanifest")[1] == "application/manifest+json"
    assert call(office, "GET", "/dost/icon-192.png")[1] == "image/png"
    assert call(office, "GET", "/dost/../etc/passwd")[0] == 404


def test_on_a_private_space_the_owner_talks_without_a_token(office):
    status, _, data = call(office, "POST", "/api/dost/say", {"text": "add a task book the plumber"})
    assert status == 200 and json.loads(data)["reply"] == "Added Book the plumber to your tasks."
    status, _, data = call(office, "GET", "/api/dost/board")
    assert json.loads(data)["counts"]["working"] == 1
    t = dost.board(office)["working"][0]
    dost.ask(office, t["id"], "Which day?", ["Tue", "Thu"])
    status, _, data = call(office, "POST", f"/api/dost/tasks/{t['id']}/answer", {"answer": "Thu", "owner_said": "Thu"})
    assert status == 200 and json.loads(data)["state"] == "working"


def test_a_public_space_or_an_unknown_one_needs_a_token(office):
    from office_os import auth
    for p in (privacy(False), privacy(None), space_dost.Privacy(env={})):
        assert call(office, "GET", "/api/dost/board", priv=p)[0] == 401          # even reading
        assert call(office, "POST", "/api/dost/say", {"text": "help"}, priv=p)[0] == 401
    owner = auth.add_token(office, "aryan", "read,submit,approve")
    status, _, data = call(office, "POST", "/api/dost/say", {"text": "help"}, priv=privacy(False),
                           auth="Bearer " + owner)
    assert status == 200 and "right away" in json.loads(data)["reply"]
    # a wrong token is refused, even on a private Space
    assert call(office, "GET", "/api/dost/board", auth="Bearer nope")[0] == 401
    assert call(office, "POST", "/api/dost/say", {"text": "x" * 20000})[0] == 413      # too big a body


def test_privacy_is_asked_again_after_a_few_minutes():
    now = [0.0]
    info = Info(True)
    p = space_dost.Privacy(env={"SPACE_ID": "a/b"}, info=info, clock=lambda: now[0])
    assert p.private() and p.private() and info.asked == 1
    info.private = False
    now[0] += space_dost.PRIVACY_TTL + 1
    assert not p.private() and info.asked == 2 and "public" in p.why


def test_dosts_calls_go_through_the_workers_brain(office, monkeypatch):
    seen = []

    class Brain:
        key = "k"
        models = {"fast": "nvidia/fast-one", "hard": "z-ai/hard-one"}

        def chat(self, messages, tier="fast", purpose="", max_tokens=600):
            seen.append((tier, purpose, messages[-1]["content"][-30:]))
            return "Thursday works."

    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    try:
        assert space_dost.use_brain(office, Brain())
        out = think.think(office, "When is the plumber?", level="deep", system="be brief", caller="test")
        assert out["text"] == "Thursday works." and out["model"] == "z-ai/hard-one"
        assert seen[-1][:2] == ("hard", "dost:deep")
        reply = dost_chat.say(office, "what do you think about the plumber?")
        assert reply["reply"] == "Thursday works." and seen[-1][0] == "fast"
        # the daily caps and the usage log still apply
        assert think.usage(office)["levels"]["deep"]["calls"] == 1
    finally:
        think.use_backend(None)


def test_a_brain_failure_is_a_think_error(office):
    class Broken:
        key = "k"
        models = {}

        def chat(self, *a, **k):
            raise RuntimeError("timed out")

    try:
        space_dost.use_brain(office, Broken())
        with pytest.raises(think.ThinkError, match="didn't answer"):
            think.think(office, "hello there", level="fast")
    finally:
        think.use_backend(None)
    assert not space_dost.use_brain(office, SimpleNamespace(key=""))


def test_dost_comes_back_after_a_restart(office, tmp_path):
    dost.create(office, "Renew the domain")
    assert space_dost.snapshot(office) and not space_dost.snapshot(office)     # unchanged: no new copy
    snap = office.state / space_dost.SNAPSHOT
    assert json.loads(snap.read_text())["kind"] == "dost.db" and snap.suffix == ".json"
    (office.state / "dost.db").unlink()                                       # the Space restarted
    assert space_dost.restore(office)
    assert [t["title"] for t in dost.board(office)["working"]] == ["Renew the domain"]
    assert not space_dost.restore(office)                                     # never over a live db
    snap.write_text(json.dumps({"data": "bm90IGEgZGI="}))
    (office.state / "dost.db").unlink()
    assert not space_dost.restore(office)                                     # only a real SQLite file


def test_the_space_app_starts_dost():
    app = (__import__("pathlib").Path(__file__).parent.parent / "deploy/hf-space/app.py").read_text()
    assert "space_dost.restore(S)" in app and "space_dost.start(demo.app, S" in app
    assert "prevent_thread_lock=True" in app and "demo.block_thread()" in app
    assert app.index("space_dost.restore(S)") < app.index("CREW = ")          # before anything opens dost.db


def test_routes_go_first_on_a_starlette_app(office):
    starlette = pytest.importorskip("starlette")
    from starlette.applications import Starlette
    from starlette.routing import Route
    from starlette.responses import PlainTextResponse
    from starlette.testclient import TestClient
    app = Starlette(routes=[Route("/{anything:path}", lambda r: PlainTextResponse("gradio"))])
    space_dost.add_routes(app, office, privacy(True))
    c = TestClient(app)
    assert b"<title>Dost</title>" in c.get("/dost").content
    assert c.post("/api/dost/say", json={"text": "help"}).json()["by"] == "code"
    assert c.get("/somewhere-else").text == "gradio"
    assert starlette


@pytest.fixture(autouse=True)
def _fresh_rate_limit(monkeypatch):
    from office_os import auth as _auth, tools as _tools
    monkeypatch.setattr(_tools, "_limiter", _auth.RateLimiter())


def test_on_the_space_dost_doesnt_report_the_macs_brain_or_browser(office, monkeypatch, tmp_path):
    from office_os import config, dost_brief, dost_doctor
    bare = config.load({"HOME": str(tmp_path)})                                # no office brain here
    monkeypatch.delenv("SPACE_ID", raising=False)
    assert "couldn't be read" in dost_brief.brief(bare)["text"]                 # on the Mac it still says so
    monkeypatch.setenv("SPACE_ID", "aryan/office")
    assert "couldn't be read" not in dost_brief.brief(bare)["text"]
    checks = {c["name"]: c for c in dost_doctor.run(office, env={"SPACE_ID": "a/b"})["checks"]}
    assert "launchctl" not in checks["timer"]["fix"] and "Mac mini" not in str(checks)
    if "Space" in checks["browser"]["detail"]:
        assert checks["browser"]["level"] == dost_doctor.OK


def test_the_space_app_turns_off_gradios_page_server():
    app = (__import__("pathlib").Path(__file__).parent.parent / "deploy/hf-space/app.py").read_text()
    assert "ssr_mode=False" in app
