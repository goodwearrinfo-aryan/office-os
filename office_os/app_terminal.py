"""Terminal rules for Office's cloud machine.

A terminal holds no keys, so it can't push, publish, spend, approve or unfreeze
anything, and nothing typed in it counts as a yes.
"""
import secrets
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

NOT_SAFE = "The free cloud machine can't keep a typed terminal apart from Office yet."

LIMITS = {"seconds": 900, "memory_mb": 512, "output_kb": 256, "at_once": 2}


def why_unsafe(probe: Dict[str, Any]) -> str:
    """Return empty string only when probe says same_user is False, sees_office is
    False and secrets is an empty list; anything else returns NOT_SAFE."""
    same_user = probe.get("same_user")
    sees_office = probe.get("sees_office")
    secrets_list = probe.get("secrets")

    if same_user is False and sees_office is False and secrets_list == []:
        return ""
    return NOT_SAFE


class Terminals:
    """Manages typed terminals for the owner on Office's cloud machine."""

    def __init__(self, root: Path, backend: Any, why_not: Any) -> None:
        """Initialize with root folder, backend object, and why_not callable."""
        self._root = Path(root)
        self._backend = backend
        self._why_not = why_not
        self._terminals: Dict[str, Dict[str, Any]] = {}
        self._log_file = self._root / "terminal.log"
        self._root.mkdir(parents=True, exist_ok=True)

    def _check_owner(self, by: Any) -> None:
        """Raise PermissionError if by is not exactly 'owner'."""
        if by != "owner":
            raise PermissionError

    def _hide_secrets(self, text: str) -> str:
        """Replace potential secrets in text with [hidden]."""
        result = text
        # Hide HF_TOKEN=...
        import re
        result = re.sub(r'HF_TOKEN=\S+', 'HF_TOKEN=[hidden]', result)
        # Hide keys like nvapi-... or hf_...
        result = re.sub(r'\b(nvapi-[a-zA-Z0-9]+)\b', '[hidden]', result)
        result = re.sub(r'\b(hf_[a-zA-Z0-9]+)\b', '[hidden]', result)
        return result

    def open(self, by: str, now: float) -> str:
        """Open a new terminal for the owner. Returns terminal id."""
        self._check_owner(by)

        if self._why_not():
            raise RuntimeError(self._why_not())

        running_count = sum(1 for t in self._terminals.values() if t.get("alive", True))
        if running_count >= LIMITS["at_once"]:
            raise RuntimeError

        tid = secrets.token_hex(16)
        folder = self._root / tid
        folder.mkdir(parents=True, exist_ok=True)

        env = {
            "PATH": "/usr/bin:/bin",
            "HOME": str(folder),
            "LANG": "C.UTF-8",
        }

        self._backend.start(tid=tid, cwd=folder, env=env, limits=LIMITS)

        self._terminals[tid] = {
            "folder": folder,
            "started_at": now,
            "alive": True,
        }

        return tid

    def type(self, tid: str, text: str, by: str, now: float) -> None:
        """Send text to terminal, log command with secrets hidden."""
        self._check_owner(by)

        if tid not in self._terminals:
            raise KeyError(tid)

        if not isinstance(text, str):
            text = str(text)

        if len(text) > 4000:
            raise RuntimeError

        hidden_text = self._hide_secrets(text)
        log_entry = f"{now} {tid} {hidden_text}\n"

        with open(self._log_file, "a", encoding="utf-8") as f:
            f.write(log_entry)

        self._backend.write(tid, text)

    def stop(self, tid: str, by: str, now: float) -> None:
        """Stop a terminal, keep its folder."""
        self._check_owner(by)

        if tid not in self._terminals:
            raise KeyError(tid)

        if self._terminals[tid].get("alive", True):
            self._backend.kill(tid)
            self._terminals[tid]["alive"] = False

    def tick(self, now: float) -> None:
        """Kill terminals older than LIMITS['seconds']."""
        for tid, term in list(self._terminals.items()):
            if term.get("alive", True):
                started = term.get("started_at", now)
                if now - started > LIMITS["seconds"]:
                    self._backend.kill(tid)
                    term["alive"] = False

    def running(self) -> List[str]:
        """Return list of running terminal ids."""
        return [tid for tid, term in self._terminals.items() if term.get("alive", True)]

    def folder(self, tid: str) -> Path:
        """Return folder path for terminal."""
        if tid not in self._terminals:
            raise KeyError(tid)
        return self._terminals[tid]["folder"]

    def log_text(self) -> str:
        """Return full log text."""
        if not self._log_file.exists():
            return ""
        with open(self._log_file, "r", encoding="utf-8") as f:
            return f.read()
