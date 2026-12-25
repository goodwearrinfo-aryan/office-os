import io
import json
import time

import pytest

from office_os import api, dost, dost_api, dost_memory, dost_review, dost_routines

NOW = time.time()
DAY = 86400


def test_weekly_review(office):
    old = dost.create(office, "Old task", now=NOW - 20 * DAY)
    dost.propose_done(office, old["id"], "done long ago", now=NOW - 19 * DAY)
    dost.close(office, old["id"], "ok done", now=NOW - 19 * DAY)
    a = dost.create(office, "Renew permit", now=NOW - 3 * DAY)
    dost.propose_done(office, a["id"], "renewed", now=NOW - 2 * DAY)
    dost.close(office, a["id"], "great, done", now=NOW - 2 * DAY)
    b = dost.create(office, "Dentist", now=NOW - DAY)
    dost.ask(office, b["id"], "Which day?", ["Tue", "Thu"], now=NOW - DAY)
    c = dost.create(office, "Refund", now=NOW - 4 * DAY)
    dost.block(office, c["id"], "site is down", now=NOW - 4 * DAY)
    d = dost.create(office, "Reply", now=NOW - DAY)
    dr = dost.add_draft(office, d["id"], "email", "x@example.com", "hi", now=NOW - DAY)
    dost.decide_draft(office, dr["id"], True, "yes send", now=NOW - DAY)
    dost_routines.add_routine(office, "Weekly health", "every 1d", "check", now=NOW - 2 * DAY)
    dost_routines.run_due(office, now=NOW - DAY)
    dost_routines.remind(office, "Call", "1h", now=NOW - 2 * DAY)
    dost_routines.run_due(office, now=NOW - DAY + 60)
    r = dost_review.review(office, now=NOW)
    lines = r["text"].splitlines()
    assert lines[0] == "This week: 1 task done, and 1 still needs you."
    assert "Done: Renew permit." in r["text"] and "Old task" not in r["text"]
    assert "- Dentist: Which day? (1 day)" in r["text"]
    assert "Longest stopped or waiting: Refund (site is down, 4 days)." in r["text"]
    assert "Drafts: you approved 1 and declined 0." in r["text"]
    assert "Schedules: 1 scheduled task ran." in r["text"]
    assert "Reminders sent: 1." in r["text"]
    assert r["done"] == 1 and r["need_you"] == 1
    assert dost_review.review(office, now=NOW, queue=True)["queued"] is True
    assert dost_review.review(office, now=NOW, queue=True)["queued"] is False


def test_quiet_week(office):
    text = dost_review.review(office, now=NOW)["text"]
    assert text.startswith("This week: 0 tasks done, and nothing waits on you.")


def test_model_use_comes_from_the_token_log(office):
    log = office.state / "think.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    day = time.strftime("%Y-%m-%d", time.localtime(NOW))
    old = time.strftime("%Y-%m-%d", time.localtime(NOW - 30 * DAY))
    log.write_text("\n".join(json.dumps(r) for r in [
        {"day": day, "level": "fast", "ok": True, "tokens_in": 100, "tokens_out": 20},
        {"day": day, "level": "deep", "ok": False, "tokens_in": 0, "tokens_out": 0},
        {"day": old, "level": "fast", "ok": True, "tokens_in": 9999, "tokens_out": 1}]) + "\n")
    assert "Model use: 2 calls, 120 tokens, 1 failed." in dost_review.review(office, now=NOW)["text"]


def test_search_everywhere_but_forgotten_memory(office):
    t = dost.create(office, "Lakeview lease", "sign by Friday")
    dost.note(office, t["id"], "Priya sent the lease draft")
    dost.add_draft(office, t["id"], "email", "priya@example.com", "Thanks for the lease, Priya")
    m = dost_memory.remember(office, "people", "Landlord at Lakeview", subject="Priya", owner_said="priya is my landlord")
    hits = dost_review.search(office, "priya")
    assert {h["where"] for h in hits} == {"timeline", "draft", "memory"}
    assert dost_review.search(office, "lakeview")[0]["where"] in ("task", "memory")
    dost_memory.forget(office, m["id"], "forget priya")
    assert "memory" not in {h["where"] for h in dost_review.search(office, "priya")}
    assert dost_review.search(office, "100%") == []
    with pytest.raises(dost.DostError):
        dost_review.search(office, "x")


def test_surfaces(office):
    dost.create(office, "Find hours")
    assert api.route(office, "GET", "/api/dost/review", {"days": "3"}, None)[1]["text"].startswith(
        "The last 3 days: 0 tasks done")
    assert api.route(office, "GET", "/api/dost/search", {"q": "hours"}, None)[1][0]["where"] == "task"
    assert api.route(office, "GET", "/api/dost/search", {"q": "h"}, None)[0] == 400
    out = io.StringIO()
    assert dost_api.cli(office, ["search", "hours"], out) == 0 and "Find hours" in out.getvalue()
    out = io.StringIO()
    assert dost_api.cli(office, ["review"], out) == 0 and out.getvalue().startswith("This week")


@pytest.fixture(autouse=True)
def _fresh_rate_limit(monkeypatch):
    # tools.call allows 30 acting calls a minute per caller name; these tests share names.
    from office_os import auth as _auth, tools as _tools
    monkeypatch.setattr(_tools, "_limiter", _auth.RateLimiter())
