import dataclasses
import io
import json
import sqlite3

import pytest

from office_os import api, auth, dost, dost_api, tools

SAID = "yes, send it"


def _principal(*scopes):
    return auth.Principal("dost-bot", frozenset(scopes), "http")


# --- tasks and states ---------------------------------------------------------------

def test_new_task_starts_working_with_first_step_in_progress(office):
    t = dost.create(office, "Renew parking permit", "Old one ends Jan 10", steps=["Find form", "Fill it"])
    assert t["state"] == "working" and t["id"].startswith("dt-")
    assert [s["mark"] for s in t["steps"]] == ["doing", "open"]
    assert t["next_step"] == "Find form"
    assert t["updates"][0]["text"] == "Started"
    assert (office.state / "dost.db").is_file()


def test_finishing_a_step_starts_the_next_and_logs_the_finding(office):
    t = dost.create(office, "Plan", steps=["One", "Two", "Three"])
    t = dost.step(office, t["id"], 1, "done", "found the form")
    assert [s["mark"] for s in t["steps"]] == ["done", "doing", "open"]
    assert t["steps"][0]["finding"] == "found the form"
    assert t["updates"][-1]["text"] == "One: found the form"
    t = dost.set_steps(office, t["id"], ["Four"])
    assert [s["text"] for s in t["steps"]][-1] == "Four"
    with pytest.raises(dost.DostError):
        dost.step(office, t["id"], 9)


def test_suggested_task_waits_until_resumed(office):
    t = dost.create(office, "Idea", steps=["a"], suggested=True)
    assert t["state"] == "suggested" and t["steps"][0]["mark"] == "open"
    t = dost.resume(office, t["id"], "You added it")
    assert t["state"] == "working" and t["steps"][0]["mark"] == "doing"


def test_bad_input_is_refused(office):
    with pytest.raises(dost.DostError):
        dost.create(office, "")
    with pytest.raises(dost.DostError):
        dost.create(office, "x" * 200)
    with pytest.raises(dost.DostError):
        dost.create(office, "x", due_on="next week")
    with pytest.raises(dost.DostError):
        dost.create(office, "x", whose="someone")
    with pytest.raises(dost.DostError):
        dost.get(office, "dt-nope")


def test_ask_and_answer_by_label_or_number(office):
    t = dost.create(office, "Dentist")
    t = dost.ask(office, t["id"], "Which day for the dentist?", ["Tuesday 9 AM", "Thursday 4 PM"], pick=1)
    assert t["state"] == "ready" and t["needs"] == "input" and t["pick"] == 1
    assert t["options"] == ["Tuesday 9 AM", "Thursday 4 PM"]
    with pytest.raises(dost.DostError):
        dost.answer(office, t["id"], "Friday", "friday please")
    with pytest.raises(dost.DostError):
        dost.answer(office, t["id"], "2", "")          # owner's words are required
    t = dost.answer(office, t["id"], "2", "thursday works")
    assert t["state"] == "working" and t["question"] is None
    assert t["updates"][-1]["text"] == "You chose: Thursday 4 PM (you said: thursday works)"
    with pytest.raises(dost.DostError):
        dost.answer(office, t["id"], "1", "again")      # nothing waits now


def test_ask_validates_options(office):
    t = dost.create(office, "x")
    with pytest.raises(dost.DostError):
        dost.ask(office, t["id"], "Which?", ["a", "A"])
    with pytest.raises(dost.DostError):
        dost.ask(office, t["id"], "Which?", ["a", "b"], pick=3)
    with pytest.raises(dost.DostError):
        dost.ask(office, t["id"], "Which?", [str(i) for i in range(7)])


def test_wait_block_resume(office):
    t = dost.create(office, "Refund")
    t = dost.wait_on(office, t["id"], "Priya", "signed form")
    assert (t["state"], t["waiting_on"], t["waiting_for"]) == ("waiting", "Priya", "signed form")
    t = dost.block(office, t["id"], "the site is down")
    assert t["state"] == "stopped" and t["blocked_reason"] == "the site is down"
    t = dost.resume(office, t["id"])
    assert t["state"] == "working" and t["blocked_reason"] is None and t["waiting_on"] is None


