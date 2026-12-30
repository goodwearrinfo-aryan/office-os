from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable


class BotPermissionsError(RuntimeError):
    """Raised when bot permissions operations fail."""


class BotPermissions:
    """Permissions for a single bot."""

    def __init__(self, permissions: dict[str, list[str]]) -> None:
        self._perms = set(permissions.get("permissions", []))

    def read(self) -> bool:
        return "read" in self._perms

    def build(self) -> bool:
        return "build" in self._perms

    def review(self) -> bool:
        return "review" in self._perms

    def plan(self) -> bool:
        return "plan" in self._perms


NEVER_GRANTABLE = {"merge", "deploy", "delete", "spend", "message"}
GRANTABLE_ACTIONS = {"read", "build", "review", "plan"}


def _load_permissions(
    settings: Any,
    *,
    read_file: Callable[[Path], str] = Path.read_text,
    agency_root: Callable[[Any], Path] | None = None,
) -> dict[str, list[str]]:
    """Load permissions table from the private state folder."""
    if agency_root is None:
        from office_os.store import agency_root as _agency_root
        agency_root = _agency_root

    root = agency_root(settings)
    perms_file = root / "bot_permissions.json"

    if not perms_file.exists():
        return {}

    try:
        content = read_file(perms_file)
        data = json.loads(content)
        return data.get("permissions", {})
    except (json.JSONDecodeError, OSError) as e:
        raise BotPermissionsError(f"Failed to load bot permissions: {e}") from e


def allowed(
    bot: str,
    action: str,
    settings: Any,
    *,
    read_file: Callable[[Path], str] = Path.read_text,
    agency_root: Callable[[Any], Path] | None = None,
) -> bool:
    """Return True if bot is allowed to perform action."""
    if action in NEVER_GRANTABLE:
        return False
    if action not in GRANTABLE_ACTIONS:
        return False

    permissions = _load_permissions(settings, read_file=read_file, agency_root=agency_root)
    bot_perms_list = permissions.get(bot, [])
    bp = BotPermissions({"permissions": bot_perms_list})

    method = getattr(bp, action, None)
    if method is None:
        return False
    return method()
