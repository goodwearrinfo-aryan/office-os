"""Office request form: prepare owner-approval job drafts.

Built switched off. Nothing is sent, paid or changed without the owner's yes.
"""
import json
import os
from pathlib import Path

OFFICE_REQUEST_FORM = "OFFICE_REQUEST_FORM"

FIELDS = [
    {"name": "client_name", "label": "Client name", "required": True},
    {"name": "service", "label": "Service", "required": True},
    {"name": "details", "label": "Details", "required": False},
    {"name": "budget_paise", "label": "Budget (paise)", "required": False},
]


def fields():
    """Return a copy of the form field descriptions."""
    return [dict(f) for f in FIELDS]


def _setting(office, key, default=""):
    """Read a setting from the Office Settings object."""
    getter = getattr(office, "get", None)
    if callable(getter):
        try:
            value = getter(key, default)
        except TypeError:
            try:
                value = getter(key)
            except Exception:
                value = default
        except Exception:
            value = default
        if value not in (None, ""):
            return value
    value = getattr(office, key, None)
    if value not in (None, ""):
        return value
    return os.environ.get(key, default)


def _enabled(office):
    """True only when the owner sets OFFICE_REQUEST_FORM=on."""
    return str(_setting(office, OFFICE_REQUEST_FORM, "off")).strip().lower() == "on"


def _now(clock):
    """Return the injected clock's timestamp."""
    return clock() if callable(clock) else str(clock)


def _clean_text(value):
    """Collapse whitespace and coerce to text."""
    return " ".join(str(value or "").split())


def _parse_budget(raw):
    """Parse a budget in paise; return (value, error)."""
    text = _clean_text(raw)
    if not text:
        return None, None
    try:
        value = int(text)
    except ValueError:
        return None, "budget_paise must be a whole number of paise"
    if value < 0:
        return None, "budget_paise must not be negative"
    return value, None


def draft(answers, office, state_dir=None, clock=None):
    """Check answers and prepare a job draft for owner approval.

    Saves only inside the private state folder; never sends or changes anything.
    """
    if not _enabled(office):
        return {"status": "off", "draft": None, "missing": [], "errors": [], "saved_path": None}

    answers = answers or {}
    cleaned = {name: _clean_text(answers.get(name)) for name in ("client_name", "service", "details")}
    missing = [name for name in ("client_name", "service") if not cleaned[name]]
    if missing:
        return {"status": "needs_answers", "draft": None, "missing": missing, "errors": [], "saved_path": None}

    budget, budget_error = _parse_budget(answers.get("budget_paise"))
    if budget_error:
        return {"status": "invalid", "draft": None, "missing": [], "errors": [budget_error], "saved_path": None}

    job = {
        "client_name": cleaned["client_name"],
        "service": cleaned["service"],
        "details": cleaned["details"],
        "budget_paise": budget,
        "status": "pending_owner_approval",
        "created_at": _now(clock),
        "source": "Office request form",
    }

    saved_path = None
    if state_dir is not None:
        folder = Path(state_dir) / "agency" / "request_form"
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / "draft.json"
        target.write_text(json.dumps(job, indent=2), encoding="utf-8")
        saved_path = str(target)

    return {"status": "ready_for_owner_approval", "draft": job, "missing": [], "errors": [], "saved_path": saved_path}
