"""A terminal holds no keys, so it can't push, publish, spend, approve or unfreeze anything, and nothing typed in it counts as a yes."""
import secrets
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

NOT_SAFE = "The free cloud machine can't keep a typed terminal apart from Office yet."
LIMITS = {"seconds": 900, "memory_mb": 512, "output_kb": 256, "at_once": 2}


def why_unsafe(probe: Dict[str, Any]) -> str:
    """Return empty string only when probe says same_user=False, sees_office=False, secrets=[]."""
    if not isinstance(probe, dict):
        return NOT_SAFE
    same_user = probe.get("same_user")
    sees_office = probe.get("sees_office")
    secrets_list = probe.get("secrets")
    if same_user is False and sees_office is False and secrets_list == []:
        return ""
    return NOT_SAFE


class Terminals:
    """Manage typed terminals for the owner on Office's cloud machine."""

    def __init__(self, root: Path, backend: Any, why_not: Callable[[], str]) -> None:
        """Store root folder, backend, and why_not callable; prepare empty terminal map."""
        self._root = Path(root)
        self._backend = backend
        self._why_not = why_not
        self._terminals: Dict[str, Dict[str, Any]] = {}
        self._log_path = self._root / "terminal.log"
        self._root.mkdir(parents=True, exist_ok=True)

    def _check_owner(self, by: Any) -> None:
        """Raise PermissionError unless by is exactly 'owner'."""
        if by != "owner":
            raise PermissionError("only the owner may use the terminal")

    def _hide_secrets(self, text: str) -> str:
        """Replace likely secrets with [hidden]."""
        result = text
        import re
        result = re.sub(r"(?i)(key|token|secret|password)\s*[=:]\s*\S+", r"\1=[hidden]", result)
        result = re.sub(r"(?i)(hf_|nvapi-|ghp_|sk-)\w+", "[hidden]", result)
        return result

    def open(self, by: str, now: float) -> str:
        """Open a new terminal for the owner; raise if unsafe or at limit."""
        self._check_owner(by)
        reason = self._why_not()
        if reason:
            raise RuntimeError(reason)
        running_count = len(self._terminals)
        if running_count >= LIMITS["at_once"]:
            raise RuntimeError("too many terminals at once")
        tid = secrets.token_hex(16)
        folder = self._root / tid
        folder.mkdir(parents=True, exist_ok=True)
        env = {"PATH": "/usr/bin:/bin", "HOME": str(folder), "LANG": "C.UTF-8"}
        self._backend.start(tid=tid, cwd=folder, env=env, limits=LIMITS)
        self._terminals[tid] = {"folder": folder, "started": now, "alive": True}
        return tid

    def type(self, tid: str, text: str, by: str, now: float) -> None:
        """Write text to terminal; log command with secrets hidden; refuse long text or unknown id."""
        self._check_owner(by)
        if tid not in self._terminals:
            raise KeyError(tid)
        if len(text) > 4000:
            raise ValueError("command too long")
        hidden = self._hide_secrets(text)
        log_line = f"{now:.6f} {tid} {hidden}\n"
        self._log_path.parent.mkdir(parents=True, exist_ok=True)
        with self._log_path.open("a", encoding="utf-8") as f:
            f.write(log_line)
        self._backend.write(tid, text)

    def stop(self, tid: str, by: str, now: float) -> None:
        """Kill terminal and keep its folder."""
        self._check_owner(by)
        if tid not in self._terminals:
            raise KeyError(tid)
        self._backend.kill(tid)
        self._terminals[tid]["alive"] = False

    def tick(self, now: float) -> None:
        """Kill terminals older than LIMITS['seconds']; keep folders."""
        max_age = LIMITS.get("seconds", 900)
        for tid, info in list(self._terminals.items()):
            if info.get("alive", False) and (now - info["started"]) > max_age:
                self._backend.kill(tid)
                info["alive"] = False

    def running(self) -> List[str]:
        """Return list of terminal ids that are still alive."""
        return [tid for tid, info in self._terminals.items() if info.get("alive", False)]

    def folder(self, tid: str) -> Path:
        """Return the folder for a terminal id."""
        if tid not in self._terminals:
            raise KeyError(tid)
        return self._terminals[tid]["folder"]

    def log_text(self) -> str:
        """Return the full log text."""
        if not self._log_path.exists():
            return ""
        return self._log_path.read_text(encoding="utf-8")
