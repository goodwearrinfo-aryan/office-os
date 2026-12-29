"""Safety page for Office OS agency module.

This module provides a function to generate a one-page Markdown summary
of the safety status of various safeguards used by small Indian businesses.
"""

from __future__ import annotations

from typing import Final


def _color_for_status(status: str) -> str:
    """Return the color word for a safeguard status.

    Args:
        status: The status of a safeguard, one of 'ok', 'warning', 'critical', or any other value.

    Returns:
        'green' for 'ok', 'amber' for 'warning', 'red' for 'critical', 'unknown' otherwise.
    """
    if status == "ok":
        return "green"
    if status == "warning":
        return "amber"
    if status == "critical":
        return "red"
    return "unknown"


def status(parts: dict[str, str]) -> str:
    """Generate a one-page Markdown summary of safeguard statuses.

    Args:
        parts: A dictionary mapping safeguard names to their status strings.
                 Expected keys are:
                 - 'kill_switch'
                 - 'spend_lock'
                 - 'auto_merge_switch'
                 - 'daily_call_cap'
                 - 'backup_age'
                 - 'last_secret_scan'

    Returns:
        A Markdown formatted string with one line per safeguard, showing the
        status word in green, amber, red, or unknown.

    Example:
        >>> status({
        ...     'kill_switch': 'ok',
        ...     'spend_lock': 'warning',
        ...     'auto_merge_switch': 'critical',
        ...     'daily_call_cap': 'ok',
        ...     'backup_age': 'warning',
        ...     'last_secret_scan': 'ok',
        ... })
        '# Safety Summary\n\n- kill_switch: green\n- spend_lock: amber\n- auto_merge_switch: red\n- daily_call_cap: green\n- backup_age: amber\n- last_secret_scan: green'
    """
    # Define the order of parts as per the specification.
    part_order: Final = [
        "kill_switch",
        "spend_lock",
        "auto_merge_switch",
        "daily_call_cap",
        "backup_age",
        "last_secret_scan",
    ]

    lines = ["# Safety Summary"]
    for part in part_order:
        status_val = parts.get(part, "unknown")
        color = _color_for_status(status_val)
        lines.append(f"- {part}: {color}")

    return "\n".join(lines)


# The following line ensures that the module can be imported without side effects.
# Office, never crew, in any text a person reads.
__all__ = ["status"]
