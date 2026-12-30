"""Dost on the Hugging Face Space: its chat page and API next to the Gradio app.

The Space runs Gradio, so Office's own HTTP server isn't there. This module adds Dost's
routes to the Gradio app's own web server:

  /dost, /dost/                     Dost's chat page (dost.html)
  /dost/app.webmanifest, icons      so the page installs as an app on a phone
  /api/dost/...                     the same routes as `office_os serve` (api.route)

Who is talking: Hugging Face lets only people with access open a private Space, and
Aryan's Space is his alone. So while the Space is private (asked of Hugging Face, and
asked again every few minutes), the page needs no Office token: what comes in is the
owner's own words. If the Space is public, or its privacy can't be checked, the page needs
a bearer token as it does anywhere else.

The brain: Dost's model calls go through the workers' own NIM client
(office_os.agency.brain.Brain): the same free NVIDIA models, with its fallbacks and rate
limit. fast stays fast; medium and deep go to the hard model.

Keeping Dost across restarts: a free Space's disk is wiped when it restarts. dost.db is
copied, whole, into one JSON file in the state folder (dost-snapshot.json), which the
Space's state sync already keeps in the private dataset. At start, dost.db comes back
from it when it's missing.

Nothing here sends, pays, merges or deploys.
"""
from __future__ import annotations

import base64
import json
import os
import sqlite3
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple

from . import api, auth, dost_app
from .config import Settings

SNAPSHOT = "dost-snapshot.json"
MAX_SNAPSHOT = 20 * 1024 * 1024
PRIVACY_TTL = 300.0
TICK_SECONDS = 300
OWNER = auth.Principal("owner", frozenset({auth.READ, auth.SUBMIT, auth.APPROVE}), "space")


# --- who is talking ------------------------------------------------------------------------

class Privacy:
    """Is this Space private? Asked of Hugging Face, remembered for a few minutes."""

    def __init__(self, env: Optional[Dict[str, str]] = None, info: Optional[Callable[[str], Any]] = None,
                 clock: Callable[[], float] = time.time):
        e = dict(os.environ if env is None else env)
        self.space = e.get("SPACE_ID", "").strip()
        self.token = e.get("HF_TOKEN", "").strip()
        self._info = info
        self.clock = clock
        self._at = -1e18
        self._private = False
        self.why = ""

    def _ask(self) -> bool:
        if not self.space:
            self.why = "not running on a Hugging Face Space"
            return False
        if self._info is None:
            from huggingface_hub import HfApi
            info = HfApi(token=self.token or None).space_info(self.space)
        else:
            info = self._info(self.space)
        private = bool(getattr(info, "private", False))
        self.why = "the Space is private" if private else "the Space is public, so the page needs a token"
        return private

    def private(self) -> bool:
        if self.clock() - self._at < PRIVACY_TTL:
            return self._private
        try:
            self._private = self._ask()
        except Exception as exc:  # the Hub is down or the token can't read it: don't trust
            self._private, self.why = False, f"couldn't check the Space is private ({type(exc).__name__})"
        self._at = self.clock()
        return self._private


def principal_for(settings: Settings, authorization: Optional[str], privacy: Privacy) -> Optional[auth.Principal]:
    """A bearer token wins; without one, the owner only while the Space is private."""
    presented = auth.bearer(authorization)
    if presented:
        try:
            return auth.verify(settings, presented, via="space")
        except auth.AuthError:
            return None
    return OWNER if privacy.private() else None


# --- the brain ----------------------------------------------------------------------------

def brain_backend(settings: Settings, brain: Any = None):
    """think.py's calls through the workers' NIM client. fast -> fast; medium and deep -> hard."""
    from . import think

    def call(messages, level, max_tokens) -> Tuple[str, str]:
        nonlocal brain
        if brain is None:
            from .agency.brain import Brain
            brain = Brain(settings)
        tier = "fast" if level == "fast" else "hard"
        try:
            text = brain.chat(messages, tier=tier, purpose=f"dost:{level}", max_tokens=int(max_tokens))
        except Exception as exc:  # BrainError, BudgetExceeded, a network error: Dost says it can't think now
            raise think.ThinkError(f"the {tier} model didn't answer: {type(exc).__name__}") from None
        model = getattr(brain, "models", {}).get(tier, tier)
        return str(text or ""), str(model)
    return call


def use_brain(settings: Settings, brain: Any = None) -> bool:
    """Send Dost's model calls through the workers' client when it has a key. True if it does."""
    from . import think
    try:
        from .agency.brain import Brain
    except ImportError:
        return False
    b = brain or Brain(settings)
    if not getattr(b, "key", ""):
        return False
    think.use_backend(brain_backend(settings, b))
    return True


# --- keeping Dost across restarts ----------------------------------------------------------

def _db_path(settings: Settings) -> Path:
    return Path(settings.state) / "dost.db"


