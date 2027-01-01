from __future__ import annotations

import json
import time
from typing import Any, Callable, Dict, List

ALWAYS_FREE_KEYS = {"safety", "undo", "kill_switch", "approvals", "export", "delete", "demo"}
ALWAYS_FREE_TITLE_WORDS = {"safety", "undo", "kill", "switch", "approval", "approvals", "export", "delete", "demo"}


def _is_always_free(feature: Dict[str, Any]) -> bool:
    """Check if a feature is always free by key or title keywords."""
    key = str(feature.get("key", "")).lower()
    title = str(feature.get("title", "")).lower()
    if key in ALWAYS_FREE_KEYS:
        return True
    for word in ALWAYS_FREE_TITLE_WORDS:
        if word in title:
            return True
    return False


def _always_free_reason(feature: Dict[str, Any]) -> str:
    """Return a human reason why this feature is always free."""
    key = str(feature.get("key", "")).lower()
    title = str(feature.get("title", "")).lower()
    if "safety" in key or "safety" in title:
        return "Safety features are always free"
    if "undo" in key or "undo" in title:
        return "Undo is always free"
    if "kill" in key or "kill" in title or "switch" in title:
        return "Kill switch is always free"
    if "approval" in key or "approval" in title:
        return "Approvals are always free"
    if "export" in key or "export" in title:
        return "Export your data is always free"
    if "delete" in key or "delete" in title:
        return "Delete your data is always free"
    if "demo" in key or "demo" in title:
        return "Demo mode is always free"
    return "This feature is always free"


def _load_state(settings) -> Dict[str, Any]:
    from .autonomy import _read
    return _read(settings, "free-or-paid.json")


def _save_state(settings, data: Dict[str, Any]) -> None:
    from .autonomy import _write
    _write(settings, "free-or-paid.json", data)


def set_rule(settings, text: str) -> None:
    """Save the owner's rule (max 500 chars) about who uses Office free or paid."""
    data = _load_state(settings)
    data["rule"] = text[:500]
    _save_state(settings, data)


def rule(settings) -> str:
    """Return the saved owner rule, or empty string."""
    data = _load_state(settings)
    return data.get("rule", "")


def suggest(settings, features: List[Dict[str, Any]], ask: Callable[[str], str]) -> List[Dict[str, Any]]:
    """Ask the owner (via ask) to label each feature free/paid with reason and risk."""
    saved_rule = rule(settings)
    feature_keys = {f["key"] for f in features}
    prompt_parts = []
    if saved_rule:
        prompt_parts.append(f"Owner's rule: {saved_rule}")
    prompt_parts.append("Features:")
    for f in features:
        prompt_parts.append(f"- {f['key']}: {f['title']} — {f['what']}")
    prompt_parts.append(
        "Return a JSON list of objects with keys: key, plan (free or paid), why (≤25 words), risk. "
        "Include all features above."
    )
    prompt = "\n".join(prompt_parts)

    try:
        response = ask(prompt)
        model_list = json.loads(response)
    except Exception:
        return [
            {"key": f["key"], "plan": "ask", "why": "Not sure, please choose", "risk": ""}
            for f in features
        ]

    model_by_key = {item.get("key"): item for item in model_list if isinstance(item, dict)}
    result = []

    for f in features:
        key = f["key"]
        if _is_always_free(f):
            result.append({
                "key": key,
                "plan": "free",
                "why": _always_free_reason(f),
                "risk": model_by_key.get(key, {}).get("risk", "")
            })
            continue

        model_item = model_by_key.get(key)
        if not model_item:
            result.append({"key": key, "plan": "ask", "why": "Not sure, please choose", "risk": ""})
            continue

        plan = model_item.get("plan")
        if plan not in ("free", "paid"):
            result.append({"key": key, "plan": "ask", "why": "Not sure, please choose", "risk": ""})
            continue

        why = str(model_item.get("why", "")).strip()
        risk = str(model_item.get("risk", "")).strip()
        result.append({"key": key, "plan": plan, "why": why, "risk": risk})

    for key, model_item in model_by_key.items():
        if key not in feature_keys:
            result.append({
                "key": key,
                "plan": "ask",
                "why": "Not sure, please choose",
                "risk": str(model_item.get("risk", ""))
            })

    return result


def decide(settings, key: str, plan: str, by: str) -> None:
    """Save the owner's decision for a feature. Only by='owner' is allowed."""
    if by != "owner":
        raise PermissionError("Only the owner may decide")
    if plan not in ("free", "paid"):
        raise ValueError("plan must be 'free' or 'paid'")
    data = _load_state(settings)
    decisions = data.setdefault("decisions", {})
    decisions[key] = {"plan": plan, "by": by, "at": time.time()}
    _save_state(settings, data)


def plan_of(settings, key: str) -> str:
    """Return 'free', 'paid', or 'undecided' based on owner decisions and always-free list."""
    if key in ALWAYS_FREE_KEYS:
        return "free"
    data = _load_state(settings)
    decisions = data.get("decisions", {})
    if key in decisions:
        return decisions[key].get("plan", "undecided")
    return "undecided"


def page(settings) -> str:
    """Return Markdown with Free, Paid, Waiting for you sections."""
    data = _load_state(settings)
    decisions = data.get("decisions", {})

    free_keys = [k for k, v in decisions.items() if v.get("plan") == "free"]
    paid_keys = [k for k, v in decisions.items() if v.get("plan") == "paid"]
    undecided_keys = [k for k in decisions if k not in free_keys and k not in paid_keys]

    lines = []
    lines.append("## Free")
    if free_keys:
        for k in free_keys:
            lines.append(f"- {k}")
    else:
        lines.append("No free features yet.")
    lines.append("")
    lines.append("## Paid")
    if paid_keys:
        for k in paid_keys:
            lines.append(f"- {k}")
    else:
        lines.append("No paid features yet.")
    lines.append("")
    lines.append("## Waiting for you")
    if undecided_keys:
        for k in undecided_keys:
            lines.append(f"- {k}")
    else:
        lines.append("Nothing waiting.")
    return "\n".join(lines)