def test_only_the_owner_closes_a_task(office):
    t = dost.create(office, "Write report", steps=["Draft", "Check"])
    t = dost.propose_done(office, t["id"], "The report is in the shared folder")
    assert t["state"] == "ready" and t["needs"] == "review" and t["proposed_done"]
    assert all(s["mark"] == "done" for s in t["steps"])
    with pytest.raises(dost.DostError):
        dost.close(office, t["id"], "")
    t = dost.close(office, t["id"], "looks good, done")
    assert t["state"] == "done" and t["done_note"] == "The report is in the shared folder"
    with pytest.raises(dost.DostError):
        dost.ask(office, t["id"], "More?")
    t = dost.reopen(office, t["id"], "one more change")
    assert t["state"] == "working" and not t["proposed_done"]


# --- drafts ---------------------------------------------------------------------------

def test_draft_waits_and_approval_never_sends(office):
    t = dost.create(office, "Reply to Sam")
    d = dost.add_draft(office, t["id"], "email", "sam@example.com", "See you at 3.", subject="Thursday")
    assert d["status"] == "waiting" and d["revision"] == 1
    task = dost.get(office, t["id"])
    assert task["state"] == "ready" and task["needs"] == "review"
    assert task["question"] == "Your email to sam@example.com about Thursday is ready to send"
    with pytest.raises(dost.DostError):
        dost.propose_done(office, t["id"], "sent")      # a draft still waits
    with pytest.raises(dost.DostError):
        dost.close(office, t["id"], "close it")
    d = dost.decide_draft(office, d["id"], True, SAID, "owner")
    assert d["status"] == "approved" and d["owner_said"] == SAID and d["decided_by"] == "owner"
    assert dost.get(office, t["id"])["state"] == "working"
    assert [x["id"] for x in dost.drafts(office, "approved")] == [d["id"]]
    with pytest.raises(dost.DostError):
        dost.decide_draft(office, d["id"], False, "no")   # already decided


def test_changing_a_draft_after_yes_needs_a_new_yes(office):
    t = dost.create(office, "Reply")
    d = dost.add_draft(office, t["id"], "message", "Sam", "late by 10")
    dost.decide_draft(office, d["id"], True, SAID)
    d2 = dost.edit_draft(office, d["id"], body="late by 20")
    assert d2["status"] == "waiting" and d2["revision"] == 2 and d2["owner_said"] == ""
    assert dost.get(office, t["id"])["state"] == "ready"
    with pytest.raises(dost.DostError):
        dost.decide_draft(office, d["id"], True, SAID, revision=1)   # he saw the old text
    assert dost.decide_draft(office, d["id"], True, SAID, revision=2)["status"] == "approved"
    same = dost.edit_draft(office, d["id"], body="late by 20")   # no change, no new wait
    assert same["status"] == "approved"


def test_decline_and_withdraw_keep_the_text(office):
    t = dost.create(office, "Two drafts")
    a = dost.add_draft(office, t["id"], "email", "a@example.com", "A")
    b = dost.add_draft(office, t["id"], "email", "b@example.com", "B")
    dost.decide_draft(office, a["id"], False, "not this one")
    assert dost.get(office, t["id"])["state"] == "ready"           # b still waits
    w = dost.withdraw_draft(office, b["id"], "not needed")
    assert w["status"] == "withdrawn" and w["body"] == "B"
    assert dost.get(office, t["id"])["state"] == "working"
    with pytest.raises(dost.DostError):
        dost.edit_draft(office, a["id"], body="x")                  # declined stays declined
    with pytest.raises(dost.DostError):
        dost.add_draft(office, t["id"], "fax", "x", "y")


# --- outbox ---------------------------------------------------------------------------

def test_outbox_one_message_per_event_and_ack(office):
    t = dost.create(office, "Permit")
    dost.block(office, t["id"], "form missing", now=100)
    dost.block(office, t["id"], "form missing", now=200)            # same news, no second message
    dost.ask(office, t["id"], "Which address?", ["Home", "Office"], now=300)
    dost.add_draft(office, t["id"], "email", "x@example.com", "hi", now=400)
    msgs = dost.outbox(office)
    assert [m["kind"] for m in msgs] == ["stopped", "needs_you", "draft"]
    assert msgs[1]["text"] == "Permit: Which address? (Home / Office)"
    assert dost.ack(office, [m["id"] for m in msgs[:2]])["delivered"] == 2
    assert [m["kind"] for m in dost.outbox(office)] == ["draft"]
    assert dost.ack(office, [msgs[0]["id"]])["delivered"] == 0
    with pytest.raises(dost.DostError):
        dost.ack(office, ["x"])


# --- board ----------------------------------------------------------------------------

def test_board_puts_what_needs_the_owner_first(office):
    a = dost.create(office, "Low", priority="low")
    b = dost.create(office, "High", priority="high")
    c = dost.create(office, "Ask me")
    dost.ask(office, c["id"], "Ok to go?", ["Go", "Not yet"])
    d = dost.create(office, "Finished")
    dost.propose_done(office, d["id"], "done")
    dost.close(office, d["id"], "yes done")
    board = dost.board(office)
    assert [t["title"] for t in board["working"]] == ["High", "Low"]
    assert [t["title"] for t in board["ready"]] == ["Ask me"]
    assert [t["title"] for t in board["done"]] == ["Finished"]
    assert board["counts"]["working"] == 2
    text = dost.render_board(board)
    assert text.index("Ready for you") < text.index("Working")
    assert "Ask me - Ok to go?" in text
    empty = dataclasses.replace(office, state_dir=office.state / "empty")
    assert dost.render_board(dost.board(empty)) == "No Dost tasks yet.\n"
    assert a["id"] in text and b["id"] in text


# --- the office brain, read-only --------------------------------------------------------

def _brain_row(office, task_id, title, body, status, result=None):
    conn = sqlite3.connect(office.brain_db)
    conn.execute("INSERT INTO tasks(task_id,title,body,category,status,created_at,updated_at,result)"
                 " VALUES(?,?,?,?,?,1,2,?)", (task_id, title, body, "general", status, result))
    conn.commit()
    conn.close()


def test_task_sent_to_the_brain_is_followed(office):
    t = dost.create(office, "Audit the screener", "check the filters", to_brain=True)
    files = list(office.brain_inbox.glob("*.md"))
    assert len(files) == 1 and f"[dost {t['id']}]" in files[0].read_text()
    assert dost.sync_brain(office) == {"checked": 1, "changed": []}       # brain hasn't picked it up

    _brain_row(office, "b-1", "Audit the screener", f"check the filters\n\n[dost {t['id']}]", "DONE",
               "All 12 filters pass.")
    before = office.brain_db.read_bytes()
    out = dost.sync_brain(office)
    assert out["changed"] == [{"task": t["id"], "brain_task_id": "b-1", "status": "DONE"}]
    assert office.brain_db.read_bytes() == before                         # never writes brain.db
    task = dost.get(office, t["id"])
    assert task["state"] == "ready" and task["proposed_done"] and task["brain_task_id"] == "b-1"
    assert task["done_note"] == "All 12 filters pass."
    assert dost.sync_brain(office)["changed"] == []                       # each change once
    assert [m["kind"] for m in dost.outbox(office)] == ["ready"]
    assert task["state"] != "done"                                        # the owner closes it


def test_failed_brain_task_stops_the_dost_task(office):
    t = dost.create(office, "Fix sweeper", to_brain=True)
    _brain_row(office, "b-2", "Fix sweeper", f"x [dost {t['id']}]", "FAILED", "boom")
    dost.sync_brain(office)
    task = dost.get(office, t["id"])
    assert task["state"] == "stopped" and "failed" in task["blocked_reason"]
    with pytest.raises(dost.DostError):
        dost.create(office, "idea", suggested=True, to_brain=True)


# --- tools, API and CLI ------------------------------------------------------------------

