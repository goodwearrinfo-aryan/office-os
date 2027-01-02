"""Basic Office: the page itself and the script that draws it. Fixed; skipped until they're written."""
import re
import shutil
import subprocess
from html.parser import HTMLParser
from pathlib import Path

import pytest

DIR = Path(__file__).resolve().parents[1] / "office_os" / "basic"
if not (DIR / "page.html").exists() or not (DIR / "draw.js").exists():
    pytest.skip("the page isn't written yet", allow_module_level=True)
HTML, DRAW = (DIR / "page.html").read_text(encoding="utf-8"), (DIR / "draw.js").read_text(encoding="utf-8")
FAKE = r"""
class N { constructor(t) { this.tag = t; this.kids = []; this.attrs = {}; }
  setAttribute(k, v) { this.attrs[k] = String(v); } append(...k) { this.kids.push(...k); } appendChild(k) { this.kids.push(k); return k; }
  replaceChildren(...k) { this.kids = k; } get textContent() { return this.kids.map(k => k.textContent).join(""); } }
const root = new N("div"); let ticks = [], asked = [], reply = () => Promise.resolve({ok: true, json: () => ({n: asked.length})});
global.document = {createElement: t => new N(t), createElementNS: (ns, t) => Object.assign(new N(t), {ns}), createTextNode: s => ({textContent: String(s)}), getElementById: () => root, title: "", hidden: false};
global.window = {OfficeView: b => ["main", {class: "x", label: "Office"}, "n is ", b.n, null, [["b", {}, "<i>"]], ["svg", {viewBox: "0 0 1 1"}, ["rect", {class: "win lit"}]]]};
global.setTimeout = (f, ms) => { ticks.push([f, ms]); return ticks.length; }; global.setInterval = () => { throw Error("use setTimeout"); };
global.fetch = u => { asked.push(u); return reply(); };
const wait = async () => { for (let i = 0; i < 9; i++) await null; }, fail = m => { console.error("FAIL " + m); process.exit(1); }, check = (c, m) => c || fail(m);
"""
LIVE = r"""(async () => { await wait();
check(asked[0] === "api/state", "asks api/state"); check(root.kids.length === 1 && root.kids[0].tag === "main", "draws the tree");
check(root.textContent === "n is 1<i>", "text stays text: " + root.textContent);
check(root.kids[0].attrs["class"] === "x" && root.kids[0].attrs["aria-label"] === "Office", "class and aria-label");
const svg = root.kids[0].kids.at(-1); check(svg.ns === "http://www.w3.org/2000/svg" && svg.kids[0].ns === svg.ns, "svg parts need createElementNS");
check(ticks.length === 1 && ticks[0][1] === 1000, "asks again after a second");
reply = () => Promise.reject(Error("gone")); ticks[0][0](); await wait();
check(root.textContent.includes("n is 1"), "keeps the last picture when Office stops"); check(document.title.includes("not running"), "the title says so");
check(ticks.length === 2, "and keeps trying"); })();"""
FRAMES = r"""(async () => { await wait(); check(root.textContent === "n is 7<i>", "first frame"); check(!asked.length, "a saved page asks nobody");
ticks[0][0](); await wait(); check(root.textContent === "n is 8<i>", "second"); ticks[1][0](); await wait(); check(root.textContent === "n is 7<i>", "starts again"); })();"""


class Tags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.seen = []

    def handle_starttag(self, tag, attrs):
        self.seen.append((tag, dict(attrs)))


def test_the_page():
    p = Tags()
    p.feed(HTML)
    assert [a.get("src") for t, a in p.seen if t == "script"] == ["view.js", "draw.js"]
    assert any(a.get("id") == "office" for _, a in p.seen) and any(a.get("name") == "viewport" for _, a in p.seen)
    assert dict(p.seen)["html"].get("lang") == "en" and "<title>Office</title>" in HTML and "<noscript>" in HTML
    assert not re.search(r"https?://|@import|url\(|<form|<iframe|\son\w+=", HTML)
    for need in (".agent", ".working", ".waiting", ".failed", ".idle", ".group", ".from", ".to", ".win", ".lit", "prefers-reduced-motion",
                 "prefers-color-scheme", "@keyframes", "max-width"):
        assert need in HTML, need


@pytest.mark.parametrize("before,script", [("", LIVE), ("window.OFFICE_FRAMES = [{n: 7}, {n: 8}];", FRAMES)])
def test_drawing(tmp_path, before, script):
    assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(|https?://(?!www\.w3\.org/2000/svg)", DRAW)
    if not shutil.which("node"):
        pytest.skip("node isn't installed here")
    f = tmp_path / "run.js"
    f.write_text(FAKE + before + DRAW + script, encoding="utf-8")
    out = subprocess.run(["node", str(f)], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr[-1500:]
