"""Acceptance test, written before the script. It is skipped until webapp/buzz.js exists; the script must pass it as it is."""
import shutil
import subprocess
from pathlib import Path

import pytest

JS = Path(__file__).resolve().parents[1] / "office_os" / "webapp" / "buzz.js"
if not JS.exists():
    pytest.skip("office_os/webapp/buzz.js isn't written yet", allow_module_level=True)

RUN = r"""
const want = (c, m) => { if (!c) { console.error("FAIL " + m); process.exit(1); } };
const kept = {}, shown = [];
global.localStorage = {getItem: k => (k in kept ? kept[k] : null), setItem: (k, v) => { kept[k] = String(v); }};
global.document = {visibilityState: "hidden"};
global.window = {};
require(process.argv[2]);
const B = window.OfficeBuzz;
const a = {key: "yes:check:7", title: "Office needs your yes", body: "Reply to a customer", open: "#approvals"};
const b = {key: "failed:job:3", title: "A job failed", body: "Read a photo", open: "#work"};
(async () => {
  want(B.state() === "off" && await B.ask() === "off" && await B.show([a]) === 0, "a browser without notices");
  let answer = "default", asked = 0;
  window.Notification = {get permission() { return answer; }, requestPermission: async () => { asked++; answer = "granted"; return answer; }};
  window.navigator = {serviceWorker: {ready: Promise.resolve({showNotification: async (title, opt) => { shown.push([title, opt]); }})}};
  want(B.state() === "ask" && await B.show([a]) === 0 && asked === 0, "nothing before he allows it, and it never asks by itself");
  want(await B.ask() === "on" && asked === 1 && B.state() === "on", "he allows it");
  document.visibilityState = "visible";
  want(await B.show([a]) === 0, "nothing while he is looking at Office");
  document.visibilityState = "hidden";
  want(await B.show([a, b]) === 2 && shown.length === 2, "two notices");
  want(shown[0][0] === "Office needs your yes" && shown[0][1].body === "Reply to a customer" && shown[0][1].tag === "yes:check:7" && shown[0][1].data.open === "#approvals", "its words");
  want(await B.show([a, b]) === 0 && await B.show([b, Object.assign({}, a, {key: "yes:check:8"})]) === 1, "the same news goes out once");
  for (let n = 0; n < 300; n++) await B.show([Object.assign({}, a, {key: "k" + n})]);
  want(JSON.parse(kept["office-buzz"]).length === 200 && JSON.parse(kept["office-buzz"])[199] === "k299", "it remembers the last 200");
  kept["office-buzz"] = "{broken"; want(await B.show([a]) === 1, "a broken memory doesn't stop it");
  answer = "denied"; want(B.state() === "blocked" && await B.ask() === "blocked" && await B.show([b]) === 0 && asked === 1, "blocked stays blocked");
})().catch(e => { console.error("FAIL " + e.stack); process.exit(1); });
"""


def test_it_tells_once_and_only_when_allowed(tmp_path):
    text = JS.read_text(encoding="utf-8")
    assert '"use strict"' in text
    for bad in ("fetch(", "innerHTML", "eval(", "http://", "https://"):
        assert bad not in text, bad
    if not shutil.which("node"):
        pytest.skip("node isn't installed here")
    f = tmp_path / "run.js"
    f.write_text(RUN, encoding="utf-8")
    out = subprocess.run(["node", str(f), str(JS)], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr[-1500:]
