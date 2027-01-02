from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Callable, Optional


class DostContextError(RuntimeError):
    """Raised when context operations fail."""


@dataclass
class Turn:
    """A single conversation turn."""
    text: str
    timestamp: float


@dataclass
class DostContext:
    """Stores and retrieves conversation history for a user session."""
    user_id: str
    retention_hours: int
    storage: Any
    _turns: list[Turn] = field(default_factory=list, init=False)
    _loaded: bool = field(default=False, init=False)

    def __post_init__(self) -> None:
        if not self.user_id:
            raise DostContextError("user_id cannot be empty")
        if self.retention_hours <= 0:
            raise DostContextError("retention_hours must be positive")

    def _load(self) -> None:
        if self._loaded:
            return
        data = self.storage.get(self.user_id)
        if data:
            self._turns = [Turn(t["text"], t["timestamp"]) for t in data]
        self._loaded = True

    def _save(self) -> None:
        data = [{"text": t.text, "timestamp": t.timestamp} for t in self._turns]
        self.storage.set(self.user_id, data)

    def append_turn(self, turn_text: str, timestamp: Optional[float] = None) -> None:
        """Append a turn to the conversation history."""
        if not turn_text:
            raise DostContextError("turn_text cannot be empty")
        ts = timestamp if timestamp is not None else time.time()
        self._load()
        self._turns.append(Turn(turn_text, ts))
        self._save()

    def summarize_context(self, max_tokens: int = 500) -> str:
        """Return a summary of recent context within token limit."""
        self._load()
        if not self._turns:
            return "[no conversation history]"
        # Rough token estimate: 1 token ~ 4 chars
        max_chars = max_tokens * 4
        summary_parts = []
        total_chars = 0
        for turn in reversed(self._turns):
            part = f"{turn.text}"
            if total_chars + len(part) > max_chars:
                break
            summary_parts.append(part)
            total_chars += len(part)
        summary_parts.reverse()
        return " | ".join(summary_parts) if summary_parts else "[summary truncated]"

    def export_draft(self) -> dict:
        """Export a draft context packet for owner review."""
        self._load()
        return {
            "session_id": self.user_id,
            "turns": [{"text": t.text, "timestamp": t.timestamp} for t in self._turns],
            "retention_hours": self.retention_hours,
            "pending_approval": True,
        }

    def clear_expired(self, now: Optional[float] = None) -> int:
        """Remove turns older than retention window. Returns count removed."""
        current = now if now is not None else time.time()
        cutoff = current - (self.retention_hours * 3600)
        self._load()
        original_len = len(self._turns)
        self._turns = [t for t in self._turns if t.timestamp >= cutoff]
        removed = original_len - len(self._turns)
        if removed:
            self._save()
        return removed
