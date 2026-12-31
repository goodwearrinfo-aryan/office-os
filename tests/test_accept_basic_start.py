"""Basic Office: the one command. Fixed; skipped until it's written."""
import json
import sys
import types

import pytest

start = pytest.importorskip("office_os.basic.__main__")


class Fake:
    server_address = ("127.0.0.1", 4747)

    def __init__(self, log):
        self.log = log

    def serve_forever(self):
        self.log.append("served")
        raise KeyboardInterrupt

    def server_close(self):
        self.log.append("closed")


@pytest.fixture
def world(monkeypatch, tmp_path):
    import office_os.basic as pkg
    log, busy = [], set()

    def make(board, port=0, read=None, answer=None):
        if port in busy:
            raise OSError("in use")
        log.append(("board", board(), port))
        return Fake(log)
    parts = {"sample": {"board": lambda at: {"title": "Sample office", "at": at}},
             "events": {"board": lambda folder, now=None: {"title": "Your agents", "folder": str(folder)}},
             "server": {"make": make}, "watch": {"run": lambda f, n, c, out=None, group="Your agents": log.append(("watch", str(f), n, c)) or 5},
             "claude_code": {"settings": lambda cmd: {"hooks": cmd}, "main": lambda f, stdin: log.append(("hook", str(f))) or 0}}
    for name, attrs in parts.items():
        m = types.ModuleType("office_os.basic." + name)
        m.__dict__.update(attrs)
        monkeypatch.setitem(sys.modules, m.__name__, m)
        monkeypatch.setattr(pkg, name, m, raising=False)
    monkeypatch.setenv("OFFICE_BASIC_HOME", str(tmp_path))
    return types.SimpleNamespace(log=log, busy=busy, home=str(tmp_path))


def go(*argv):
    said, opened = [], []
    code = start.main(list(argv), out=said.append, open_page=opened.append)
    return code, "\n".join(map(str, said)), opened


def test_no_words_at_all_starts_the_sample_office(world):
    code, said, opened = go()
    assert code == 0 and world.log[0][1]["title"] == "Sample office" and world.log[1:] == ["served", "closed"]
    assert opened == ["http://127.0.0.1:4747/"] and "http://127.0.0.1:4747/" in said and "Ctrl+C" in said and "sample" in said.lower()


def test_a_busy_port_and_no_browser(world):
    world.busy.update({4747, 4748})
    assert go("--no-browser")[2] == [] and world.log[0][2] == 4749
    world.log.clear()
    assert go("--port", "4748")[0] == 1 and "4748" in go("--port", "4748")[1] and world.log == []


def test_your_own_agents(world):
    assert go("mine")[0] == 0 and {k: v for k, v in world.log[0][1].items() if k != "asks"} == {"title": "Your agents", "folder": world.home}
    world.log.clear()
    assert go("watch", "Scout", "--", "python3", "bot.py", "--port", "9")[0] == 5
    assert world.log == [("watch", world.home, "Scout", ["python3", "bot.py", "--port", "9"])]
    code, said, _ = go("watch", "Scout")
    assert code == 2 and 'watch "Scout" -- python3 my_agent.py' in said


def test_claude_code(world):
    code, said, _ = go("claude-code")
    assert code == 0 and ".claude/settings.json" in said
    body = json.loads(said[said.index("{"):said.rindex("}") + 1])
    assert body["hooks"].endswith("claude-code-hook") and go("claude-code-hook")[1] == "" and ("hook", world.home) in world.log


def test_help_and_version(world):
    code, said, _ = go("--help")
    assert code == 0 and all(w in said for w in ("mine", "watch", "claude-code", "--no-browser")) and world.log == []
    assert go("--version") == (0, "Basic Office 0.1.0", []) and go("dance")[0] == 2
