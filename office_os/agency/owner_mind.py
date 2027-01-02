"""Owner mind: recall past decisions, build a brief, suggest a next step, and sanitise text for public use."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from .decisions import entries, record
from .store import agency_root


class _DecisionStore:
    """Adapter that presents decisions.jsonl entries in the shape the old Store returned."""

    def __init__(self, settings) -> None:
        self._settings = settings

    def all(self) -> List[Dict[str, Any]]:
        raw = entries(self._settings)
        transformed = []
        for d in raw:
            transformed.append({
                "id": d["id"],
                "title": d["job"],
                "kind": d["kind"],
                "choice": d["choice"],
            })
        return transformed

    def add(self, item: Dict[str, Any]) -> Dict[str, Any]:
        """Add a decision via decisions.record, mapping title->job."""
        kind = item.get("kind", "")
        title = item.get("title", "")
        choice = item.get("choice", "")
        reason = item.get("reason", "")
        # decisions.record expects kind, choice, reason, job
        return record(self._settings, kind=kind, choice=choice, reason=reason, job=title)


def _decisions_store(settings) -> _DecisionStore:
    """Return an object with an .all() method that yields decisions in the legacy format."""
    return _DecisionStore(settings)


def _guide_path(settings) -> Path:
    """Path to the way-of-thinking guide."""
    return Path(settings.office_tree) / "way_of_thinking.md"


def _read_guide(path: Path) -> str:
    """Read the guide file; return empty string if missing or unreadable."""
    try:
        return path.read_text(encoding="utf-8")
    except Exception:
        return ""


def _shared_words(a: str, b: str) -> int:
    """Count words that appear in both strings (case-insensitive)."""
    if not a or not b:
        return 0
    set_a = set(a.lower().split())
    set_b = set(b.lower().split())
    return len(set_a & set_b)


def closest(settings, job_title: str, kind: str, k: int = 3) -> List[Dict[str, Any]]:
    """Return up to k decisions closest to the job.

    Same kind first, then by number of shared words in the title.
    """
    if k <= 0:
        return []
    store = _decisions_store(settings)
    decisions = store.all()
    if not decisions:
        return []

    scored = []
    for d in decisions:
        kind_match = 1 if d.get("kind") == kind else 0
        shared = _shared_words(job_title, d.get("title", ""))
        scored.append((kind_match, shared, d))

    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return [d for _, _, d in scored[:k]]


def brief(settings, job_title: str, kind: str) -> str:
    """Build a prompt brief for a worker: guide, past decisions, and the rule."""
    parts = []

    guide_text = _read_guide(_guide_path(settings))
    if guide_text:
        parts.append(guide_text.strip())

    decisions = closest(settings, job_title, kind, k=3)
    if decisions:
        parts.append("Past decisions:")
        for d in decisions:
            parts.append(f"- {d.get('id')}: {d.get('title')} -> {d.get('choice')}")

    parts.append(
        "Rule: say which past choice you followed; with no close match, ask Aryan instead of guessing."
    )
    return "\n".join(parts)


def suggest(settings, job_title: str, kind: str) -> Dict[str, Any]:
    """Return a suggestion based on the closest past decision of the same kind.

    The suggestion is never an approval; merges, spending, messages, etc. still need Aryan's yes.
    """
    matches = closest(settings, job_title, kind, k=1)
    if matches and matches[0].get("kind") == kind:
        followed = matches[0].get("id")
        suggestion = matches[0].get("choice", "")
    else:
        followed = None
        suggestion = "Ask Aryan"
    return {"suggestion": suggestion, "followed": followed, "approval": False}


def public_safe(text: Any) -> str:
    """Remove lines that contain private markers (reason, choice, [private])."""
    if not isinstance(text, str):
        text = str(text)
    lines = text.splitlines()
    kept = []
    for line in lines:
        low = line.lower()
        if "reason" in low or "choice" in low or "[private]" in low:
            continue
        kept.append(line)
    return "\n".join(kept)


def read_decisions(settings) -> List[Dict[str, Any]]:
    """Read all decisions from decisions.jsonl via decisions.entries.

    Returns empty list if file is missing or unreadable.
    """
    try:
        return entries(settings)
    except Exception:
        return []


def get_decision_by_id(settings, decision_id: str) -> Optional[Dict[str, Any]]:
    """Find a single decision by its id.

    Returns None if not found or on any read error.
    """
    try:
        all_decisions = entries(settings)
        for d in all_decisions:
            if str(d.get("id")) == str(decision_id):
                return d
        return None
    except Exception:
        return None
