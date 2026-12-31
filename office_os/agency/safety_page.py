from __future__ import annotations


class SafetyPage:
    """One-page Markdown summary of safeguard states."""

    PARTS = [
        ("kill_switch", "kill switch"),
        ("spend_lock", "spend lock"),
        ("auto_merge", "auto merge"),
        ("daily_call_cap", "daily call cap"),
        ("backup_age", "backup age"),
        ("last_secret_scan", "last secret scan"),
    ]

    def __init__(self, parts: dict) -> None:
        self.parts = parts

    def status(self) -> str:
        lines = []
        for key, display_name in self.PARTS:
            value = self.parts.get(key, "unknown")
            lines.append(f"{display_name}: {value}")
        return "\n".join(lines)
