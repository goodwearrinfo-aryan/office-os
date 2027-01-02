"""Acceptance test, written before the screen. It is skipped until webapp/screen_today.js exists; the screen must pass it as it is."""
import tests.app_screen_kit as kit

pytestmark = kit.needs("today")

DATA = r"""
const row = (id, x) => Object.assign({id, area: "Office app", title: "Job <b>" + id + "</b>", worker: "Builder 1", say: "Writing it", minutes: 4, bad: false}, x);
const D = {at: "3:35 PM", frozen: false, waiting: 0, working: 2, now: [row(7), row(8, {area: "", say: "Tests failed, trying again", bad: true})],
  done: {day: "Yesterday", passed: 12, failed: 85, note: "Nothing has passed yet today.", rows: [{ref: "job:60", area: "Workers", title: "A private folder", by: "Builder 5", when: "5:08 PM"}]},
  next: {rows: [{id: 21, area: "Office app", title: "Stay signed in"}], more: 253}};
const building = ["div", {class: "building"}, "six windows"];
const at = (t, tag) => find(t, n => n[0] === tag);
"""


def test_what_runs_what_passed_and_what_is_next(tmp_path):
    kit.run("today", DATA + r"""
const t = sound(S(D, {building})), secs = at(t, "section");
check(t[0] === "div" && t[1].class === "today", "one div.today");
check(text(at(t, "h1")[0]) === "2 workers are building" && text(has(t, "lead")[0]) === "Updated 3:35 PM", "the headline and when");
check(has(t, "building").length === 1, "the building it was given");
check(text(has(t, "calm")[0]) === "Nothing needs you." && !has(t, "yes").length, "calm when nothing waits");
check(secs.length === 3, "three sections: now, done, next");
const [now, done, next] = secs;
check(text(at(now, "h2")[0]) === "Working now Open the map" && at(now, "a")[0][1].href === "#control", "working now, with the map");
check(act(now, "job").length === 2 && act(now, "job", 7)[0][0] === "button", "a press on a row opens its job");
check(text(has(now, "area")[0]) === "Office app" && has(now, "area").length === 1, "the area above the title, and none when it's empty");
check(text(at(now, "b")[0]) === "Job <b>7</b>", "words stay words");
check(text(at(now, "small")[0]) === "Builder 1. Writing it, 4 min" && at(now, "small")[1][1].class === "bad", "who, what and how long; trouble is small.bad");
check(text(at(done, "h2")[0]) === "Yesterday All results" && at(done, "a")[0][1].href === "#results", "the day, with all results");
check(text(has(done, "sum")[0]) === "12 builds passed 85 tries failed", "the two numbers");
check(text(act(done, "result", "job:60")[0]).includes("A private folder") && text(done).includes("Builder 5, 5:08 PM"), "what passed");
check(text(done).includes("Nothing has passed yet today."), "the note");
check(text(at(next, "h2")[0]) === "Up next" && text(act(next, "first", 21)[0]) === "Do this next", "the next job can go first");
check(text(next).includes("253 more wait behind these."), "how many more");
""", tmp_path)


def test_other_days(tmp_path):
    kit.run("today", DATA + r"""
const h1 = d => text(at(sound(S(Object.assign({}, D, d), {})), "h1")[0]);
check(h1({working: 1}) === "1 worker is building" && h1({working: 0}) === "Nobody is working right now" && h1({frozen: true}) === "Office is frozen", "the other headlines");
const two = sound(S(Object.assign({}, D, {waiting: 2}), {}));
check(text(has(two, "yes")[0]) === "2 things wait for your yes" && has(two, "yes")[0][1].href === "#approvals" && !has(two, "calm").length, "what waits goes to Approvals");
check(text(has(sound(S(Object.assign({}, D, {waiting: 1}), {})), "yes")[0]) === "1 thing waits for your yes", "one thing");
const e = sound(S({at: "9:00 AM", waiting: 0, working: 0, now: [], done: null, next: null}, {}));
check(text(e).includes("Nothing is running. Ask Dost for something.") && at(e, "section").length === 1, "an empty office has only the first section");
""", tmp_path)
