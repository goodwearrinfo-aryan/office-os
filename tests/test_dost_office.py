"""Dost's "update": real figures from Office's records now, never a promise for later."""
import time

from office_os import dost, dost_chat, dost_office


def test_update_gives_figures_or_says_it_cant_see_them(office, monkeypatch):
    out = dost_chat.say(office, "update")
    assert out["by"] == "code"
    assert "right away" not in out["reply"] and "I'll send" not in out["reply"]
    assert out["reply"].startswith(("Office today:", "I can't see Office's work"))
    monkeypatch.setattr(dost_office, "figures", lambda s, now=None, tz=None: {
        "done": 4, "failed": 2, "running": 1, "queued": 6, "queued_builds": 2, "prs": 4, "last_done": "Build health tracker"})
    dost.ask(office, dost.create(office, "Sign the form")["id"], "Sign it?", ["Yes", "No"])
    reply = dost_chat.say(office, "give the live update")["reply"]
    assert reply.startswith("Office today: 4 jobs done (4 with a draft PR), 2 failed, 1 running and 6 waiting (2 of them builds).")
    assert "1 thing of yours needs you." in reply
    assert dost_chat.say(office, "when?")["reply"].startswith("Office today:")  # a follow-up to "update"


def test_dost_sees_the_time_and_open_task_titles(office, monkeypatch):
    monkeypatch.setenv("OFFICE_DOST_TZ", "Asia/Kolkata")
    dost.create(office, "Renew the domain")
    ctx = dost_chat._context(office)
    assert ctx.startswith("Now: ") and "Asia/Kolkata" in ctx.splitlines()[0]
    assert "Open tasks: Renew the domain" in ctx
    seen = {}
    dost_chat.say(office, "what's the time", think_fn=lambda s, p, **k: seen.update(p=p, sys=k["system"]) or
                  {"text": "It's late.", "model": "m"})
    assert "Now: " in seen["p"] and "Never promise" in seen["sys"]


def test_figures_count_only_today(office, monkeypatch):
    now = time.time()

    class Store:
        def all(self):
            return [{"status": "done", "updated_at": now, "pr": {"number": 9}, "title": "A"},
                    {"status": "done", "updated_at": now - 3 * 86400, "title": "old"},
                    {"status": "failed", "updated_at": now}, {"status": "queued", "kind": "build"}, {"status": "queued", "kind": "review"}, {"status": "running"}]
    from office_os.agency import orchestra
    monkeypatch.setattr(orchestra, "_jobs", lambda s: Store())
    f = dost_office.figures(office, now)
    assert (f["done"], f["failed"], f["queued"], f["queued_builds"], f["running"], f["prs"], f["last_done"]) == \
        (1, 1, 2, 1, 1, 1, "A")
