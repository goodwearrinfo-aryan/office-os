import dataclasses
import json
import re
import subprocess

import pytest

from office_os import api, auth, dost
from tests.test_api import call, live  # noqa: F401


def test_page_is_text_only_and_needs_a_token_to_talk():
    html = api._dost_html().decode()
    assert "<title>Dost</title>" in html
    assert "innerHTML" not in html and "eval(" not in html
    for path in ("/api/dost/chat", "/api/dost/outbox", "/api/dost/outbox/ack", "/api/dost/say",
                 "/api/dost/drafts?status=waiting", "/approve", "/edit", "/decline",
                 "/api/dost/board?done_limit=5", "\"answer\"", "\"close\"", "\"resume\"", "\"reopen\"",
                 "/api/dost/memory", "\"confirm\"", "\"correct\"", "\"forget\"",
                 "/api/dost/routines", "/api/dost/reminders", "/pause", "/resume", "/end",
                 "/api/dost/brief", "/api/dost/search?q=", "/api/dost/handoff", "/api/dost/doctor", "/api/dost/docs", "/api/dost/review?days="):
        assert path in html
    script = re.search(r"<script>(.*)</script>", html, re.S).group(1)
    try:
        r = subprocess.run(["node", "--check", "-"], input=script.encode(), capture_output=True, timeout=30)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pytest.skip("node isn't installed")
    assert r.returncode == 0, r.stderr.decode()


def test_live_chat_from_the_page(office, live):  # noqa: F811
    base = live(office)
    status, body, headers = call(base + "/dost")
    assert status == 200 and headers["Content-Type"].startswith("text/html") and b"<title>Dost</title>" in body
    # on this Mac reading is open, but saying something needs a token with approve
    assert call(base + "/api/dost/say", "POST", {"text": "help"})[0] in (401, 403)
    bot = auth.add_token(office, "dost-bot", "read,submit")
    owner = auth.add_token(office, "aryan", "read,submit,approve")
    assert call(base + "/api/dost/say", "POST", {"text": "help"},
                headers={"Authorization": "Bearer " + bot})[0] == 403
    status, body, _ = call(base + "/api/dost/say", "POST", {"text": "add a task book the plumber"},
                           headers={"Authorization": "Bearer " + owner})
    assert status == 200 and json.loads(body)["reply"] == "Added Book the plumber to your tasks."
    t = dost.board(office)["working"][0]
    dost.ask(office, t["id"], "Which day?", ["Tue", "Thu"])
    status, body, _ = call(base + "/api/dost/outbox")
    msgs = json.loads(body)
    assert [m["kind"] for m in msgs] == ["needs_you"]
    # a button press on the page sends the option's label as his message
    status, body, _ = call(base + "/api/dost/say", "POST", {"text": "Thu"},
                           headers={"Authorization": "Bearer " + owner})
    assert json.loads(body)["reply"] == "Got it: Thu for Book the plumber."
    status, body, _ = call(base + "/api/dost/outbox/ack", "POST", {"ids": [m["id"] for m in msgs]},
                           headers={"Authorization": "Bearer " + owner})
    assert json.loads(body) == {"delivered": 1}
    status, body, _ = call(base + "/api/dost/chat")
    assert [m["role"] for m in json.loads(body)] == ["owner", "dost", "owner", "dost"]


def test_beyond_loopback_even_reading_needs_a_token(office, live):  # noqa: F811
    auth.add_token(office, "aryan", "read,submit,approve")
    base = live(dataclasses.replace(office, host="0.0.0.0"))
    assert call(base + "/dost")[0] == 200            # the page itself, so the token form can show
    assert call(base + "/api/dost/chat")[0] == 401


