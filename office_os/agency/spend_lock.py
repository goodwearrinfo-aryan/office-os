"""Office spend lock.

A paid call, or a call whose cost is not known, is blocked unless the owner
has given an approval for that exact provider and model that is still live.
There is no build flag, setting or switch that turns this off: the only way
through is an owner approval. Every decision is written to a private record.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional

RECORD_NAME = "spend_record.jsonl"


class SpendBlocked(Exception):
    """Raised when a paid or unknown-cost call has no live owner approval."""


def CLOCK() -> int:
    """Return the current time in whole seconds."""
    return int(time.time())


@dataclass(frozen=True)
class Approval:
    """An owner approval for one provider and model."""

    provider: str
    model: str
    owner: bool
    granted_at: int
    expires_at: int


def _as_int(value: Any) -> Optional[int]:
    """Return a paise amount as an int, or None; reject anything else."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise SpendBlocked("cost must be paise as an int, got {0!r}".format(value))
    return value


def is_free(call: Mapping[str, Any]) -> bool:
    """True only when the call is marked free and costs zero paise."""
    if call.get("paid") is not False:
        return False
    return _as_int(call.get("est_cost")) == 0


def find_approval(
    call: Mapping[str, Any],
    approvals: Iterable[Approval],
    now: int,
) -> Optional[Approval]:
    """Return the live owner approval for this provider and model, else None."""
    for item in approvals:
        if item.provider != call.get("provider"):
            continue
        if item.model != call.get("model"):
            continue
        if not item.owner:
            continue
        if item.granted_at <= now < item.expires_at:
            return item
    return None


def guard(
    call: Mapping[str, Any],
    approvals: Iterable[Approval],
    now: Optional[int] = None,
    clock=CLOCK,
) -> None:
    """Allow a free call; block paid or unknown-cost calls without approval."""
    when = clock() if now is None else now
    if is_free(call):
        return
    if find_approval(call, approvals, when) is not None:
        return
    raise SpendBlocked(
        "spend blocked for {provider}/{model}: owner approval needed".format(
            provider=call.get("provider"), model=call.get("model")
        )
    )


def record_path(settings: Any, folder: Any) -> Path:
    """Return the private spend record path inside a folder."""
    return Path(folder) / RECORD_NAME


def _private(path: Path) -> None:
    """Keep the spend record readable by the owner only."""
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def _entry(call: Mapping[str, Any], allowed: bool, when: int) -> dict:
    """Build one private record row for a call decision."""
    return {
        "at": when,
        "provider": call.get("provider"),
        "model": call.get("model"),
        "paid": call.get("paid"),
        "est_cost": _as_int(call.get("est_cost")),
        "allowed": bool(allowed),
    }


def log(
    settings: Any,
    call: Mapping[str, Any],
    allowed: bool,
    folder: Any,
    now: Optional[int] = None,
    clock=CLOCK,
) -> Path:
    """Append one private record line for a call decision."""
    when = clock() if now is None else now
    path = record_path(settings, folder)
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(_entry(call, allowed, when), sort_keys=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")
    _private(path)
    return path


def read_log(settings: Any, folder: Any) -> list:
    """Return recorded spend decisions, oldest first."""
    path = record_path(settings, folder)
    if not path.exists():
        return []
    rows = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows
