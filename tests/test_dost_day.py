"""A whole day with Dost, end to end, the way the owner and his assistant use it.

Everything goes through the MCP server, the way Dost's front end calls Office
OS: a bot token (read and submit) for Dost's own moves, and an owner token
(with approve) only where the owner's own words are passed on.
"""
import json
import time

import pytest

from office_os import auth, dost_routines, mcp_server

ENV_DAY = time.time()


def call(server, tool, **args):
    r = server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                       "params": {"name": tool, "arguments": args}})
    assert "result" in r, r
    body = r["result"]["content"][0]["text"]
    assert not r["result"]["isError"], body
    try:
        return json.loads(body)
    except ValueError:
        return body


def failed(server, tool, **args):
    r = server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                       "params": {"name": tool, "arguments": args}})
    return "error" in r or r["result"]["isError"]


def test_a_day_with_dost(office, monkeypatch):
    monkeypatch.setenv("OFFICE_DOST_QUIET", "off")
    bot = mcp_server.Server(office, auth.Principal("dost-bot", frozenset({auth.READ, auth.SUBMIT}), "http"))
    owner = mcp_server.Server(office, auth.Principal("aryan", frozenset({auth.READ, auth.SUBMIT, auth.APPROVE}),
                                                     "http"))

    # Morning: he tells Dost what matters and how he likes things done.
    assert call(owner, "dost_say", text="remember that nothing goes out without my yes")["reply"].startswith("Got it")
    assert call(owner, "dost_say", text="I'll keep calendar")["reply"].startswith("Got it: calendar is now keep")
    call(owner, "dost_say", text="add a task reply to Priya about the lease")

    # Dost works the task: steps, then a draft that waits for his yes.
    board = call(bot, "dost_board")
    task = board["working"][0]
    call(bot, "dost_task_steps", task_id=task["id"], steps=["Read Priya's mail", "Draft the reply"])
    call(bot, "dost_task_step", task_id=task["id"], n=1, finding="she wants the signed copy by Friday")
    draft = call(bot, "dost_draft_add", task_id=task["id"], kind="email", to="priya@example.com",
                 subject="Lease", body="Hi Priya,\n\nI'll send the signed copy by Friday.\n\nAryan")
    assert failed(bot, "dost_draft_approve", id=draft["id"], owner_said="yes")     # the bot can't say yes

    # A calendar job is his to keep, so it only waits as a suggestion.
    cal = call(bot, "dost_task_start", kind="calendar", title="Move the Monday standup")
    assert cal["state"] == "suggested"

    # A reminder and a watch.
    call(bot, "dost_remind", text="Call the bank", when="1h")
    call(bot, "dost_watch_add", name="Lease task done", kind="dost_task", target=task["id"], until="done")

    # The brief leads with what needs him.
    brief = call(bot, "dost_brief")
    assert brief["text"].splitlines()[0].startswith("2 things need you today")
    assert "2. Reply to Priya about the lease: Your email to priya@example.com about Lease is ready to send" \
        in brief["text"]

    # He reads the draft and says yes, for the revision he saw. Nothing is sent by Office OS.
    seen = call(bot, "dost_drafts", status="waiting")[0]
    assert call(owner, "dost_draft_approve", id=seen["id"], owner_said="yes send it",
                revision=seen["revision"])["status"] == "approved"
    assert call(bot, "dost_drafts", status="approved")[0]["owner_said"] == "yes send it"

    # Later: the reminder goes, the office's sender reports back, and he closes the task.
    out = dost_routines.run_due(office, now=time.time() + 3601)
    assert out["reminders"]
    call(bot, "dost_task_note", task_id=task["id"], text="The office's sender says the reply went out")
    call(bot, "dost_task_propose_done", task_id=task["id"], done_note="Replied to Priya; signed copy due Friday")
    call(owner, "dost_say", text="what needs me")
    call(owner, "dost_task_close", task_id=task["id"], owner_said="done, thanks")
    met = dost_routines.run_due(office, now=time.time() + 3 * 3600)
    assert met["watches_met"] and met["watches_met"][0]["what"].endswith("is now done")

    # Every message for him went to the outbox once; the front end delivers and acknowledges.
    msgs = call(bot, "dost_outbox")
    kinds = [m["kind"] for m in msgs]
    assert kinds.count("draft") == 1 and "reminder" in kinds and "watch" in kinds and "ready" in kinds
    assert call(bot, "dost_outbox_ack", ids=[m["id"] for m in msgs])["delivered"] == len(msgs)
    assert call(bot, "dost_outbox") == []

    # Evening: the week in review, and search finds the day's work.
    review = call(bot, "dost_review")
    assert review["text"].startswith("This week: 1 task done")
    assert "Drafts: you approved 1 and declined 0." in review["text"]
    hits = call(bot, "dost_search", text="Priya")
    assert {h["where"] for h in hits} >= {"task", "timeline", "draft", "chat"}
    assert call(bot, "dost_memory_context")["text"].startswith("Rules:\n- Nothing goes out without my yes")

    # The audit log names who did what.
    who = {(r["who"], r["tool"]) for r in call(bot, "office_audit", limit=200)}
    assert ("aryan", "dost_draft_approve") in who and ("dost-bot", "dost_draft_add") in who


@pytest.fixture(autouse=True)
def _fresh_rate_limit(monkeypatch):
    # tools.call allows 30 acting calls a minute per caller name; these tests share names.
    from office_os import auth as _auth, tools as _tools
    monkeypatch.setattr(_tools, "_limiter", _auth.RateLimiter())
