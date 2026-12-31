"""Basic Office: an agent that needs a real terminal, like Claude Code or Codex. Fixed; skipped until it's written."""
import os
import sys
import types

import pytest

terminal = pytest.importorskip("office_os.basic.terminal")


@pytest.fixture
def notes(monkeypatch):
    got = []
    fake = types.ModuleType("office_os.basic.events")
    fake.add = lambda folder, agent, state, **kw: got.append(dict(kw, agent=agent, state=state))
    import office_os.basic as pkg
    monkeypatch.setitem(sys.modules, "office_os.basic.events", fake)
    monkeypatch.setattr(pkg, "events", fake, raising=False)
    return got


def spawner(chunks, status, passed):
    """Stands in for pty.spawn(command, master_read): gives the program's bytes and returns how it ended."""
    def spawn(command, master_read):
        for c in chunks:
            r, w = os.pipe()
            os.write(w, c)
            os.close(w)
            passed.append(master_read(r))
            os.close(r)
        return status
    return spawn


def test_the_terminal_is_untouched_and_the_page_follows(tmp_path, notes):
    passed, clock = [], iter(range(0, 1000, 5))
    chunks = [b"\x1b[1mReading\x1b[0m files\r\n", "Caf\u00e9 \xe2".encode()[:7], b"\x1b]0;title\x07\x1b[2K\r\n"]
    code = terminal.run(tmp_path, "Codex", ["codex"], spawn=spawner(chunks, 0, passed), clock=lambda: float(next(clock)))
    assert code == 0 and passed == chunks, "every byte goes through as it came"
    assert notes[0]["state"] == "working" and notes[0]["task"] == "codex" and notes[1]["line"] == "Reading files"
    assert not any("\x1b" in str(n) or "\x07" in str(n) for n in notes)
    assert (notes[-1]["state"], notes[-1]["line"]) == ("idle", "Finished")


def test_a_busy_terminal_notes_at_most_one_line_a_second(tmp_path, notes):
    terminal.run(tmp_path, "Codex", ["codex"], spawn=spawner([b"line %d\n" % i for i in range(50)], 0, []), clock=lambda: 7.0)
    assert len(notes) <= 4


def test_how_it_ended(tmp_path, notes):
    assert terminal.run(tmp_path, "A", ["a"], spawn=spawner([], 3 << 8, [])) == 3
    assert notes[-1]["state"] == "failed" and notes[-1]["line"] == "Stopped with code 3"

    def missing(command, master_read):
        raise FileNotFoundError(command[0])
    assert terminal.run(tmp_path, "A", ["nope"], spawn=missing) == 127 and notes[-1]["state"] == "failed"
    with pytest.raises(ValueError):
        terminal.run(tmp_path, "A", [])