def test_drafts_on_the_page_wait_for_his_yes_on_the_words_he_saw(office, live):  # noqa: F811
    base = live(office)
    owner = {"Authorization": "Bearer " + auth.add_token(office, "aryan", "read,submit,approve")}
    bot = {"Authorization": "Bearer " + auth.add_token(office, "dost-bot", "read,submit")}
    t = dost.create(office, "Reply to the landlord")
    d = dost.add_draft(office, t["id"], "email", "landlord@example.com", "Hi, the boiler is fixed.", "Boiler")
    status, body, _ = call(base + "/api/dost/drafts?status=waiting")
    shown = json.loads(body)
    assert status == 200 and [x["id"] for x in shown] == [d["id"]]
    assert shown[0]["task_title"] == "Reply to the landlord" and shown[0]["revision"] == 1
    # only his own token can say yes
    assert call(base + f"/api/dost/drafts/{d['id']}/approve", "POST",
                {"owner_said": "Approved on the Dost page", "revision": 1}, headers=bot)[0] == 403
    # he changes the words: the yes must be on the new revision
    status, body, _ = call(base + f"/api/dost/drafts/{d['id']}/edit", "POST",
                           {"body": "Hi, the boiler is fixed. Thanks!"}, headers=owner)
    assert status == 200 and json.loads(body)["revision"] == 2
    status, body, _ = call(base + f"/api/dost/drafts/{d['id']}/approve", "POST",
                           {"owner_said": "Approved on the Dost page", "revision": 1}, headers=owner)
    assert status != 200 and "changed since you saw it" in json.loads(body)["error"]
    status, body, _ = call(base + f"/api/dost/drafts/{d['id']}/approve", "POST",
                           {"owner_said": "Approved on the Dost page", "revision": 2}, headers=owner)
    out = json.loads(body)
    assert status == 200 and out["status"] == "approved" and out["body"].endswith("Thanks!")
    assert json.loads(call(base + "/api/dost/drafts?status=waiting")[1]) == []
    # a second draft he turns down keeps its text
    d2 = dost.add_draft(office, t["id"], "email", "landlord@example.com", "One more thing.")
    status, body, _ = call(base + f"/api/dost/drafts/{d2['id']}/decline", "POST",
                           {"owner_said": "Declined on the Dost page"}, headers=owner)
    assert json.loads(body)["status"] == "declined" and json.loads(body)["body"] == "One more thing."
    said = [u["text"] for u in dost.get(office, t["id"])["updates"]]
    assert f"Draft #{d['id']} approved (you said: Approved on the Dost page)" in said


def test_tasks_on_the_page_answer_start_mark_done_and_reopen(office, live):  # noqa: F811
    base = live(office)
    owner = {"Authorization": "Bearer " + auth.add_token(office, "aryan", "read,submit,approve")}
    bot = {"Authorization": "Bearer " + auth.add_token(office, "dost-bot", "read,submit")}
    plumber = dost.create(office, "Book the plumber")
    dost.ask(office, plumber["id"], "Which day?", ["Tue", "Thu"])
    idea = dost.create(office, "Renew the domain", suggested=True)
    report = dost.create(office, "Write the GST summary")
    dost.propose_done(office, report["id"], "Summary is on the task")
    board = json.loads(call(base + "/api/dost/board?done_limit=5")[1])
    assert {t["id"] for t in board["ready"]} == {plumber["id"], report["id"]}
    assert [t["id"] for t in board["suggested"]] == [idea["id"]]
    # pressing an option is his answer; only his own token can give it
    assert call(base + f"/api/dost/tasks/{plumber['id']}/answer", "POST",
                {"answer": "Thu", "owner_said": "Thu"}, headers=bot)[0] == 403
    status, body, _ = call(base + f"/api/dost/tasks/{plumber['id']}/answer", "POST",
                           {"answer": "Thu", "owner_said": "Thu"}, headers=owner)
    assert status == 200 and json.loads(body)["state"] == "working"
    # Start on a suggested task adds it
    status, body, _ = call(base + f"/api/dost/tasks/{idea['id']}/resume", "POST",
                           {"what": "You added it on the Dost page"}, headers=owner)
    assert json.loads(body)["state"] == "working"
    # Mark done needs his token too, then Reopen brings it back
    assert call(base + f"/api/dost/tasks/{report['id']}/close", "POST",
                {"owner_said": "Marked done on the Dost page"}, headers=bot)[0] == 403
    status, body, _ = call(base + f"/api/dost/tasks/{report['id']}/close", "POST",
                           {"owner_said": "Marked done on the Dost page"}, headers=owner)
    assert json.loads(body)["state"] == "done"
    board = json.loads(call(base + "/api/dost/board?done_limit=5")[1])
    assert board["ready"] == [] and [t["id"] for t in board["done"]] == [report["id"]]
    status, body, _ = call(base + f"/api/dost/tasks/{report['id']}/reopen", "POST",
                           {"owner_said": "Reopened on the Dost page"}, headers=owner)
    assert status == 200 and json.loads(body)["state"] != "done"
    said = [u["text"] for u in dost.get(office, report["id"])["updates"]]
    assert "Done (you said: Marked done on the Dost page)" in said


