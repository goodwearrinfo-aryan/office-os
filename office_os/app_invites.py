"""Office app_invites module — manages one-time invitation codes."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from pathlib import Path


class Invites:
    """Keeps invites in one JSON file, written with mode 0600 via temp + os.replace."""

    def __init__(self, path: Path, clock=time.time):
        self._path = path
        self._clock = clock
        self._lock = threading.Lock()
        self._data = self._load()

    # ── load / save ──────────────────────────────────────────────

    def _load(self) -> dict:
        """Return the stored dict, or an empty one if the file is missing/bad."""
        try:
            text = self._path.read_text()
            data = json.loads(text)
            if isinstance(data, dict):
                return data
        except Exception:
            pass
        return {}

    def _save(self) -> None:
        """Write the current data as JSON with mode 0600 via a temp file + os.replace."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".tmp")
        data = dict(self._data)  # shallow copy
        tmp.write_text(json.dumps(data, indent=2))
        os.chmod(tmp, 0o600)
        os.replace(tmp, self._path)

    # ── public API ───────────────────────────────────────────────

    def create(self, person: str, role: str, by: str) -> str:
        """Create a new invite for *person* with *role* by *by*.

        Returns a one-time code.  Raises ValueError if the role is forbidden
        or the person does not look like an e‑mail address.
        """
        self._lock.acquire()
        try:
            self._validate_role(role)
            self._validate_person(person)

            # drop any earlier invite for this person
            self._data = {
                k: v for k, v in self._data.items()
                if not (isinstance(v, dict) and v.get("person") == person)
            }

            code = secrets.token_urlsafe(18)
            digest = hashlib.sha256(code.encode()).hexdigest()

            entry = {
                "id": digest,
                "person": person,
                "role": role,
                "by": by,
                "at": self._clock(),
            }
            self._data[digest] = entry
            self._save()
            return code
        finally:
            self._lock.release()

    def use(self, code: str):
        """Return ``{person, role}`` once and remove the invite, or ``None``.

        Codes wrong or older than 48 h are refused.  After 10 consecutive wrong
        attempts every code is refused for 15 min; a correct code resets the
        counter to zero.
        """
        self._lock.acquire()
        try:
            wrong = self._data.get("_wrong_count", 0)
            locked = self._data.get("_locked_until", 0)

            now = self._clock()
            if now < locked:
                # still in cooldown – any attempt resets the wrong counter
                self._data["_wrong_count"] = 0
                self._save()
                return None

            # compare the sha256 digest with constant‑time compare
            digest = hashlib.sha256(code.encode()).hexdigest()
            entry = None
            for key, value in self._data.items():
                if key in ("_wrong_count", "_locked_until"):
                    continue
                if hmac.compare_digest(key, digest):
                    entry = value
                    break

            if entry is None:
                # wrong code
                self._data["_wrong_count"] = wrong + 1
                if self._data["_wrong_count"] >= 10:
                    self._data["_locked_until"] = now + 15 * 60
                self._save()
                return None

            # correct code – but check 48‑h expiry
            if now - entry["at"] >= 48 * 3600:
                # expired – treat as wrong and remove
                del self._data[entry["id"]]
                self._data["_wrong_count"] = wrong + 1
                if self._data["_wrong_count"] >= 10:
                    self._data["_locked_until"] = now + 15 * 60
                else:
                    self._data.pop("_wrong_count", None)
                    self._data.pop("_locked_until", None)
                self._save()
                return None

            # success
            del self._data[entry["id"]]
            self._data.pop("_wrong_count", None)
            self._data.pop("_locked_until", None)
            self._save()
            return {"person": entry["person"], "role": entry["role"]}
        finally:
            self._lock.release()

    def waiting(self) -> list[dict]:
        """Return a list of live invites without their hashes.

        Each dict contains ``id``, ``person``, ``role``, ``by`` and ``at``.
        """
        self._lock.acquire()
        try:
            result = []
            for key, value in self._data.items():
                if key in ("_wrong_count", "_locked_until"):
                    continue
                if isinstance(value, dict):
                    result.append(dict(value))
            return result
        finally:
            self._lock.release()

    def cancel(self, invite_id: str) -> bool:
        """Remove the invite with *invite_id* and return ``True`` if it existed."""
        self._lock.acquire()
        try:
            entry = self._data.pop(invite_id, None)
            if entry is not None:
                self._data.pop("_wrong_count", None)
                self._data.pop("_locked_until", None)
                self._save()
                return True
            self._save()
            return False
        finally:
            self._lock.release()

    # ── validation ───────────────────────────────────────────────

    @staticmethod
    def _validate_role(role: str) -> None:
        """Raise ValueError if *role* is not one of the allowed ones."""
        if role not in ("viewer", "operator", "approver"):
            raise ValueError(f"invalid role {role!r}")

    @staticmethod
    def _validate_person(person: str) -> None:
        """Raise ValueError if *person* does not look like an e‑mail address."""
        if "@" not in person or "." not in person.split("@")[1]:
            raise ValueError(f"invalid person {person!r}")
