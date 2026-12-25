import pytest
import io

from office_os import api, auth, dost, dost_api, dost_chat, dost_memory, dost_review, dost_routines, think


def test_commands_cost_no_tokens(office):
    calls = []

    def model(*a, **k):
        calls.append(a)
        return {"text": "x", "model": "nemo"}

    say = lambda text: dost_chat.say(office, text, think_fn=model)  # noqa: E731
    assert say("add a task renew the parking permit")["reply"] == "Added Renew the parking permit to your tasks."
    r = say("remind me to call the bank in 2h")
    assert r["by"] == "code" and r["reply"].startswith("I'll remind you on ") and "call the bank" in r["reply"]
    assert dost_routines.routines(office)["reminders"][0]["text"] == "call the bank"
    assert say("remember that never book me before 10")["reply"] == "Got it: never book me before 10."
    rules = dost_memory.lines(office, "rules")
    assert rules[0]["source"] == "told" and rules[0]["owner_said"] == "remember that never book me before 10"
    assert say("remember that I like short replies")["reply"].startswith("Got it")
    assert dost_memory.lines(office, "notes")[0]["text"] == "I like short replies"
    assert say("what needs me")["reply"] == "Nothing needs you right now. I'm on 1 task."
    assert say("what's scheduled")["reply"].startswith("- Reminder: call the bank")
    assert "search lease" in say("help")["reply"]
    assert say("search permit")["reply"].startswith("- Renew the parking permit")
    assert say("brief")["reply"]
    assert say("weekly review")["reply"].startswith("This week")
    assert say(f"forget #{rules[0]['id']}")["reply"] == f"Forgotten: #{rules[0]['id']}."
    assert calls == []


def test_answering_the_one_question_waiting(office):
    t = dost.create(office, "Dentist")
    dost.ask(office, t["id"], "Which day?", ["Tuesday", "Thursday"])
    r = dost_chat.say(office, "thursday", think_fn=lambda *a, **k: {"text": "no"})
    assert r["reply"] == "Got it: Thursday for Dentist." and r["by"] == "code"
    task = dost.get(office, t["id"])
    assert task["state"] == "working" and task["updates"][-1]["text"] == "You chose: Thursday (you said: thursday)"
    # two questions waiting: a bare "1" is not guessed
    for title in ("A", "B"):
        x = dost.create(office, title)
        dost.ask(office, x["id"], "Pick?", ["Yes", "No"])
    r = dost_chat.say(office, "1", think_fn=lambda *a, **k: {"text": "Which one do you mean?", "model": "nemo"})
    assert r["by"] == "nemo"
    assert [t["state"] for t in dost.board(office)["ready"]] == ["ready", "ready"]


def test_everything_else_goes_to_the_model_with_a_short_context(office):
    dost_memory.remember(office, "people", "My brother, runs the store with me", subject="Rohan",
                         owner_said="rohan is my brother")
    seen = {}

    def model(settings, prompt, **kw):
        seen.update(prompt=prompt, **kw)
        return {"text": "Rohan runs the store with you.", "model": "nemo"}

    r = dost_chat.say(office, "who is rohan?", think_fn=model)
    assert r == {"reply": "Rohan runs the store with you.", "by": "nemo"}
    assert seen["level"] == "fast" and "never say you sent" in seen["system"]
    assert "Rohan: My brother" in seen["prompt"] and seen["prompt"].endswith("His message: who is rohan?")
    assert len(seen["prompt"]) < 4000
    second = {}
    dost_chat.say(office, "and his phone?", think_fn=lambda s, p, **k: second.update(p=p) or {"text": "I don't know."})
    assert "Him: who is rohan?" in second["p"] and "Dost: Rohan runs the store with you." in second["p"]


def test_no_model_means_a_plain_answer(office):
    def broken(*a, **k):
        raise think.ThinkError("no NIM key")
    r = dost_chat.say(office, "tell me a joke", think_fn=broken)
    assert r["by"] == "code" and "isn't reachable" in r["reply"]


def test_a_refused_command_is_said_plainly(office):
    r = dost_chat.say(office, "remind me to pay rent on 2020-01-01 09:00")
    assert r["reply"] == "I couldn't do that: that time has passed."
    r = dost_chat.say(office, "remember that my password is hunter2")
    assert r["reply"].startswith("I couldn't do that: that looks like a password")


def test_chats_are_kept_and_searchable(office):
    dost_chat.say(office, "add a task book the lakeview viewing")
    hist = dost_chat.history(office)
    assert [h["role"] for h in hist] == ["owner", "dost"]
    assert any(h["where"] == "chat" for h in dost_review.search(office, "lakeview viewing"))


def test_surfaces(office):
    bot = auth.Principal("dost-bot", frozenset({auth.READ, auth.SUBMIT}), "http")
    owner = auth.Principal("dost-owner", frozenset({auth.READ, auth.SUBMIT, auth.APPROVE}), "http")
    assert api.route(office, "POST", "/api/dost/say", {}, {"text": "help"}, bot)[0] == 403
    st, r = api.route(office, "POST", "/api/dost/say", {}, {"text": "add a task water plants"}, owner)
    assert st == 200 and r["reply"].startswith("Added")
    assert len(api.route(office, "GET", "/api/dost/chat", {}, None)[1]) == 2
    out = io.StringIO()
    assert dost_api.cli(office, ["say", "what", "needs", "me"], out) == 0
    assert out.getvalue().startswith("Nothing needs you")


@pytest.fixture(autouse=True)
def _fresh_rate_limit(monkeypatch):
    # tools.call allows 30 acting calls a minute per caller name; these tests share names.
    from office_os import auth as _auth, tools as _tools
    monkeypatch.setattr(_tools, "_limiter", _auth.RateLimiter())
