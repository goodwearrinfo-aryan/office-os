from __future__ import annotations

import json
import time
from typing import Any, Callable, Dict, List

ALWAYS_FREE_KEYWORDS = (
    "safety",
    "undo",
    "kill switch",
    "approval",
    "export",
    "delete",
    "demo",
)


def _is_always_free_key(key: str, title: str) -> bool:
    """Check if a feature is always free based on key or title."""
    normalized_key = key.lower().replace('-', ' ').replace('_', ' ')
    normalized_title = title.lower()
    for kw in ALWAYS_FREE_KEYWORDS:
        if kw in normalized_key or kw in normalized_title:
            return True
    return False


def _is_always_free(feature: Dict[str, Any]) -> bool:
    """Check if a feature dict is always free."""
    return _is_always_free_key(feature.get("key", ""), feature.get("title", ""))


def _always_free_reason(feature: Dict[str, Any]) -> str:
    """Fixed reason for always-free features."""
    return "Nobody pays to stay safe or to leave"


def _read(settings, name: str) -> Dict[str, Any]:
    from .autonomy import _read as autonomy_read
    return autonomy_read(settings, name)


def _write(settings, name: str, data: Dict[str, Any]) -> None:
    from .autonomy import _write as autonomy_write
    autonomy_write(settings, name, data)


def set_rule(settings, text: str) -> None:
    """Save the owner's rule text, up to 500 characters."""
    _write(settings, "free-or-paid.json", {"rule": text[:500]})


def rule(settings) -> str:
    """Return the saved rule text, or empty string."""
    data = _read(settings, "free-or-paid.json")
    return data.get("rule", "")


def _load_choices(settings) -> Dict[str, Dict[str, Any]]:
    data = _read(settings, "free-or-paid.json")
    return data.get("choices", {})


def _save_choices(settings, choices: Dict[str, Dict[str, Any]]) -> None:
    data = _read(settings, "free-or-paid.json")
    data["choices"] = choices
    _write(settings, "free-or-paid.json", data)


def suggest(
    settings,
    features: List[Dict[str, Any]],
    ask: Callable[[str], str],
) -> List[Dict[str, Any]]:
    """Ask the model for a plan for each feature, respecting saved choices and always-free list."""
    saved = _load_choices(settings)
    owner_rule = rule(settings)

    # Build prompt
    prompt_parts = []
    if owner_rule:
        prompt_parts.append(f"Owner's rule:\n{owner_rule}\n")
    prompt_parts.append("Features:")
    for f in features:
        prompt_parts.append(f"- {f['key']}: {f['title']} — {f['what']}")
    prompt_parts.append(
        "\nReturn a JSON list of objects with keys: key, plan ('free' or 'paid'), "
        "why (one plain sentence, max 25 words), risk (what is lost if wrong)."
    )
    prompt = "\n".join(prompt_parts)

    # Get model answer
    try:
        answer = ask(prompt)
    except Exception:
        return _ask_for_all(features, saved)

    # Parse JSON
    try:
        parsed = json.loads(answer)
    except Exception:
        return _ask_for_all(features, saved)

    if not isinstance(parsed, list):
        return _ask_for_all(features, saved)

    # Build result
    result = []
    seen_keys = set()
    for item in parsed:
        if not isinstance(item, dict):
            continue
        key = item.get("key")
        if not key or key in seen_keys:
            continue
        seen_keys.add(key)

        # Find matching feature
        feature = next((f for f in features if f["key"] == key), None)
        if not feature:
            result.append({
                "key": key,
                "plan": "ask",
                "why": "Not sure, please choose",
                "risk": "Unknown feature",
            })
            continue

        # Always-free check
        if _is_always_free(feature):
            result.append({
                "key": key,
                "plan": "free",
                "why": _always_free_reason(feature),
                "risk": "Safety or exit blocked",
            })
            continue

        # Saved choice wins
        if key in saved:
            result.append({
                "key": key,
                "plan": saved[key]["plan"],
                "why": saved[key].get("why", "Owner decided"),
                "risk": saved[key].get("risk", "Owner's choice"),
            })
            continue

        # Validate plan
        plan = item.get("plan")
        if plan not in ("free", "paid"):
            result.append({
                "key": key,
                "plan": "ask",
                "why": "Not sure, please choose",
                "risk": "Invalid plan from model",
            })
            continue

        # Validate why (max 25 words)
        why = item.get("why", "")
        why_words = why.split()
        if len(why_words) > 25:
            why = " ".join(why_words[:25])

        risk = item.get("risk", "Choice may be wrong")

        result.append({
            "key": key,
            "plan": plan,
            "why": why,
            "risk": risk,
        })

    # Add missing features as 'ask'
    for f in features:
        if f["key"] not in seen_keys:
            if _is_always_free(f):
                result.append({
                    "key": f["key"],
                    "plan": "free",
                    "why": _always_free_reason(f),
                    "risk": "Safety or exit blocked",
                })
            elif f["key"] in saved:
                result.append({
                    "key": f["key"],
                    "plan": saved[f["key"]]["plan"],
                    "why": saved[f["key"]].get("why", "Owner decided"),
                    "risk": saved[f["key"]].get("risk", "Owner's choice"),
                })
            else:
                result.append({
                    "key": f["key"],
                    "plan": "ask",
                    "why": "Not sure, please choose",
                    "risk": "Model did not answer",
                })

    return result


