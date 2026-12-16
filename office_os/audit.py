"""Audit log: one JSON line per tool call, at <state>/audit.jsonl.

Each line says when, who (the token name), over which transport, which tool,
the arguments (long text cut short), whether it worked, and how long it took.
Tokens are never written. The file rolls over to audit.jsonl.1 at 5 MB.
A failure to log never breaks the call itself: it goes to stderr instead.
"""
from __future__ import annotations

import json
import os
import sys
import threading
import time
from collections import deque
from typing import Any, Dict, List, Optional

from .config import Settings

MAX_BYTES = 5 * 1024 * 1024
MAX_FIELD = 200
SECRET_KEYS = {"token", "password", "passphrase", "secret", "authorization"}
_lock = threading.Lock()


def _clean(value: Any) -> Any:
    if isinstance(value, str):
        return value if len(value) <= MAX_FIELD else value[:MAX_FIELD] + "..."
    if isinstance(value, dict):
        return {k: ("[hidden]" if str(k).lower() in SECRET_KEYS else _clean(v))
                for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(v) for v in value[:20]]
    return value


def record(settings: Settings, who: str, via: str, tool: str, args: Dict[str, Any],
           ok: bool, error: Optional[str] = None, ms: Optional[float] = None,
           now: Optional[float] = None) -> None:
    entry = {"ts": time.time() if now is None else now, "who": who, "via": via,
             "tool": tool, "args": _clean(args or {}), "ok": ok}
    if error:
        entry["error"] = _clean(error)
    if ms is not None:
        entry["ms"] = round(ms, 1)
    line = json.dumps(entry, default=str) + "\n"
    path = settings.audit_log
    try:
        with _lock:
            path.parent.mkdir(parents=True, exist_ok=True)
            try:
                if path.stat().st_size > MAX_BYTES:
                    os.replace(path, path.with_name(path.name + ".1"))
            except FileNotFoundError:
                pass
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            with os.fdopen(fd, "a") as fh:
                fh.write(line)
    except OSError as exc:
        sys.stderr.write(f"office-os: audit log write failed: {exc}\n")


def recent(settings: Settings, limit: int = 50, tool: Optional[str] = None) -> List[Dict[str, Any]]:
    """Newest first."""
    limit = max(1, min(int(limit), 1000))
    keep: deque = deque(maxlen=limit)
    try:
        with open(settings.audit_log) as fh:
            for raw in fh:
                try:
                    entry = json.loads(raw)
                except ValueError:
                    continue
                if tool and entry.get("tool") != tool:
                    continue
                keep.append(entry)
    except FileNotFoundError:
        return []
    return list(reversed(keep))
