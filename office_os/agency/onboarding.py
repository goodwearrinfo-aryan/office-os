"""Onboarding steps for a new agency client.

Steps are plain strings describing what to do.  The ``run`` function
executes them one‑by‑one via an injected ``apply(step)`` callable and stops
at the first failure, reporting everything that was done.

The whole module is switched off unless the environment variable
``OFFICE_ONBOARDING`` is set to ``on``.  Even then nothing is sent, paid or
published – only drafts or Approvals‑tab requests are prepared and the owner
must explicitly say ``yes``.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional


def plan(
    client: Dict[str, str],
) -> Dict[str, List[str]]:
    """Return the steps needed to set up an agency client.

    The returned dictionary contains:
        - ``tenant_id``       : the id to reserve in the tenant registry
        - ``state_folder``    : private folder under the tenant's state dir
        - ``job_lanes``       : default lanes for the job board
        - ``portal_token``    : token for the client portal (draft only)
        - ``welcome_checklist``: checklist items the client must complete

    The caller (``run``) will execute these steps through ``apply`` and stop
    at the first failure.
    """
    steps: List[str] = []

    # 1. Reserve a tenant id (simple, deterministic slug from client name)
    tenant_id = _slugify(client.get("name", "client"))
    steps.append(f"reserve_tenant_id:{tenant_id}")

    # 2. Create a private state folder for the client
    steps.append(f"create_state_folder:{tenant_id}")

    # 3. Set up default job lanes
    steps.append("setup_job_lanes")

    # 4. Generate a portal token (draft – never sent)
    steps.append(f"generate_portal_token:{tenant_id}")

    # 5. Build the welcome checklist
    steps.append("build_welcome_checklist")

    return {
        "tenant_id": [tenant_id],
        "state_folder": [f"tenants/{tenant_id}"],
        "job_lanes": ["new", "in_progress", "completed"],
        "portal_token": [f"token-{tenant_id}-draft"],
        "welcome_checklist": [
            "verify_email",
            "set_password",
            "connect_bank",
        ],
    }


def run(plan: Dict[str, List[str]], apply: Callable[[str], bool]) -> Optional[Dict[str, str]]:
    """Carry the steps out, stopping at the first failure.

    ``apply`` receives a step string and must return ``True`` on success or
    ``False`` on failure.  If any step returns ``False`` the function returns
    ``None`` and all steps executed so far are reported as ``done``.

    The function is a no‑op when ``OFFICE_ONBOARDING`` is not ``on``; it only
    prints the plan in that case.
    """
    # Switch off unless the owner explicitly turns it on
    if os.getenv("OFFICE_ONBOARDING", "off") != "on":
        print("Onboarding disabled (set OFFICE_ONBOARDING=on to prepare drafts).")
        return None

    done: List[str] = []
    for step_key in ("tenant_id", "state_folder", "job_lanes", "portal_token", "welcome_checklist"):
        for step in plan.get(step_key, []):
            if not apply(step):
                _report_done(done)
                return None
            done.append(step)

    # All steps succeeded – return a summary of what was created
    return {
        "tenant_id": plan["tenant_id"][0],
        "state_folder": plan["state_folder"][0],
        "job_lanes": plan["job_lanes"],
        "portal_token": plan["portal_token"][0],
        "welcome_checklist": plan["welcome_checklist"],
    }


def _slugify(name: str) -> str:
    """Lower‑case, replace runs of non‑alphanumerics with a single hyphen."""
    name = name.strip().lower()
    return re.sub(r"[^a-z0-9]+", "-", name).strip("-")


def _report_done(done: List[str]) -> None:
    """Print the steps that were attempted before a failure."""
    print("Onboarding stopped. Done so far:")
    for s in done:
        print(f"  - {s}")


# --------------------------------------------------------------------- #
#  Nothing is billed, emailed or published below this line.
# --------------------------------------------------------------------- #

__all__ = ["plan", "run", "_slugify", "_report_done"]