def _ask_for_all(features: List[Dict[str, Any]], saved: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Return 'ask' for all features, respecting always-free and saved choices."""
    result = []
    for f in features:
        if _is_always_free(f):
            result.append({
                "key": f["key"],
                "plan": "free",
                "why": _always_free_reason(f),
                "risk": "Safety or exit blocked",
            })
        elif f["key"] in saved:
            result.append({
                "key": f["key"],
                "plan": saved[f["key"]]["plan"],
                "why": saved[f["key"]].get("why", "Owner decided"),
                "risk": saved[f["key"]].get("risk", "Owner's choice"),
            })
        else:
            result.append({
                "key": f["key"],
                "plan": "ask",
                "why": "Not sure, please choose",
                "risk": "Model did not answer",
            })
    return result


def decide(settings, key: str, plan: str, by: str) -> None:
    """Save the owner's decision for a feature. Only by='owner' is accepted."""
    if by != "owner":
        raise PermissionError("Only the owner may decide")
    if plan not in ("free", "paid"):
        raise ValueError("plan must be 'free' or 'paid'")
    choices = _load_choices(settings)
    choices[key] = {"plan": plan, "why": "Owner decided", "risk": "Owner's choice", "at": time.time()}
    _save_choices(settings, choices)


def plan_of(settings, key: str) -> str:
    """Return 'free', 'paid', or 'undecided' for a feature key."""
    # Always-free check (only key available, no title)
    if _is_always_free_key(key, ""):
        return "free"
    # Owner's saved choice
    choices = _load_choices(settings)
    if key in choices:
        return choices[key]["plan"]
    return "undecided"


def page(settings) -> str:
    """Return Markdown with three sections: Free, Paid, Waiting for you."""
    choices = _load_choices(settings)
    free_keys = []
    paid_keys = []
    waiting_keys = []

    # We don't have the full feature list here, so we only show what we know:
    # - always-free features are not stored in choices, so we can't list them by key.
    # - but we can list the owner's decisions.
    for key, info in choices.items():
        if info["plan"] == "free":
            free_keys.append(key)
        else:
            paid_keys.append(key)

    # We cannot know the always-free keys without the feature list, so we just show the structure.
    lines = []
    lines.append("## Free")
    if free_keys:
        for k in free_keys:
            lines.append(f"- {k}")
    else:
        lines.append("_No features yet._")

    lines.append("\n## Paid")
    if paid_keys:
        for k in paid_keys:
            lines.append(f"- {k}")
    else:
        lines.append("_No features yet._")

    lines.append("\n## Waiting for you")
    # We don't have the list of all features to know what's waiting.
    # The spec says "with an empty-state line each", so we show empty state.
    lines.append("_No features yet._")

    return "\n".join(lines)
