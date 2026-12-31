from __future__ import annotations

import hashlib
import json
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional


class Audit:
    """Append-only audit log with chained SHA-256 hashes."""

    _TOKEN_RE = re.compile(
        r'(nvapi-[\w-]+|ghp_[\w-]+|github_pat_[\w-]+|hf_[\w-]+|sk-[\w-]+)'
    )
    _GENESIS = "0" * 64

    def __init__(self, path: Path, clock: Optional[callable] = None) -> None:
        self.path = Path(path)
        self.clock = clock or time.time
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _sanitize(self, text: str) -> str:
        """Hide tokens and truncate to 300 chars."""
        text = self._TOKEN_RE.sub('[hidden]', text)
        return text[:300]

    def _line_content(self, ts: float, bot: str, action: str, target: str, result: str) -> Dict[str, Any]:
        """Build the JSON-serialisable content for one line (without hashes)."""
        return {
            "ts": ts,
            "bot": self._sanitize(bot),
            "action": self._sanitize(action),
            "target": self._sanitize(target),
            "result": self._sanitize(result),
        }

    def _hash(self, prev_hash: str, content: Dict[str, Any]) -> str:
        """SHA-256 of previous hash + canonical JSON of content."""
        canon = json.dumps(content, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256((prev_hash + canon).encode()).hexdigest()

    def _last_hash(self) -> str:
        """Return hash of last line, or genesis if file empty/missing."""
        if not self.path.exists():
            return self._GENESIS
        try:
            with open(self.path, "r") as f:
                lines = f.readlines()
        except OSError:
            return self._GENESIS
        if not lines:
            return self._GENESIS
        try:
            last = json.loads(lines[-1])
            return last.get("hash", self._GENESIS)
        except (json.JSONDecodeError, KeyError):
            return self._GENESIS

    def record(self, bot: str, action: str, target: str, result: str) -> None:
        """Append one audit line with chained hash."""
        prev = self._last_hash()
        ts = self.clock()
        content = self._line_content(ts, bot, action, target, result)
        h = self._hash(prev, content)
        line = {**content, "prev_hash": prev, "hash": h}
        with open(self.path, "a") as f:
            f.write(json.dumps(line, separators=(",", ":")) + "\n")

    def verify(self) -> Dict[str, Any]:
        """Check hash chain; return {ok, first_bad_line} (1-based, None if ok)."""
        if not self.path.exists():
            return {"ok": True, "first_bad_line": None}
        try:
            with open(self.path, "r") as f:
                lines = f.readlines()
        except OSError:
            return {"ok": True, "first_bad_line": None}

        expected_prev = self._GENESIS
        for i, ln in enumerate(lines, 1):
            try:
                rec = json.loads(ln)
            except json.JSONDecodeError:
                return {"ok": False, "first_bad_line": i}

            if rec.get("prev_hash") != expected_prev:
                return {"ok": False, "first_bad_line": i}

            content = {k: v for k, v in rec.items() if k not in ("hash", "prev_hash")}
            if rec.get("hash") != self._hash(expected_prev, content):
                return {"ok": False, "first_bad_line": i}

            expected_prev = rec["hash"]

        return {"ok": True, "first_bad_line": None}

    def for_bot(self, bot: str, since: int = 0) -> List[Dict[str, Any]]:
        """Return lines for `bot` after line index `since` (1-based)."""
        if not self.path.exists():
            return []
        try:
            with open(self.path, "r") as f:
                lines = f.readlines()
        except OSError:
            return []

        out = []
        for i, ln in enumerate(lines, 1):
            if i <= since:
                continue
            try:
                rec = json.loads(ln)
            except json.JSONDecodeError:
                continue
            if rec.get("bot") == bot:
                out.append({k: v for k, v in rec.items() if k not in ("hash", "prev_hash")})
        return out

    def today(self, now: Optional[float] = None) -> List[Dict[str, Any]]:
        """Return lines whose timestamp falls on the same calendar day as `now`."""
        if now is None:
            now = self.clock()
        if not self.path.exists():
            return []
        try:
            with open(self.path, "r") as f:
                lines = f.readlines()
        except OSError:
            return []

        day_start = datetime.fromtimestamp(now).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        day_end = day_start + 86400

        out = []
        for ln in lines:
            try:
                rec = json.loads(ln)
            except json.JSONDecodeError:
                continue
            ts = rec.get("ts", 0)
            if day_start <= ts < day_end:
                out.append({k: v for k, v in rec.items() if k not in ("hash", "prev_hash")})
        return out
