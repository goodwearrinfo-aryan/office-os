"""Acceptance test, written before the screen. It is skipped until webapp/screen_score.js exists; the screen must pass it as it is."""
import tests.app_screen_kit as kit

pytestmark = kit.needs("score")

DATA = r"""
const T = [{team: "Engineering", number: "builds finished", now: 14, target: 20, hit: null, why: ""},
  {team: "Quality", number: "pass rate (%)", now: 83, target: 70, hit: true, why: ""},
  {team: "Growth", number: "<b>drafts</b>", now: null, target: 2, hit: false, why: "No free worker took its jobs"}];
const rows = t => find(t, n => n[0] === "li");
"""


def test_each_team_has_its_line(tmp_path):
    kit.run("score", DATA + r"""
const t = sound(S({scored: false, teams: T}, {}));
check(t[0] === "div" && t[1].class === "score", "one div.score");
check(text(find(t, n => n[0] === "h2")[0]) === "Today so far", "the heading before the evening");
check(has(t, "list").length === 1 && rows(t).length === 3, "one list, one line per team, in order");
const [a, b, c] = rows(t);
check(text(find(a, n => n[0] === "b")[0]) === "Engineering", "the team in b");
check(text(has(a, "state")[0]) === "Still open" && !has(a, "bad").length, "no result yet");
check(text(find(a, n => n[0] === "small")[0]) === "builds finished: 14, goal 20", "its number and goal");
check(text(has(b, "state")[0]) === "Hit" && !has(b, "bad").length, "hit");
check(text(has(c, "state")[0]) === "Missed" && has(c, "bad").length === 1, "missed is state bad");
check(text(find(c, n => n[0] === "small")[0]) === "<b>drafts</b>: no number yet, goal 2", "no number yet, and words stay words");
check(text(find(c, n => n[0] === "p")[0]) === "No free worker took its jobs", "why it missed, in a p");
check(!find(a, n => n[0] === "p").length && !find(b, n => n[0] === "p").length, "no empty why");
""", tmp_path)


def test_the_evening_and_an_empty_day(tmp_path):
    kit.run("score", DATA + r"""
check(text(find(sound(S({scored: true, teams: T}, {})), n => n[0] === "h2")[0]) === "Today's score", "the evening heading");
const t = sound(S({scored: false, teams: [Object.assign({}, T[0], {target: null})]}, {}));
check(text(find(t, n => n[0] === "small")[0]) === "builds finished: 14, no goal set", "no goal");
for (const d of [{scored: false, teams: []}, {}]) {
  const e = sound(S(d, {}));
  check(text(e).includes("No goals for today yet.") && !rows(e).length, "an empty day");
}
""", tmp_path)
