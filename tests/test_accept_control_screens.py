"""Mission control, Team and Code screens: sample data, and what each must show and offer. Fixed; skipped until written."""
import json
import pytest
from tests.app_screen_kit import needs, run

G = {"number": "pass rate (%)", "target": 70, "now": 60, "hit": None, "why": "", "yours": True}
W = [{"name": "GLM Flash #1", "busy": False, "job": None, "title": "", "paused": True},
     {"name": "Nemotron #1", "busy": True, "job": 4, "title": "Match <b>", "paused": False}]
T = {"team": "Quality", "head": "GLM Flash #1", "does": "share of builds that pass", "waiting": 2, "paused": False, "goal": G, "workers": W}
CONTROL = {"day": "2026-12-30", "scored": False, "frozen": False, "at_work": 1, "teams": [T], "gate": [{"id": 7, "title": "Open PR 9"}],
           "handovers": [{"job": 3, "title": "GST table", "from": "Engineering", "to": "Quality", "at": 1}]}
WORKER = {"name": "Nemotron #1", "busy": True, "job": 4, "title": "Match <b>", "seconds": 90, "tests": {"passed": 40, "failed": 2},
          "log": [{"seconds_ago": 60, "text": "planned"}], "pr": {"number": 9, "url": "https://github.com/a/b/pull/9"}}
FREE = dict(WORKER, busy=False, job=None, title="", seconds=0, tests=None, log=[], pr=None)
CODE = {"worker": "Nemotron #1", "running": True, "branch": "app/edit-1", "pr": None, "files": ["office_os/a.py"],
        "open": {"path": "office_os/a.py", "text": "x = 1"}, "tests": {"state": "none", "passed": 0, "failed": 0, "why": ""},
        "chat": [{"who": "you", "text": "Fix it"}, {"who": "worker", "text": "Done"}],
        "changes": [{"path": "office_os/a.py", "what": "changed", "added": 1, "removed": 1, "lines": [
            {"kind": "gap", "old": None, "new": None, "text": ""}, {"kind": "del", "old": 2, "new": None, "text": "two"},
            {"kind": "add", "old": None, "new": 2, "text": "2"}]}]}
OK = dict(CODE, running=False, tests={"state": "passed", "passed": 5, "failed": 0, "why": ""}, pr={"number": 9, "url": "https://github.com/a/b/pull/9"})
BAD = dict(OK, tests={"state": "failed", "passed": 4, "failed": 1, "why": "test_a: 1 != 2"})
R = [  # screen, data, ui, acts it offers (act or act|ref), acts it must not offer, words
    ("control", CONTROL, {"view": "map"}, "view|list team|Quality gate freeze", "unfreeze", "1 of 2 at work;60 of 70;GST table;Dost"),
    ("control", CONTROL, {"view": "list"}, "view|map team|Quality worker|Nemotron #1", "", "Match <b>;Paused;Engineering to Quality"),
    ("control", dict(CONTROL, frozen=True), {"view": "map"}, "unfreeze", "freeze", "Everyone has stopped. Nothing was lost."),
    ("control", dict(CONTROL, scored=True, teams=[dict(T, goal=dict(G, hit=False, why="3 of 5 passed"))], gate=[], handovers=[]),
     {"view": "list"}, "", "gate", "Today's scorecard;Missed;3 of 5 passed"),
    ("team", {"team": T, "worker": None}, {}, "back worker|Nemotron #1 pause|team:Quality goal|Quality", "tell", "GLM Flash #1;2 waiting"),
    ("team", {"team": dict(T, paused=True), "worker": None}, {}, "resume|team:Quality", "pause|team:Quality", "Paused"),
    ("team", {"team": T, "worker": WORKER}, {}, "back tell|4 lesson|4 pause|worker:Nemotron #1", "goal", "planned;40 passed, 2 failed;1 min;Match <b>"),
    ("team", {"team": T, "worker": FREE}, {}, "back", "tell lesson", "free and takes the next job that fits"),
    ("code", CODE, {"tab": "chat"}, "tab|files tab|changes tab|tests send stop|Nemotron #1 lesson", "merge review", "Fix it;Done"),
    ("code", CODE, {"tab": "files"}, "file|office_os/a.py save|office_os/a.py", "send", "office_os/a.py"),
    ("code", CODE, {"tab": "changes"}, "", "merge review", "1 added, 1 removed;two"),
    ("code", CODE, {"tab": "tests"}, "test", "merge", "Not run yet"),
    ("code", BAD, {"tab": "tests"}, "test", "merge review", "4 passed, 1 failed;test_a: 1 != 2"),
    ("code", dict(OK, pr=None), {"tab": "changes"}, "review", "merge", ""),
    ("code", OK, {"tab": "changes"}, "merge", "merge-yes review stop", "Draft PR 9"),
    ("code", OK, {"tab": "changes", "confirm": True}, "merge-yes merge-no", "merge", "Merge into main?")]


@pytest.mark.parametrize("i", range(len(R)))
def test_screen(i, tmp_path):
    name, data, ui, yes, no, words = R[i]
    if needs(name).args[0]:
        pytest.skip("not written yet")
    split = lambda s: [] if not s else [a.strip() for a in __import__("re").split(r" (?=[a-z]+(?:-[a-z]+)?(?:[| ]|$))", s)]  # noqa: E731
    run(name, f"""const t = sound(S({json.dumps(data)}, {json.dumps(ui)})), w = text(t).replace(/\\u2019/g, "'").replace(/\\s+/g, " ");
const n = a => {{ const [k, r] = a.split("|"); return act(t, k, r).length; }};
for (const a of {json.dumps(split(yes))}) check(n(a), "should offer " + a);
for (const a of {json.dumps(split(no))}) check(!n(a), "should not offer " + a);
for (const x of {json.dumps([x for x in words.split(";") if x])}) check(w.includes(x), "should say: " + x);
""", tmp_path)
