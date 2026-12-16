"""Sign-in for Office OS: named tokens with scopes, and a write rate limit.

Scopes
  read     every read tool, resource and prompt
  submit   queue work: submit_brain_task, submit_mini_task
  approve  approve or decline a Duet request, on the owner's own word
  admin    administer Office OS: export and verify the audit log, see who
           has which role (identity.py). Never needed to use the office.

Tokens live in <state>/tokens.json (mode 0600) as SHA-256 hashes, never in
the clear: `python3 -m office_os token add NAME --scopes read,submit` prints
the token once and keeps only its hash. `token list` and `token revoke NAME`
manage them.

The older single OFFICE_OS_TOKEN still works and means read + submit. It
never grants approve: that needs a named token that asks for it.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import tempfile
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Deque, Dict, FrozenSet, Iterable, List, Optional

from .config import Settings

READ, SUBMIT, APPROVE, ADMIN = "read", "submit", "approve", "admin"
SCOPES = (READ, SUBMIT, APPROVE, ADMIN)
LEGACY_SCOPES = frozenset({READ, SUBMIT})
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,39}$")
TOKEN_PREFIX = "oos_"


class AuthError(ValueError):
    pass


@dataclass(frozen=True)
class Principal:
    """Who is calling, and what they may do."""
    name: str
    scopes: FrozenSet[str]
    via: str = "stdio"

    def can(self, scope: str) -> bool:
        return scope in self.scopes


def parse_scopes(text: str | Iterable[str]) -> FrozenSet[str]:
    items = text.split(",") if isinstance(text, str) else list(text)
    scopes = {s.strip().lower() for s in items if s and s.strip()}
    unknown = scopes - set(SCOPES)
    if unknown:
        raise AuthError(f"unknown scope(s): {', '.join(sorted(unknown))}; "
                        f"use {', '.join(SCOPES)}")
    if not scopes:
        raise AuthError("give at least one scope")
    if scopes - {READ}:
        scopes.add(READ)  # anyone who may act may also look
    return frozenset(scopes)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _load(settings: Settings) -> Dict[str, dict]:
    try:
        data = json.loads(settings.tokens_file.read_text())
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        raise AuthError(f"can't read {settings.tokens_file}: {exc}")
    return data.get("tokens", {}) if isinstance(data, dict) else {}


def _save(settings: Settings, tokens: Dict[str, dict]) -> None:
    folder = settings.tokens_file.parent
    folder.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(folder, 0o700)
    except OSError:
        pass
    fd, tmp = tempfile.mkstemp(dir=str(folder), prefix=".tmp-", suffix=".part")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w") as fh:
            json.dump({"version": 1, "tokens": tokens}, fh, indent=2, sort_keys=True)
        os.replace(tmp, settings.tokens_file)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def add_token(settings: Settings, name: str, scopes: Iterable[str] | str,
              now: Optional[float] = None, expires_days: Optional[float] = None,
              owner: Optional[str] = None) -> str:
    """Make a token, keep its hash, and return the token. It can't be shown again.

    expires_days: the token stops working after this many days (None = never).
    owner: who the token was made for (an email), so the audit log can say so.
    """
    if not NAME_RE.match(name or ""):
        raise AuthError("token names are 1-40 letters, digits, '.', '_' or '-'")
    granted = parse_scopes(scopes)
    tokens = _load(settings)
    if name in tokens:
        raise AuthError(f"a token named {name} already exists; revoke it first")
    if expires_days is not None and expires_days <= 0:
        raise AuthError("expires_days must be more than 0")
    token = TOKEN_PREFIX + secrets.token_urlsafe(32)
    made = time.time() if now is None else now
    entry = {"sha256": _hash(token), "scopes": sorted(granted), "created_at": made}
    if expires_days is not None:
        entry["expires_at"] = made + expires_days * 86400
    if owner:
        entry["owner"] = owner
    tokens[name] = entry
    _save(settings, tokens)
    return token


def list_tokens(settings: Settings) -> List[dict]:
    return [{"name": n, "scopes": v.get("scopes", []), "created_at": v.get("created_at"),
             "expires_at": v.get("expires_at"), "owner": v.get("owner")}
            for n, v in sorted(_load(settings).items())]


def revoke_token(settings: Settings, name: str) -> bool:
    tokens = _load(settings)
    if tokens.pop(name, None) is None:
        return False
    _save(settings, tokens)
    return True


def verify(settings: Settings, presented: Optional[str], via: str = "http",
           now: Optional[float] = None) -> Optional[Principal]:
    """The principal a bearer token belongs to, or None. Expired tokens are None."""
    if not presented:
        return None
    got = _hash(presented)
    now = time.time() if now is None else now
    match: Optional[Principal] = None
    for name, entry in _load(settings).items():
        if hmac.compare_digest(got, str(entry.get("sha256", ""))):
            expires = entry.get("expires_at")
            if expires is not None and now >= float(expires):
                match = None
                continue
            try:
                match = Principal(name, parse_scopes(entry.get("scopes", [])), via)
            except AuthError:
                match = None
    if match is None and settings.token and hmac.compare_digest(
            presented.encode(), settings.token.encode()):
        match = Principal("owner-token", LEGACY_SCOPES, via)
    return match


def bearer(header: Optional[str]) -> Optional[str]:
    if not header:
        return None
    kind, _, value = header.strip().partition(" ")
    return value.strip() if kind.lower() == "bearer" and value.strip() else None


def auth_configured(settings: Settings) -> bool:
    """Is there any way to sign in: a token, or single sign-on through a proxy?"""
    return settings.sso is not None or tokens_configured(settings)


def tokens_configured(settings: Settings) -> bool:
    try:
        return bool(settings.token) or bool(_load(settings))
    except AuthError:
        return bool(settings.token)


class RateLimiter:
    """At most `limit` acting calls per `window` seconds for each principal."""

    def __init__(self, limit: int = 30, window: float = 60.0):
        self.limit = limit
        self.window = window
        self._hits: Dict[str, Deque[float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str, now: Optional[float] = None) -> bool:
        now = time.monotonic() if now is None else now
        with self._lock:
            hits = self._hits.setdefault(key, deque())
            while hits and now - hits[0] >= self.window:
                hits.popleft()
            if len(hits) >= self.limit:
                return False
            hits.append(now)
            return True


def file_is_private(path: Path) -> bool:
    try:
        return (path.stat().st_mode & 0o077) == 0
    except OSError:
        return True
