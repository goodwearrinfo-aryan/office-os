"""Audit log: one JSON line per tool call, at <state>/audit.jsonl.

Each line says when, who (the token name or the signed-in email), over which
transport, which tool, the arguments (long text cut short), whether it worked,
and how long it took. Tokens and secrets are never written.

Tamper evidence: every line carries `prev` (the hash of the line before it)
and `hash` (SHA-256 over the line's own fields and `prev`). Editing or
deleting a line breaks the chain from there on; `audit verify` finds where.
Lines written before the chain existed are counted as legacy and chained onto.

Rotation and retention: at 5 MB the log moves to audit-<UTC time>.jsonl in the
same folder and a new one starts, continuing the chain. Rotated files older
than OFFICE_OS_AUDIT_RETAIN_DAYS (default 365; 0 keeps them forever) are
deleted at rotation time. `audit export` reads every file, oldest first.

A failure to log never breaks the call itself: it goes to stderr instead.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import sys
import threading
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

from .config import Settings

try:  # Unix: lock across processes (the MCP stdio server and the HTTP server)
    import fcntl
except ImportError:  # pragma: no cover - Windows
    fcntl = None

MAX_BYTES = 5 * 1024 * 1024
MAX_FIELD = 200
SECRET_KEYS = {"token", "password", "passphrase", "secret", "authorization", "cookie"}
GENESIS = "0" * 64
ARCHIVE_GLOB = "audit-*.jsonl"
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


def entry_hash(entry: Dict[str, Any]) -> str:
    body = {k: v for k, v in entry.items() if k != "hash"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, default=str,
                                     separators=(",", ":")).encode()).hexdigest()


def _line_hash(raw: str) -> str:
    """What the next line's `prev` must be: the line's own hash, or for a legacy
    line without one, the SHA-256 of its text."""
    try:
        entry = json.loads(raw)
    except ValueError:
        entry = None
    if isinstance(entry, dict) and isinstance(entry.get("hash"), str):
        return entry["hash"]
    return hashlib.sha256(raw.strip().encode()).hexdigest()


def _last_line(path: Path) -> Optional[str]:
    try:
        with open(path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            block = min(size, 65536)
            while True:
                fh.seek(size - block)
                lines = [ln for ln in fh.read(block).splitlines() if ln.strip()]
                if len(lines) >= 2 or block == size:
                    return lines[-1].decode(errors="replace") if lines else None
                block = min(size, block * 4)
    except FileNotFoundError:
        return None


def files(settings: Settings) -> List[Path]:
    """Every audit file, oldest first: the legacy .1, the rotated ones, the live one."""
    folder = settings.audit_log.parent
    out: List[Path] = []
    legacy = settings.audit_log.with_name(settings.audit_log.name + ".1")
    if legacy.exists():
        out.append(legacy)
    out.extend(sorted(folder.glob(ARCHIVE_GLOB)))
    if settings.audit_log.exists():
        out.append(settings.audit_log)
    return out


def _prev_hash(settings: Settings) -> str:
    for path in reversed(files(settings)):
        raw = _last_line(path)
        if raw:
            return _line_hash(raw)
    return GENESIS


def _rotate(settings: Settings, now: float) -> None:
    path = settings.audit_log
    stamp = datetime.fromtimestamp(now, timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    os.replace(path, path.with_name(f"audit-{stamp}.jsonl"))
    days = settings.audit_retain_days
    if days and days > 0:
        cutoff = now - days * 86400
        for old in path.parent.glob(ARCHIVE_GLOB):
            try:
                if old.stat().st_mtime < cutoff:
                    old.unlink()
            except OSError:
                pass


class _FileLock:
    def __init__(self, path: Path):
        self.path = path
        self.fd: Optional[int] = None

    def __enter__(self):
        if fcntl is not None:
            self.fd = os.open(self.path, os.O_WRONLY | os.O_CREAT, 0o600)
            fcntl.flock(self.fd, fcntl.LOCK_EX)
        return self

    def __exit__(self, *exc):
        if self.fd is not None:
            fcntl.flock(self.fd, fcntl.LOCK_UN)
            os.close(self.fd)


def record(settings: Settings, who: str, via: str, tool: str, args: Dict[str, Any],
           ok: bool, error: Optional[str] = None, ms: Optional[float] = None,
           now: Optional[float] = None) -> None:
    now = time.time() if now is None else now
    entry: Dict[str, Any] = {"ts": now, "who": who, "via": via,
                             "tool": tool, "args": _clean(args or {}), "ok": ok}
    if error:
        entry["error"] = _clean(error)
    if ms is not None:
        entry["ms"] = round(ms, 1)
    path = settings.audit_log
    try:
        with _lock:
            path.parent.mkdir(parents=True, exist_ok=True)
            with _FileLock(path.with_name("audit.lock")):
                try:
                    if path.stat().st_size > MAX_BYTES:
                        _rotate(settings, now)
                except FileNotFoundError:
                    pass
                entry["prev"] = _prev_hash(settings)
                entry["hash"] = entry_hash(entry)
                line = json.dumps(entry, default=str) + "\n"
                fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
                with os.fdopen(fd, "a") as fh:
                    fh.write(line)
    except OSError as exc:
        sys.stderr.write(f"office-os: audit log write failed: {exc}\n")


def recent(settings: Settings, limit: int = 50, tool: Optional[str] = None) -> List[Dict[str, Any]]:
    """Newest first, from the live file."""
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


def _raw_lines(settings: Settings) -> Iterator[str]:
    for path in files(settings):
        try:
            with open(path) as fh:
                for raw in fh:
                    if raw.strip():
                        yield raw.rstrip("\n")
        except FileNotFoundError:
            continue


def entries(settings: Settings, since: Optional[float] = None, until: Optional[float] = None,
            tool: Optional[str] = None, who: Optional[str] = None) -> Iterator[Dict[str, Any]]:
    """Every entry across all files, oldest first, filtered."""
    for raw in _raw_lines(settings):
        try:
            e = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(e, dict):
            continue
        ts = e.get("ts") or 0
        if since is not None and ts < since:
            continue
        if until is not None and ts >= until:
            continue
        if tool and e.get("tool") != tool:
            continue
        if who and e.get("who") != who:
            continue
        yield e


CSV_FIELDS = ["time_utc", "ts", "who", "via", "tool", "ok", "error", "ms", "args", "hash"]


def export(settings: Settings, fmt: str = "jsonl", **filters: Any) -> str:
    """The filtered log as JSON lines or CSV (for a SIEM or an auditor)."""
    fmt = (fmt or "jsonl").lower()
    if fmt not in ("jsonl", "csv"):
        raise ValueError("format is jsonl or csv")
    rows = entries(settings, **filters)
    if fmt == "jsonl":
        return "".join(json.dumps(e, default=str) + "\n" for e in rows)
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=CSV_FIELDS, extrasaction="ignore")
    w.writeheader()
    for e in rows:
        ts = e.get("ts") or 0
        w.writerow({
            "time_utc": datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="seconds"),
            "ts": ts, "who": e.get("who"), "via": e.get("via"), "tool": e.get("tool"),
            "ok": e.get("ok"), "error": e.get("error", ""), "ms": e.get("ms", ""),
            "args": json.dumps(e.get("args", {}), sort_keys=True, default=str),
            "hash": e.get("hash", ""),
        })
    return buf.getvalue()


def verify(settings: Settings) -> Dict[str, Any]:
    """Walk the chain across every file. ok is False at the first break."""
    prev_raw: Optional[str] = None
    count = chained = legacy = 0
    pruned_head = False
    for raw in _raw_lines(settings):
        count += 1
        try:
            e = json.loads(raw)
        except ValueError:
            e = None
        if not isinstance(e, dict) or "hash" not in e:
            if chained:
                return {"ok": False, "entries": count, "chained": chained, "legacy": legacy,
                        "broken_at": count, "reason": "a line without a hash after the chain began"}
            legacy += 1
            prev_raw = raw
            continue
        if prev_raw is None and e.get("prev") != GENESIS:
            # Older files were deleted by the retention rule: the chain starts here.
            pruned_head = True
        elif e.get("prev") != (GENESIS if prev_raw is None else _line_hash(prev_raw)):
            return {"ok": False, "entries": count, "chained": chained, "legacy": legacy,
                    "broken_at": count, "ts": e.get("ts"),
                    "reason": "prev doesn't match the line before: a line was removed or changed"}
        if entry_hash(e) != e.get("hash"):
            return {"ok": False, "entries": count, "chained": chained, "legacy": legacy,
                    "broken_at": count, "ts": e.get("ts"),
                    "reason": "the line's hash doesn't match its contents: it was edited"}
        chained += 1
        prev_raw = raw
    out = {"ok": True, "entries": count, "chained": chained, "legacy": legacy}
    if pruned_head:
        out["note"] = "the oldest entries were removed by the retention rule; checked from there"
    return out
