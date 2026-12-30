"""Acceptance test, written before the screen. It is skipped until the file exists; the screen must pass it as it is."""
import app_screen_kit as kit

pytestmark = kit.needs("approvals")
DATA = r"""
const msg = {ref: "draft:1", kind: "message", title: "Invoice INV-104", from: "Dost", to: "a@example.com, cc b@example.com",
  text: "A gentle <b>reminder</b>.", revision: 3, warning: "Goes to someone outside", can_edit: true, options: []};
const book = {ref: "check:7", kind: "change", title: "Record 12 entries", from: "accounting", to: "", text: "", revision: "ab12",
  warning: "", can_edit: false, options: []};
const ask = {ref: "question:dt-9", kind: "question", title: "Pick a courier", from: "Dost", to: "", text: "Which courier?",
  revision: null, warning: "", can_edit: false, options: ["A", "B"]};
"""


def test_a_message_waits(tmp_path):
    kit.run("approvals", DATA + r"""
const t = sound(S({cards: [msg, book], can: true, decided: []}, {editing: null}));
check(find(t, n => n[0] === "h1").map(text)[0] === "Approvals", "title");
check(text(t).includes("2 things wait for your yes. Nothing goes out before that."), "count line");
check(has(t, "card").length === 2, "two cards");
const c = has(t, "card")[0], words = text(c);
for (const w of ["Invoice INV-104", "Dost", "a@example.com, cc b@example.com", "Goes to someone outside"]) check(words.includes(w), w);
check(text(has(c, "paper")[0]) === "A gentle <b>reminder</b>.", "the exact words");
check(text(act(c, "allow", "draft:1")[0]) === "Allow" && text(act(c, "decline", "draft:1")[0]) === "Decline", "buttons");
check(act(c, "edit", "draft:1").length === 1 && !act(has(t, "card")[1], "edit").length, "only a message can be changed");
check(!text(has(t, "card")[1]).includes("Goes to"), "no empty line for who it goes to");
""", tmp_path)


def test_changing_the_words(tmp_path):
    kit.run("approvals", DATA + r"""
const c = has(sound(S({cards: [msg], can: true, decided: []}, {editing: "draft:1"})), "card")[0];
const box = find(c, n => n[0] === "textarea")[0];
check(box && box[1].id === "edit-text" && box[1].value === msg.text, "the words in a box");
check(act(c, "save", "draft:1").length === 1 && act(c, "unedit").length === 1, "save and cancel");
check(!act(c, "allow").length, "no Allow while the words are being changed");
""", tmp_path)


def test_a_question(tmp_path):
    kit.run("approvals", DATA + r"""
const c = has(sound(S({cards: [ask], can: true, decided: []}, {})), "card")[0];
check(text(c).includes("Which courier?"), "question");
check(act(c, "answer", "question:dt-9").map(n => n[1].value).join() === "A,B", "one button per answer");
check(!act(c, "allow").length && !act(c, "decline").length, "no Allow on a question");
""", tmp_path)


def test_someone_who_may_not_decide(tmp_path):
    kit.run("approvals", DATA + r"""
const t = sound(S({cards: [msg, ask], can: false, decided: []}, {editing: "draft:1"}));
for (const a of ["allow", "decline", "edit", "save", "answer", "undo"]) check(!act(t, a).length, "no " + a);
check(text(t).includes("Only an approver of this office can allow or decline this. You can read it."), "why");
""", tmp_path)


def test_after_a_yes_and_when_empty(tmp_path):
    kit.run("approvals", DATA + r"""
let t = sound(S({cards: [], can: true, decided: [
  {ref: "check:7", title: "Record 12 entries", choice: "allow", when: "3:12 PM", device: "phone", undo: true},
  {ref: "check:6", title: "Old one", choice: "decline", when: "1:00 PM", device: "laptop", undo: false}]}, {}));
check(text(t).includes("Nothing waits for you."), "empty words");
const stamps = has(t, "stamp");
check(stamps.length === 1 && text(stamps[0]) === "Allowed", "a stamp while it can be undone");
check(act(t, "undo").length === 1 && act(t, "undo", "check:7").length === 1, "undo only while there's time");
check(text(t).includes("Declined") && text(t).includes("on your laptop, 1:00 PM"), "who and where");
""", tmp_path)
