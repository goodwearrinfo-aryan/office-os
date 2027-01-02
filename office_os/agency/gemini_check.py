"""A one-time check that a Gemini key works, with nothing of the key kept anywhere public.

When GEMINI_API_KEY is set, Office lists Google's models once through the official endpoint,
with the key in a header and never in the address, and keeps only one of four words with the
time: "works", "key refused", "quota or billing message" or "couldn't reach Google". It checks
again only when the key changes. To tell, it keeps a salted hash of the key in Office's private
state, never in the repo, a log or any public place. It generates no text, switches no worker to
Gemini, and leaves model-trial alone.
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import time
import urllib.error
import urllib.request
from typing import Any, Callable, Dict, Mapping, Optional, Tuple

from .store import agency_root

URL = "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1"
WORKS, REFUSED, QUOTA, UNREACHABLE = "works", "key refused", "quota or billing message", "couldn't reach Google"
RESULTS = (WORKS, REFUSED, QUOTA, UNREACHABLE)
FILE = "gemini-check.json"

Get = Callable[[str, Dict[str, str]], Tuple[int, str]]  # url, headers -> (status, body)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **kw):  # never send the key on to another address
        return None


def _get(url: str, headers: Dict[str, str]) -> Tuple[int, str]:
    req = urllib.request.Request(url, headers=headers, method="GET")
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(req, timeout=20) as r:  # nosec B310: the fixed https Google address only
            return r.status, r.read(20000).decode("utf-8", "replace")
    except urllib.error.HTTPError as err:
        return err.code, err.read(20000).decode("utf-8", "replace")


def classify(status: int, body: str) -> str:
    """One of the four words from Google's answer. The body is read here and never kept."""
    text = (body or "").lower()
    if status == 200:
        return WORKS
    if status == 429 or any(w in text for w in ("quota", "billing", "resource_exhausted", "rate limit")):
        return QUOTA
    if status in (400, 401, 403):
        return REFUSED
    return UNREACHABLE


def _path(settings):
    return agency_root(settings) / FILE


def _tag(key: str, salt: str) -> str:
    return hashlib.sha256((salt + "\n" + key).encode("utf-8")).hexdigest()


def last(settings) -> Dict[str, Any]:
    """The kept result: {result, at}, or {} before any check. The salt and hash are left out."""
    try:
        data = json.loads(_path(settings).read_text())
    except (OSError, ValueError):
        return {}
    if data.get("result") not in RESULTS:
        return {}
    return {"result": data["result"], "at": data.get("at")}


def check(settings, env: Optional[Mapping[str, str]] = None, get: Optional[Get] = None,
          now: Optional[float] = None) -> Optional[str]:
    """Check the key once; None when there is no key, or it was checked already."""
    e = os.environ if env is None else env
    key = "".join(str(e.get("GEMINI_API_KEY") or "").split())
    if not key:
        return None
    path = _path(settings)
    try:
        old = json.loads(path.read_text())
    except (OSError, ValueError):
        old = {}
    salt = str(old.get("salt") or "") or secrets.token_hex(16)
    tag = _tag(key, salt)
    if old.get("tag") == tag and old.get("result") in RESULTS:
        return None
    try:
        status, body = (get or _get)(URL, {"x-goog-api-key": key, "Accept": "application/json"})
        result = classify(status, body)
    except Exception:  # nosec B110: any network failure is one plain word, never the error text
        result = UNREACHABLE
    del key
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"result": result, "at": time.time() if now is None else now,
                               "salt": salt, "tag": tag}))
    os.replace(tmp, path)
    return result
