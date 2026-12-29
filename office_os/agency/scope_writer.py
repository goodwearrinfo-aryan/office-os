"""Scope writer for Office, injects model calls, returns [PRICE] placeholder."""

from __future__ import annotations

PLACEHOLDER = "[PRICE]"
_SECTIONS = ("in_scope", "out_of_scope", "steps", "client_provides")


def _parse_items(lines: list[str], /) -> list[str]:
    """Return non-empty, non-skip items from bullet or numbered lines."""
    result: list[str] = []
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped == "skip":
            continue
        if stripped.startswith("- "):
            result.append(stripped[2:])
        elif stripped[:2].rstrip(".").isdigit() and "." in stripped:
            result.append(stripped[stripped.index(".") + 1:].lstrip())
        else:
            result.append(stripped)
    return result


def _parse_reply(reply: str, /) -> dict[str, list[str]]:
    """Split a reply string into the four section lists."""
    sections: dict[str, list[str]] = {name: [] for name in _SECTIONS}
    current: str | None = None
    for line in reply.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        matched = False
        for name in _SECTIONS:
            if stripped.startswith(name + ":"):
                current = name
                matched = True
                break
        if matched:
            continue
        if current is not None:
            sections[current].append(stripped)
    return sections


class ScopeWriter:
    """Ask a model for scope items and render a draft with [PRICE] placeholder."""

    def __init__(self, office, model) -> None:
        self.office = office
        self.model = model

    def scope(self, request: str, ask: str) -> dict[str, object]:
        """Ask the model for scope details; price stays [PRICE] placeholder."""
        prompt = (
            f"Request: {request}\n"
            f"Notes: {ask}\n"
            "Please list in_scope, out_of_scope, steps, and client_provides items."
        )
        reply = self.model(prompt)
        parts: dict[str, object] = {
            name: _parse_items(raw) for name, raw in _parse_reply(reply).items()
        }
        parts["price"] = PLACEHOLDER
        return parts

    def draft(self, request: str, ask: str) -> str:
        """Render a draft text with all sections and the price placeholder."""
        parts = self.scope(request, ask)
        lines: list[str] = []
        lines.append("In scope:")
        for item in parts["in_scope"]:
            lines.append(f"- {item}")
        lines.append("Out of scope:")
        for item in parts["out_of_scope"]:
            lines.append(f"- {item}")
        lines.append("Steps:")
        for idx, item in enumerate(parts["steps"], start=1):
            lines.append(f"{idx}. {item}")
        lines.append("Client provides:")
        for item in parts["client_provides"]:
            lines.append(f"- {item}")
        lines.append(f"Price: {PLACEHOLDER}")
        return "\n".join(lines)
