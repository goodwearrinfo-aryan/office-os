"""Acceptance test, written before the screen. It is skipped until the file exists; the screen must pass it as it is."""
import app_screen_kit as kit

pytestmark = kit.needs("schedules")
DATA = r"""
const data = {can: true,
  scheduled: [{id: 1, name: "Morning brief", schedule: "daily 09:00", state: "active", next: "tomorrow 9:00 AM"},
              {id: 2, name: "Bank <b>match</b>", schedule: "weekdays 18:30", state: "paused", next: null}],
  watches: [{id: 3, name: "Supplier mail", schedule: "every 2h", state: "active", next: "today 4:00 PM"}],
  reminders: [{id: 9, text: "Call the CA", when: "today 6:00 PM"}]};
"""


def test_the_list(tmp_path):
    kit.run("schedules", DATA + r"""
const t = sound(S(data, {}));
check(find(t, n => n[0] === "h1").map(text)[0] === "Schedules", "title");
check(JSON.stringify(find(t, n => n[0] === "h2").map(text)) === '["Watches","Reminders","Add a schedule"]', "headings");
const sw = find(t, n => n[1].role === "switch");
check(sw.length === 3 && sw.every(b => b[0] === "button" && b[1].class === "switch"), "a switch each");
check(sw[0][1].checked === true && sw[0][1].act === "pause" && sw[0][1].ref === 1 && sw[0][1].label === "Morning brief", "on");
check(sw[1][1].checked === false && sw[1][1].act === "resume" && sw[1][1].ref === 2, "off");
for (const w of ["Every day at 9:00 AM. Next: tomorrow 9:00 AM", "Every weekday at 6:30 PM. Off", "Every 2 hours. Next: today 4:00 PM"])
  check(text(t).includes(w), w);
check(text(t).includes("Call the CA") && act(t, "end-reminder", 9).length === 1, "reminder");
""", tmp_path)


def test_the_form(tmp_path):
    kit.run("schedules", DATA + r"""
const f = find(sound(S(data, {name: "Check stock", error: "Pick a time."})), n => n[0] === "form")[0];
check(f[1].id === "newsched" && f[1].act === "add-schedule", "form");
check(find(f, n => n[1].id === "sc-name")[0][1].value === "Check stock", "keeps what was typed");
const often = find(f, n => n[1].id === "sc-rule")[0];
check(find(often, n => n[0] === "option").map(n => n[1].value).join() === "daily,weekdays,mon", "how often");
check(find(f, n => n[1].id === "sc-time")[0][1].type === "time", "time");
const e = find(f, n => n[1].role === "alert")[0];
check(e && text(e) === "Pick a time.", "the problem in words");
""", tmp_path)


def test_empty_and_look_only(tmp_path):
    kit.run("schedules", DATA + r"""
let t = sound(S({can: true, scheduled: [], watches: [], reminders: []}, {}));
check(text(t).includes("Nothing is scheduled yet."), "empty");
check(JSON.stringify(find(t, n => n[0] === "h2").map(text)) === '["Add a schedule"]', "no empty groups");
t = sound(S({...data, can: false}, {}));
check(!find(t, n => n[0] === "button" || n[0] === "form").length, "nothing to press");
""", tmp_path)
