"""Basic Office: run your own agent and see it live. Fixed; skipped until it's written."""
import io
import sys
import types

import pytest

watch = pytest.importorskip("office_os.basic.watch")


@pytest.fixture
def notes(monkeypatch):
    got = []
    fake = types.ModuleType("office_os.basic.events")
    fake.add = lambda folder, agent, state, **kw: got.append(dict(kw, folder=folder, agent=agent, state=state))
    import office_os.basic as pkg
    monkeypatch.setitem(sys.modules, "office_os.basic.events", fake)
    monkeypatch.setattr(pkg, "events", fake, raising=False)
    return got


def test_a_good_run(tmp_path, notes):
    out = io.StringIO()
    code = watch.run(tmp_path, "Scout", [sys.executable, "-c", "print('one'); print('two')"], out=out)
    assert code == 0 and out.getvalue().splitlines() == ["one", "two"]
    assert notes[0]["state"] == "working" and notes[0]["agent"] == "Scout" and notes[0]["task"]
    assert [n["line"] for n in notes if n["state"] == "working" and n.get("line")] == ["one", "two"]
    assert notes[-1]["state"] == "idle" and notes[-1]["line"] == "Finished"


def test_a_failed_run_keeps_its_exit_code(tmp_path, notes):
    out = io.StringIO()
    code = watch.run(tmp_path, "Scout", [sys.executable, "-c", "import sys; print('no', file=sys.stderr); sys.exit(3)"], out=out)
    assert code == 3 and "no" in out.getvalue()
    assert notes[-1]["state"] == "failed" and notes[-1]["line"] == "Stopped with code 3"


def test_a_command_that_is_not_there(tmp_path, notes):
    out = io.StringIO()
    assert watch.run(tmp_path, "Scout", ["no-such-program-here"], out=out) == 127
    assert "no-such-program-here wasn't found" in out.getvalue() and notes[-1]["state"] == "failed"
    with pytest.raises(ValueError):
        watch.run(tmp_path, "Scout", [])


def test_never_a_shell(tmp_path, notes):
    out = io.StringIO()
    watch.run(tmp_path, "Scout", [sys.executable, "-c", "import sys; print(sys.argv[1])", "a; echo b && $HOME"], out=out)
    assert out.getvalue().strip() == "a; echo b && $HOME"
    assert "shell=True" not in open(watch.__file__, encoding="utf-8").read()
