from __future__ import annotations

import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List


class RehearsalError(RuntimeError):
    """Raised when the rehearsal guard refuses to start."""


@dataclass
class StepResult:
    name: str
    ok: bool
    secs: float
    error: str | None


REAL_CHANNELS = {"shopify", "myntra", "meesho", "whatsapp", "gmail", "slack", "telegram"}


def guard(ctx: Dict[str, Any]) -> None:
    """
    Ensure workdir is a fresh temporary folder and no real channel appears in step settings.
    ctx must contain 'workdir' (Path) and 'steps' (list of callables with a 'settings' dict).
    """
    workdir: Path = ctx["workdir"]
    steps: List[Callable] = ctx["steps"]

    # workdir must exist, be a directory, and be empty (fresh)
    if not workdir.exists() or not workdir.is_dir():
        raise RehearsalError("workdir does not exist or is not a directory")
    if any(workdir.iterdir()):
        raise RehearsalError("workdir is not empty")

    # each step may have a 'settings' attribute (dict) with a 'channel' key
    for step in steps:
        settings = getattr(step, "settings", {})
        channel = settings.get("channel", "")
        if channel in REAL_CHANNELS:
            raise RehearsalError(f"real channel '{channel}' not allowed in rehearsal")


def rehearse(
    steps: List[Callable[[Dict[str, Any]], Dict[str, Any]]],
    workdir: Path,
    now: Any,
) -> Dict[str, Any]:
    """
    Run steps in order with a shared ctx dict. Return a summary dict.
    Each step is a callable(ctx) -> dict (merged into ctx). Exceptions are caught,
    truncated to 160 chars, and the rehearsal continues.
    """
    ctx: Dict[str, Any] = {"workdir": workdir, "now": now, "steps": steps}
    try:
        guard(ctx)
    except RehearsalError as e:
        return {
            "ok": False,
            "steps": [],
            "brief": f"Dress rehearsal: guard failed: {e}",
        }

    results: List[StepResult] = []
    for step in steps:
        start = time.perf_counter()
        error: str | None = None
        ok = True
        try:
            result = step(ctx)
            if result:
                ctx.update(result)
        except Exception as e:
            ok = False
            error = str(e)[:160]
        secs = time.perf_counter() - start
        results.append(StepResult(name=step.__name__, ok=ok, secs=secs, error=error))

    passed = sum(1 for r in results if r.ok)
    total = len(results)
    brief = f"Dress rehearsal: {passed} of {total} steps passed."
    return {
        "ok": all(r.ok for r in results),
        "steps": [asdict(r) for r in results],
        "brief": brief,
    }