def test_memory_on_the_page_confirm_correct_and_forget(office, live):  # noqa: F811
    from office_os import dost_memory as dm
    base = live(office)
    owner = {"Authorization": "Bearer " + auth.add_token(office, "aryan", "read,submit,approve")}
    bot = {"Authorization": "Bearer " + auth.add_token(office, "dost-bot", "read,submit")}
    rule = dm.remember(office, "rules", "Never book me before 10", owner_said="never book me before 10")
    seat = dm.remember(office, "preferences", "Likes aisle seats", evidence="picked the aisle twice")
    city = dm.remember(office, "notes", "Lives in Pune", evidence="a delivery address")
    shown = json.loads(call(base + "/api/dost/memory")[1])
    assert {m["id"]: m["source"] for m in shown} == {rule["id"]: "told", seat["id"]: "guessed", city["id"]: "guessed"}
    # only his own token can confirm, correct or forget
    assert call(base + f"/api/dost/memory/{seat['id']}/confirm", "POST",
                {"owner_said": "That's right (on the Dost page)"}, headers=bot)[0] == 403
    status, body, _ = call(base + f"/api/dost/memory/{seat['id']}/confirm", "POST",
                           {"owner_said": "That's right (on the Dost page)"}, headers=owner)
    assert status == 200 and json.loads(body)["source"] == "told"
    status, body, _ = call(base + f"/api/dost/memory/{city['id']}/correct", "POST",
                           {"text": "Lives in Meerut", "owner_said": "Lives in Meerut"}, headers=owner)
    assert status == 200 and json.loads(body)["text"] == "Lives in Meerut"
    status, body, _ = call(base + f"/api/dost/memory/{rule['id']}/forget", "POST",
                           {"owner_said": "Forget it (on the Dost page)"}, headers=owner)
    assert status == 200
    shown = json.loads(call(base + "/api/dost/memory")[1])
    assert sorted(m["text"] for m in shown) == ["Likes aisle seats", "Lives in Meerut"]
    assert all(m["source"] == "told" for m in shown)


def test_schedules_on_the_page_add_pause_resume_end_and_call_off(office, live):  # noqa: F811
    from office_os import dost_routines as dr
    base = live(office)
    owner = {"Authorization": "Bearer " + auth.add_token(office, "aryan", "read,submit,approve")}
    task = dost.create(office, "Ship the release")
    daily = dr.add_routine(office, "Morning repo check", "daily 09:00", "Look at failing checks")
    watch = dr.add_watch(office, "Release finished", "dost_task", task["id"])
    # he adds a reminder from the page
    status, body, _ = call(base + "/api/dost/reminders", "POST",
                           {"text": "call the bank", "when": "in 2h"}, headers=owner)
    rem = json.loads(body)
    assert status == 200 and rem["when"]
    shown = json.loads(call(base + "/api/dost/routines")[1])
    assert [m["text"] for m in shown["reminders"]] == ["call the bank"]
    assert [x["id"] for x in shown["scheduled"]] == [daily["id"]] and shown["scheduled"][0]["next"]
    assert [x["id"] for x in shown["watches"]] == [watch["id"]]
    # nobody signed in can change them
    assert call(base + f"/api/dost/routines/{daily['id']}/pause", "POST", {})[0] == 401
    # pause, then resume, a scheduled task
    status, body, _ = call(base + f"/api/dost/routines/{daily['id']}/pause", "POST", {}, headers=owner)
    assert json.loads(body)["state"] == "paused"
    assert json.loads(call(base + "/api/dost/routines")[1])["scheduled"][0]["next"] is None
    status, body, _ = call(base + f"/api/dost/routines/{daily['id']}/resume", "POST", {}, headers=owner)
    assert json.loads(body)["state"] == "active"
    # end the watch and call off the reminder: both leave the list, and the rows stay in the record
    call(base + f"/api/dost/routines/{watch['id']}/end", "POST", {}, headers=owner)
    status, body, _ = call(base + f"/api/dost/reminders/{rem['id']}/end", "POST", {}, headers=owner)
    assert status == 200 and json.loads(body)["ended_at"]
    shown = json.loads(call(base + "/api/dost/routines")[1])
    assert shown["reminders"] == [] and shown["watches"] == []
    assert [x["state"] for x in dr.routines(office, include_ended=True)["watches"]] == ["ended"]


