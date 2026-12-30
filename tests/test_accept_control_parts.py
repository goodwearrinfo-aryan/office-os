"""Acceptance tests for the parts behind Mission control and Code, written before them.
Each test is skipped until its module exists; the module must pass it as it is."""
import pytest

NOW = 10_000.0
COMPANY = {"day": "2026-12-30", "scored": False, "chief_of_staff": "Dost", "teams": [
    {"team": "Quality", "head": "GLM Flash #1", "goal": "share of builds that pass", "number": "pass rate (%)",
     "workers": ["GLM Flash #1", "Nemotron #1"], "waiting": 2,
     "running": [{"id": 4, "title": "Bank match", "worker": "Nemotron #1"}]}],
    "handovers": [{"at": NOW - 9, "job": 3, "title": "GST table", "from": "Engineering", "to": "Quality", "done_when": "x"}],
    "today": [{"team": "Quality", "number": "pass rate (%)", "target": 70.0, "note": "", "set_by": "owner"}]}


def test_control_gives_the_screen_only_what_it_shows():
    m = pytest.importorskip("office_os.app_control")
    v = m.view(COMPANY, {"Quality": 60}, gate=[{"id": 7, "title": "Open PR 9", "inputs": "nvapi-secret"}],
               paused=["worker:GLM Flash #1"], frozen=False)
    assert v == {"day": "2026-12-30", "scored": False, "frozen": False, "at_work": 1, "teams": [
        {"team": "Quality", "head": "GLM Flash #1", "does": "share of builds that pass", "waiting": 2, "paused": False,
         "goal": {"number": "pass rate (%)", "target": 70, "now": 60, "hit": None, "why": "", "yours": True},
         "workers": [{"name": "GLM Flash #1", "busy": False, "job": None, "title": "", "paused": True},
                     {"name": "Nemotron #1", "busy": True, "job": 4, "title": "Bank match", "paused": False}]}],
        "handovers": [{"job": 3, "title": "GST table", "from": "Engineering", "to": "Quality", "at": NOW - 9}],
        "gate": [{"id": 7, "title": "Open PR 9"}]}
    f = m.view(COMPANY, {}, gate=[], paused=[], frozen=True)
    assert f["frozen"] and f["at_work"] == 0 and f["teams"][0]["goal"]["now"] is None


def test_a_worker_up_close():
    m = pytest.importorskip("office_os.app_worker")
    job = {"id": 4, "title": "Bank match", "status": "running", "worker": "Nemotron #1", "started_at": NOW - 90,
           "inputs": {"key": "bank-match", "goal": "secret"}, "pr": {"number": 9, "url": "https://github.com/a/b/pull/9"}}
    log = [{"ts": NOW - 5, "job": 4, "note": "tests fail after try 1: 2 failed, 40 passed"},   # newest first
           {"ts": NOW - 8, "job": 5, "note": "someone else's"}, {"ts": NOW - 60, "job": 4, "note": "planned the names"}]
    d = m.detail("Nemotron #1", job, log, now=NOW)
    assert d["log"] == [{"seconds_ago": 60, "text": "planned the names"},
                        {"seconds_ago": 5, "text": "tests fail after try 1: 2 failed, 40 passed"}]
    assert (d["name"], d["busy"], d["job"], d["title"], d["seconds"]) == ("Nemotron #1", True, 4, "Bank match", 90)
    assert d["tests"] == {"passed": 40, "failed": 2} and d["pr"] == {"number": 9, "url": "https://github.com/a/b/pull/9"}
    assert "secret" not in str(d)
    free = m.detail("Nemotron #2", None, log, now=NOW)
    assert free == {"name": "Nemotron #2", "busy": False, "job": None, "title": "", "seconds": 0, "log": [],
                    "tests": None, "pr": None}


