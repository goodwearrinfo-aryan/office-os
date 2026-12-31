"""Basic Office approvals: Yes and No on the page. Fixed; skipped until view.js shows them."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.app_screen_kit import KIT
from tests.test_accept_basic_page import FAKE

DIR = Path(__file__).resolve().parents[1] / "office_os" / "basic"
VIEW, DRAW = (DIR / "view.js").read_text(encoding="utf-8"), (DIR / "draw.js").read_text(encoding="utf-8")
if "asks" not in VIEW.replace("win asks", "").replace('"asks"', "") or not shutil.which("node"):
    pytest.skip("no Yes and No on the page yet", allow_module_level=True)
B = {"title": "Your agents", "sample": False, "at": 9, "groups": [], "handovers": [], "log": [],
     "asks": [{"id": "a1", "agent": "Scout", "question": "Send <b>?", "at": 1}, {"id": "a2", "agent": "Rex", "question": "Go?", "at": 2}]}


def node(tmp_path, text):
    f = tmp_path / "run.js"
    f.write_text(text, encoding="utf-8")
    out = subprocess.run(["node", str(f)], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr[-1500:]


def test_the_view(tmp_path):
    node(tmp_path, KIT + VIEW + """
const S = window.OfficeView, b = %s, t = sound(S(b));
for (const i of ["a1", "a2"]) for (const a of ["yes", "no"]) check(act(t, a, i).length === 1 && act(t, a, i)[0][0] === "button", a + " for " + i);
check(text(act(t, "yes", "a1")[0]).trim() === "Yes" && text(act(t, "no", "a1")[0]).trim() === "No", "the words are Yes and No");
check(act(t, "yes", "a1")[0][1].label.includes("Scout"), "a label says whose question it is");
check(has(t, "asking").length === 2 && text(has(t, "asking")[0]).includes("Scout") && text(has(t, "asking")[0]).includes("Send <b>?"), "2 of class asking");
delete b.asks; check(!act(sound(S(b)), "yes").length, "no asks, no buttons");
""" % json.dumps(B))


def test_a_press_is_sent_once(tmp_path):
    node(tmp_path, FAKE + """
N.prototype.addEventListener = function (k, f) { (this.on = this.on || {})[k] = f; };
window.OfficeView = b => ["main", {}, ["button", {act: "yes", ref: "a1"}, "Yes"], ["button", {act: "no", ref: "a1"}, "No"], ["b", {}, "x"]];
const sent = []; reply = () => Promise.resolve({ok: true, json: () => ({})});
const f0 = global.fetch; global.fetch = (u, o) => { if (o && o.method === "POST") sent.push([u, o]); return f0(u); };
""" + DRAW + """
(async () => { await wait(); const [y, n, x] = root.kids[0].kids; check(!x.on, "only buttons take a press");
y.on.click(); y.on.click(); n.on.click(); await wait();
check(sent.length === 1, "one question, one press: " + sent.length);
const [u, o] = sent[0]; check(u === "api/answer" && JSON.stringify(JSON.parse(o.body)) === '{"id":"a1","yes":true}', "what is sent " + o.body);
check(o.headers["X-Office"] === "1" && o.headers["Content-Type"] === "application/json", "headers");
check(y.disabled === true && n.disabled === true, "both buttons rest after a press"); })();
""")