def test_voice_is_off_until_pressed_and_never_sends_by_itself():
    html = api._dost_html().decode()
    script = re.search(r"<script>(.*)</script>", html, re.S).group(1)
    assert "SpeechRecognition" in script and "speechSynthesis" in script
    # what the mic hears goes into the box; only the Send button (or Enter) sends it
    on_result = re.search(r"rec\.onresult = \(ev\) => \{(.*?)\};", script, re.S).group(1)
    assert '$("text").value' in on_result and "send(" not in on_result
    assert "rec.onend" in script and "send(" not in re.search(r"rec\.onend = (.*?);\n", script).group(1)
    # reading aloud is off unless he turned it on
    assert 'localStorage.getItem("dost-speak") === "1"' in script
    assert re.search(r'id="speak"(?![^>]*checked)', html)


def test_the_page_installs_as_an_app_on_a_phone(office, live):  # noqa: F811
    import struct
    import zlib
    from office_os import dost_app
    html = api._dost_html().decode()
    assert 'rel="manifest"' in html and 'rel="apple-touch-icon"' in html and "viewport-fit=cover" in html
    m = json.loads(dost_app.manifest())
    assert m["name"] == "Dost" and m["display"] == "standalone" and m["start_url"] == m["scope"] == "./"
    for icon in m["icons"]:
        assert icon["src"] in dost_app.ROUTE_NAMES and icon["type"] == "image/png"
    for n in dost_app.SIZES:
        png = dost_app.icon_png(n)
        assert png[:8] == b"\x89PNG\r\n\x1a\n"
        assert struct.unpack(">II", png[16:24]) == (n, n)
        idat = png[png.index(b"IDAT") + 4:png.index(b"IEND") - 8]
        assert len(zlib.decompress(idat)) == n * (1 + 3 * n)
    with pytest.raises(ValueError):
        dost_app.icon_png(64)
    # served without a token even beyond loopback, because nothing in them is private
    auth.add_token(office, "aryan", "read,submit,approve")
    base = live(dataclasses.replace(office, host="0.0.0.0"))
    status, body, headers = call(base + "/dost/app.webmanifest")
    assert status == 200 and headers["Content-Type"] == "application/manifest+json"
    assert json.loads(body)["short_name"] == "Dost"
    status, body, headers = call(base + "/dost/icon-192.png")
    assert status == 200 and headers["Content-Type"] == "image/png" and body == dost_app.icon_png(192)
    assert call(base + "/dost/icon-64.png")[0] in (401, 404)
    assert call(base + "/dost/../api/dost/chat")[0] in (400, 401, 404)


def test_today_and_search_on_the_page(office, live):  # noqa: F811
    from office_os import dost_memory as dm
    base = live(office)
    t = dost.create(office, "Book the plumber")
    dost.ask(office, t["id"], "Which day?", ["Tue", "Thu"])
    dost.add_draft(office, t["id"], "email", "plumber@example.com", "Can you come on Thursday?")
    dm.remember(office, "people", "Ravi is the plumber", owner_said="ravi is our plumber")
    status, body, _ = call(base + "/api/dost/brief")
    b = json.loads(body)
    assert status == 200 and b["asks"] >= 1 and "Book the plumber" in b["text"]
    assert dost.outbox(office) and not any(m["kind"] == "brief" for m in dost.outbox(office))  # reading it queues nothing
    status, body, _ = call(base + "/api/dost/search?q=plumber")
    hits = json.loads(body)
    assert status == 200 and {"task", "draft", "memory"} <= {h["where"] for h in hits}
    assert all(h["text"] for h in hits)
    assert call(base + "/api/dost/search?q=x")[0] == 400


