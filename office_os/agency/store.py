"""A JSON document store under <state>/agency/, safe across processes.

Each collection is one JSON file holding {"next_id": n, "items": {id: {...}}}.
Writes take an exclusive lock on a sidecar .lock file and replace the file
atomically, so the dashboard, the webhook and the CLI can share it.
"""
from __future__ import annotations

import json
import os
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows
    fcntl = None

_THREAD_LOCK = threading.Lock()


class Store:
    def __init__(self, root: Path, name: str):
        self.root = Path(root)
        self.path = self.root / f"{name}.json"
        self._lock_path = self.root / f"{name}.lock"

    @contextmanager
    def _locked(self) -> Iterator[None]:
        self.root.mkdir(parents=True, exist_ok=True)
        with _THREAD_LOCK:
            with open(self._lock_path, "a") as fh:
                if fcntl:
                    fcntl.flock(fh, fcntl.LOCK_EX)
                try:
                    yield
                finally:
                    if fcntl:
                        fcntl.flock(fh, fcntl.LOCK_UN)

    def _read(self) -> Dict[str, Any]:
        try:
            data = json.loads(self.path.read_text())
        except (OSError, ValueError):
            return {"next_id": 1, "items": {}}
        if not isinstance(data, dict) or not isinstance(data.get("items"), dict):
            return {"next_id": 1, "items": {}}
        return data

    def _write(self, data: Dict[str, Any]) -> None:
        fd, tmp = tempfile.mkstemp(dir=str(self.root), prefix=self.path.name, suffix=".tmp")
        try:
            with os.fdopen(fd, "w") as fh:
                json.dump(data, fh, indent=1, sort_keys=True)
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.path)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)

    def add(self, item: Dict[str, Any]) -> Dict[str, Any]:
        with self._locked():
            data = self._read()
            n = int(data.get("next_id", 1))
            item = dict(item, id=n, created_at=item.get("created_at", time.time()))
            data["items"][str(n)] = item
            data["next_id"] = n + 1
            self._write(data)
            return item

    def get(self, n: Any) -> Optional[Dict[str, Any]]:
        return self._read()["items"].get(str(n))

    def all(self) -> List[Dict[str, Any]]:
        items = list(self._read()["items"].values())
        return sorted(items, key=lambda i: i.get("id", 0))

    def update(self, n: Any, change: Callable[[Dict[str, Any]], Dict[str, Any]]) -> Dict[str, Any]:
        """Apply `change` to item n under the lock; `change` may raise to refuse."""
        with self._locked():
            data = self._read()
            item = data["items"].get(str(n))
            if item is None:
                raise KeyError(n)
            new = change(dict(item))
            new["updated_at"] = time.time()
            data["items"][str(n)] = new
            self._write(data)
            return new

    def take(self, pick: Callable[[Dict[str, Any]], bool],
             change: Callable[[Dict[str, Any]], Dict[str, Any]],
             order: Optional[Callable[[Dict[str, Any]], Any]] = None) -> Optional[Dict[str, Any]]:
        """Find the first item `pick` accepts and apply `change`, both under one lock, so two
        workers can never take the same item. Items go oldest first unless `order` says otherwise."""
        with self._locked():
            data = self._read()
            items = sorted(data["items"].values(), key=order or (lambda i: i.get("id", 0)))
            for item in items:
                if pick(item):
                    new = change(dict(item))
                    new["updated_at"] = time.time()
                    data["items"][str(item["id"])] = new
                    self._write(data)
                    return new
            return None

    def find(self, **match: Any) -> List[Dict[str, Any]]:
        return [i for i in self.all() if all(i.get(k) == v for k, v in match.items())]


def agency_root(settings) -> Path:
    return Path(settings.state) / "agency"
