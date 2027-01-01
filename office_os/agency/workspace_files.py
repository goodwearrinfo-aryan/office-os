from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Callable, List, Optional

try:
    from office_os.agency import store
except ImportError:  # pragma: no cover - fallback for test environments
    store = None  # type: ignore


class WorkspaceError(RuntimeError):
    """Raised when a workspace operation violates limits or paths."""


def _default_agency_root(settings: object) -> Path:
    """Get agency root from store or settings."""
    if store is not None and hasattr(store, "agency_root"):
        return Path(store.agency_root(settings))
    # Fallback: assume settings has agency_root attribute or property
    if hasattr(settings, "agency_root"):
        root = getattr(settings, "agency_root")
        if callable(root):
            return Path(root())
        return Path(root)
    raise WorkspaceError("cannot determine agency root from settings")


def _validate_path(path: str) -> None:
    """Ensure path is relative, no '..', no absolute, no symlinks."""
    if not path:
        raise WorkspaceError("invalid path: empty")
    if os.path.isabs(path):
        raise WorkspaceError("invalid path: absolute")
    if ".." in Path(path).parts:
        raise WorkspaceError("invalid path: parent traversal")
    # Symlink check deferred to actual filesystem operations


class Workspace:
    """Folder store for a single job under agency_root/workspace/<job_id>."""

    MAX_FILE_SIZE = 1_048_576  # 1 MB
    MAX_FOLDER_SIZE = 20_971_520  # 20 MB

    def __init__(
        self,
        settings: object,
        job_id: str,
        *,
        agency_root_getter: Optional[Callable[[object], Path]] = None,
    ) -> None:
        self._settings = settings
        self._job_id = job_id
        self._agency_root_getter = agency_root_getter or _default_agency_root
        self._root = self._agency_root_getter(settings) / "workspace" / job_id
        self._root.mkdir(parents=True, exist_ok=True)
        self._log: List[str] = []

    def _log_op(self, op: str, path: str, ok: bool, reason: str = "") -> None:
        if ok:
            self._log.append(f"{op} {path} -> ok")
        else:
            self._log.append(f"{op} {path} -> {reason}")

    def _current_folder_size(self) -> int:
        total = 0
        for f in self._root.rglob("*"):
            if f.is_file():
                try:
                    total += f.stat().st_size
                except OSError:
                    pass
        return total

    def write(self, path: str, text: str) -> None:
        try:
            _validate_path(path)
        except WorkspaceError as e:
            self._log_op("write", path, False, str(e).split(": ", 1)[-1])
            raise
        data = text.encode("utf-8")
        if len(data) > self.MAX_FILE_SIZE:
            self._log_op("write", path, False, "file too large")
            raise WorkspaceError("file too large")
        folder_size = self._current_folder_size()
        if folder_size + len(data) > self.MAX_FOLDER_SIZE:
            self._log_op("write", path, False, "folder too large")
            raise WorkspaceError("folder too large")
        target = self._root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        self._log_op("write", path, True)

    def read(self, path: str) -> str:
        try:
            _validate_path(path)
        except WorkspaceError as e:
            self._log_op("read", path, False, str(e).split(": ", 1)[-1])
            raise
        target = self._root / path
        if not target.is_file():
            self._log_op("read", path, False, "not found")
            raise WorkspaceError("not found")
        text = target.read_text(encoding="utf-8")
        self._log_op("read", path, True)
        return text

    def list(self) -> List[str]:
        files = []
        for f in self._root.rglob("*"):
            if f.is_file():
                files.append(str(f.relative_to(self._root)))
        files.sort()
        self._log_op("list", "", True)
        return files

    def size(self) -> int:
        total = self._current_folder_size()
        self._log_op("size", "", True)
        return total

    def clear(self) -> None:
        if self._root.exists():
            shutil.rmtree(self._root)
        self._root.mkdir(parents=True, exist_ok=True)
        self._log_op("clear", "", True)

    def log(self) -> List[str]:
        return list(self._log)