def test_handoff_levels_on_the_page(office, live):  # noqa: F811
    from office_os import dost_trust
    base = live(office)
    owner = {"Authorization": "Bearer " + auth.add_token(office, "aryan", "read,submit,approve")}
    bot = {"Authorization": "Bearer " + auth.add_token(office, "dost-bot", "read,submit")}
    assert json.loads(call(base + "/api/dost/handoff")[1]) == []
    said = {"kind": "Calendar", "level": "do", "owner_said": "Just do it (on the Dost page)"}
    assert call(base + "/api/dost/handoff", "POST", said, headers=bot)[0] == 403      # only his word sets it
    status, body, _ = call(base + "/api/dost/handoff", "POST", said, headers=owner)
    out = json.loads(body)
    assert status == 200 and out["level"] == "do" and out["set_by_you"]
    assert any("yes" in w for w in out["still_waits_for_you"])                       # messages still wait at "do"
    call(base + "/api/dost/handoff", "POST",
         {"kind": "invoices", "level": "keep", "owner_said": "Keep it (on the Dost page)"}, headers=owner)
    rows = json.loads(call(base + "/api/dost/handoff")[1])
    assert {(r["kind"], r["level"]) for r in rows} == {("calendar", "do"), ("invoices", "keep")}
    # a kind he keeps only ever suggests
    t = dost_trust.start(office, "invoices", "Chase the Acme invoice")
    assert t["state"] == "suggested"


def test_setup_checks_on_the_page(office, live, monkeypatch):  # noqa: F811
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    monkeypatch.delenv("OFFICE_DOST_TZ", raising=False)
    base = live(office)
    status, body, _ = call(base + "/api/dost/doctor")
    r = json.loads(body)
    assert status == 200 and {"name", "level", "detail", "fix"} <= set(r["checks"][0])
    by = {c["name"]: c for c in r["checks"]}
    assert by["dost_db"]["level"] == "ok"
    # what's missing comes with the step that fixes it, and nothing in it is a secret
    for c in r["checks"]:
        if c["level"] != "ok":
            assert c["fix"]
        assert "nvapi-" not in c["detail"] + c["fix"]


def test_documents_on_the_page(office, live):  # noqa: F811
    from office_os import dost_docs
    base = live(office)
    t = dost.create(office, "Compare GST filing tools")
    page = "# GST tools\n\n- ClearTax: fast\n- Zoho: cheaper\n"
    table = 'tool,price\nClearTax,"1,999"\nZoho,999\n'
    fake = iter([{"text": page, "model": "test"}, {"text": table, "model": "test"}])
    dost_docs.write(office, t["id"], "GST tools", "compare the tools", "markdown", think_fn=lambda *a, **k: next(fake))
    dost_docs.write(office, t["id"], "GST prices", "the prices as a table", "csv", think_fn=lambda *a, **k: next(fake))
    listed = json.loads(call(base + "/api/dost/docs")[1])
    assert len(listed) == 2 and {d["name"].rsplit(".", 1)[1] for d in listed} == {"md", "csv"}
    for d in listed:
        status, body, _ = call(base + "/api/dost/docs/" + d["name"])
        assert status == 200 and json.loads(body)["text"].strip() in (page.strip(), table.strip())
    assert call(base + "/api/dost/docs/..%2F..%2Fdost.db")[0] in (400, 404)
    # the page's own CSV reader keeps a quoted comma inside its cell
    script = re.search(r"<script>(.*)</script>", api._dost_html().decode(), re.S).group(1)
    fn = re.search(r"function csvRows\(text\) \{.*?\n\}", script, re.S).group(0)
    try:
        r = subprocess.run(["node", "-e", fn + "\nconsole.log(JSON.stringify(csvRows(process.argv[1])))", table],
                           capture_output=True, timeout=30)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pytest.skip("node isn't installed")
    assert json.loads(r.stdout) == [["tool", "price"], ["ClearTax", "1,999"], ["Zoho", "999"]]


def test_your_week_on_the_page(office, live):  # noqa: F811
    base = live(office)
    done = dost.create(office, "Renew the domain")
    dost.close(office, done["id"], "done, renewed it")
    waiting = dost.create(office, "Pick a GST tool")
    dost.ask(office, waiting["id"], "Which tool?", ["ClearTax", "Zoho"])
    for days in (7, 30):
        status, body, _ = call(base + f"/api/dost/review?days={days}")
        r = json.loads(body)
        assert status == 200 and r["days"] == days and r["done"] == 1 and r["need_you"] == 1
        assert "Renew the domain" in r["text"] and "Pick a GST tool" in r["text"]
    assert not any(m["kind"] == "review" for m in dost.outbox(office, pending_only=False))  # reading queues nothing


@pytest.fixture(autouse=True)
def _fresh_rate_limit(monkeypatch):
    from office_os import auth as _auth, tools as _tools
    monkeypatch.setattr(_tools, "_limiter", _auth.RateLimiter())
