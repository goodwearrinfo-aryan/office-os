"""Mission control (its map and its bars) and the Terminals screen: sample data, acts, words and lights. Fixed; skipped until written."""
import json
import re
import pytest
from tests.app_screen_kit import needs, run


def N(i, kind, parent, state="idle", **kw):
    return dict({"id": i, "name": i.split(":")[-1], "kind": kind, "parent": parent, "state": state, "doing": "", "job": None,
                 "title": "", "seconds": 0, "last_seen": 0, "lines": []}, **kw)


NODES = [N("owner", "owner", None, name="You"), N("dost", "chief", "owner", name="Dost"), N("team:Quality", "team", "dost"),
         N("agent:GLM 1", "lead", "team:Quality", "needs_you", doing="Waiting for your yes"),
         N("agent:Nemo 1", "worker", "team:Quality", "working", doing="Running tests", job=4, title="Match <b>", seconds=90, lines=["$ pytest", "40 passed"]),
         N("try:4:1", "try", "agent:Nemo 1", "working", name="Try 1"), N("mac", "mac", "owner", "not_connected", name="On your Mac")]
D = {"nodes": NODES, "gate": [{"id": 7, "title": "Open PR 9"}], "frozen": False, "at": "8:08 PM",
     "handovers": [{"job": 3, "title": "GST table", "from": "Engineering", "to": "Quality", "at": 1}]}
QUIET = dict(D, nodes=[dict(n, state="gone" if n["kind"] == "worker" else "idle", doing="") for n in NODES if n["kind"] != "try"], gate=[], handovers=[])
U = {"view": "tree", "picked": None, "find": "", "only": "all"}
L = [{"at": 1, "text": "$ pytest <i>"}, {"at": 2, "text": "40 passed"}]
T1 = {"id": 4, "name": "Nemo 1", "title": "Match", "state": "running", "lines": L, "missed": 2, "cut": True, "mine": False}
T2 = dict(T1, id=5, state="restarted", missed=0, cut=False)
SHUT = {"terminals": [T1, T2], "why_not": "The free cloud machine can't keep a typed terminal apart from Office yet."}
R = [  # screen, data, ui, acts offered, acts never offered, words, how many elements carry each class
    ("map", D, U, "team|Quality agent|agent:Nemo 1 agent|try:4:1 agent|mac gate", "view freeze open",
     "2 workers, 1 working;Running tests;40 passed;On your Mac;Not connected;1 waiting", {"fc": 3, "on": 2, "need": 1, "lead": 1, "fbox": 1}),
    ("map", D, dict(U, picked="agent:Nemo 1"), "", "", "Match <b>", {"sel": 1}),
    ("map", D, dict(U, find="glm"), "agent|agent:GLM 1", "", "", {"dim": 2}),
    ("map", D, dict(U, only="need"), "", "", "", {"dim": 2}),
    ("map", QUIET, U, "agent|agent:Nemo 1", "gate", "", {"on": 0, "need": 0, "gone": 1}),
    ("map", dict(D, frozen=True), U, "", "", "", {"on": 0}),
    ("control", D, U, "view|orbit view|list fit zoom|in zoom|out freeze only|need find", "unfreeze open agent", "GST table;8:08 PM", {"fc": 0}),
    ("control", D, dict(U, picked="agent:Nemo 1"), "open|agent:Nemo 1 close", "", "Match <b>;1 min", {"fpanel": 1}),
    ("control", QUIET, U, "only|all", "", "Nothing is running right now.", {}),
    ("control", dict(D, frozen=True), U, "unfreeze", "freeze", "Everyone has stopped. Nothing was lost.", {}),
    ("control", D, dict(U, view="list"), "view|tree agent|agent:Nemo 1", "zoom fit", "Quality;Nemo 1;Match <b>;Not connected", {}),
    ("terminals", SHUT, {"open": None}, "open|4 open|5 stop|4 pause|4", "new type take stop|5", "$ pytest <i>;2 new lines;" + SHUT["why_not"]
     + ";The cloud machine restarted, so this one ended. Its log is kept.", {"term": 2, "cursor": 1}),
    ("terminals", SHUT, {"open": 4}, "close tell|4 stop|4 pause|4", "type take open|5", "Older lines are in the job's log;40 passed", {"term": 1}),
    ("terminals", dict(SHUT, why_not="", terminals=[T1, dict(T1, id=6, mine=True, name="Your terminal")]), {"open": None}, "new open|6", "", "Your terminal", {"cursor": 2}),
    ("terminals", dict(SHUT, why_not=""), {"open": 4}, "take|4 tell|4", "type", "", {}),
    ("terminals", dict(SHUT, why_not="", terminals=[dict(T1, id=6, mine=True)]), {"open": 6}, "type|6 key|tab key|ctrl key|esc key|up key|down key|paste stop|6 back|6", "tell take", "", {}),
    ("terminals", dict(SHUT, terminals=[]), {"open": None}, "", "stop open", "No terminal is running.", {"term": 0})]


@pytest.mark.parametrize("i", range(len(R)))
def test_screen(i, tmp_path):
    name, data, ui, yes, no, words, count = R[i]
    if needs(name).args[0]:
        pytest.skip("not written yet")
    acts = [re.split(r" (?=[a-z]+(?:[| ]|$))", s) if s else [] for s in (yes, no)]
    run(name, f"""const t = sound(S({json.dumps(data)}, {json.dumps(ui)})), w = text(t).replace(/\\u2019/g, "'").replace(/\\s+/g, " ");
const n = a => {{ const [k, r] = a.split("|"); return act(t, k, r).length; }};
for (const a of {json.dumps(acts[0])}) check(n(a), "should offer " + a);
for (const a of {json.dumps(acts[1])}) check(!n(a), "should not offer " + a);
for (const x of {json.dumps([x for x in words.split(";") if x])}) check(w.includes(x), "should say: " + x);
for (const [c, k] of Object.entries({json.dumps(count)})) check(has(t, c).length === k, `class ${{c}}: ${{has(t, c).length}}, not ${{k}}`);
""", tmp_path)
