"""Hand work to the brain and to the mini worker through their file inboxes.

Office OS does not write the brain database. Both receivers already take
work from a folder, so that is the only way in:

* Brain: a markdown file in brain/inbox/. The brain's inbox agent reads the
  first `# Title` line as the title and a leading `[category]` on the first
  body line as the category, then queues the task.
* Mini worker: one JSON file per task in ~/ai-office/data/office-inbox, with
  {"id", "type", "prompt", "from", "sent_at"} and optional "priority" (1-5),
  "repeat" ("hourly"|"daily"|"weekly") and "chain" (an earlier task id).
  The worker answers in office-outbox/<id>.json.

Every write is a temp file plus os.replace, so a reader never sees half a
file. A STOP file in the mini root means the worker is paused; submitting
still works, but the result says so.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from .config import Settings

SENDER = "office-os"
SLUG = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")
TASK_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
REPEATS = ("hourly", "daily", "weekly")
MAX_TITLE = 120
MAX_TEXT = 4000


class BridgeError(ValueError):
    """The request was refused before anything was written."""


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _atomic_write(path: Path, data: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", suffix=".part", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w") as fh:
            fh.write(data)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _clean_line(text: str, limit: int) -> str:
    text = " ".join(str(text or "").split())
    return text[:limit]


def _new_id(prefix: str) -> str:
    return f"{prefix}-{datetime.now(timezone.utc):%Y%m%d%H%M%S}-{secrets.token_hex(3)}"


# --- brain -------------------------------------------------------------------

def submit_brain_task(settings: Settings, title: str, body: str = "",
                      category: str = "general") -> Dict[str, Any]:
    title = _clean_line(title, MAX_TITLE)
    if not title:
        raise BridgeError("title is required")
    category = (category or "general").strip().lower()
    if not SLUG.match(category):
        raise BridgeError("category must be a short lowercase word, like audit or fix")
    body = str(body or "").strip()[:MAX_TEXT] or title
    # A body line starting with '#' would be taken as the title by the brain.
    body = "\n".join(("\\" + ln) if ln.startswith("#") else ln for ln in body.splitlines())

    file_id = _new_id("os")
    path = settings.brain_inbox / f"{file_id}.md"
    text = f"# {title}\n\n[{category}] {body}\n\n_from {SENDER} at {_now_iso()}_\n"
    _atomic_write(path, text)
    return {"receiver": "brain", "file": str(path), "title": title, "category": category}


def pending_brain_files(settings: Settings) -> List[str]:
    if not settings.brain_inbox.is_dir():
        return []
    return sorted(p.name for p in settings.brain_inbox.glob("*.md") if p.is_file())


# --- mini worker -------------------------------------------------------------

def submit_mini_task(settings: Settings, prompt: str, task_type: str = "analysis",
                     priority: int = 3, repeat: Optional[str] = None,
                     chain: Optional[str] = None,
                     task_id: Optional[str] = None) -> Dict[str, Any]:
    prompt = str(prompt or "").strip()
    if not prompt:
        raise BridgeError("prompt is required")
    if len(prompt) > MAX_TEXT:
        raise BridgeError(f"prompt is longer than {MAX_TEXT} characters")
    task_type = (task_type or "analysis").strip().lower()
    if not SLUG.match(task_type):
        raise BridgeError("type must be a short lowercase word, like analysis or summary")
    try:
        priority = int(priority)
    except (TypeError, ValueError):
        raise BridgeError("priority must be a number from 1 (urgent) to 5")
    if not 1 <= priority <= 5:
        raise BridgeError("priority must be a number from 1 (urgent) to 5")
    if repeat is not None and repeat not in REPEATS:
        raise BridgeError(f"repeat must be one of {', '.join(REPEATS)}")
    if chain is not None and not TASK_ID.match(chain):
        raise BridgeError("chain must be an existing task id")
    task_id = task_id or _new_id("os")
    if not TASK_ID.match(task_id):
        raise BridgeError("id may use letters, digits, dot, dash and underscore only")

    path = settings.mini_inbox / f"{task_id}.json"
    if path.exists() or (settings.mini_outbox / f"{task_id}.json").exists():
        raise BridgeError(f"a task with id {task_id} already exists")

    task: Dict[str, Any] = {
        "id": task_id, "type": task_type, "prompt": prompt,
        "from": SENDER, "sent_at": _now_iso(), "priority": priority,
    }
    if repeat:
        task["repeat"] = repeat
    if chain:
        task["chain"] = chain
    _atomic_write(path, json.dumps(task, indent=2) + "\n")
    return {
        "receiver": "mini", "id": task_id, "file": str(path),
        "worker_paused": settings.mini_stop_file.exists(),
    }


def mini_result(settings: Settings, task_id: str) -> Dict[str, Any]:
    if not TASK_ID.match(task_id or ""):
        raise BridgeError("not a valid task id")
    answer = settings.mini_outbox / f"{task_id}.json"
    if answer.is_file():
        try:
            data = json.loads(answer.read_text())
        except (OSError, ValueError):
            return {"id": task_id, "state": "unreadable"}
        result: Dict[str, Any] = {"id": task_id, "state": data.get("status", "answered"),
                                  "answer": data}
        full = settings.mini_results / f"{task_id}.md"
        if full.is_file():
            try:
                result["text"] = full.read_text()[:20000]
            except OSError:
                pass
        return result
    if (settings.mini_inbox / f"{task_id}.json").is_file():
        return {"id": task_id, "state": "waiting",
                "worker_paused": settings.mini_stop_file.exists()}
    return {"id": task_id, "state": "unknown"}


def mini_queue(settings: Settings, limit: int = 50) -> Dict[str, Any]:
    def listing(folder: Path) -> List[Path]:
        if not folder.is_dir():
            return []
        return sorted((p for p in folder.glob("*.json") if p.is_file()),
                      key=lambda p: p.stat().st_mtime, reverse=True)

    waiting = listing(settings.mini_inbox)
    answered = listing(settings.mini_outbox)
    recent = []
    for p in answered[:limit]:
        try:
            data = json.loads(p.read_text())
        except (OSError, ValueError):
            data = {"id": p.stem, "status": "unreadable"}
        recent.append({k: data.get(k) for k in ("id", "status", "type", "finished_at", "model")})
    return {
        "paused": settings.mini_stop_file.exists(),
        "waiting": len(waiting),
        "waiting_ids": [p.stem for p in waiting[:limit]],
        "answered": len(answered),
        "recent": recent,
    }
