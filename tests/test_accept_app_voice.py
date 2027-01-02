"""Acceptance test, written before the script. It is skipped until webapp/voice.js exists; the script must pass it as it is."""
import shutil
import subprocess
from pathlib import Path

import pytest

JS = Path(__file__).resolve().parents[1] / "office_os" / "webapp" / "voice.js"
if not JS.exists():
    pytest.skip("office_os/webapp/voice.js isn't written yet", allow_module_level=True)

RUN = r"""
const made = [];
class Rec { constructor() { made.push(this); this.did = []; } start() { this.did.push("start"); } stop() { this.did.push("stop"); } }
const want = (c, m) => { if (!c) { console.error("FAIL " + m); process.exit(1); } };
global.window = {};
require(process.argv[2]);
const V = window.OfficeVoice, heard = [], ends = [];
const words = (...parts) => ({results: parts.map(([t, f]) => Object.assign([{transcript: t}], {isFinal: f}))});
want(V.able() === false && V.start(() => {}, () => {}) === false, "a browser that can't listen");
window.webkitSpeechRecognition = Rec;
want(V.able() === true && V.start((t, done) => heard.push([t, done]), why => ends.push(why)) === true, "it can listen");
const r = made[0];
want(r.lang === "en-IN" && r.interimResults === true && r.continuous === false && r.did.join() === "start", "set up");
r.onresult(words(["remind me", false])); r.onresult(words(["remind me at six ", true], ["tomorrow", false])); r.onresult(words(["remind me at six ", true], [" tomorrow", true]));
want(JSON.stringify(heard) === JSON.stringify([["remind me", false], ["remind me at six tomorrow", false], ["remind me at six tomorrow", true]]), "words " + JSON.stringify(heard));
r.onend(); r.onend();
want(ends.length === 1 && ends[0] === "", "it ends once, with no complaint");
V.start(() => {}, why => ends.push(why)); made[1].onerror({error: "not-allowed"}); made[1].onend();
V.start(() => {}, why => ends.push(why)); made[2].onerror({error: "no-speech"}); made[2].onend();
V.start(() => {}, why => ends.push(why)); made[3].onerror({error: "network"}); made[3].onend();
want(JSON.stringify(ends.slice(1)) === JSON.stringify(["Your browser isn't letting Office listen. Allow the microphone, then try again.",
  "I didn't hear anything.", "Listening stopped. Type it instead."]), "why it ended " + JSON.stringify(ends));
V.start(() => {}, () => {}); V.start(() => {}, () => {});
want(made[4].did.join() === "start,stop" && made[5].did.join() === "start", "a second start stops the first");
V.stop(); V.stop();
want(made[5].did.join() === "start,stop", "stop stops it once");
"""


def test_it_hears_words_and_never_sends_them(tmp_path):
    text = JS.read_text(encoding="utf-8")
    assert '"use strict"' in text
    for bad in ("fetch(", "innerHTML", "eval(", "localStorage", "http://", "https://", "XMLHttpRequest"):
        assert bad not in text, bad
    if not shutil.which("node"):
        pytest.skip("node isn't installed here")
    f = tmp_path / "run.js"
    f.write_text(RUN, encoding="utf-8")
    out = subprocess.run(["node", str(f), str(JS)], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr[-1500:]
