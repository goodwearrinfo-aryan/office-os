from __future__ import annotations
import pathlib
import re


def folder(settings) -> pathlib.Path:
    """Return the app folder under settings.state with mode 0700."""
    path = settings.state / "app"
    path.mkdir(mode=0o700, exist_ok=True)
    return path


def file(settings, name: str) -> pathlib.Path:
    """Return a path in the app folder for a valid plain name ending in .json or .jsonl."""
    if not isinstance(name, str):
        raise ValueError("name must be a string")
    if len(name) > 64:
        raise ValueError("name too long")
    if not re.fullmatch(r"[a-z0-9_-]+\.(?:json|jsonl)", name):
        raise ValueError("invalid file name")
    return folder(settings) / name


def same_office(settings, office: str) -> bool:
    """Return True only when office is a non-empty string exactly equal to settings.tenant."""
    return isinstance(office, str) and office != "" and office == settings.tenant


def shared_paths(a, b) -> list:
    """Return names of fields among state, office_tree, brain_db, brain_inbox, reports that are the same path in both settings."""
    fields = ("state", "office_tree", "brain_db", "brain_inbox", "reports")
    shared = []
    for field in fields:
        path_a = getattr(a, field, None)
        path_b = getattr(b, field, None)
        if path_a is not None and path_b is not None and path_a == path_b:
            shared.append(field)
    return shared
