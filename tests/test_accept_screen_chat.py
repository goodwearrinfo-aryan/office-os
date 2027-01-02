"""Acceptance test, written before the screen. It is skipped until the file exists; the screen must pass it as it is."""
import app_screen_kit as kit

pytestmark = kit.needs("chat")


def test_the_conversation(tmp_path):
    kit.run("chat", r"""
const t = sound(S({messages: [{role: "dost", text: "Good <b>morning</b>"}, {role: "owner", text: "Check GST"}], waiting: 2, can: true},
                  {draft: "half a sent", busy: false}));
check(text(has(t, "dost")[0]).includes("Good <b>morning</b>") && text(has(t, "dost")[0]).includes("Dost"), "dost's words and name");
check(text(has(t, "me")[0]) === "Check GST", "the owner's words");
const log = has(t, "log")[0];
check(log[1].role === "log" && log[1].label === "Chat with Dost", "log role and label");
const link = find(t, n => n[1].href === "#approvals")[0];
check(link && text(link) === "2 things wait for your yes", "waiting link");
const box = find(t, n => n[0] === "textarea")[0];
check(box[1].id === "text" && box[1].value === "half a sent" && box[1].label === "Message Dost" && box[1].maxlength === 2000, "message box");
const form = find(t, n => n[0] === "form")[0];
check(form[1].id === "ask" && form[1].act === "say", "form");
const send = find(t, n => n[0] === "button" && n[1].label === "Send")[0];
check(send[1].type === "submit" && !send[1].disabled, "send button");
""", tmp_path)


def test_quick_asks(tmp_path):
    kit.run("chat", r"""
let t = sound(S({messages: [], waiting: 0, can: true}, {draft: ""}));
const chips = act(t, "ask").map(n => n[1].ref);
check(chips.includes("What needs me?") && chips.length === 3, "three chips: " + chips);
check(act(t, "ask").every(n => n[1].type === "button" && text(n) === n[1].ref), "a chip says what it asks");
check(!find(t, n => n[1].href === "#approvals").length, "no link when nothing waits");
check(text(has(t, "log")[0]).includes("Ask Dost for anything. Office's workers do it, and you say yes before it goes out."), "first words");
t = sound(S({messages: [], waiting: 1, can: true}, {draft: ""}));
check(text(t).includes("1 thing waits for your yes"), "one");
""", tmp_path)


def test_someone_who_can_only_look(tmp_path):
    kit.run("chat", r"""
const t = sound(S({messages: [], waiting: 0, can: false}, {draft: ""}));
check(!find(t, n => n[0] === "form").length && !act(t, "ask").length, "no message box");
check(text(t).includes("You can look at this office. Only its owner can ask for work."), "why");
""", tmp_path)


def test_while_dost_answers(tmp_path):
    kit.run("chat", r"""
const t = sound(S({messages: [{role: "owner", text: "hi"}], waiting: 0, can: true}, {draft: "", busy: true}));
check(find(t, n => n[1].label === "Send")[0][1].disabled === true, "send is off while Dost answers");
check(text(has(t, "log")[0]).includes("Dost is thinking"), "thinking");
""", tmp_path)
