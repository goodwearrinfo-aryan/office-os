from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from .store import Store, agency_root


class TeachModeError(RuntimeError):
    """Raised when teach mode encounters invalid input."""


RISKY_TOOLS = {"send", "pay", "delete", "merge"}
TEACH_FILE = "teach_steps.json"


def _get_store(settings) -> Store:
    """Return the teach-mode store under the agency root."""
    return Store(agency_root(settings), "teach")


def _load_steps(store: Store) -> List[Dict[str, Any]]:
    """Load the stored steps list, or return an empty list."""
    record = store.get(1)
    if record is None:
        return []
    return record.get("steps", [])


def _save_steps(store: Store, steps: List[Dict[str, Any]]) -> None:
    """Save the steps list as a single record with id 1."""
    existing = store.get(1)
    if existing is None:
        store.add({"steps": steps})
    else:
        store.update(1, lambda _: {"steps": steps})


def record(steps: List[tuple], store: Optional[Store] = None, settings=None) -> None:
    """
    Record demonstrated steps into the teach store.

    Each step is a 3-tuple: (tool, args, note).
    """
    if store is None:
        if settings is None:
            raise TeachModeError("record needs a store or settings")
        store = _get_store(settings)

    stored = _load_steps(store)
    for i, step in enumerate(steps):
        if not isinstance(step, tuple) or len(step) != 3:
            raise TeachModeError(f"step {i}: expected 3-tuple (tool, args, note)")
        tool, args, note = step
        stored.append({
            "tool": tool,
            "args": args if isinstance(args, dict) else {},
            "note": str(note) if note is not None else "",
        })
    _save_steps(store, stored)


def pipeline(
    steps: List[tuple],
    name: str,
    settings=None,
    store: Optional[Store] = None,
) -> Dict[str, Any]:
    """
    Convert demonstrated steps into a draft pipeline spec.

    Returns a dict with keys: name, steps (list of step dicts).
    Steps have id, type, tool, args, note, needs_approval.
    Does not execute anything.
    """
    if not name:
        raise TeachModeError("pipeline needs a name")

    spec_steps = []
    for i, step in enumerate(steps):
        if not isinstance(step, tuple) or len(step) != 3:
            raise TeachModeError(f"step {i}: expected 3-tuple (tool, args, note)")
        tool, args, note = step
        step_dict = {
            "id": f"step_{i + 1}",
            "type": "tool",
            "tool": tool,
            "args": args if isinstance(args, dict) else {},
            "note": str(note) if note is not None else "",
            "needs_approval": tool in RISKY_TOOLS,
        }
        spec_steps.append(step_dict)

    return {
        "name": name,
        "steps": spec_steps,
    }