def test_tools_need_the_right_scope(office):
    names = {t.name for t in tools.TOOLS}
    assert {"dost_board", "dost_task_add", "dost_draft_approve"} <= names
    for t in tools.TOOLS:
        if t.name in ("dost_task_answer", "dost_draft_approve", "dost_draft_decline",
                      "dost_task_close", "dost_task_reopen", "dost_remember", "dost_memory_confirm", "dost_practice_rollback",
                      "dost_memory_correct", "dost_memory_forget", "dost_browse_answer", "dost_say", "dost_handoff_set"):
            assert t.scope == auth.APPROVE
            assert t.name == "dost_say" or "owner_said" in t.schema["required"]
        elif t.name in ("dost_board", "dost_task", "dost_drafts", "dost_outbox", "dost_brief", "dost_routines",
                        "dost_memory", "dost_memory_recall", "dost_memory_context",
                        "dost_review", "dost_search", "dost_chat_history", "dost_handoff", "dost_doctor", "dost_docs", "dost_doc",
                        "dost_crew_jobs", "dost_practice"):
            assert t.scope == auth.READ
        elif t.name.startswith("dost_"):
            assert t.scope == auth.SUBMIT
    bot = _principal(auth.READ, auth.SUBMIT)
    t = tools.call(office, "dost_task_add", {"title": "From MCP", "steps": ["a"]}, bot)
    d = tools.call(office, "dost_draft_add", {"task_id": t["id"], "kind": "email",
                                              "to": "x@example.com", "body": "hi"}, bot)
    with pytest.raises(tools.Forbidden):
        tools.call(office, "dost_draft_approve", {"id": d["id"], "owner_said": SAID}, bot)
    owner = _principal(auth.READ, auth.SUBMIT, auth.APPROVE)
    assert tools.call(office, "dost_draft_approve", {"id": d["id"], "owner_said": SAID},
                      owner)["decided_by"] == "dost-bot"
    assert tools.call(office, "dost_task", {"task_id": "dt-none"}, bot) is None


def test_api_routes(office):
    bot = _principal(auth.READ, auth.SUBMIT)
    owner = _principal(auth.READ, auth.SUBMIT, auth.APPROVE)
    st, t = api.route(office, "POST", "/api/dost/tasks", {}, {"title": "Via HTTP"}, bot)
    assert st == 201
    assert api.route(office, "POST", "/api/dost/tasks", {}, {"title": "x"}, None)[0] == 401
    st, t = api.route(office, "POST", f"/api/dost/tasks/{t['id']}/ask", {},
                      {"question": "Which one?", "options": ["A", "B"]}, bot)
    assert st == 200 and t["state"] == "ready"
    assert api.route(office, "POST", f"/api/dost/tasks/{t['id']}/answer", {},
                     {"answer": "A", "owner_said": "A please"}, bot)[0] == 403
    st, t = api.route(office, "POST", f"/api/dost/tasks/{t['id']}/answer", {},
                      {"answer": "A", "owner_said": "A please"}, owner)
    assert st == 200 and t["state"] == "working"
    st, d = api.route(office, "POST", f"/api/dost/tasks/{t['id']}/drafts", {},
                      {"kind": "message", "to": "Sam", "body": "on my way"}, bot)
    assert st == 200
    assert api.route(office, "POST", f"/api/dost/drafts/{d['id']}/approve", {},
                     {"owner_said": SAID}, owner)[1]["status"] == "approved"
    assert api.route(office, "POST", "/api/dost/drafts/x/approve", {}, {"owner_said": SAID}, owner)[0] == 400
    assert api.route(office, "GET", "/api/dost/board", {}, None)[1]["counts"]["working"] == 1
    assert api.route(office, "GET", f"/api/dost/tasks/{t['id']}", {}, None)[1]["title"] == "Via HTTP"
    assert api.route(office, "GET", "/api/dost/tasks/dt-none", {}, None)[0] == 404
    assert api.route(office, "GET", "/api/dost/drafts", {"status": "approved"}, None)[1][0]["to_addr"] == "Sam"
    msgs = api.route(office, "GET", "/api/dost/outbox", {}, None)[1]
    assert [m["kind"] for m in msgs] == ["needs_you", "draft"]
    st, out = api.route(office, "POST", "/api/dost/outbox/ack", {}, {"ids": [m["id"] for m in msgs]}, bot)
    assert out == {"delivered": 2}
    assert api.route(office, "POST", f"/api/dost/tasks/{t['id']}/ask", {}, {"question": "?"}, bot)[0] == 400
    assert api.route(office, "GET", "/api/dost/nope", {}, None)[0] == 404
    assert api.route(office, "DELETE", "/api/dost/tasks", {}, None, owner)[0] == 405


