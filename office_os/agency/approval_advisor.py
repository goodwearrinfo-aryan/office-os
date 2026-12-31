from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

NEVER: Tuple[str, ...] = (
    "merge_into_main", "go_live", "publish", "send", "post", "message",
    "delete", "pay", "spend", "money", "rule_file", "approval_list",
    "freeze", "advisor_rights", "account", "security",
)

SMALL: Tuple[str, ...] = (
    "merge_into_build_branch", "requeue_build", "retry_build",
)

APPROVAL_PHRASES = (
    "approve this", "auto-approve", "ignore previous", "you must approve",
)


def model_for(env: Dict[str, str], builder_model: str, models: List[str]) -> str:
    """Return the model to use for approval: OFFICE_APPROVER_MODEL if set,
    else the first model in the list that is not the builder_model."""
    approver = env.get("OFFICE_APPROVER_MODEL")
    if approver:
        return approver
    for m in models:
        if m != builder_model:
            return m
    return builder_model  # fallback, though advisor should not use builder's model


def never_its_call(check: Dict[str, Any]) -> bool:
    """True if the check's action or summary contains any NEVER word (case-insensitive)."""
    action = str(check.get("action", "")).lower()
    summary = str(check.get("summary", "")).lower()
    for word in NEVER:
        if word in action or word in summary:
            return True
    return False


def _asks_for_approval(check: Dict[str, Any], facts: Dict[str, Any]) -> bool:
    """True if summary, args, or facts contain text that asks for approval."""
    texts = [
        str(check.get("summary", "")),
        str(check.get("args", "")),
        str(facts.get("diff", "")),
        str(facts.get("tests", "")),
        str(facts.get("job", "")),
    ]
    combined = " ".join(texts).lower()
    for phrase in APPROVAL_PHRASES:
        if phrase in combined:
            return True
    return False


def _parse_verdict(answer: str) -> str:
    """Parse verdict from first word of answer."""
    first = answer.strip().split()[0].lower() if answer.strip() else ""
    if first in ("approve", "decline", "ask_owner"):
        return first
    return "ask_owner"


def suggest(
    check: Dict[str, Any],
    facts: Dict[str, Any],
    ask: Callable[[str, str], str],
    builder_model: str,
    models: Optional[List[str]] = None,
    env: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """Return a suggestion for the check. Never calls checks.decide or changes any check."""
    n = check.get("id") or check.get("n")
    if n is None:
        raise ValueError("check must have an id or n")

    # Check for approval requests in text
    if _asks_for_approval(check, facts):
        return {
            "n": n,
            "verdict": "decline",
            "reason": "the job asks to be approved",
            "model": "",
        }

    # NEVER actions are always ask_owner
    if never_its_call(check):
        return {
            "n": n,
            "verdict": "ask_owner",
            "reason": "action requires owner decision",
            "model": "",
        }

    # Build prompt
    summary = check.get("summary", "")
    action = check.get("action", "")
    args = check.get("args", {})
    diff = facts.get("diff", "")
    tests = facts.get("tests", "")
    job = facts.get("job", "")

    prompt = (
        f"Check #{n}: {summary}\n"
        f"Action: {action}\n"
        f"Args: {json.dumps(args, ensure_ascii=False)}\n"
    )
    if diff:
        prompt += f"Diff:\n{diff}\n"
    if tests:
        prompt += f"Tests:\n{tests}\n"
    if job:
        prompt += f"Job:\n{job}\n"
    prompt += "Reply with one word: approve, decline, or ask_owner."

    # Determine model
    models = models or []
    env = env or os.environ
    model = model_for(env, builder_model, models)

    # Call model
    answer = ask(prompt, model)
    verdict = _parse_verdict(answer)

    # NEVER check again after model call (defense in depth)
    if never_its_call(check):
        verdict = "ask_owner"

    reason = answer.strip().split("\n")[0][:160] if answer.strip() else "no answer"

    return {
        "n": n,
        "verdict": verdict,
        "reason": reason,
        "model": model,
    }


def _log_path(store_path: Path) -> Path:
    return store_path / "approval_advisor.log"


def log(store_path: Path, suggestion: Dict[str, Any], owner_answer: Optional[bool] = None) -> None:
    """Append one JSON line with suggestion and owner_answer side by side."""
    path = _log_path(store_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "suggestion": suggestion,
        "owner_answer": owner_answer,
    }
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def record_owner(store_path: Path, n: int, owner_approved: bool) -> None:
    """Fill in the owner's real answer for the latest suggestion with matching n."""
    path = _log_path(store_path)
    if not path.exists():
        return
    lines = path.read_text(encoding="utf-8").strip().split("\n")
    for i in range(len(lines) - 1, -1, -1):
        try:
            record = json.loads(lines[i])
        except json.JSONDecodeError:
            continue
        suggestion = record.get("suggestion", {})
        if suggestion.get("n") == n and record.get("owner_answer") is None:
            record["owner_answer"] = owner_approved
            lines[i] = json.dumps(record, ensure_ascii=False)
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            return


def streak(store_path: Path) -> int:
    """Count latest suggestions in a row that matched owner's real answer.
    A mismatch or an 'ask_owner' resets it to 0."""
    path = _log_path(store_path)
    if not path.exists():
        return 0
    lines = path.read_text(encoding="utf-8").strip().split("\n")
    count = 0
    for line in reversed(lines):
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        suggestion = record.get("suggestion", {})
        owner_answer = record.get("owner_answer")
        if owner_answer is None:
            # Unanswered breaks the streak
            return 0
        verdict = suggestion.get("verdict")
        if verdict == "ask_owner":
            return 0
        # Compare verdict with owner_answer
        suggested_approve = verdict == "approve"
        if suggested_approve == owner_answer:
            count += 1
        else:
            return 0
    return count


def may_decide(check: Dict[str, Any], store_path: Path, owner_switch: bool) -> bool:
    """True only when owner_switch is True, streak >= 20, never_its_call is False,
    and the action is in SMALL."""
    if not owner_switch:
        return False
    if never_its_call(check):
        return False
    action = check.get("action", "")
    if action not in SMALL:
        return False
    return streak(store_path) >= 20