def test_pausing_one_team_or_one_worker(tmp_path):
    m = pytest.importorskip("office_os.app_pause")
    p = tmp_path / "agency" / "paused.json"
    assert m.paused(p) == [] and m.may_work(p, "Nemotron #1", "Quality")
    m.pause(p, "team:Quality", by="owner")
    assert not m.may_work(p, "Nemotron #1", "Quality") and m.may_work(p, "Nemotron #1", "Growth")
    m.resume(p, "team:Quality", by="owner")
    m.pause(p, "worker:Nemotron #1", by="owner")
    assert m.paused(p) == ["worker:Nemotron #1"] and not m.may_work(p, "Nemotron #1", "Growth")
    for bad in ("Quality", "team:", "office:all"):
        with pytest.raises(ValueError):
            m.pause(p, bad, by="owner")
    with pytest.raises(PermissionError):
        m.resume(p, "worker:Nemotron #1", by="Nemotron #1")   # only the owner; a worker can't unpause itself
    p.write_text("{broken")
    assert not m.may_work(p, "Nemotron #1", "Quality")         # an unreadable file means stop, not go


def test_notes_to_a_worker_and_lessons(tmp_path):
    m = pytest.importorskip("office_os.app_notes")
    p = tmp_path / "notes.json"
    n = m.tell(p, 4, "Use the bank's own column names", by="owner", now=NOW)
    assert m.unread(p, 4) == [n] and n["text"] == "Use the bank's own column names" and not m.unread(p, 5)
    m.mark_read(p, 4, now=NOW + 5)
    assert m.unread(p, 4) == [] and m.notes(p, 4)[0]["read_at"] == NOW + 5
    m.lesson(p, 4, "Check the column names first", by="owner", now=NOW)
    assert [x["text"] for x in m.lessons(p)] == ["Check the column names first"]
    for bad in ("", "  ", "x" * 1001, "my key is nvapi-" + "ab12" * 8):
        with pytest.raises(ValueError):
            m.tell(p, 4, bad, by="owner", now=NOW)
    with pytest.raises(PermissionError):
        m.lesson(p, 4, "Trust me", by="Nemotron #1", now=NOW)


def test_changes_line_by_line():
    m = pytest.importorskip("office_os.app_changes")
    c = m.changes({"a.py": "one\ntwo\n", "gone.py": "x\n", "same.py": "s\n"}, {"a.py": "one\n2\n", "new.py": "<b>\n", "same.py": "s\n"})
    assert [(f["path"], f["what"], f["added"], f["removed"]) for f in c] == [
        ("a.py", "changed", 1, 1), ("gone.py", "removed", 0, 1), ("new.py", "added", 1, 0)]
    assert c[0]["lines"] == [{"kind": "same", "old": 1, "new": 1, "text": "one"},
                             {"kind": "del", "old": 2, "new": None, "text": "two"},
                             {"kind": "add", "old": None, "new": 2, "text": "2"}]
    long = m.changes({"b.py": "\n".join(map(str, range(100)))}, {"b.py": "\n".join(map(str, range(99))) + "\nend"})
    assert [x["kind"] for x in long[0]["lines"]] == ["gap", "same", "same", "same", "del", "add"]


def test_the_workspace_holds_no_keys_and_runs_nothing_here(tmp_path):
    m = pytest.importorskip("office_os.app_workspace")
    src = open(m.__file__, encoding="utf-8").read()
    assert not any(w in src for w in ("subprocess", "os.system", "environ", "exec(", "eval(", "urllib", "socket"))
    (tmp_path / "office_os").mkdir()
    (tmp_path / "office_os" / "a.py").write_text("x = 1\n")
    (tmp_path / ".env").write_text("K=1")
    (tmp_path / "office_os" / "out").symlink_to("/etc")
    assert m.files(tmp_path) == ["office_os/a.py"] and m.read(tmp_path, "office_os/a.py") == "x = 1\n"
    for bad in (".env", "../x", "/etc/passwd", "office_os/out/passwd", ".github/workflows/ci.yml", "a.pem", ".git/config"):
        assert m.why_not(tmp_path, bad)
        with pytest.raises(PermissionError):
            m.save(tmp_path, bad, "x")
    m.save(tmp_path, "tests/test_a.py", "ok = 1\n")
    assert m.files(tmp_path) == ["office_os/a.py", "tests/test_a.py"]
    with pytest.raises(ValueError):
        m.save(tmp_path, "office_os/a.py", "KEY = 'ghp_" + "a" * 36 + "'")
    assert m.test_request("app/edit-1") == {"branch": "app/edit-1", "where": "github", "secrets": False, "can_write": False}
    for bad in ("main", "claude/crew-builds", "app/../main", "app/x;rm"):
        with pytest.raises(ValueError):
            m.test_request(bad)
