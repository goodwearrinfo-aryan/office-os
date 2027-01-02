"""The Code page's join: a copy of public files, one worker, and drafts on GitHub. No network, no real model."""
import io
import json
import tarfile
import urllib.error
from types import SimpleNamespace

import pytest

from office_os import app_desk as m
from office_os import app_workspace, auth, space_app, space_dost
from office_os.agency.brain import BrainError

SHA = "a" * 40
A = "x = 1\ny = 2\n"


def tarball(files):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        for name, text in files.items():
            info = tarfile.TarInfo("office-os-abc/" + name)
            info.size = len(text.encode())
            tar.addfile(info, io.BytesIO(text.encode()))
    return out.getvalue()


class Hub:
    """Stands in for GitHub's API and remembers each write."""

    def __init__(self):
        self.did, self.heads, self.runs, self.down = [], {}, [], False

    def __call__(self, method, path, body=None):
        if self.down:
            raise urllib.error.URLError("no network")
        if method != "GET":
            self.did.append((method, path, body))
        if path == "/git/ref/heads/claude/crew-builds":
            return {"object": {"sha": SHA}}
        if method == "GET" and path.startswith("/git/ref/heads/"):
            return {"object": {"sha": self.heads[path[len("/git/ref/heads/"):]]}}
        if method == "GET" and path.startswith("/commits/"):
            return {"check_runs": self.runs}
        if method == "GET":
            return {"tree": {"sha": "t0"}}
        if path == "/git/refs":
            self.heads[body["ref"][len("refs/heads/"):]] = body["sha"]
        if path == "/pulls":
            return {"number": 9, "html_url": "https://github.com/a/b/pull/9"}
        return {"sha": "b" * 40}

    def writes(self, path):
        return [b for _, p, b in self.did if p.startswith(path)]


class Model:
    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def chat(self, messages, **_):
        self.asked.append(messages)
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a


def block(old, new, said="Made x two."):
    return f"{said}\n<<<<<<< FIND\n{old}\n=======\n{new}\n>>>>>>> REPLACE"


@pytest.fixture
def made(tmp_path):
    state = tmp_path / "state"
    state.mkdir()
    settings, hub = SimpleNamespace(state=state), Hub()
    files = {"office_os/a.py": A, "tests/test_a.py": "def test_a():\n    pass\n", "deploy/app.py": "secret = 1\n", ".env": "K=1\n"}

    def room(*answers, token="tok"):
        return m.Room(settings, env={"OFFICE_BUILD_TOKEN": token, "NVIDIA_API_KEY": "nvapi-never-shown-to-anyone"}, call=hub,
                      get=lambda url: tarball(files), brain=Model(*answers), where=tmp_path / f"w{len(list(tmp_path.iterdir()))}")
    return room, hub, state


def test_the_copy_holds_public_files_only_and_survives_a_restart(made):
    room, hub, state = made
    r = room()
    v = r.view("office_os/a.py")
    assert v["files"] == ["office_os/a.py", "tests/test_a.py"] and v["open"]["text"] == A and v["pr"] is None
    assert v["branch"].startswith("app/edit-") and r.view("deploy/app.py")["open"] is None and r.view("../x")["open"] is None
    r.save("office_os/a.py", "x = 3\n")
    again = room().view("office_os/a.py")          # a new process, with only the saved state
    assert again["open"]["text"] == "x = 3\n" and again["branch"] == v["branch"] and hub.did == []
    assert "nvapi" not in (state / m.FILE).read_text() + json.dumps(again) and "tok" not in json.dumps(again)


def test_a_key_is_refused_and_ordinary_words_are_not(made):
    r = made[0]()
    r.save("office_os/a.py", "name = 'task-list-for-the-whole-office and hf_space'\n")
    for key in ("nvapi-" + "a1" * 20, "sk-" + "b2" * 12, "ghp_" + "c3" * 18, "-----BEGIN RSA PRIVATE KEY-----"):
        with pytest.raises(m.CodeError, match="wasn't saved"):
            r.save("office_os/a.py", f"k = '{key}'\n")
        with pytest.raises(ValueError):
            app_workspace.save(r.desk.root, "office_os/a.py", key)
    with pytest.raises(m.CodeError):
        r.save("deploy/app.py", "x")


def test_safety_files_can_be_read_and_never_changed(made):
    r = made[0]()
    names = sorted(m.SAFETY)
    for need in ("agency/autonomy_rules.json", "agency/autonomy.py", "agency/checks.py", "app_guard.py", "app_workspace.py", "auth.py"):
        assert "office_os/" + need in names
    path = "office_os/agency/autonomy.py"
    (r._open().root / "office_os" / "agency").mkdir()
    for root in (r.desk.root, r.desk.source):
        (root / "office_os" / "agency").mkdir(exist_ok=True)
        (root / path).write_text("FROZEN = True\n")
    v = r.view(path)
    assert v["locked"] and v["open"]["text"] == "FROZEN = True\n" and not r.view("office_os/a.py")["locked"]
    for act in (lambda: r.save(path, "FROZEN = False\n"), lambda: r.ask(path, "Turn Freeze off", wait=True)):
        with pytest.raises(m.CodeError, match="safety"):
            act()
    assert r.view(path)["open"]["text"] == "FROZEN = True\n" and r.brain.asked == []


def test_the_source_download_signs_in_and_falls_back(monkeypatch):
    used = []

    def http(method, url, token="", body=None, raw=False):
        used.append(token)
        if token == "old":
            raise urllib.error.HTTPError(url, 401, "no", {}, None)
        return b"ok"
    monkeypatch.setattr(m.builder, "http", http)
    assert m.GitHub("a/b", "main", "good").download("u") == b"ok" and m.GitHub("a/b", "main", "old").download("u") == b"ok"
    assert used == ["good", "old", ""]


