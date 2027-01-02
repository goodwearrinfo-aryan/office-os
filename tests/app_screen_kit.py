"""How the Office app's screens are written and tested.

A screen file holds one function: window.OfficeScreens.<name> = (data, ui) => tree. It draws nothing itself.
A tree is [tag, props, ...children]; a child is a string, a number, a tree, null (skipped) or a list of children:
  ["button", {class: "btn go", act: "allow", ref: "check:7"}, "Allow"]
Text is always a plain string child, never HTML. Props: class id type href value max rows maxlength placeholder for
name role disabled selected label (aria-label) pressed checked current (true or false) act (what a press does) ref
(what it does it to), and for svg viewBox d fill cx cy r x y width height. Never style, on... or html.
"""
import shutil
import subprocess
from pathlib import Path

import pytest

WEB = Path(__file__).resolve().parents[1] / "office_os" / "webapp"
KIT = r"""
global.window = {};
const OK = "class id type href value max rows maxlength placeholder for name role disabled selected label pressed checked current act ref viewBox d fill cx cy r x y width height".split(" ");
const fail = m => { console.error("FAIL " + m); process.exit(1); };
const check = (c, m) => { if (!c) fail(m); };
const isTree = t => Array.isArray(t) && typeof t[0] === "string" && t[1] && typeof t[1] === "object" && !Array.isArray(t[1]);
const spread = c => c == null || c === false ? [] : isTree(c) ? [c] : Array.isArray(c) ? c.flatMap(spread) : [c];
const all = t => [t, ...spread(t.slice(2)).filter(isTree).flatMap(all)];
const text = t => isTree(t) ? spread(t.slice(2)).map(text).join(" ") : String(t);
const find = (t, f) => all(t).filter(f);
const act = (t, a, r) => find(t, n => n[1].act === a && (r === undefined || String(n[1].ref) === String(r)));
const has = (t, c) => find(t, n => (" " + (n[1].class || "") + " ").includes(" " + c + " "));
function sound(t) {
  check(isTree(t), "a screen returns [tag, props, ...children]");
  const ids = {};
  const lost = c => { if (!Array.isArray(c)) return; check(isTree(c) || !/^(a|b|button|div|h[123]|i|li|p|small|span|svg|ul)$/.test(c[0]), "a " + c[0] + " without its {} props"); (isTree(c) ? c.slice(2) : c).forEach(lost); };
  lost(t);
  for (const n of all(t)) {
    check(/^[a-z][a-z0-9]*$/.test(n[0]) && !["script", "style", "iframe", "object", "embed"].includes(n[0]), "tag " + n[0]);
    for (const k of Object.keys(n[1])) check(OK.includes(k), "prop " + k + " on " + n[0]);
    if (n[1].id) { check(!ids[n[1].id], "id used twice: " + n[1].id); ids[n[1].id] = 1; }
    if (n[1].href) check(/^(#[a-z]+|https:\/\/github\.com\/)/.test(n[1].href), "href " + n[1].href);
    if (n[0] === "button") check(text(n).trim() || n[1].label, "a button needs words or a label");
    if (["input", "textarea", "select"].includes(n[0]))
      check(n[1].label || find(t, x => x[0] === "label" && x[1].for === n[1].id && n[1].id).length, n[0] + " needs a label");
  }
  check(!/undefined|NaN|\[object|null/.test(text(t)), "broken words: " + text(t).slice(0, 200));
  return t;
}
"""


def needs(name):
    """Skip a screen's tests until its file exists."""
    return pytest.mark.skipif(not (WEB / f"screen_{name}.js").exists(), reason=f"screen_{name}.js isn't written yet")


def run(name, script, tmp_path):
    """Load the screen in node and run `script` against it; S is the screen function."""
    src = (WEB / f"screen_{name}.js").read_text(encoding="utf-8")
    for bad in ("innerHTML", "document.", "fetch(", "eval(", "localStorage", "http://", "require(", "import "):
        assert bad not in src, f"a screen only returns a tree; found {bad}"
    if not shutil.which("node"):
        pytest.skip("node isn't installed here")
    f = tmp_path / "run.js"
    f.write_text(KIT + src + f"\nconst S = window.OfficeScreens.{name};\n" + script, encoding="utf-8")
    out = subprocess.run(["node", str(f)], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr[-1500:]
