"""Basic Office approvals: python3 office.pyz ask NAME "Question". Fixed; skipped until the command is there."""
import json
import sys
import types

import pytest

start = pytest.importorskip("office_os.basic.__main__")
if "asks" not in open(start.__file__, encoding="utf-8").read():
    pytest.skip("no ask command yet", allow_module_level=True)
from tests.test_accept_basic_start import go, world  # noqa: E402,F401


@pytest.fixture
def parts(world, monkeypatch):  # noqa: F811
    import office_os.basic as pkg
    world.reply, world.given = True, {}
    m = types.ModuleType("office_os.basic.asks")
    m.ask = lambda folder, agent, question, **kw: world.log.append(("ask", str(folder), agent, question)) or "id1"
    m.wait = lambda folder, i, timeout=None, **kw: world.log.append(("wait", i, timeout)) or world.reply
    m.waiting = lambda folder: [{"id": "id1", "agent": "Scout", "question": "Go?", "at": 1.0}]
    m.answer = lambda folder, i, yes, **kw: world.log.append(("answer", str(folder), i, yes))
    monkeypatch.setitem(sys.modules, m.__name__, m)
    monkeypatch.setattr(pkg, "asks", m, raising=False)
    old = pkg.server.make

    def make(board, port=0, read=None, answer=None):
        world.given.update(board=board, answer=answer)
        return old(board, port, read)
    monkeypatch.setattr(pkg.server, "make", make)
    return world


def test_yes_is_0_no_is_1_and_silence_is_3(parts):
    code, said, _ = go("ask", "Scout", "Send it?")
    assert code == 0 and parts.log == [("ask", parts.home, "Scout", "Send it?"), ("wait", "id1", None)] and "mine" in said
    parts.reply = False
    assert go("ask", "Scout", "Send it?")[0] == 1
    parts.reply = None
    assert go("ask", "Scout", "Send it?", "--timeout", "30")[0] == 3 and parts.log[-1] == ("wait", "id1", 30.0)
    assert go("ask", "Scout")[0] == 2 and go("ask", "Scout", "Go?", "--timeout", "soon")[0] == 2


def test_your_own_page_shows_and_takes_answers(parts):
    go("mine")
    assert parts.given["board"]()["asks"][0]["id"] == "id1"
    parts.given["answer"]("id1", True)
    assert parts.log[-1] == ("answer", parts.home, "id1", True)


def test_the_sample_office_can_be_answered_too(parts, monkeypatch):
    b = lambda at: {"title": "Sample office", "at": at, "log": [], "groups": [{"name": "G", "agents": [
        {"id": "di", "name": "Di", "state": "waiting", "question": "Publish?"}, {"id": "ed", "name": "Ed", "state": "idle", "question": ""}]}]}
    monkeypatch.setattr(sys.modules["office_os.basic.sample"], "board", b)
    go()
    board, answer = parts.given["board"], parts.given["answer"]
    assert [(a["id"], a["agent"], a["question"]) for a in board()["asks"]] == [("di", "Di", "Publish?")]
    answer("di", True)
    after = board()
    assert after["asks"] == [] and "You said yes to Di" in [x["text"] for x in after["log"]]
    assert not [x for x in parts.log if x[0] == "answer"], "the sample writes nothing"


def test_what_a_stranger_pastes_really_runs(parts, monkeypatch, tmp_path):
    f = tmp_path / "my files" / "office.pyz"
    monkeypatch.setattr(sys, "argv", [str(f)])
    said = go("claude-code")[1]
    cmd = json.loads(said[said.index("{"):said.rindex("}") + 1])["hooks"]
    import shlex
    assert shlex.split(cmd) == [sys.executable, str(f), "claude-code-hook"]
    assert "python3 office.pyz mine" in go()[1] and 'ask' in go("--help")[1]