def test_the_worker_changes_only_the_open_file(made):
    r = made[0](block("x = 1", "x = 2"))
    r.ask("office_os/a.py", "Make x two", wait=True)
    v = r.view("office_os/a.py")
    assert v["open"]["text"] == "x = 2\ny = 2\n" and not v["running"] and [c["path"] for c in v["changes"]] == ["office_os/a.py"]
    assert v["chat"] == [{"who": "you", "text": "Make x two"}, {"who": "worker", "text": "Made x two."}]
    r.back("office_os/a.py")
    assert r.view()["changes"] == []


def test_an_answer_that_does_not_fit_gets_one_more_try_then_changes_nothing(made):
    r = made[0](block("z = 9", "z = 1"), block("y = 2", "y = 5", "Made y five."))
    r.ask("office_os/a.py", "Make y five", wait=True)
    assert r.view("office_os/a.py")["open"]["text"] == "x = 1\ny = 5\n" and len(r.brain.asked) == 2
    r.brain.answers = ["I can't", "Still no", BrainError("busy"), BrainError("busy")]
    for words in ("Once", "Twice"):
        r.ask("office_os/a.py", words, wait=True)
        v = r.view("office_os/a.py")
        assert v["open"]["text"] == "x = 1\ny = 5\n" and not v["running"] and "Nothing was changed" in v["chat"][-1]["text"]


def test_stop_drops_the_answer(made):
    r = made[0](block("x = 1", "x = 2"))
    r.brain.chat = lambda messages, **_: (r.stop(), block("x = 1", "x = 2"))[1]
    r.ask("office_os/a.py", "Make x two", wait=True)
    v = r.view("office_os/a.py")
    assert v["open"]["text"] == A and not v["running"] and v["chat"][-1]["text"].startswith("Stopped")


def test_tests_run_on_github_in_one_draft_and_never_on_main(made):
    room, hub, _ = made
    r = room()
    with pytest.raises(m.CodeError, match="Nothing has changed"):
        r.send()
    r.save("office_os/a.py", "x = 2\n")
    r.send()
    with pytest.raises(m.CodeError, match="already"):
        r.send()                                     # the same changes never make a second commit
    branch, pulls = r.view()["branch"], hub.writes("/pulls")
    assert hub.writes("/git/refs") == [{"ref": f"refs/heads/{branch}", "sha": "b" * 40}]
    assert [(p["draft"], p["head"], p["base"]) for p in pulls] == [(True, branch, "claude/crew-builds")]
    assert r.view()["tests"]["state"] == "running" and r.view()["pr"]["number"] == 9
    r.git._seen = (0, "", {})
    hub.runs = [{"name": "pytest (3.9)", "status": "completed", "conclusion": "failure"}, {"name": "sync", "status": "completed", "conclusion": "skipped"},
                {"name": "pytest (3.12)", "status": "completed", "conclusion": "success"}]
    assert r.view()["tests"] == {"state": "failed", "passed": 1, "failed": 1, "why": "pytest (3.9)"}
    r.save("office_os/a.py", "x = 3\n")
    assert r.view()["tests"]["state"] == "none"      # those checks were of the older version
    with pytest.raises(m.CodeError, match="aren't on GitHub"):
        r.fresh()
    r.send()
    assert len(hub.writes("/pulls")) == 1 and hub.did[-1][0] == "PATCH" and hub.did[-1][2]["force"] is False
    assert not any("merge" in p for _, p, _ in hub.did)
    with pytest.raises(m.CodeError):
        r.git.push("main", {"office_os/a.py": "x"}, "no")
    r.fresh()
    assert r.view()["pr"] is None and r.view()["changes"] == []


def test_no_token_or_no_network_keeps_the_changes(made):
    room, hub, _ = made
    r = room(token="")
    r.save("office_os/a.py", "x = 2\n")
    with pytest.raises(m.CodeError, match="no GitHub key"):
        r.send()
    r.git.token, hub.down = "tok", True
    with pytest.raises(m.CodeError, match="still here"):
        r.send()
    assert r.view("office_os/a.py")["open"]["text"] == "x = 2\n"


def test_only_the_owner_opens_or_presses_it(made, monkeypatch):
    r = made[0](block("x = 1", "x = 2"))
    monkeypatch.setattr(m, "room", lambda settings: r)
    monkeypatch.setattr(space_app, "frozen", lambda settings: True)
    viewer, head = auth.Principal("Guest", frozenset(), "x"), {"content-type": "application/json"}
    api = lambda method, name, who, body=None: space_app._api(None, method, name, json.dumps(body or {}).encode(), head, who)
    for call in (lambda: api("GET", "code", viewer), lambda: api("POST", "code", viewer, {"act": "test"})):
        with pytest.raises(space_app.Refused) as no:
            call()
        assert no.value.status == 403
    own = space_dost.OWNER
    assert json.loads(api("GET", "code/office_os/a.py", own)[2])["open"]["text"] == A
    with pytest.raises(space_app.Refused, match="frozen"):   # the worker rests; the owner's own hands don't
        api("POST", "code", own, {"act": "send", "ref": "office_os/a.py", "value": "Make x two"})
    api("POST", "code", own, {"act": "save", "ref": "office_os/a.py", "value": "x = 7\n" + "# " + "a" * 100_000})
    assert r.view("office_os/a.py")["open"]["text"].startswith("x = 7")
    with pytest.raises(space_app.Refused):
        api("POST", "code", own, {"act": "merge"})
