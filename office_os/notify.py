"""Desktop notices for what needs the owner: new Duet requests, fresh failures, stuck tasks.

`python3 -m office_os notify` checks once and shows a notice for each item it
hasn't shown before; `--every 300` keeps checking. Seen items are kept in
<state>/notified.json, so a request is announced once, not every run.

On macOS a notice goes through `osascript` (Notification Center). The title and
text go in as arguments to the script, never into the script itself, so nothing
from the brain can run as AppleScript. Elsewhere, or with --print, notices are
printed instead. Nothing here writes to the brain or the mini worker.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Callable, Dict, List, Optional

from .config import Settings
from .status import needs_you

MAX_PER_RUN = 3
KEEP = 500
SCRIPT = ["on run argv",
          "display notification (item 2 of argv) with title (item 1 of argv)",
          "end run"]

Notice = Dict[str, str]
Sender = Callable[[str, str], None]


def _short(text: str, n: int = 140) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


def items(settings: Settings, now: Optional[float] = None) -> List[Notice]:
    """Everything waiting on the owner right now, each with a stable key."""
    n = needs_you(settings, now=now)
    out: List[Notice] = []
    for a in n["approvals"]:
        out.append({"key": f"approval:{a['id']}", "title": f"Duet request #{a['id']}",
                    "text": _short(f"{a.get('summary', '')} (asked by {a.get('requested_by') or 'an agent'})")})
    for t in n["failed_last_24h"]:
        out.append({"key": f"failed:{t['task_id']}:{t.get('updated_at')}",
                    "title": "Task failed", "text": _short(f"{t['title']} ({t.get('assigned_to') or 'unassigned'})")})
    for t in n["stuck"]:
        out.append({"key": f"stuck:{t['task_id']}", "title": "Task stuck",
                    "text": _short(f"{t['title']} has been in progress for hours ({t.get('assigned_to') or 'unassigned'})")})
    return out


def _state_path(settings: Settings):
    return settings.state / "notified.json"


def load_seen(settings: Settings) -> List[str]:
    try:
        data = json.loads(_state_path(settings).read_text())
        return [str(k) for k in data.get("seen", [])] if isinstance(data, dict) else []
    except (OSError, ValueError):
        return []


def save_seen(settings: Settings, seen: List[str]) -> None:
    path = _state_path(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".notified.")
    try:
        with os.fdopen(fd, "w") as fh:
            json.dump({"seen": seen[-KEEP:], "updated_at": time.time()}, fh)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def macos_sender(title: str, text: str) -> None:
    cmd = ["osascript"]
    for line in SCRIPT:
        cmd += ["-e", line]
    subprocess.run(cmd + [title, text], check=False, timeout=10,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def print_sender(title: str, text: str) -> None:
    print(f"{title}: {text}", flush=True)


def default_sender() -> Sender:
    return macos_sender if sys.platform == "darwin" and shutil.which("osascript") else print_sender


def run_once(settings: Settings, send: Optional[Sender] = None, dry_run: bool = False,
             now: Optional[float] = None) -> List[Notice]:
    """Show what's new since last time. Returns the new items (shown or not)."""
    send = send or default_sender()
    seen = load_seen(settings)
    seen_set = set(seen)
    fresh = [i for i in items(settings, now=now) if i["key"] not in seen_set]
    if dry_run:
        return fresh
    for item in fresh[:MAX_PER_RUN]:
        send(item["title"], item["text"])
    if len(fresh) > MAX_PER_RUN:
        send("Office OS", f"{len(fresh) - MAX_PER_RUN} more things need you. "
                          "Run `python3 -m office_os needs-you` to see them all.")
    if fresh:
        save_seen(settings, seen + [i["key"] for i in fresh])
    return fresh


def loop(settings: Settings, every: float, send: Optional[Sender] = None) -> None:  # pragma: no cover
    every = max(30.0, float(every))
    while True:
        try:
            run_once(settings, send)
        except Exception as exc:  # keep watching even if one check fails
            sys.stderr.write(f"office-os notify: {exc}\n")
        time.sleep(every)