def snapshot(settings: Settings) -> bool:
    """Copy dost.db, consistently, into dost-snapshot.json. True if the file changed."""
    db = _db_path(settings)
    if not db.is_file():
        return False
    fd, tmp = tempfile.mkstemp(dir=str(db.parent), suffix=".db.tmp")
    os.close(fd)
    try:
        src, dst = sqlite3.connect(str(db)), sqlite3.connect(tmp)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        data = Path(tmp).read_bytes()
    finally:
        os.unlink(tmp)
    if len(data) > MAX_SNAPSHOT:
        return False
    out = Path(settings.state) / SNAPSHOT
    body = json.dumps({"kind": "dost.db", "bytes": len(data), "data": base64.b64encode(data).decode()})
    if out.is_file() and json.loads(out.read_text()).get("data") == json.loads(body)["data"]:
        return False
    out.write_text(body)
    os.chmod(out, 0o600)
    return True


def restore(settings: Settings) -> bool:
    """Bring dost.db back from the snapshot when the Space started without it."""
    db, snap = _db_path(settings), Path(settings.state) / SNAPSHOT
    if db.exists() or not snap.is_file():
        return False
    try:
        data = base64.b64decode(json.loads(snap.read_text())["data"])
    except (ValueError, KeyError, TypeError):
        return False
    if not data.startswith(b"SQLite format 3\x00"):
        return False
    db.parent.mkdir(parents=True, exist_ok=True)
    db.write_bytes(data)
    os.chmod(db, 0o600)
    return True


# --- routes -------------------------------------------------------------------------------

def handle(settings: Settings, method: str, path: str, query: Dict[str, str], raw: bytes,
           authorization: Optional[str], privacy: Privacy) -> Tuple[int, str, bytes]:
    """One request: (status, content type, body). Pure, so tests need no web server."""
    if method == "GET" and path in ("/dost", "/dost/"):
        return 200, "text/html; charset=utf-8", api._dost_html()
    if method == "GET" and path.startswith("/dost/") and path[len("/dost/"):] in dost_app.ROUTE_NAMES:
        data, kind = dost_app.routes()[path[len("/dost/"):]]
        return 200, kind, data
    if not path.startswith("/api/dost"):
        return 404, "application/json", b'{"error": "not found"}'
    principal = principal_for(settings, authorization, privacy)
    if principal is None:  # a Space is never this Mac's loopback: reading needs a sign-in too
        return 401, "application/json", json.dumps({"error": "sign in with a bearer token: " + privacy.why}).encode()
    body = None
    if method == "POST":
        if len(raw) > api.MAX_BODY:
            return 413, "application/json", b'{"error": "too large"}'
        try:
            body = json.loads(raw.decode() or "{}")
        except ValueError:
            return 400, "application/json", b'{"error": "send a JSON object"}'
    status, payload = api.route(settings, method, path, query, body, principal)
    return int(status), "application/json", json.dumps(payload, default=str).encode()


def add_routes(app: Any, settings: Settings, privacy: Optional[Privacy] = None) -> None:
    """Put Dost's routes first on a Starlette/FastAPI app (the Gradio app's own server)."""
    from starlette.requests import Request
    from starlette.responses import Response
    from starlette.routing import Route

    priv = privacy or Privacy()

    async def endpoint(request: Request) -> Response:
        from starlette.concurrency import run_in_threadpool
        raw = await request.body() if request.method == "POST" else b""
        # off the event loop: a model call must never freeze the Gradio pages
        status, kind, data = await run_in_threadpool(
            handle, settings, request.method, request.url.path, dict(request.query_params), raw,
            request.headers.get("authorization"), priv)
        return Response(data, status_code=status, media_type=kind.split(";")[0],
                        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                                 "Referrer-Policy": "no-referrer"})

    routes = [Route("/dost", endpoint, methods=["GET"]), Route("/dost/", endpoint, methods=["GET"]),
              Route("/dost/{name}", endpoint, methods=["GET"]),
              Route("/api/dost", endpoint, methods=["GET", "POST"]),
              Route("/api/dost/{rest:path}", endpoint, methods=["GET", "POST"])]
    for r in reversed(routes):
        app.router.routes.insert(0, r)


def start(app: Any, settings: Settings, after: Optional[Callable[[str], Any]] = None,
          privacy: Optional[Privacy] = None) -> Dict[str, Any]:
    """Everything Dost needs on the Space: its data back, the brain, the routes and the timer."""
    restored = restore(settings)
    brain = use_brain(settings)
    add_routes(app, settings, privacy)

    def loop() -> None:
        from . import dost_brief
        while True:
            try:
                dost_brief.tick(settings)
            except Exception:  # nosec B110: one bad tick mustn't stop the next
                pass
            try:
                from . import dost_practice
                # the first round runs soon after the first start (the "before" score), then nightly
                if not dost_practice.rounds(settings, 1) or dost_practice.due(settings, tz=dost_brief.owner_tz()):
                    dost_practice.start(settings)  # in its own thread, one at a time
            except Exception:  # nosec B110
                pass
            try:
                if snapshot(settings) and after:
                    after("dost")
            except Exception:  # nosec B110
                pass
            time.sleep(TICK_SECONDS)

    threading.Thread(target=loop, name="dost-tick", daemon=True).start()
    return {"restored": restored, "brain": brain}
