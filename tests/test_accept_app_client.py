"""Acceptance test, written before the module. It is skipped until the module exists; the module must pass it as it is."""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

JS = Path(__file__).resolve().parents[1] / "office_os" / "webapp" / "client.js"
if not JS.exists():
    pytest.skip("office_os/webapp/client.js isn't written yet", allow_module_level=True)
text = JS.read_text(encoding="utf-8")
code = re.sub(r"//[^\n]*|/\*.*?\*/", "", text, flags=re.S)


def test_it_is_safe():
    for bad in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function",
                "localStorage", "document.cookie", "http://", "https://"):
        assert bad not in code, bad
    assert '"use strict"' in text


def test_it_talks_only_to_its_own_office():
    assert 'fetch("api/' in code or "fetch(`api/" in code or 'fetch("api/" +' in code or "fetch(path" in code
    assert not re.search(r"""fetch\(\s*["'`]/""", code)      # relative, so /t/<id>/app/ works
    assert 'credentials: "same-origin"' in code and "If-None-Match" in code and "AbortController" in code


def test_it_exports_the_five_calls():
    for name in ("getWork", "getApprovals", "decide", "say", "poll"):
        assert re.search(rf"\b{name}\b", code)
    assert "window.Office" in code


RUN = r"""
const calls = [], waits = [];
global.window = {}; global.document = {visibilityState: "visible", addEventListener() {}};
global.setTimeout = (f, ms) => { waits.push(ms); return 0; }; global.clearTimeout = () => {};
let status = 200;
global.fetch = async (url, opt = {}) => { calls.push([opt.method || "GET", url, opt.body || "", opt.headers || {}]);
  return {status, ok: status < 300, headers: {get: () => '"tag1"'}, json: async () => ({error: "no", ok: 1})}; };
require(process.argv[2]);
const want = (c, m) => { if (!c) { console.error("FAIL " + m + " " + JSON.stringify(calls)); process.exit(1); } };
(async () => {
  const O = window.Office;
  await O.getWork(); want(calls[0][0] === "GET" && calls[0][1] === "api/app/work", "work");
  await O.getWork(); want(calls[1][3]["If-None-Match"] === '"tag1"', "tag");
  await O.decide("check:7", "allow", 3);
  want(calls[2][0] === "POST" && calls[2][1] === "api/app/decide", "decide");
  want(JSON.stringify(JSON.parse(calls[2][2])) === '{"ref":"check:7","choice":"allow","revision":3}', "decide body");
  await O.say("hello"); want(calls[3][1] === "api/app/say" && JSON.parse(calls[3][2]).text === "hello", "say");
  status = 401; let who = ""; try { await O.getApprovals(); } catch (e) { who = e.code; } want(who === "signed-out", "401");
  status = 500; let msg = ""; try { await O.getApprovals(); } catch (e) { msg = e.code; } want(msg === "failed", "500");
})();
"""


@pytest.mark.skipif(not shutil.which("node"), reason="node isn't installed here")
def test_it_runs(tmp_path):
    (tmp_path / "run.js").write_text(RUN)
    out = subprocess.run(["node", str(tmp_path / "run.js"), str(JS)], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr[-1500:]
