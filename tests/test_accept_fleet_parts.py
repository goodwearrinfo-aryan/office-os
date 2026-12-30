"""Acceptance tests for the agent tree and the cloud terminals, written before them. Skipped until each module exists."""
import re

import pytest

NOW = 100_000.0
COMPANY = {"chief_of_staff": "Dost", "teams": [
    {"team": "Quality", "head": "GLM Flash #1", "workers": ["GLM Flash #1", "Nemotron #1"], "running": []},
    {"team": "Growth", "head": "Nemotron #2", "workers": ["Nemotron #2"], "running": []}]}
JOBS = [{"id": 4, "title": "Bank match", "status": "running", "worker": "Nemotron #1", "started_at": NOW - 90, "model": "nemotron-3.5"}]
LOG = [  # newest first, as orchestra.activity() gives it
    {"ts": NOW - 5, "job": 4, "worker": "Nemotron #1", "note": "Nemotron #1: 2 fresh tries side by side, the first to pass wins"},
    {"ts": NOW - 40, "job": 4, "worker": "Nemotron #1", "note": "tests fail after try 1: 2 failed, 40 passed"},
    {"ts": NOW - 50, "job": 9, "worker": "Trading check", "note": "read 4 repos"},
    {"ts": NOW - 9000, "job": 3, "worker": "Nemotron #2", "note": "done"}]


def nodes(**kw):
    m = pytest.importorskip("office_os.app_tree")
    a = dict(company=COMPANY, jobs=JOBS, log=LOG, needs=["GLM Flash #1"], reports=None, now=NOW, silent_after=3600)
    a.update(kw)
    return {n["id"]: n for n in m.nodes(**a)}


def test_the_tree_holds_every_real_agent_and_no_invented_one():
    t = nodes()
    assert [(k, t[k]["kind"], t[k]["parent"]) for k in t] == [
        ("owner", "owner", None), ("dost", "chief", "owner"), ("team:Quality", "team", "dost"),
        ("agent:GLM Flash #1", "lead", "team:Quality"), ("agent:Nemotron #1", "worker", "team:Quality"),
        ("try:4:1", "try", "agent:Nemotron #1"), ("try:4:2", "try", "agent:Nemotron #1"),
        ("team:Growth", "team", "dost"), ("agent:Nemotron #2", "lead", "team:Growth"),
        ("agent:Trading check", "helper", "dost"), ("mac", "mac", "owner")]
    w = t["agent:Nemotron #1"]
    assert (w["name"], w["state"], w["job"], w["title"], w["seconds"], w["last_seen"]) == (
        "Nemotron #1", "working", 4, "Bank match", 90, NOW - 5)
    assert w["doing"] == "Trying again" and w["lines"] == ["tests fail after try 1: 2 failed, 40 passed",
                                                          "2 fresh tries side by side, the first to pass wins"]
    assert t["agent:GLM Flash #1"]["state"] == "needs_you" and t["agent:Nemotron #2"]["state"] == "gone"
    assert t["agent:Trading check"]["state"] == "idle" and t["mac"]["state"] == "not_connected"
    assert set(w) == {"id", "name", "kind", "parent", "state", "doing", "job", "title", "seconds", "last_seen", "lines"}


def test_the_mac_branch_comes_only_from_its_reports():
    t = nodes(reports={"at": NOW - 60, "agents": [{"name": "example bot", "last_seen": NOW - 60, "doing": "watching", "path": "/Users/x"}]})
    assert t["mac"]["state"] == "idle" and t["agent:mac:example bot"]["parent"] == "mac" and "/Users" not in str(t)
    assert nodes(reports={"at": NOW - 9000, "agents": []})["mac"]["state"] == "gone"
    assert all(n["state"] != "working" for n in nodes(jobs=[]).values())      # nothing runs: nothing glows


def test_a_workers_terminal_is_short_and_holds_no_secret():
    m = pytest.importorskip("office_os.app_terminal_view")
    log = [{"ts": NOW - 1, "job": 4, "note": "key nvapi-" + "ab12" * 8 + " and HF_TOKEN=hf_" + "z" * 30}, *LOG]
    v = m.view(JOBS[0], log, seen=NOW - 10, boot=0)
    assert (v["id"], v["name"], v["title"], v["state"], v["missed"], v["cut"]) == (4, "Nemotron #1", "Bank match", "running", 2, False)
    assert [x["at"] for x in v["lines"]] == [NOW - 40, NOW - 5, NOW - 1] and v["lines"][2]["text"] == "key [hidden] and HF_TOKEN=[hidden]"
    many = m.view(JOBS[0], [{"ts": NOW - i, "job": 4, "note": "x" * 900} for i in range(999)], seen=0, boot=0, limit=50)
    assert len(many["lines"]) == 50 and many["cut"] and len(many["lines"][0]["text"]) <= 400 and many["lines"][-1]["at"] == NOW
    assert m.view(JOBS[0], LOG, seen=0, boot=NOW - 30)["state"] == "restarted"   # it began before the machine last started


class Fake:
    def __init__(self):
        self.did = []

    def start(self, **kw):
        self.did.append(("start", kw))

    def write(self, tid, text):
        self.did.append(("write", tid, text))

    def kill(self, tid):
        self.did.append(("kill", tid))


def test_only_the_owner_types_and_only_when_it_is_safe(tmp_path):
    m = pytest.importorskip("office_os.app_terminal")
    src = open(m.__file__, encoding="utf-8").read()
    assert not re.search(r"\bsubprocess\b|os\.system|os\.environ|getenv|import pty|\b(exec|eval)\(", src)
    assert m.why_unsafe({"same_user": False, "sees_office": False, "secrets": []}) == ""
    for bad in ({"same_user": True}, {"sees_office": True}, {"secrets": ["HF_TOKEN"]}, {}):
        assert m.why_unsafe(bad) == m.NOT_SAFE if bad != {"secrets": ["HF_TOKEN"]} else m.why_unsafe(bad)
    b = Fake()
    shut = m.Terminals(tmp_path / "a", b, why_not=lambda: m.NOT_SAFE)
    with pytest.raises(RuntimeError, match="can't keep"):
        shut.open(by="owner", now=NOW)
    t = m.Terminals(tmp_path / "b", b, why_not=lambda: "")
    for who in ("", "Nemotron #1", "Owner ", None):
        with pytest.raises(PermissionError):
            t.open(by=who, now=NOW)
    assert b.did == []
    one = t.open(by="owner", now=NOW)
    kw = b.did[0][1]
    assert set(kw["env"]) == {"PATH", "HOME", "LANG"} and str(kw["cwd"]).startswith(str(tmp_path / "b")) and kw["limits"] == m.LIMITS
    assert m.LIMITS == {"seconds": 900, "memory_mb": 512, "output_kb": 256, "at_once": 2}
    two = t.open(by="owner", now=NOW)
    assert one != two and t.folder(one) != t.folder(two)
    with pytest.raises(RuntimeError):
        t.open(by="owner", now=NOW)                                           # two at once is the limit
    t.type(one, "echo hf_" + "z" * 30, by="owner", now=NOW + 1)
    with pytest.raises(PermissionError):
        t.type(one, "ls", by="Nemotron #1", now=NOW + 1)
    assert "hf_zzz" not in t.log_text() and "echo [hidden]" in t.log_text()   # every command is kept, without the secret
    t.stop(two, by="owner", now=NOW + 2)
    assert ("kill", two) in b.did
    t.tick(now=NOW + 901)
    assert ("kill", one) in b.did and t.running() == []
