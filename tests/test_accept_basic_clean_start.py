"""The finish line: a stranger's clean computer, one file, one command, a live office in seconds. Fixed; skipped until every part is in."""
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

DIR = Path(__file__).resolve().parents[1] / "office_os" / "basic"
PARTS = ("__main__.py", "sample.py", "events.py", "asks.py", "watch.py", "terminal.py", "claude_code.py", "server.py", "page.html", "view.js", "draw.js", "pack.py")
if not all((DIR / p).exists() for p in PARTS):
    pytest.skip("not every part of Basic Office is in yet", allow_module_level=True)


def test_basic_stands_alone():
    """Nothing in the free part may lean on the rest of Office."""
    for f in DIR.glob("*.py"):
        text = f.read_text(encoding="utf-8")
        assert not re.search(r"from \.\.|import office_os|from office_os", text), f.name
        assert not re.search(r"urllib|http\.client|create_connection|smtplib|ftplib|xmlrpc", text), f"{f.name} may not send anything anywhere"


def test_a_stranger_sees_a_live_office(tmp_path):
    from office_os.basic import pack
    f = pack.one_file(DIR, tmp_path / "office.pyz")
    assert f.stat().st_size < 200_000
    env = {"PATH": os.environ.get("PATH", ""), "HOME": str(tmp_path), "PYTHONUNBUFFERED": "1", "SYSTEMROOT": os.environ.get("SYSTEMROOT", "")}
    p = subprocess.Popen([sys.executable, "-S", str(f), "--no-browser"], cwd=str(tmp_path), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        started, url = time.time(), ""
        while not url and time.time() - started < 10:
            m = re.search(r"http://127\.0\.0\.1:\d+/", p.stdout.readline())
            url = m[0] if m else ""
        get = lambda path: urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url + path, timeout=5).read()
        board = json.loads(get("api/state"))
        assert board["title"] == "Sample office" and len(board["groups"]) == 3 and b"view.js" in get("")
        assert time.time() - started < 10
    finally:
        p.kill()
        p.wait()
    run = subprocess.run([sys.executable, str(f), "watch", "Scout", "--", sys.executable, "-c", "print('hi')"],
                         cwd=str(tmp_path), env=env, capture_output=True, text=True, timeout=30)
    assert run.returncode == 0 and "hi" in run.stdout
    assert [x.name for x in tmp_path.iterdir() if x.name.startswith(".office")] == [".office-basic"]


# Waits for the job basic-ask-command: until __main__.py knows `ask ... --timeout`, this one step
# is expected to fail. The mark switches itself off when the command lands; then delete it.
@pytest.mark.xfail("--timeout" not in (DIR / "__main__.py").read_text(encoding="utf-8"),
                   reason="waits for the job basic-ask-command", strict=True)
def test_an_unanswered_ask_is_never_a_yes(tmp_path):
    from office_os.basic import pack
    f = pack.one_file(DIR, tmp_path / "office.pyz")
    env = {"PATH": os.environ.get("PATH", ""), "HOME": str(tmp_path), "PYTHONUNBUFFERED": "1", "SYSTEMROOT": os.environ.get("SYSTEMROOT", "")}
    ask = subprocess.run([sys.executable, str(f), "ask", "Scout", "Go?", "--timeout", "1"], cwd=str(tmp_path), env=env,
                         capture_output=True, text=True, timeout=30)
    assert ask.returncode == 3, "nobody answered, so it's never a yes: " + ask.stderr
    assert [x.name for x in tmp_path.iterdir() if x.name.startswith(".office")] == [".office-basic"]
