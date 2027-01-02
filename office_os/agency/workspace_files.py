from __future__ import annotations

from pathlib import Path
from typing import List


class WorkspaceError(RuntimeError):
    """Raised when a workspace operation cannot complete."""


def agency_root(settings) -> Path:
    """Return the workspace folder for the agency."""
    return settings.office_tree / "agency" / "workspace"


class Workspace:
    """A folder store for a single job."""

    def __init__(self, settings, job_id: str) -> None:
        self._settings = settings
        self._job_id = job_id
        self._log: List[str] = []
        self._folder = agency_root(settings) / job_id
        self._folder.mkdir(parents=True, exist_ok=True)

    def _check_path(self, path: str) -> Path:
        """Validate path and return the full Path, raising WorkspaceError if not allowed."""
        p = Path(path)
        if p.is_absolute() or ".." in p.parts:
            raise WorkspaceError("path not allowed")
        return self._folder / p

    def _check_size(self, delta: int) -> None:
        """Raise WorkspaceError if adding delta bytes exceeds the 20 MB folder limit."""
        current = 0
        for f in self._folder.rglob("*"):
            if f.is_file():
                current += f.stat().st_size
        if current + delta > 20 * 1024 * 1024:
            raise WorkspaceError("folder full")

    def write(self, path: str, text: str) -> str:
        """Write text to a file path, returning 'ok' or raising WorkspaceError."""
        target = self._check_path(path)
        self._check_size(len(text))
        target.write_text(text, encoding="utf-8")
        self._log.append(f"write {path} -> ok")
        return "ok"

    def read(self, path: str) -> str:
        """Read text from a file path, raising WorkspaceError if path not allowed."""
        target = self._check_path(path)
        if not target.is_file():
            raise WorkspaceError("path not allowed")
        return target.read_text(encoding="utf-8")

    def list(self) -> list:
        """Return a list of filenames in the workspace folder."""
        return [p.name for p in self._folder.iterdir() if p.is_file()]

    def size(self) -> int:
        """Return total bytes of all files in the workspace."""
        current = 0
        for f in self._folder.rglob("*"):
            if f.is_file():
                current += f.stat().st_size
        return current

    def clear(self) -> None:
        """Remove the workspace folder for this job."""
        import shutil
        shutil.rmtree(self._folder, ignore_errors=True)
        self._folder.mkdir(parents=True, exist_ok=True)

    def log(self) -> List[str]:
        """Return the list of log lines."""
        return list(self._log)
