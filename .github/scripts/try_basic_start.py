"""Try Basic Office the way a stranger does: one file, an empty home folder, one command. Works on Linux, Mac and Windows."""
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path


def main(one_file: str) -> int:
    """Start the sample office, read its page, then put one command on the board."""
    home = Path(tempfile.mkdtemp())
    env = dict(os.environ, HOME=str(home), USERPROFILE=str(home), PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
    run = [sys.executable, str(Path(one_file).resolve())]
    began, found = time.time(), []
    office = subprocess.Popen(run + ["--no-browser"], cwd=home, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

    def listen() -> None:
        for line in office.stdout:
            print("  " + line.rstrip(), flush=True)
            found.extend(re.findall(r"http://127\.0\.0\.1:\d+/", line))

    threading.Thread(target=listen, daemon=True).start()
    try:
        while not found and office.poll() is None and time.time() - began < 20:
            time.sleep(0.02)
        assert found, "no address came within 20 seconds"
        get = urllib.request.build_opener(urllib.request.ProxyHandler({})).open
        board = json.loads(get(found[0] + "api/state", timeout=5).read())
        assert b"view.js" in get(found[0], timeout=5).read() and len(board["groups"]) == 3
        print(f"{sys.platform}, Python {sys.version.split()[0]}: {board['title']} is live after {time.time() - began:.2f} s")
    finally:
        office.kill()
        office.wait()
    assert not list(home.iterdir()), "the sample office left files behind"
    watched = subprocess.run(run + ["watch", "Scout", "--", sys.executable, "-c", "print('hi')"], cwd=home, env=env,
                             capture_output=True, text=True, timeout=30)
    print("watch:", watched.returncode, watched.stdout.strip(), watched.stderr.strip())
    assert watched.returncode == 0 and "hi" in watched.stdout
    assert [x.name for x in home.iterdir()] == [".office-basic"], [x.name for x in home.iterdir()]
    hooks = subprocess.run(run + ["claude-code"], cwd=home, env=env, capture_output=True, text=True, timeout=30).stdout
    command = json.loads(hooks[hooks.index("{"):])["hooks"]["SessionStart"][0]["hooks"][0]["command"]
    event = json.dumps({"session_id": "abc", "hook_event_name": "UserPromptSubmit", "prompt": "fix it", "cwd": str(home)})
    hooked = subprocess.run(command, shell=True, cwd=home, env=env, input=event, capture_output=True, text=True, timeout=30)
    print("Claude Code line:", hooked.returncode, hooked.stderr.strip())
    assert hooked.returncode == 0 and "Claude Code" in (home / ".office-basic" / "events.jsonl").read_text(encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
