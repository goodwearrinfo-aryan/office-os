from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, List, Dict


class Queue:
    """Queue of approval steps stored in a single JSON file."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._data: List[Dict[str, Any]] = []
        self._next_id = 1
        self._load()

    def _load(self) -> None:
        if self.path.exists():
            with open(self.path, "r", encoding="utf-8") as f:
                self._data = json.load(f)
            if self._data:
                self._next_id = max(item["id"] for item in self._data) + 1

    def _save(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self._data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)

    def ask(
        self,
        agent: str,
        action: str,
        summary: str,
        now: Callable[[], datetime],
    ) -> Dict[str, Any]:
        """Add a waiting step; return existing one if same agent/action/summary is waiting."""
        for item in self._data:
            if (
                item["agent"] == agent
                and item["action"] == action
                and item["summary"] == summary
                and item["status"] == "waiting"
            ):
                return item

        item = {
            "id": self._next_id,
            "agent": agent,
            "action": action,
            "summary": summary,
            "status": "waiting",
            "asked_at": now().isoformat(),
        }
        self._next_id += 1
        self._data.append(item)
        self._save()
        return item

    def waiting(self) -> List[Dict[str, Any]]:
        """Return waiting items, oldest first."""
        waiting_items = [item for item in self._data if item["status"] == "waiting"]
        waiting_items.sort(key=lambda x: x["asked_at"])
        return waiting_items

    def decide(
        self,
        n: int,
        yes: bool,
        by: str,
        now: Callable[[], datetime],
    ) -> Dict[str, Any]:
        """Approve or decline a waiting item; only owner may decide."""
        item = next((i for i in self._data if i["id"] == n), None)
        if not item or item["status"] != "waiting":
            raise ValueError("item not waiting or not found")
        if by == item["agent"]:
            raise ValueError("agent cannot approve own step")
        if by != "owner":
            raise ValueError("only owner may decide")

        item["status"] = "approved" if yes else "declined"
        item["decided_at"] = now().isoformat()
        item["decided_by"] = by
        self._save()
        return item

    def decide_many(
        self,
        ids: List[int],
        yes: bool,
        by: str,
        now: Callable[[], datetime],
    ) -> Dict[str, List[Any]]:
        """Decide each id; return done and skipped lists."""
        done: List[Dict[str, Any]] = []
        skipped: List[int] = []
        for n in ids:
            item = next((i for i in self._data if i["id"] == n), None)
            if not item or item["status"] != "waiting":
                skipped.append(n)
                continue
            if by != "owner" or by == item["agent"]:
                skipped.append(n)
                continue
            item["status"] = "approved" if yes else "declined"
            item["decided_at"] = now().isoformat()
            item["decided_by"] = by
            done.append(item)
        if done:
            self._save()
        return {"done": done, "skipped": skipped}

    def as_rows(self) -> List[Dict[str, Any]]:
        """Return all items as plain rows with a one-sentence 'what'."""
        rows = []
        for item in self._data:
            what = item["summary"].strip()
            if not what.endswith("."):
                what += "."
            rows.append(
                {
                    "id": item["id"],
                    "agent": item["agent"],
                    "what": what,
                    "status": item["status"],
                }
            )
        return rows
