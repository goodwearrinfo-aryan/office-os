"""Acceptance test, written before the file. It is skipped until webapp/fleet_phone.js exists."""
import shutil
import subprocess
from pathlib import Path

import pytest

F = Path(__file__).resolve().parents[1] / "office_os" / "webapp" / "fleet_phone.js"
pytestmark = pytest.mark.skipif(not F.exists() or not shutil.which("node"), reason="fleet_phone.js isn't written yet, or node isn't here")
JS = r"""
const check = (c, m) => { if (!c) { console.error("FAIL " + m); process.exit(1); } };
const T = [["Product", 1], ["Engineering", 4], ["Quality", 1], ["Operations", 1], ["Growth", 1], ["Training", 1], ["Helpers", 3]]
  .map(([id, n]) => ({id, workers: Array.from({length: n}, (_, i) => id + i)}));
const L = window.OfficeFleetPhone.layout, one = L(T), B = one.boxes, C = one.cards;
const hit = (a, b) => a[0] < b[0] + b[2] && b[0] < a[0] + a[2] && a[1] < b[1] + b[3] && b[1] < a[1] + a[3];
"""


def run(script, tmp_path):
    f = tmp_path / "run.js"
    f.write_text("global.window = {};\n" + F.read_text(encoding="utf-8") + JS + script, encoding="utf-8")
    got = subprocess.run(["node", str(f)], capture_output=True, text=True, timeout=20)
    assert got.returncode == 0, got.stderr[-600:]


def test_every_box_and_card_has_room(tmp_path):
    run(r"""
check(Object.keys(B).length === 7 && Object.keys(C).length === 12, "a box for each team, a card for each worker");
const boxes = Object.values(B), cards = Object.entries(C).map(([id, [x, y]]) => [x, y, 250, 184, id]);
for (const b of boxes) check(b.length === 4 && b[0] >= 0 && b[0] + b[2] <= 600 && b[1] >= 0 && b[1] + b[3] <= one.height, "inside 600 wide");
boxes.forEach((a, i) => boxes.slice(i + 1).forEach(b => check(!hit(a, [b[0], b[1] - 70, b[2], b[3] + 70]) && !hit(b, [a[0], a[1] - 70, a[2], a[3] + 70]), "70 free above each box for its name")));
cards.forEach((a, i) => cards.slice(i + 1).forEach(b => check(!hit(a, b), "cards don't overlap: " + a[4] + " " + b[4])));
for (const t of T) for (const w of t.workers) { const [x, y] = C[w], b = B[t.id]; check(x >= b[0] + 10 && x + 250 <= b[0] + b[2] - 10 && y >= b[1] + 10 && y + 184 <= b[1] + b[3] - 10, w + " sits in its team's box"); }
check(one.width === 600 && one.height === 2256, "600 wide, and as high as its rows");
""", tmp_path)


def test_small_teams_share_a_row_and_the_lead_is_on_top(tmp_path):
    run(r"""
check(B.Product[1] === B.Quality[1] && B.Product[0] < B.Quality[0], "the next team of one joins the row");
check(B.Operations[1] === B.Growth[1] && B.Product[1] < B.Engineering[1] && B.Engineering[1] < B.Operations[1], "in the given order");
check(B.Engineering[2] === 600 && B.Helpers[2] === 600 && B.Training[2] < 300, "a bigger team takes the whole row");
const [lead, a, b, c] = [0, 1, 2, 3].map(i => C["Engineering" + i]);
check(lead[0] === 175 && a[1] === b[1] && a[1] > lead[1] + 184 && a[0] < b[0] && c[1] > a[1] + 184 && c[0] === 175, "the lead in the middle, then two in a row, a last one in the middle");
const none = L([]); check(none.height === 0 && !Object.keys(none.boxes).length, "no teams");
check(JSON.stringify(L(T)) === JSON.stringify(one), "the same every time");
""", tmp_path)
