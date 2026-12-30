from __future__ import annotations
import re
from typing import Any


def pick(events: list[dict[str, Any]], seen: set[str], hour: int, wants: dict[str, bool]) -> list[dict[str, Any]]:
    """Chooses what to tell a phone based on events, seen keys, local hour, and requested kinds."""
    if hour >= 22 or hour <= 7:
        return []

    filtered = _filter_events(events, seen, wants)
    by_kind = _group_by_kind(filtered)
    return _build_notices(by_kind)


def _filter_events(events: list[dict[str, Any]], seen: set[str], wants: dict[str, bool]) -> list[tuple[str, dict[str, Any]]]:
    """Returns (key, event) for events that are wanted, unseen, and not repeated."""
    out = []
    seen_keys = set(seen)
    for event in events:
        kind = event.get("kind")
        if not wants.get(kind, False):
            continue
        key = f"{kind}:{event.get('ref', '')}"
        if key in seen_keys:
            continue
        seen_keys.add(key)
        out.append((key, event))
    return out


def _group_by_kind(items: list[tuple[str, dict[str, Any]]]) -> dict[str, list[tuple[str, dict[str, Any]]]]:
    """Groups (key, event) pairs by event kind."""
    groups: dict[str, list[tuple[str, dict[str, Any]]]] = {}
    for key, event in items:
        groups.setdefault(event["kind"], []).append((key, event))
    return groups


def _build_notices(by_kind: dict[str, list[tuple[str, dict[str, Any]]]]) -> list[dict[str, Any]]:
    """Builds notice dicts from grouped events."""
    notices = []
    for kind, items in by_kind.items():
        if len(items) > 3:
            notices.append(_grouped_notice(kind, items))
        else:
            notices.extend(_individual_notices(items))
    return notices


def _grouped_notice(kind: str, items: list[tuple[str, dict[str, Any]]]) -> dict[str, Any]:
    """Creates a single notice covering many events of one kind."""
    keys = [k for k, _ in items]
    first_title = items[0][1]["title"]
    return {
        "key": f"{kind}:group",
        "title": _grouped_title(kind, len(items)),
        "body": _sanitize_body(first_title),
        "open": _open_for_kind(kind),
        "keys": keys,
    }


def _individual_notices(items: list[tuple[str, dict[str, Any]]]) -> list[dict[str, Any]]:
    """Creates one notice per event."""
    return [
        {
            "key": key,
            "title": _title_for_kind(event["kind"]),
            "body": _sanitize_body(event["title"]),
            "open": _open_for_kind(event["kind"]),
        }
        for key, event in items
    ]


def _title_for_kind(kind: str) -> str:
    """Returns the notice title for a kind."""
    return {
        "yes": "Office needs your yes",
        "failed": "A job failed",
        "finished": "A job finished",
    }[kind]


def _grouped_title(kind: str, count: int) -> str:
    """Returns the grouped notice title for a kind."""
    return {
        "yes": f"{count} things need your yes",
        "failed": f"{count} jobs failed",
        "finished": f"{count} jobs finished",
    }[kind]


def _open_for_kind(kind: str) -> str:
    """Returns the open URL for a kind."""
    return {
        "yes": "#approvals",
        "failed": "#work",
        "finished": "#results",
    }[kind]


def _sanitize_body(text: str) -> str:
    """Replaces emails with 'someone', long phone numbers with 'a number', cuts to 80 chars."""
    text = re.sub(r"\S+@\S+", "someone", text)
    text = re.sub(r"\+?\d[\d\s-]{7,}\d", "a number", text)
    return text[:80]
