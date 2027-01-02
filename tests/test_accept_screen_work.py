"""Acceptance test, written before the screen. It is skipped until the file exists; the screen must pass it as it is."""
import app_screen_kit as kit

pytestmark = kit.needs("work")
DATA = r"""
const data = {frozen: false, at_work: 1, workers: [
    {name: "GLM Flash #1", busy: true, job: 1, title: "Build <b>it</b>", step: "Writing the file", seconds: 130},
    {name: "Nemotron #1", busy: false, job: null, title: "", step: "", seconds: 0}],
  jobs: {working: [{id: 1, title: "Build <b>it</b>", worker: "GLM Flash #1", why: "", when: 5}],
         waiting: [{id: 2, title: "Reminder draft", worker: "", why: "", when: 0}],
         failed: [{id: 3, title: "Read a photo", worker: "Nemotron #1", why: "the photo is too blurry", when: 4}], finished: []}};
"""


def test_the_building(tmp_path):
    kit.run("work", DATA + r"""
const t = sound(S(data, {picked: null}));
check(has(t, "building").length === 1 && has(t, "floors").length === 1, "building and floors");
const w = has(t, "win");
check(w.length === 2 && w.every(b => b[0] === "button" && b[1].act === "desk"), "one window button per worker");
check(w[0][1].ref === "GLM Flash #1" && w[0][1].label === "GLM Flash #1, working on Build <b>it</b>", "busy label");
check(w[1][1].label === "Nemotron #1, free", "free label");
check(JSON.stringify(w[0]).includes("#ffd23f") && !JSON.stringify(w[1]).includes("#ffd23f"), "only a busy window is lit");
check(text(t).includes("1 of 2 at work"), "count");
check(text(has(t, "street")[0]).includes("Tap a window to see what that worker is doing."), "hint");
""", tmp_path)


def test_a_picked_window(tmp_path):
    kit.run("work", DATA + r"""
let t = sound(S(data, {picked: "GLM Flash #1"}));
check(has(t, "win")[0][1].pressed === true && has(t, "win")[1][1].pressed === false, "pressed");
let line = text(has(t, "street")[0]);
check(line.includes("GLM Flash #1") && line.includes("Writing the file") && line.includes("2 min"), "line: " + line);
line = text(has(sound(S(data, {picked: "Nemotron #1"})), "street")[0]);
check(line.includes("is free and takes the next job that fits."), "free line");
""", tmp_path)


def test_the_jobs(tmp_path):
    kit.run("work", DATA + r"""
const t = sound(S(data, {picked: null}));
const heads = find(t, n => n[0] === "h2").map(text);
check(JSON.stringify(heads) === '["Working now","Waiting","Failed"]', "headings, empty groups left out: " + heads);
check(act(t, "job").map(n => n[1].ref).join() === "1,2,3", "one button per job");
check(text(act(t, "job", 3)[0]).includes("the photo is too blurry"), "why it failed");
""", tmp_path)


def test_frozen_and_empty(tmp_path):
    kit.run("work", DATA + r"""
let t = sound(S({...data, frozen: true, at_work: 0, workers: data.workers.map(w => ({...w, busy: false}))}, {picked: null}));
check(text(has(t, "building")[0]).includes("Frozen") && !JSON.stringify(has(t, "floors")).includes("#ffd23f"), "frozen");
check(text(t).includes("Everyone has stopped. Nothing was lost."), "frozen words");
t = sound(S({frozen: false, at_work: 0, workers: [], jobs: {working: [], waiting: [], failed: [], finished: []}}, {}));
check(text(t).includes("Nothing is running. Ask Dost for something in Chat."), "empty words");
""", tmp_path)
