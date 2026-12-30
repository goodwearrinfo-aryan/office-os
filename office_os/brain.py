"""Read-only view of the office brain's database.

The brain owns brain.db. This module opens it with SQLite's read-only mode,
so nothing here can change a task, an event or an approval. Missing tables
(an older brain, or one without Duet) read as empty rather than failing.
"""
from __future__ import annotations

import json
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

STATUSES = ("QUEUED", "IN_PROGRESS", "DONE", "FAILED")


# Two services, two users: the brain keeps its files private to its own user.
NOT_ALLOWED = ("not allowed to read {}; run Office OS as the same user as the brain "
               "(see docs/ADMIN.md)")
MAX_REPORT = 20_000


class BrainUnavailable(RuntimeError):
    """The brain database is missing or can't be opened."""


class BrainReader:
    def __init__(self, db_path: Path, reports_dir: Optional[Path] = None):
        self.db_path = Path(db_path)
        self.reports_dir = Path(reports_dir) if reports_dir else None

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        try:
            found = self.db_path.is_file()
        except PermissionError:
            raise BrainUnavailable(NOT_ALLOWED.format(self.db_path)) from None
        if not found:
            raise BrainUnavailable(f"brain database not found at {self.db_path}")
        uri = f"file:{self.db_path.as_posix()}?mode=ro"
        try:
            conn = sqlite3.connect(uri, uri=True, timeout=5)
        except sqlite3.Error as exc:
            raise BrainUnavailable(str(exc)) from exc
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    @staticmethod
    def _has_table(conn: sqlite3.Connection, name: str) -> bool:
        row = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
        ).fetchone()
        return row is not None

    # --- tasks ---------------------------------------------------------------
    def task_counts(self) -> Dict[str, int]:
        with self._conn() as conn:
            if not self._has_table(conn, "tasks"):
                return {s: 0 for s in STATUSES}
            rows = conn.execute(
                "SELECT status, COUNT(*) AS n FROM tasks GROUP BY status"
            ).fetchall()
        counts = {s: 0 for s in STATUSES}
        for r in rows:
            counts[r["status"]] = r["n"]
        return counts

    def tasks(self, status: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
        limit = _clamp(limit, 1, 500)
        if status is not None and status not in STATUSES:
            raise ValueError(f"status must be one of {', '.join(STATUSES)}")
        with self._conn() as conn:
            if not self._has_table(conn, "tasks"):
                return []
            if status:
                rows = conn.execute(
                    "SELECT * FROM tasks WHERE status=? ORDER BY updated_at DESC LIMIT ?",
                    (status, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM tasks ORDER BY updated_at DESC LIMIT ?", (limit,)
                ).fetchall()
        return [dict(r) for r in rows]

    def task(self, task_id: str) -> Optional[Dict[str, Any]]:
        with self._conn() as conn:
            if not self._has_table(conn, "tasks"):
                return None
            row = conn.execute("SELECT * FROM tasks WHERE task_id=?", (task_id,)).fetchone()
        if not row:
            return None
        out = dict(row)
        text = self._report_text(out.get("result"))
        if text is not None:
            out["report_text"] = text
        return out

    def _report_text(self, result: Any) -> Optional[str]:
        """What an agent wrote, when a task's result is `report:<path>`.

        Only a file inside the reports folder is read: the path comes from the
        database, so it is checked after symlinks and `..` are resolved. In a
        container the folder is mounted somewhere else, so the last two parts
        (`fix-<day>/<task>.md`) are tried under this side's folder too."""
        if not (isinstance(result, str) and result.startswith("report:") and self.reports_dir):
            return None
        said = Path(result[len("report:"):].strip())
        for path in (said, self.reports_dir / Path(*said.parts[-2:])):
            try:
                real = path.resolve()
                if real.suffix == ".md" and real.is_file() and \
                        self.reports_dir.resolve() in real.parents:
                    return real.read_text(errors="replace")[:MAX_REPORT]
            except (OSError, ValueError):
                continue
        return None

    def stuck_tasks(self, hours: float = 6, now: Optional[float] = None) -> List[Dict[str, Any]]:
        now = time.time() if now is None else now
        with self._conn() as conn:
            if not self._has_table(conn, "tasks"):
                return []
            rows = conn.execute(
                "SELECT task_id,title,category,assigned_to,updated_at FROM tasks "
                "WHERE status='IN_PROGRESS' AND updated_at<? ORDER BY updated_at ASC LIMIT 50",
                (now - hours * 3600,),
            ).fetchall()
        return [dict(r) for r in rows]

    def search_tasks(self, text: str, limit: int = 20) -> List[Dict[str, Any]]:
        """Tasks whose title, body or result contains `text` (case-insensitive)."""
        text = (text or "").strip()
        if len(text) < 2:
            raise ValueError("search text must be at least 2 characters")
        pattern = "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        limit = _clamp(limit, 1, 200)
        with self._conn() as conn:
            if not self._has_table(conn, "tasks"):
                return []
            rows = conn.execute(
                "SELECT task_id,title,status,category,assigned_to,updated_at,"
                "substr(coalesce(result,''),1,300) AS result_preview FROM tasks "
                "WHERE title LIKE ? ESCAPE '\\' OR body LIKE ? ESCAPE '\\' "
                "OR coalesce(result,'') LIKE ? ESCAPE '\\' "
                "ORDER BY updated_at DESC LIMIT ?",
                (pattern, pattern, pattern, limit),
            ).fetchall()
        return [dict(r) for r in rows]

    # --- events --------------------------------------------------------------
    def events(self, agent: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
        limit = _clamp(limit, 1, 500)
        with self._conn() as conn:
            if not self._has_table(conn, "events"):
                return []
            if agent:
                rows = conn.execute(
                    "SELECT * FROM events WHERE agent=? ORDER BY ts DESC LIMIT ?",
                    (agent, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM events ORDER BY ts DESC LIMIT ?", (limit,)
                ).fetchall()
        out = []
        for r in rows:
            item = dict(r)
            try:
                item["payload"] = json.loads(item["payload"])
            except (TypeError, ValueError):
                pass
            out.append(item)
        return out

    def last_event_by_agent(self) -> Dict[str, float]:
        with self._conn() as conn:
            if not self._has_table(conn, "events"):
                return {}
            rows = conn.execute(
                "SELECT agent, MAX(ts) AS ts FROM events GROUP BY agent"
            ).fetchall()
        return {r["agent"]: r["ts"] for r in rows}

    # --- locks ---------------------------------------------------------------
    def locks(self) -> List[Dict[str, Any]]:
        with self._conn() as conn:
            if not self._has_table(conn, "locks"):
                return []
            rows = conn.execute("SELECT * FROM locks ORDER BY taken_at ASC").fetchall()
        return [dict(r) for r in rows]

    # --- Duet (approvals + brief) -------------------------------------------
    def pending_approvals(self) -> List[Dict[str, Any]]:
        with self._conn() as conn:
            if not self._has_table(conn, "approvals"):
                return []
            rows = conn.execute(
                "SELECT * FROM approvals WHERE status='PENDING' ORDER BY created_at ASC"
            ).fetchall()
        return [dict(r) for r in rows]

    def approval(self, approval_id: int) -> Optional[Dict[str, Any]]:
        with self._conn() as conn:
            if not self._has_table(conn, "approvals"):
                return None
            row = conn.execute("SELECT * FROM approvals WHERE id=?", (int(approval_id),)).fetchone()
        return dict(row) if row else None

    def recent_approvals(self, limit: int = 20) -> List[Dict[str, Any]]:
        """Decided approvals, newest decision first."""
        with self._conn() as conn:
            if not self._has_table(conn, "approvals"):
                return []
            rows = conn.execute(
                "SELECT * FROM approvals WHERE status!='PENDING' "
                "ORDER BY COALESCE(decided_at, created_at) DESC LIMIT ?",
                (_clamp(limit, 1, 200),)).fetchall()
        return [dict(r) for r in rows]

    def owner_rules(self) -> Dict[str, str]:
        """The rules the owner saved with `duet.py remember`."""
        with self._conn() as conn:
            if not self._has_table(conn, "owner_prefs"):
                return {}
            rows = conn.execute("SELECT key, value FROM owner_prefs ORDER BY key").fetchall()
        return {r["key"]: r["value"] for r in rows}

    def latest_brief(self) -> Optional[Dict[str, Any]]:
        if not self.reports_dir or not self.reports_dir.is_dir():
            return None
        briefs = sorted(self.reports_dir.glob("brief-????-??-??.md"))
        if not briefs:
            return None
        path = briefs[-1]
        try:
            text = path.read_text()
        except OSError:
            return None
        return {"day": path.stem[len("brief-"):], "path": str(path), "text": text}


def _clamp(value: int, low: int, high: int) -> int:
    try:
        value = int(value)
    except (TypeError, ValueError):
        value = low
    return max(low, min(high, value))
