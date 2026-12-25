import io

import pytest

from office_os import api, auth, dost, dost_api
from office_os import dost_memory as dm


def test_told_and_guessed_lines(office):
    r = dm.remember(office, "rules", "Never book anything before 10 AM", owner_said="never book me before 10")
    assert (r["source"], r["status"], r["owner_said"]) == ("told", "confirmed", "never book me before 10")
    g = dm.remember(office, "preferences", "Prefers aisle seats", evidence="picked aisle twice in Dec")
    assert (g["source"], g["status"]) == ("guessed", "proposed")
    with pytest.raises(dost.DostError):
        dm.remember(office, "rules", "Always cc the assistant", evidence="a mail signature said so")
    with pytest.raises(dost.DostError):
        dm.remember(office, "notes", "A guess with nothing behind it")
    with pytest.raises(dost.DostError):
        dm.remember(office, "rules", "never book ANYTHING before 10 am", owner_said="again")   # same line
    with pytest.raises(dost.DostError):
        dm.remember(office, "feelings", "x", owner_said="y y")


def test_confirm_correct_forget(office):
    g = dm.remember(office, "people", "Works at Harbor Health", subject="Priya", evidence="her mail footer")
    c = dm.confirm(office, g["id"], "yes, Priya is at Harbor")
    assert c["source"] == "told" and c["owner_said"] == "yes, Priya is at Harbor"
    k = dm.correct(office, g["id"], "Moved to Lakeview in December", "she moved to Lakeview")
    assert k["text"] == "Moved to Lakeview in December" and k["evidence"] == ""
    with pytest.raises(dost.DostError):
        dm.forget(office, g["id"], "")
    assert dm.forget(office, g["id"], "forget that") == {"id": g["id"], "forgotten": True}
    assert dm.lines(office) == []
    with pytest.raises(dost.DostError):
        dm.confirm(office, g["id"], "yes")
    # the words are gone from the database, not just hidden
    import sqlite3
    raw = sqlite3.connect(dost.db_path(office)).execute("SELECT * FROM memory").fetchall()
    assert all("Lakeview" not in str(row) and "Priya" not in str(row) for row in raw)


@pytest.mark.parametrize("text", [
    "My card is 4111 1111 1111 1111",
    "Aadhaar 123456789012",
    "PAN ABCDE1234F",
    "password is hunter2",
    "the OTP: 445566",
    "key nvapi-abcdefghijkl1234",
    "ghp_abcdefghijklmnop",
])
def test_secrets_are_refused(office, text):
    with pytest.raises(dost.DostError):
        dm.remember(office, "notes", text, owner_said="remember this")


def test_recall_and_context(office):
    dm.remember(office, "rules", "Nothing goes out without my yes", owner_said="nothing goes out without my yes")
    dm.remember(office, "goals", "Ship Office OS to the first client by March", owner_said="ship office by march")
    dm.remember(office, "projects", "Office OS runs on the Mac mini", evidence="the docs say so")
    dm.remember(office, "people", "Brother, helps with the store", subject="Rohan", owner_said="my brother rohan")
    hits = dm.recall(office, "office mac mini")
    assert hits[0]["text"] == "Office OS runs on the Mac mini"
    assert dm.recall(office, "Rohan")[0]["subject"] == "Rohan"
    with pytest.raises(dost.DostError):
        dm.recall(office, "the a of")
    ctx = dm.context(office)
    lines = ctx.splitlines()
    assert lines[0] == "Rules:" and lines[1] == "- Nothing goes out without my yes"
    assert "- Office OS runs on the Mac mini (guessed: the docs say so)" in ctx
    assert len(dm.context(office, max_chars=60)) <= 60
    md = dm.markdown(office)
    assert md.startswith("# Dost's memory\n") and "## People" in md and "- Rohan: Brother" in md


def test_surfaces(office):
    bot = auth.Principal("dost-bot", frozenset({auth.READ, auth.SUBMIT}), "http")
    owner = auth.Principal("dost-owner", frozenset({auth.READ, auth.SUBMIT, auth.APPROVE}), "http")
    st, g = api.route(office, "POST", "/api/dost/memory", {},
                      {"section": "preferences", "text": "Likes short replies", "evidence": "said 'too long' twice"},
                      bot)
    assert st == 200 and g["source"] == "guessed"
    # telling needs the approve scope
    assert api.route(office, "POST", "/api/dost/memory", {},
                     {"section": "rules", "text": "No calls after 9 PM", "owner_said": "no calls after 9"},
                     bot)[0] == 403
    st, r = api.route(office, "POST", "/api/dost/memory", {},
                      {"section": "rules", "text": "No calls after 9 PM", "owner_said": "no calls after 9"}, owner)
    assert st == 200 and r["source"] == "told"
    assert api.route(office, "POST", f"/api/dost/memory/{g['id']}/confirm", {}, {"owner_said": "yes short"},
                     owner)[1]["source"] == "told"
    assert len(api.route(office, "GET", "/api/dost/memory", {"section": "rules"}, None)[1]) == 1
    assert api.route(office, "GET", "/api/dost/memory/recall", {"q": "calls"}, None)[1][0]["id"] == r["id"]
    assert api.route(office, "GET", "/api/dost/memory/context", {}, None)[1]["text"].startswith("Rules:")
    assert api.route(office, "POST", f"/api/dost/memory/{r['id']}/forget", {}, {"owner_said": "drop it"},
                     owner)[1]["forgotten"]
    out = io.StringIO()
    assert dost_api.cli(office, ["remember", "goals", "Hire a designer", "--said", "hire a designer"], out) == 0
    out = io.StringIO()
    assert dost_api.cli(office, ["memory", "--markdown"], out) == 0 and "Hire a designer" in out.getvalue()
    assert dost_api.cli(office, ["remember", "rules", "x y", "--evidence", "saw it"], io.StringIO()) == 2


@pytest.fixture(autouse=True)
def _fresh_rate_limit(monkeypatch):
    # tools.call allows 30 acting calls a minute per caller name; these tests share names.
    from office_os import auth as _auth, tools as _tools
    monkeypatch.setattr(_tools, "_limiter", _auth.RateLimiter())
