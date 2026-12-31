"""Basic Office: the live page as a tree (see tests/app_screen_kit.py). Fixed; skipped until it's written."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.app_screen_kit import KIT

VIEW = Path(__file__).resolve().parents[1] / "office_os" / "basic" / "view.js"
if not VIEW.exists():
    pytest.skip("view.js isn't written yet", allow_module_level=True)


def A(i, state="idle", **kw):
    return dict({"id": i, "name": i.title(), "state": state, "task": "", "since": 0, "lines": [], "question": ""}, **kw)


B = {"title": "Sample office", "sample": True, "at": 95, "log": [{"at": 90, "text": "Ada handed Prices to Ben"}],
     "handovers": [{"from": "ada", "to": "ben", "task": "Prices"}],
     "groups": [{"name": "Research", "agents": [A("ada", "working", task="Compare <b>", since=5, lines=["one", "two <i>"]), A("cy")]},
                {"name": "Checks", "agents": [A("ben", "waiting", task="Check", question="Publish it?"), A("di", "failed", task="Load")]}]}
EMPTY = {"title": "Your agents", "sample": False, "at": 0, "groups": [], "handovers": [], "log": []}
SCRIPT = """
const t = sound(S(%s)), w = text(t).replace(/\\s+/g, " ");
check(has(t, "group").length === 2, "2 of class group"); check(has(t, "agent").length === 4, "4 of class agent");
for (const [c, k] of [["working", 1], ["waiting", 1], ["failed", 1], ["idle", 1]]) check(has(t, c).length === k, "class " + c);
for (const x of ["Sample office", "Sample data", "Research", "2 agents, 1 working", "Checks", "2 agents, 0 working", "Compare <b>",
  "two <i>", "Working", "1 min", "Needs you", "Publish it?", "Failed", "Free", "Prices", "Ada handed Prices to Ben"]) check(w.includes(x), "should say: " + x);
check(has(t, "from").length === 1 && text(has(t, "from")[0]).includes("Ada"), "class from marks who hands over");
check(has(t, "to").length === 1 && text(has(t, "to")[0]).includes("Ben"), "class to marks who gets it");
const win = has(t, "win"); check(win.length === 4 && win.every(n => n[0] === "rect") && find(t, n => n[0] === "svg").length === 1, "one svg building with a window per agent");
for (const [c, k] of [["lit", 1], ["asks", 1], ["stopped", 1], ["dark", 1]]) check(win.filter(n => n[1].class === "win " + c).length === k, "window class win " + c);
check(find(t, n => n[0] === "h1").length === 1 && find(t, n => n[0] === "h2").length === 2, "one h1, one h2 per group");
const e = sound(S(%s)), v = text(e);
check(v.includes("No agents yet") && v.includes("office.pyz watch"), "an empty page says how to start");
check(!v.includes("Sample data"), "your own page isn't called sample");
"""


def test_the_live_page(tmp_path):
    src = VIEW.read_text(encoding="utf-8")
    for bad in ("innerHTML", "document.", "fetch(", "eval(", "localStorage", "http", "require(", "import "):
        assert bad not in src, f"the view only returns a tree; found {bad}"
    if not shutil.which("node"):
        pytest.skip("node isn't installed here")
    f = tmp_path / "run.js"
    f.write_text(KIT + src + "\nconst S = window.OfficeView;\n" + SCRIPT % (json.dumps(B), json.dumps(EMPTY)), encoding="utf-8")
    out = subprocess.run(["node", str(f)], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr[-1500:]
