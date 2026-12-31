"""Acceptance test, written before the screen. It is skipped until the file exists; the screen must pass it as it is."""
import app_screen_kit as kit

pytestmark = kit.needs("settings")
DATA = r"""
const data = {can: true, you: "owner@example.com", frozen: false, calls: 214, install: "Open the menu, then choose Install.",
  people: [{person: "owner@example.com", role: "admin"}, {person: "ca@example.com", role: "approver"}],
  invites: [{id: "i1", person: "new@example.com", role: "viewer"}],
  devices: [{id: "d1", device: "Phone", here: true, when: "now"}, {id: "d2", device: "Laptop", here: false, when: "yesterday"}],
  handoff: [{kind: "Books and GST", level: "draft"}]};
"""


def test_people(tmp_path):
    kit.run("settings", DATA + r"""
const t = sound(S(data, {}));
check(JSON.stringify(find(t, n => n[0] === "h2").map(text)) ===
  '["Put Office on your phone and laptop","People in this office","How much Office does by itself","Cost","Safety","Signed in on"]', "headings");
const sel = act(t, "role");
check(sel.length === 1 && sel[0][0] === "select" && sel[0][1].ref === "ca@example.com", "you can't change your own role");
check(find(sel[0], n => n[0] === "option").map(n => n[1].value + "=" + text(n)).join() ===
  "viewer=Can look,operator=Can ask for work,approver=Can approve", "roles in plain words");
check(find(sel[0], n => n[1].selected).map(n => n[1].value).join() === "approver", "the role now");
check(text(t).includes("new@example.com") && act(t, "cancel-invite", "i1").length === 1, "invite");
check(find(t, n => n[0] === "form")[0][1].act === "invite", "invite form");
check(text(t).includes("Nobody sees another office."), "walls");
""", tmp_path)


def test_how_much_by_itself(tmp_path):
    kit.run("settings", DATA + r"""
const b = act(S(data, {}), "handoff", "Books and GST");
check(b.map(text).join() === "I do it,Draft it for me,Just do it" && b.map(n => n[1].value).join() === "keep,draft,do", "three levels");
check(b.map(n => n[1].pressed).join() === "false,true,false", "the level now");
check(text(S(data, {})).includes("Messages to other people, money and deleting always wait for your yes, whatever you choose here."), "limits");
""", tmp_path)


def test_cost_safety_devices(tmp_path):
    kit.run("settings", DATA + r"""
let t = sound(S(data, {}));
check(text(t).includes("\u20b90 spent.") && text(t).includes("214 calls today"), "cost");
check(text(act(t, "freeze")[0]) === "Freeze Office" && !act(t, "unfreeze").length, "freeze");
check(act(t, "end-device").map(n => n[1].ref).join() === "d2", "sign out other devices only");
check(act(t, "sign-out").length === 1, "sign out here");
t = sound(S({...data, frozen: true}, {}));
check(text(act(t, "unfreeze")[0]) === "Unfreeze Office" && !act(t, "freeze").length, "unfreeze");
""", tmp_path)


def test_someone_who_can_only_look(tmp_path):
    kit.run("settings", DATA + r"""
const t = sound(S({...data, can: false, invites: []}, {}));
for (const a of ["role", "invite", "handoff", "freeze", "unfreeze", "cancel-invite"]) check(!act(t, a).length, "no " + a);
check(text(t).includes("Can approve") && act(t, "sign-out").length === 1, "still sees people and can sign out");
""", tmp_path)
