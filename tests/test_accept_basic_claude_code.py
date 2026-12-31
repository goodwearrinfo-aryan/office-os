"""Basic Office: Claude Code sessions on the live page. Fixed; skipped until it's written."""
import io
import json
import sys
import types

import pytest

cc = pytest.importorskip("office_os.basic.claude_code")


@pytest.fixture
def notes(monkeypatch):
    got = []
    fake = types.ModuleType("office_os.basic.events")
    fake.add = lambda folder, agent, state, **kw: got.append(dict(kw, agent=agent, state=state))
    import office_os.basic as pkg
    monkeypatch.setitem(sys.modules, "office_os.basic.events", fake)
    monkeypatch.setattr(pkg, "events", fake, raising=False)
    return got


def hook(name, **kw):
    return dict({"session_id": "abcd1234-ffff", "cwd": "/home/me/shop-site", "hook_event_name": name}, **kw)


CASES = [("SessionStart", {}, "idle", "Ready"), ("UserPromptSubmit", {"prompt": "PRIVATE"}, "working", "Started on your message"),
         ("PreToolUse", {"tool_name": "Bash", "tool_input": {"command": "PRIVATE"}}, "working", "Using Bash"),
         ("Notification", {"message": "PRIVATE"}, "waiting", "Waiting for you"),
         ("Stop", {"last_assistant_message": "PRIVATE"}, "idle", "Finished its turn"), ("SessionEnd", {}, "idle", "Closed")]


@pytest.mark.parametrize("name,extra,state,line", CASES)
def test_each_event(tmp_path, notes, name, extra, state, line):
    cc.note(tmp_path, hook(name, **extra))
    n = notes[-1]
    assert (n["agent"], n["state"], n["line"], n["group"]) == ("shop-site abcd", state, line, "Claude Code")
    assert bool(n.get("question")) == (state == "waiting")
    assert "PRIVATE" not in json.dumps(notes)


def test_a_helper_is_its_own_agent(tmp_path, notes):
    cc.note(tmp_path, hook("SubagentStart", agent_id="99ee77", agent_type="Explore"))
    assert notes[0]["agent"] == "shop-site abcd" and notes[0]["to"] == "Explore 99ee"
    assert notes[1]["agent"] == "Explore 99ee" and notes[1]["state"] == "working"
    cc.note(tmp_path, hook("PreToolUse", agent_id="99ee77", agent_type="Explore", tool_name="Read"))
    assert notes[-1]["agent"] == "Explore 99ee"
    cc.note(tmp_path, hook("SubagentStop", agent_id="99ee77", agent_type="Explore"))
    assert notes[-1]["agent"] == "Explore 99ee" and notes[-1]["state"] == "idle"


def test_it_never_gets_in_the_way(tmp_path, notes, capsys):
    for text in ("", "not json", "[1]", json.dumps(hook("SomethingNew")), json.dumps({"hook_event_name": "Stop"})):
        assert cc.main(tmp_path, io.StringIO(text)) == 0
    sys.modules["office_os.basic.events"].add = None
    assert cc.main(tmp_path, io.StringIO(json.dumps(hook("Stop")))) == 0
    assert capsys.readouterr() == ("", "")


def test_the_settings_to_paste():
    s = cc.settings("python3 office.pyz claude-code-hook")
    want = {"SessionStart", "UserPromptSubmit", "PreToolUse", "Notification", "SubagentStart", "SubagentStop", "Stop", "SessionEnd"}
    assert set(s["hooks"]) == want
    for groups in s["hooks"].values():
        assert groups == [{"hooks": [{"type": "command", "command": "python3 office.pyz claude-code-hook", "async": True}]}]
