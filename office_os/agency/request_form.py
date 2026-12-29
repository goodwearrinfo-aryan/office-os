"""Office automation suite – agency request form.

The form is disabled by default. It can be enabled via the
`request_form_enabled` flag in the Settings object. When disabled,
`draft()` returns ``None``. When enabled, the function validates required
fields and returns a draft dictionary with defaults for optional fields.
No external state is persisted; all data lives in the returned dict.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any, Dict, List, Optional


@dataclass(frozen=True)
class Settings:
    """Configuration for the request form."""
    request_form_enabled: bool = False
    # Future settings can be added here.


# ----------------------------------------------------------------------
# Field definitions – internal, not part of public API.
# ----------------------------------------------------------------------
def _field_definitions() -> List[Dict[str, Any]]:
    """Return a list of field specifications used by :func:`draft`.

    Each spec contains:
        - ``name``: internal key used in the draft dict.
        - ``label``: human‑readable label (not used in drafts).
        - ``required``: ``True`` if the field must be supplied when the
          form is enabled.
        - ``default``: default value when the field is missing.
    """
    return [
        {"name": "agency_name", "label": "Agency Name", "required": True, "default": ""},
        {"name": "contact_name", "label": "Contact Name", "required": True, "default": ""},
        {"name": "contact_phone", "label": "Contact Phone", "required": True, "default": ""},
        {"name": "service_type", "label": "Service Type", "required": True, "default": ""},
        {"name": "service_date", "label": "Service Date", "required": True, "default": date.today().isoformat()},
        {"name": "notes", "label": "Notes", "required": False, "default": ""},
    ]


# Cache the field list – cheap and avoids repeated computation.
_FIELDS = _field_definitions()


def _validate(answers: Dict[str, Any]) -> List[str]:
    """Return a list of error messages for missing required fields.

    The function does **not** raise; it returns an empty list when the
    required fields are present.
    """
    errors: List[str] = []
    for spec in _FIELDS:
        if spec["required"]:
            value = answers.get(spec["name"], "")
            if value == "":
                errors.append(spec["label"])
    return errors


def draft(answers: Dict[str, Any], settings: Settings) -> Optional[Dict[str, Any]]:
    """Create a draft request form.

    Args:
        answers: Mapping of field names to user‑provided values.
        settings: Current Office settings; the form must be enabled.

    Returns:
        * ``None`` – if the form is disabled or any required field is missing/empty.
        * ``dict`` – a new dictionary containing all fields (required and optional)
          with defaults applied for missing optional fields. The dict is **not**
          mutated by the caller.

    The function never writes to disk or performs any I/O.
    """
    if not settings.request_form_enabled:
        return None

    missing_errors = _validate(answers)
    if missing_errors:
        return None

    draft_dict: Dict[str, Any] = {}
    for spec in _FIELDS:
        key = spec["name"]
        value = answers.get(key, "")
        if value == "" and not spec["required"]:
            value = spec["default"]
        draft_dict[key] = value

    return draft_dict


# ----------------------------------------------------------------------
# Public helper – expose the field list for introspection (used in tests).
# ----------------------------------------------------------------------
def _field_definitions() -> List[Dict[str, Any]]:  # pragma: no cover
    """Return the internal field definitions (same as private helper)."""
    return _FIELDS
