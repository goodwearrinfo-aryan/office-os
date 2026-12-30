from __future__ import annotations


def why_not(person: dict, card: dict, now: float, only_approver: bool = False) -> str:
    """Return '' if person may decide this card, else a reason sentence."""
    # via must be exactly 'session'
    if person.get("via") != "session":
        return "A yes has to come from a person who is signed in to the app."

    # person office must be set and equal card office
    person_office = person.get("office")
    card_office = card.get("office")
    if not person_office or person_office != card_office:
        return "This belongs to another office."

    # role must be exactly 'approver' or 'admin'
    role = person.get("role")
    if role not in ("approver", "admin"):
        return "Only an approver of this office can allow or decline this."

    # asked_by must not be same person (case-insensitive), unless only_approver
    asked_by = card.get("asked_by", "")
    person_id = person.get("person", "")
    if not only_approver and asked_by and person_id and asked_by.lower() == person_id.lower():
        return "You asked for this, so someone else has to allow it."

    # warning check: signed_in_at at most 12 hours ago
    warning = card.get("warning", "")
    if warning:
        signed_in_at = person.get("signed_in_at")
        if signed_in_at is None or (now - signed_in_at) > 12 * 3600:
            return "Sign in again first, because this one can't be taken back."

    return ""


def record(person: dict, card: dict, decision: str, device: str, revision: int, now: float) -> dict:
    """Return audit line for decision; raise ValueError if decision not allow/decline."""
    if decision not in ("allow", "decline"):
        raise ValueError("decision must be 'allow' or 'decline'")
    return {
        "at": now,
        "who": person.get("person", ""),
        "office": person.get("office", ""),
        "ref": card.get("ref", ""),
        "decision": decision,
        "device": device,
        "revision": revision,
        "via": person.get("via", ""),
    }
