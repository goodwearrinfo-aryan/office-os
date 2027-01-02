from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import tempfile
import threading
import time
from typing import Any, Callable, Dict, List, Optional


class Sessions:
    """Manage sign-in sessions stored in a JSON file."""

    def __init__(self, path: str, clock: Callable[[], float] = time.time) -> None:
        self._path = path
        self._clock = clock
        self._lock = threading.Lock()

    def _load(self) -> List[Dict[str, Any]]:
        """Load sessions from file, return empty list if missing or broken."""
        try:
            with open(self._path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, list):
                return data
        except (OSError, json.JSONDecodeError):
            pass
        return []

    def _save(self, sessions: List[Dict[str, Any]]) -> None:
        """Write sessions to file atomically with mode 0600."""
        dirname = os.path.dirname(self._path) or "."
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=dirname, delete=False
        ) as tmp:
            json.dump(sessions, tmp)
            tmp_path = tmp.name
        try:
            os.replace(tmp_path, self._path)
            os.chmod(self._path, 0o600)
        except OSError:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise

    def _hash_secret(self, secret: str) -> str:
        """Return sha256 hex digest of secret."""
        return hashlib.sha256(secret.encode("utf-8")).hexdigest()

    def create(self, person: str, device: str) -> str:
        """Create a new session, store its hash, return the secret."""
        secret = secrets.token_urlsafe(32)
        now = self._clock()
        session = {
            "id": secrets.token_urlsafe(16),
            "person": person,
            "device": device,
            "hash": self._hash_secret(secret),
            "created": now,
            "seen": now,
        }
        with self._lock:
            sessions = self._load()
            sessions.append(session)
            self._save(sessions)
        return secret

    def verify(self, secret: Optional[str]) -> Optional[Dict[str, Any]]:
        """Verify secret, update seen, return record without hash or None."""
        if not secret:
            return None
        secret_hash = self._hash_secret(secret)
        now = self._clock()
        with self._lock:
            sessions = self._load()
            for i, sess in enumerate(sessions):
                if hmac.compare_digest(sess["hash"], secret_hash):
                    # check expiration
                    if now - sess["seen"] > 30 * 86400:
                        return None
                    if now - sess["created"] > 90 * 86400:
                        return None
                    # update seen
                    sess["seen"] = now
                    self._save(sessions)
                    # return copy without hash
                    return {
                        "id": sess["id"],
                        "person": sess["person"],
                        "device": sess["device"],
                        "created": sess["created"],
                        "seen": sess["seen"],
                    }
        return None

    def devices(self, person: str) -> List[Dict[str, Any]]:
        """Return list of sessions for person, oldest first, without hashes."""
        with self._lock:
            sessions = self._load()
        user_sessions = [s for s in sessions if s["person"] == person]
        user_sessions.sort(key=lambda s: s["created"])
        return [
            {
                "id": s["id"],
                "person": s["person"],
                "device": s["device"],
                "created": s["created"],
                "seen": s["seen"],
            }
            for s in user_sessions
        ]

    def end(self, person: str, session_id: str) -> bool:
        """Remove one session if it belongs to person, return True if removed."""
        with self._lock:
            sessions = self._load()
            for i, sess in enumerate(sessions):
                if sess["id"] == session_id and sess["person"] == person:
                    sessions.pop(i)
                    self._save(sessions)
                    return True
        return False

    def end_all(self, person: str) -> None:
        """Remove all sessions for person."""
        with self._lock:
            sessions = self._load()
            sessions = [s for s in sessions if s["person"] != person]
            self._save(sessions)


def cookie(secret: str, path: str) -> str:
    """Return Set-Cookie header value for the session secret."""
    max_age = "0" if secret == "" else "2592000"
    return (
        f"office_session={secret}; HttpOnly; Secure; SameSite=Strict; "
        f"Path={path}; Max-Age={max_age}"
    )


def from_header(text: str) -> str:
    """Extract office_session value from Cookie header."""
    if not text:
        return ""
    for part in text.split(";"):
        part = part.strip()
        if part.startswith("office_session="):
            return part[len("office_session=") :]
    return ""
