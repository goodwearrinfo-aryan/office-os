"""The way of thinking: one guide that Dost's model calls carry."""
import subprocess
import sys
import tempfile

import pytest

from office_os import dost, dost_chat, dost_docs, thinking_way


def test_the_guide_has_the_eight_points_in_order():
    pts = thinking_way.points()
    assert len(pts) == 8
    for i, word in enumerate(["wants", "Look", "Small steps", "Another route", "Check yourself",
                              "risky", "data", "result first"]):
        assert word in pts[i]
    assert "yes" in pts[5] and "deploying" in pts[5]          # spending, deleting, sending, merging, deploying
    s = thinking_way.short()
    assert s.startswith("How to think: 1. Know what he really wants.") and "8. Reply short, result first." in s
    assert len(s) < 400 and len(thinking_way.full()) < 3000   # cheap enough for the free models' daily caps


def test_deep_calls_carry_the_whole_guide_and_chat_the_headlines(office):
    seen = {}

    def fake(settings, prompt, level="fast", system="", **kw):
        seen[kw.get("caller")] = (level, system)
        return {"text": "# Plan\n\nStep one." if kw.get("caller") == "dost-docs" else "Okay.", "model": "test"}

    t = dost.create(office, "Plan the GST filing")
    dost_docs.write(office, t["id"], "Plan", "a plan for the filing", "markdown", think_fn=fake)
    level, system = seen["dost-docs"]
    assert level == "deep" and system.startswith(dost_docs.SYSTEM["markdown"]) and thinking_way.full() in system
    dost_chat.say(office, "what do you make of the filing plan?", think_fn=fake)
    level, system = seen["dost-chat"]
    assert thinking_way.short() in system and thinking_way.full() not in system


def test_the_guide_ships_in_the_package():
    with tempfile.TemporaryDirectory() as d:
        r = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--no-deps", "--target", d, "."],
                           capture_output=True, text=True, timeout=300)
        if r.returncode != 0:
            pytest.skip("pip can't build here: " + r.stderr[-200:])
        out = subprocess.run([sys.executable, "-c", "from office_os import thinking_way as t; print(len(t.points()))"],
                             capture_output=True, text=True, cwd=d, env={"PYTHONPATH": d}, timeout=60)
        assert out.stdout.strip() == "8", out.stderr


@pytest.fixture(autouse=True)
def _fresh_rate_limit(monkeypatch):
    from office_os import auth as _auth, tools as _tools
    monkeypatch.setattr(_tools, "_limiter", _auth.RateLimiter())
