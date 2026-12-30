from __future__ import annotations


class PilotChecklistError(RuntimeError):
    """Raised when a pilot checklist operation cannot proceed."""


class PilotChecklist:
    """Validate criteria required before launching an agency pilot."""

    def __init__(
        self,
        config: object | None = None,
        portal: object | None = None,
        workspace: object | None = None,
        approvals: object | None = None,
    ) -> None:
        self._config = config
        self._portal = portal
        self._workspace = workspace
        self._approvals = approvals

    def check_all(self) -> dict[str, str]:
        """Return a draft map of all checks with pass/fail values."""
        return {
            "billing": self.check_billing(),
            "portal": self.check_portal(),
            "workspace": self.check_workspace(),
            "approvals": self.check_approvals(),
        }

    def check_billing(self) -> str:
        """Return pass if billing is configured, else fail."""
        try:
            if self._config is None:
                return "fail"
            configured = getattr(self._config, "is_billing_configured", lambda: False)()
            return "pass" if configured else "fail"
        except Exception:
            return "fail"

    def check_portal(self) -> str:
        """Return pass if client portal is accessible, else fail."""
        try:
            if self._portal is None:
                return "fail"
            accessible = getattr(self._portal, "is_accessible", lambda: False)()
            return "pass" if accessible else "fail"
        except Exception:
            return "fail"

    def check_workspace(self) -> str:
        """Return pass if demo workspace is seeded, else fail."""
        try:
            if self._workspace is None:
                return "fail"
            seeded = getattr(self._workspace, "is_seeded", lambda: False)()
            return "pass" if seeded else "fail"
        except Exception:
            return "fail"

    def check_approvals(self) -> str:
        """Return pass if owner approvals are recorded, else fail."""
        try:
            if self._approvals is None:
                return "fail"
            recorded = getattr(self._approvals, "are_recorded", lambda: False)()
            return "pass" if recorded else "fail"
        except Exception:
            return "fail"
