"""Write a short scope note for an Office job.

The note lists what is in scope, what is out of scope, the steps and what the
client provides. The price is left as a placeholder for the owner to fill in.
Nothing here sends messages, pays, deletes or merges anything.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, List, Optional

PRICE_PLACEHOLDER = "[PRICE]"

SECTION_IN_SCOPE = "In scope"
SECTION_OUT_OF_SCOPE = "Out of scope"
SECTION_STEPS = "Steps"
SECTION_CLIENT_PROVIDES = "Client provides"

SECTION_ORDER = (
    SECTION_IN_SCOPE,
    SECTION_OUT_OF_SCOPE,
    SECTION_STEPS,
    SECTION_CLIENT_PROVIDES,
)

_BULLETS = ("-", "*", "\u2022")
_EMPTY_LINE = "- (nothing written)"


@dataclass
class ScopeRequest:
    """What the owner knows about the job so far."""

    business: str
    client: str
    job: str
    notes: str = ""

    def as_prompt(self) -> str:
        """Build the text sent to the injected model."""
        lines = [
            "Write a short scope note for an Office job.",
            "",
            "Business: " + self.business.strip(),
            "Client: " + self.client.strip(),
            "Job: " + self.job.strip(),
        ]
        if self.notes.strip():
            lines.append("Notes: " + self.notes.strip())
        lines.append("")
        lines.append("Use these headings, in this order:")
        for name in SECTION_ORDER:
            lines.append(name + ":")
        lines.append("")
        lines.append("One item per line, each line starting with '- '.")
        lines.append("Do not write any price.")
        return "\n".join(lines)


@dataclass
class ScopeNote:
    """A written scope note. The price stays a placeholder."""

    in_scope: List[str] = field(default_factory=list)
    out_of_scope: List[str] = field(default_factory=list)
    steps: List[str] = field(default_factory=list)
    client_provides: List[str] = field(default_factory=list)
    price: str = PRICE_PLACEHOLDER

    def is_empty(self) -> bool:
        """True when no section has any item."""
        return not (self.in_scope or self.out_of_scope or self.steps or self.client_provides)

    def as_text(self) -> str:
        """Render the note as plain text for the owner."""
        blocks = []
        for name, items in self._sections():
            blocks.append(name + ":")
            if items:
                blocks.extend("- " + item for item in items)
            else:
                blocks.append(_EMPTY_LINE)
        blocks.append("")
        blocks.append("Price: " + self.price)
        return "\n".join(blocks)

    def _sections(self):
        """Return each section name with its items, in the fixed order."""
        return (
            (SECTION_IN_SCOPE, self.in_scope),
            (SECTION_OUT_OF_SCOPE, self.out_of_scope),
            (SECTION_STEPS, self.steps),
            (SECTION_CLIENT_PROVIDES, self.client_provides),
        )


class ScopeWriter:
    """Asks an injected model for a scope note."""

    def __init__(self, model: Callable[[str], str]) -> None:
        """Keep the injected model callable."""
        if not callable(model):
            raise TypeError("model must be a callable")
        self._model = model

    def scope(self, request: ScopeRequest) -> ScopeNote:
        """Ask the model once and turn the answer into a note."""
        _check_request(request)
        return build_note(self._model(request.as_prompt()))


def build_note(answer: Optional[str]) -> ScopeNote:
    """Read model text into a note, dropping anything unknown."""
    note = ScopeNote()
    section = None
    for line in (answer or "").splitlines():
        heading = _heading(line)
        if heading is not None:
            section = heading
            continue
        item = _bullet(line)
        if item is not None and section is not None:
            _add(note, section, item)
    return note


def _check_request(request: ScopeRequest) -> None:
    """Raise when a required field is missing."""
    for name in ("business", "client", "job"):
        if not getattr(request, name, "").strip():
            raise ValueError("scope request needs " + name)


def _heading(line: str) -> Optional[str]:
    """Return the section name a line starts, or None."""
    text = line.strip().lstrip("#").strip().rstrip(":").strip().lower()
    if not text:
        return None
    for name in SECTION_ORDER:
        if text == name.lower():
            return name
    return None


def _bullet(line: str) -> Optional[str]:
    """Return the item text of a bullet line, or None."""
    text = line.strip()
    if not text or text[0] not in _BULLETS:
        return None
    return text[1:].strip() or None


def _add(note: ScopeNote, section: str, item: str) -> None:
    """Put one item into the list for its section."""
    if section == SECTION_IN_SCOPE:
        note.in_scope.append(item)
    elif section == SECTION_OUT_OF_SCOPE:
        note.out_of_scope.append(item)
    elif section == SECTION_STEPS:
        note.steps.append(item)
    elif section == SECTION_CLIENT_PROVIDES:
        note.client_provides.append(item)
