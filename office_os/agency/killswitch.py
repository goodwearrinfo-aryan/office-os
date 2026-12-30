"""Office's killswitch: one switch that freezes every Office bot.

The switch keeps its state in a small JSON file. While it is frozen, guarded
work refuses to start (raising Frozen); jobs already running finish their
current call. A frozen switch never deletes, cancels or changes jobs.

Reading a broken or missing file counts as not frozen, but a file that says
frozen and can't be parsed in full counts as frozen, to be safe.
"""
from __future__ import annotations

import functools
import json
import os
import time
from typing import Callable, Optional, TypeVar

T = TypeVar("T")


class Frozen(Exception):
    """Raised when guarded work is asked to start while the switch is frozen."""


def _says_frozen(raw: str) -> bool:
    """Does this text, parsed or not, claim the switch is frozen?"""
    try:
        return bool(json.loads(raw).get("frozen"))
    except ValueError:
        return '"frozen"' in raw and "true" in raw


class Switch:
    """The one switch that freezes every Office bot; state lives in a JSON file."""

    def __init__(self, path: str, clock: Callable[[], float] = time.time):
        self.path = path
        self.clock = clock

    def _save(self, state: dict) -> None:
        """Write the state atomically, so a crash can't leave a half file."""
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(state, f)
        os.replace(tmp, self.path)

    def _read_raw(self) -> Optional[str]:
        """The file's text, or None when it's missing or unreadable."""
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                return f.read()
        except OSError:
            return None

    def freeze(self, by: str, why: str) -> None:
        """Turn the switch on: who froze it and why."""
        self._save({"frozen": True, "by": by, "why": why, "at": self.clock()})

    def thaw(self, by: str) -> None:
        """Turn the switch off again."""
        self._save({"frozen": False, "by": by, "at": self.clock()})

    def frozen(self) -> bool:
        """Is the switch on? A cut-off frozen file counts as frozen, to be safe."""
        raw = self._read_raw()
        if raw is None:
            return False
        return _says_frozen(raw)

    def status(self) -> str:
        """One plain line saying whether the bots may work."""
        raw = self._read_raw()
        if raw is None:
            return "Not frozen"
        try:
            state = json.loads(raw)
        except ValueError:
            if _says_frozen(raw):
                return "Frozen (state file is cut off; treating as frozen)"
            return "Not frozen"
        if not state.get("frozen"):
            return "Not frozen"
        who = state.get("by") or "someone"
        why = state.get("why") or "no reason given"
        at = state.get("at")
        when = time.strftime("%H:%M", time.localtime(float(at))) if at else "an unknown time"
        return f"Frozen by {who} at {when}: {why}"

    def guard(self, fn: Callable[..., T]) -> Callable[..., T]:
        """Wrap a callable so it raises Frozen instead of running while frozen."""

        @functools.wraps(fn)
        def wrapped(*args, **kwargs):
            if self.frozen():
                raise Frozen("the killswitch is frozen; new work may not start")
            return fn(*args, **kwargs)

        return wrapped