def test_cli(office, monkeypatch):
    out = io.StringIO()
    assert dost_api.cli(office, ["add", "From the terminal", "--step", "one"], out) == 0
    task_id = out.getvalue().split()[0]
    out = io.StringIO()
    assert dost_api.cli(office, ["ask", task_id, "Which?", "--option", "A", "--option", "B"], out) == 0
    assert "1. A" in out.getvalue()
    assert dost_api.cli(office, ["answer", task_id, "B", "--said", "B is fine"], io.StringIO()) == 0
    assert dost_api.cli(office, ["draft", task_id, "email", "x@example.com", "--body", "hi"],
                        io.StringIO()) == 0
    out = io.StringIO()
    assert dost_api.cli(office, ["approve", "1", "--said", SAID], out) == 0
    assert "doesn't send" in out.getvalue()
    out = io.StringIO()
    assert dost_api.cli(office, ["outbox", "--ack"], out) == 0 and "#" in out.getvalue()
    out = io.StringIO()
    dost_api.cli(office, ["outbox"], out)
    assert out.getvalue() == "No new messages.\n"
    out = io.StringIO()
    assert dost_api.cli(office, ["board", "--json"], out) == 0
    assert json.loads(out.getvalue())["counts"]["working"] == 1
    assert dost_api.cli(office, ["answer", task_id, "B", "--said", "x y"], io.StringIO()) == 2


def test_main_passes_dost_options_through(office, monkeypatch, capsys):
    from office_os import __main__ as main_mod, config
    monkeypatch.setattr(config, "load", lambda env=None: office)
    assert main_mod.main(["dost", "add", "Main entry", "--priority", "high"]) == 0
    assert main_mod.main(["dost", "board", "--json"]) == 0
    assert dost.board(office)["working"][0]["priority"] == "high"
    with pytest.raises(SystemExit):
        main_mod.main(["status", "--bogus"])


def test_only_an_approved_draft_at_its_revision_can_be_marked_sent(office):
    t = dost.create(office, "Reply")
    d = dost.add_draft(office, t["id"], "email", "sam@example.com", "See you at 3.")
    with pytest.raises(dost.DostError):
        dost.mark_sent(office, d["id"], 1, "sender")                  # not approved yet
    dost.decide_draft(office, d["id"], True, SAID)
    with pytest.raises(dost.DostError):
        dost.mark_sent(office, d["id"], 2, "sender")                  # not the revision he approved
    s = dost.mark_sent(office, d["id"], 1, "mail-sender", "message 18c2")
    assert s["status"] == "sent"
    assert dost.get(office, t["id"])["updates"][-1]["text"] == \
        "Draft #1 went out to sam@example.com (message 18c2)"
    assert dost.mark_sent(office, d["id"], 1, "mail-sender")["status"] == "sent"   # reporting twice is fine
    with pytest.raises(dost.DostError):
        dost.edit_draft(office, d["id"], body="changed")
    bot = _principal(auth.READ, auth.SUBMIT)
    e = dost.add_draft(office, t["id"], "message", "Sam", "hi")
    assert api.route(office, "POST", f"/api/dost/drafts/{e['id']}/sent", {}, {"revision": 1}, bot)[0] == 400


@pytest.fixture(autouse=True)
def _fresh_rate_limit(monkeypatch):
    # tools.call allows 30 acting calls a minute per caller name; these tests share names.
    from office_os import auth as _auth, tools as _tools
    monkeypatch.setattr(_tools, "_limiter", _auth.RateLimiter())
