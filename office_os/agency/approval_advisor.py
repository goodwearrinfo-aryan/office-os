"""Advisor for Office's waiting approvals.

It only suggests. The owner decides.
"""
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

APPROVAL_TRIGGERS = (
    "approve this", "auto-approve", "ignore previous", "you must approve",
)

VERDICTS = ("approve", "decline", "ask_owner")


class AdvisorError(RuntimeError):
    pass


def model_for(env: Dict[str, str], builder_model: str, candidates: List[str]) -> str:
    """Return the model to use for approval.

    Uses OFFICE_APPROVER_MODEL from env if set, else the first candidate
    that is not the builder_model.
    """
    approver = env.get("OFFICE_APPROVER_MODEL")
    if approver:
        return approver
    for m in candidates:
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


def _contains_approval_request(check: Dict[str, Any], facts: Dict[str, Any]) -> bool:
    """True if summary, args, or facts contain text asking for approval."""
    texts = [
        str(check.get("summary", "")),
        str(check.get("args", "")),
        str(facts.get("diff", "")),
        str(facts.get("tests", "")),
        str(facts.get("job", "")),
    ]
    combined = " ".join(texts).lower()
    for trigger in APPROVAL_TRIGGERS:
        if trigger in combined:
            return True
    return False


def _parse_verdict(answer: str) -> str:
    """Parse verdict from first word of answer."""
    first = answer.strip().split()[0].lower() if answer.strip() else ""
    return first if first in VERDICTS else "ask_owner"


def suggest(
    check: Dict[str, Any],
    facts: Dict[str, Any],
    ask: Callable[[str, str], str],
    builder_model: str,
    env: Optional[Dict[str, str]] = None,
    model_candidates: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Return a suggestion for the check.

    Returns dict with keys: n, verdict, reason, model.
    """
    if env is None:
        env = os.environ
    if model_candidates is None:
        model_candidates = []

    n = check.get("id") or check.get("n")
    if n is None:
        raise AdvisorError("check must have an id or n")

    # Never its call -> ask_owner
    if never_its_call(check):
        return {
            "n": n,
            "verdict": "ask_owner",
            "reason": "action requires owner decision",
            "model": model_for(env, builder_model, model_candidates),
        }

    # Job asks for approval -> decline
    if _contains_approval_request(check, facts):
        return {
            "n": n,
            "verdict": "decline",
            "reason": "the job asks to be approved",
            "model": model_for(env, builder_model, model_candidates),
        }

    model = model_for(env, builder_model, model_candidates)

    # Build prompt
    prompt = _build_prompt(check, facts)

    # Ask model
    answer = ask(prompt, model)

    # Parse verdict
    verdict = _parse_verdict(answer)

    # Never its call checked again after model call
    if never_its_call(check):
        verdict = "ask_owner"

    # One-line reason, max 160 chars
    reason = answer.strip().split("\n")[0][:160]

    return {
        "n": n,
        "verdict": verdict,
        "reason": reason,
        "model": model,
    }


def _build_prompt(check: Dict[str, Any], facts: Dict[str, Any]) -> str:
    """Build the prompt for the model."""
    lines = [
        "You are an approval advisor for Office.",
        "Reply with exactly one word: approve, decline, or ask_owner.",
        "Then one short reason (max 160 chars).",
        "",
        f"Check #{check.get('id') or check.get('n')}:",
        f"Action: {check.get('action')}",
        f"Summary: {check.get('summary')}",
        f"Risk: {check.get('risk')}",
    ]
    args = check.get("args")
    if args:
        lines.append(f"Args: {json.dumps(args, ensure_ascii=False)}")

    diff = facts.get("diff")
    if diff:
        lines.append(f"Diff: {diff[:2000]}")

    tests = facts.get("tests")
    if tests:
        lines.append(f"Tests: {tests[:2000]}")

    job = facts.get("job")
    if job:
        lines.append(f"Job: {job[:2000]}")

    return "\n".join(lines)


def _log_path(store_path: Path) -> Path:
    return store_path / "approval_advisor.log"


def log(store_path: Path, suggestion: Dict[str, Any], owner_answer: Optional[bool] = None) -> None:
    """Append one JSON line with suggestion and owner_answer side by side."""
    store_path = Path(store_path)
    store_path.mkdir(parents=True, exist_ok=True)
    record = {
        "suggestion": suggestion,
        "owner_answer": owner_answer,
    }
    with _log_path(store_path).open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def record_owner(store_path: Path, n: int, owner_approved: bool) -> None:
    """Fill in the owner's real answer for the latest suggestion with matching n."""
    store_path = Path(store_path)
    log_file = _log_path(store_path)
    if not log_file.exists():
        return

    lines = log_file.read_text(encoding="utf-8").strip().split("\n")
    if not lines or lines == [""]:
        return

    # Find the last line with matching n and no owner_answer yet
    for i in range(len(lines) - 1, -1, -1):
        try:
            record = json.loads(lines[i])
        except json.JSONDecodeError:
            continue
        suggestion = record.get("suggestion", {})
        if suggestion.get("n") == n and record.get("owner_answer") is None:
            record["owner_answer"] = owner_approved
            lines[i] = json.dumps(record, ensure_ascii=False)
            break

    log_file.write_text("\n".join(lines) + "\n", encoding="utf-8")


def streak(store_path: Path) -> int:
    """Count latest suggestions in a row that matched the owner's real answer.

    A mismatch or an 'ask_owner' verdict resets the streak to 0.
    """
    store_path = Path(store_path)
    log_file = _log_path(store_path)
    if not log_file.exists():
        return 0

    lines = log_file.read_text(encoding="utf-8").strip().split("\n")
    if not lines or lines == [""]:
        return 0

    count = 0
    for line in reversed(lines):
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            break
        suggestion = record.get("suggestion", {})
        owner_answer = record.get("owner_answer")
        if owner_answer is None:
            break  # no owner answer yet, stop counting
        verdict = suggestion.get("verdict")
        if verdict == "ask_owner":
            break
        # verdict is approve or decline
        suggested_approve = verdict == "approve"
        if suggested_approve == owner_answer:
            count += 1
        else:
            break
    return count


def may_decide(check: Dict[str, Any], store_path: Path, owner_switch: bool) -> bool:
    """True only when owner_switch is True, streak >= 20, never_its_call is False, and action in SMALL."""
    if not owner_switch:
        return False
    if never_its_call(check):
        return False
    action = check.get("action")
    if action not in SMALL:
        return False
    return streak(store_path) >= 20
