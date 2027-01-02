"""Office approvals: cards, fingerprint, problem, and timing helpers."""
import hashlib
import json
from typing import Any

HOLD = 10

INSIDE_STEPS = {
    "accounting.apar",
    "accounting.close",
    "accounting.journal",
    "accounting.lock_period",
    "accounting.purchase_invoice",
    "booking.request",
    "close.lock",
    "ledger.post",
    "order.book",
    "reminder.draft",
    "whatsapp.handoff",
}


def fingerprint(check: dict[str, Any]) -> str:
    """Short sha256 of action, summary and args only."""
    data = {
        "action": check.get("action", ""),
        "summary": check.get("summary", ""),
        "args": check.get("args", {}),
    }
    serialized = json.dumps(data, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialized.encode()).hexdigest()[:12]


def _check_card(check: dict[str, Any]) -> dict[str, Any]:
    """Build a card for a pending check."""
    args = check.get("args", {})
    action = check.get("action", "")
    warning = "" if action in INSIDE_STEPS else "Goes to someone outside"
    return {
        "ref": f"check:{check['id']}",
        "kind": "check",
        "title": check.get("summary", ""),
        "from": check.get("source", ""),
        "to": args.get("to", ""),
        "text": args.get("text", ""),
        "revision": fingerprint(check),
        "warning": warning,
        "can_edit": False,
        "options": [],
    }


def _draft_card(draft: dict[str, Any]) -> dict[str, Any]:
    """Build a card for a waiting draft."""
    to_addr = draft.get("to_addr", "")
    cc = draft.get("cc", "")
    to = f"{to_addr}, cc {cc}" if cc else to_addr
    return {
        "ref": f"draft:{draft['id']}",
        "kind": "message",
        "title": draft.get("task_title", ""),
        "from": "Dost",
        "to": to,
        "text": draft.get("body", ""),
        "revision": draft.get("revision", 0),
        "warning": "Goes to someone outside",
        "can_edit": True,
        "options": [],
    }


def _question_card(question: dict[str, Any]) -> dict[str, Any]:
    """Build a card for a ready question."""
    return {
        "ref": f"question:{question['id']}",
        "kind": "question",
        "title": question.get("title", ""),
        "from": "Office",
        "to": "",
        "text": question.get("question", ""),
        "revision": None,
        "warning": "",
        "can_edit": False,
        "options": question.get("options", []),
    }


def cards(checks: list[dict], drafts: list[dict], questions: list[dict]) -> list[dict]:
    """Join pending checks, waiting drafts, ready questions; newest created_at first."""
    items = []
    for check in checks:
        if check.get("status") == "pending":
            items.append((check["created_at"], _check_card(check)))
    for draft in drafts:
        if draft.get("status") == "waiting":
            items.append((draft["created_at"], _draft_card(draft)))
    for question in questions:
        if question.get("state") == "ready" and question.get("question"):
            items.append((question["created_at"], _question_card(question)))
    items.sort(key=lambda x: x[0], reverse=True)
    return [card for _, card in items]


def problem(card: dict[str, Any] | None, choice: str, revision: int | None) -> str:
    """Return '' or the plain reason a decision can't count."""
    if card is None:
        return "This no longer waits for you."
    kind = card.get("kind")
    if kind == "message":
        if revision != card.get("revision"):
            return "This changed after you opened it. Read it again."
        if choice not in ("allow", "decline"):
            return "Choose Allow or Decline."
        return ""
    if kind == "question":
        options = card.get("options", [])
        if choice not in options:
            return "Pick one of the answers."
        return ""
    return ""


def may_undo(decided_at: float, now: float) -> bool:
    """True if less than HOLD seconds have passed since decided_at."""
    return now - decided_at < HOLD


def ready_to_run(decided_at: float, now: float) -> bool:
    """True if HOLD seconds have passed since decided_at."""
    return not may_undo(decided_at, now)
