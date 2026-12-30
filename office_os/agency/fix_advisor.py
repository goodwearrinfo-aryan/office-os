"""Ask a free NVIDIA model for advice on a repair job.

Never runs a command, edits a file or restarts anything.
Any recommended action becomes an Approvals-tab request.
A reply that cannot be read gives ``{'needs a person'}``.

Only the free NVIDIA models are used.  Outside calls are injected.
"""
from __future__ import annotations

import json
from typing import Any, Dict, Callable


def advise(job: Dict[str, Any], ask: Callable[[str], str]) -> Dict[str, Any]:
    """Ask a free model for likely cause and one recommended action.

    *job* must contain at least ``error``, ``log`` (last lines) and ``files``.
    *ask* is a callable that sends a prompt to a free NVIDIA model and
    returns the model's raw string response.

    Returns a dict with keys ``cause``, ``action``, ``risk``, ``steps``.
    If the reply cannot be parsed, returns ``{'needs a person'}``.
    """
    error = job.get("error", "")
    log_tail = job.get("log", "")[-200:] if job.get("log") else ""
    files = job.get("files", [])

    prompt = (
        "Office repair job advice.\n"
        f"Error: {error}\n"
        f"Log (last 200 chars): {log_tail}\n"
        f"Files mentioned: {files}\n"
        "Provide a JSON with keys: cause, action, risk (low|medium|high), steps (list of short plain steps)."
    )

    try:
        raw = ask(prompt)
    except Exception:
        return {"needs a person"}

    if not raw:
        return {"needs a person"}

    try:
        parsed = json.loads(raw)
    except (json.JSONDecodeError, ValueError):
        return {"needs a person"}

    cause = parsed.get("cause", "")
    action = parsed.get("action", "")
    risk = parsed.get("risk", "")
    steps = parsed.get("steps", [])

    if not cause or not action or risk not in ("low", "medium", "high") or not isinstance(steps, list):
        return {"needs a person"}

    return {"cause": cause, "action": action, "risk": risk, "steps": steps}
