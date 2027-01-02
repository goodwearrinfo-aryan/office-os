from __future__ import annotations

import os
from typing import Callable, List, Dict, Any, Optional


class LeadsFinderError(RuntimeError):
    """Error raised by LeadsFinder."""


class LeadsFinder:
    """Finds small automation agency leads for Office."""

    def __init__(
        self,
        search: Optional[Callable[[], List[Dict[str, str]]]] = None,
    ) -> None:
        """Initialize with an injected search callable."""
        self._search = search
        self._enabled = os.environ.get("OFFICE_LEAD_FINDER", "off").lower() == "on"
        self._drafts: List[Dict[str, Any]] = []
        self._approvals: List[Dict[str, Any]] = []

    def enable(self, enabled: str) -> None:
        """Toggle OFFICE_LEAD_FINDER on or off."""
        if enabled not in ("on", "off"):
            raise LeadsFinderError("enable value must be 'on' or 'off'")
        self._enabled = enabled == "on"

    def find(self, seen: List[str]) -> List[Dict[str, str]]:
        """Find new leads using search, skipping seen ones. Returns new leads with name, site, why."""
        if not self._enabled or self._search is None:
            return []

        self._drafts = []
        self._approvals = []

        all_leads = self._search()
        if not isinstance(all_leads, list):
            raise LeadsFinderError("search must return a list")

        seen_set = set(seen)
        new_leads: List[Dict[str, str]] = []

        for lead in all_leads:
            if not isinstance(lead, dict):
                continue
            name = lead.get("name", "")
            site = lead.get("site", "")
            if name in seen_set or site in seen_set:
                continue
            new_leads.append(lead)
            self._drafts.append({
                "lead": lead,
                "type": "draft",
                "status": "pending",
            })
            self._approvals.append({
                "lead": lead,
                "type": "approval",
                "status": "pending",
            })

        return new_leads

    def get_drafts(self) -> List[Dict[str, Any]]:
        """Return prepared drafts."""
        if not self._enabled:
            return []
        return self._drafts.copy()

    def get_approvals(self) -> List[Dict[str, Any]]:
        """Return approval requests."""
        if not self._enabled:
            return []
        return self._approvals.copy()
