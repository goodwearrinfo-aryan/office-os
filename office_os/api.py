"""HTTP API and dashboard for Office OS (stdlib only).

Read endpoints (GET, JSON):
  /api/health              office_health
  /api/needs-you           office_needs_you
  /api/tasks?status=&limit=
  /api/tasks/<task_id>
  /api/events?agent=&limit=
  /api/brief
  /api/mini                mini worker queue
  /api/mini/<id>           one mini worker answer
  /api/agents, /api/throughput?hours=, /api/locks, /api/mini/stats?hours=
  /api/search?q=&limit=, /api/digest?hours=
  /api/tools               the tool list (same as MCP)
Write endpoints (POST, JSON body, need `Authorization: Bearer <token>` with the
`submit` scope; see auth.py):
  /api/brain/tasks         {"title", "body"?, "category"?}
  /api/mini/tasks          {"prompt", "type"?, "priority"?, "repeat"?, "chain"?}
MCP over streamable HTTP (needs a bearer token; its scopes pick the tools):
  POST /mcp                JSON-RPC message or batch; replies as JSON
  DELETE /mcp              ends the session named in Mcp-Session-Id
  GET /mcp                 405: this server sends no server-initiated stream
Other:
  /healthz                 liveness only, no office data, no sign-in
  /                        the dashboard

Safety:
  * Binds to 127.0.0.1 by default. Binding anywhere else needs a token, and the
    server refuses to start without one.
  * Without a token, POST is switched off entirely.
  * A browser Origin other than localhost is refused on /mcp and on writes.
  * On loopback, requests whose Host header isn't localhost are refused, which
    stops a web page from reaching the API through DNS rebinding.
"""
from __future__ import annotations

import json
import secrets
import sys
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from typing import Any, Dict, Optional, Tuple
from urllib.parse import parse_qs, unquote, urlsplit

from . import __version__, auth, mcp_server, metrics, tools
from .bridge import BridgeError
from .brain import BrainUnavailable
from .config import Settings

MAX_BODY = 16 * 1024
MIN_TOKEN = 32
LOOPBACK = {"127.0.0.1", "::1", "localhost"}


class ConfigError(RuntimeError):
    pass


def check_settings(settings: Settings) -> None:
    if settings.token is not None and len(settings.token) < MIN_TOKEN:
        raise ConfigError(f"OFFICE_OS_TOKEN must be at least {MIN_TOKEN} characters")
    if settings.host not in LOOPBACK and not auth.tokens_configured(settings):
        raise ConfigError(
            f"refusing to listen on {settings.host} without a token; "
            "use 127.0.0.1, or make one with `office_os token add NAME`")


SESSION_TTL = 24 * 3600
MAX_SESSIONS = 200


class Sessions:
    """MCP sessions over HTTP: each id belongs to the token that opened it."""

    def __init__(self):
        self._items: Dict[str, Tuple[str, float, "mcp_server.Server"]] = {}
        self._lock = threading.Lock()

    def open(self, server: "mcp_server.Server") -> str:
        sid = secrets.token_urlsafe(24)
        now = time.time()
        with self._lock:
            self._items = {k: v for k, v in self._items.items() if now - v[1] < SESSION_TTL}
            if len(self._items) >= MAX_SESSIONS:
                oldest = min(self._items, key=lambda k: self._items[k][1])
                self._items.pop(oldest)
            self._items[sid] = (server.principal.name, now, server)
        return sid

    def get(self, sid: str, principal: auth.Principal) -> Optional["mcp_server.Server"]:
        with self._lock:
            item = self._items.get(sid)
            if not item or item[0] != principal.name or time.time() - item[1] >= SESSION_TTL:
                return None
            server = item[2]
        server.principal = principal  # scopes follow the token as it is now
        return server

    def close(self, sid: str, principal: auth.Principal) -> bool:
        with self._lock:
            item = self._items.get(sid)
            if not item or item[0] != principal.name:
                return False
            del self._items[sid]
            return True


def _dashboard_html() -> bytes:
    return resources.files("office_os").joinpath("dashboard.html").read_bytes()


def route(settings: Settings, method: str, path: str, query: Dict[str, str],
          body: Optional[Dict[str, Any]],
          principal: Optional[auth.Principal] = None) -> Tuple[int, Any]:
    """Pure routing: returns (status, json-able payload). Used by the handler and tests."""
    parts = [unquote(p) for p in path.strip("/").split("/") if p]

    def run(name: str, args: Dict[str, Any]) -> Tuple[int, Any]:
        try:
            value = tools.call(settings, name, args, principal)
        except tools.Forbidden as exc:
            return HTTPStatus.FORBIDDEN, {"error": str(exc)}
        except BrainUnavailable as exc:
            return HTTPStatus.SERVICE_UNAVAILABLE, {"error": str(exc)}
        except (BridgeError, ValueError) as exc:
            return HTTPStatus.BAD_REQUEST, {"error": str(exc)}
        if value is None:
            return HTTPStatus.NOT_FOUND, {"error": "not found"}
        return HTTPStatus.OK, value

    if method == "GET":
        if parts == ["api", "health"]:
            return run("office_health", {})
        if parts == ["api", "needs-you"]:
            return run("office_needs_you", {})
        if parts == ["api", "tasks"]:
            return run("office_tasks", {k: v for k, v in query.items() if k in ("status", "limit")})
        if len(parts) == 3 and parts[:2] == ["api", "tasks"]:
            return run("office_task", {"task_id": parts[2]})
        if parts == ["api", "events"]:
            return run("office_events", {k: v for k, v in query.items() if k in ("agent", "limit")})
        if parts == ["api", "brief"]:
            return run("office_brief", {})
        if parts == ["api", "search"]:
            return run("office_search", {"text": query.get("q", ""),
                                         **({"limit": query["limit"]} if "limit" in query else {})})
        if parts == ["api", "digest"]:
            return run("office_digest", {k: v for k, v in query.items() if k == "hours"})
        if parts == ["api", "agents"]:
            return run("office_agents", {})
        if parts == ["api", "throughput"]:
            return run("office_throughput", {k: v for k, v in query.items() if k == "hours"})
        if parts == ["api", "locks"]:
            return run("office_locks", {})
        if parts == ["api", "mini", "stats"]:
            return run("mini_stats", {k: v for k, v in query.items() if k == "hours"})
        if parts == ["api", "mini"]:
            return run("mini_queue", {k: v for k, v in query.items() if k == "limit"})
        if len(parts) == 3 and parts[:2] == ["api", "mini"]:
            return run("mini_result", {"id": parts[2]})
        if parts == ["api", "approvals"]:
            return run("office_approvals", {k: v for k, v in query.items() if k == "recent"})
        if parts == ["api", "rules"]:
            return run("office_rules", {})
        if parts == ["api", "audit"]:
            return run("office_audit", {k: v for k, v in query.items() if k in ("tool", "limit")})
        if parts == ["api", "tools"]:
            return HTTPStatus.OK, [
                {"name": t.name, "description": t.description, "writes": t.writes,
                 "scope": t.scope, "inputSchema": t.schema} for t in tools.TOOLS]
        return HTTPStatus.NOT_FOUND, {"error": "not found"}

    if method == "POST":
        if body is None or not isinstance(body, dict):
            return HTTPStatus.BAD_REQUEST, {"error": "send a JSON object"}
        if principal is None:
            return HTTPStatus.UNAUTHORIZED, {"error": "sign in with a bearer token"}
        if parts == ["api", "brain", "tasks"]:
            status, value = run("submit_brain_task", body)
            return (HTTPStatus.CREATED if status == HTTPStatus.OK else status), value
        if parts == ["api", "mini", "tasks"]:
            status, value = run("submit_mini_task", body)
            return (HTTPStatus.CREATED if status == HTTPStatus.OK else status), value
        return HTTPStatus.NOT_FOUND, {"error": "not found"}

    return HTTPStatus.METHOD_NOT_ALLOWED, {"error": "method not allowed"}


def make_handler(settings: Settings, sessions: Optional[Sessions] = None):
    sessions = sessions or Sessions()

    class Handler(BaseHTTPRequestHandler):
        server_version = "office-os"
        sys_version = ""

        def log_message(self, fmt, *args):  # to stderr, without query strings
            sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

        # --- helpers ---
        def _send(self, status: int, payload: Any, content_type: str = "application/json",
                  headers: Optional[Dict[str, str]] = None) -> None:
            data = payload if isinstance(payload, bytes) else (
                b"" if payload is None else json.dumps(payload, default=str).encode())
            self.send_response(status)
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            if data or payload is not None:
                self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(data)

        def _host_ok(self) -> bool:
            if settings.host not in LOOPBACK:
                return True  # token required for every read and write in that mode
            host = (self.headers.get("Host") or "").strip().lower()
            if host.startswith("["):
                name = host[1:host.find("]")] if "]" in host else host
            else:
                name = host.rsplit(":", 1)[0]
            return name in LOOPBACK

        def _origin_ok(self) -> bool:
            origin = (self.headers.get("Origin") or "").strip().lower()
            if not origin or origin == "null":
                return not origin
            host = urlsplit(origin).hostname or ""
            return host in LOOPBACK

        def _principal(self) -> Optional[auth.Principal]:
            try:
                return auth.verify(settings, auth.bearer(self.headers.get("Authorization")))
            except auth.AuthError as exc:
                sys.stderr.write(f"office-os: {exc}\n")
                return None

        def _read_json(self) -> Tuple[bool, Any]:
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = -1
            if length < 0 or length > MAX_BODY:
                self._send(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "body too large"})
                return False, None
            raw = self.rfile.read(length) if length else b""
            try:
                return True, json.loads(raw or b"null")
            except ValueError:
                self._send(HTTPStatus.BAD_REQUEST, {"error": "invalid JSON"})
                return False, None

        def _unauthorized(self) -> None:
            self._send(HTTPStatus.UNAUTHORIZED, {"error": "missing or wrong token"},
                       headers={"WWW-Authenticate": 'Bearer realm="office-os"'})

        def _query(self) -> Tuple[str, Dict[str, str]]:
            split = urlsplit(self.path)
            q = {k: v[-1] for k, v in parse_qs(split.query).items()}
            return split.path, q

        # --- verbs ---
        def do_GET(self):  # noqa: N802
            if not self._host_ok():
                return self._send(HTTPStatus.FORBIDDEN, {"error": "bad Host header"})
            path, query = self._query()
            if path == "/healthz":
                return self._send(HTTPStatus.OK, {"ok": True, "version": __version__})
            if path == "/mcp":
                return self._send(HTTPStatus.METHOD_NOT_ALLOWED,
                                  {"error": "no server stream; POST JSON-RPC to /mcp"},
                                  headers={"Allow": "POST, DELETE"})
            if path in ("/", "/index.html"):
                return self._send(HTTPStatus.OK, _dashboard_html(), "text/html; charset=utf-8")
            principal = None
            if settings.host not in LOOPBACK:
                # Beyond this Mac, reading the office needs a token with the read scope.
                principal = self._principal()
                if principal is None:
                    return self._unauthorized()
                if not principal.can(auth.READ):
                    return self._send(HTTPStatus.FORBIDDEN, {"error": "this token can't read"})
            if path == "/metrics":
                try:
                    text = metrics.render(settings)
                except Exception as exc:  # the scrape should say why, not drop the socket
                    return self._send(HTTPStatus.SERVICE_UNAVAILABLE, {"error": str(exc)})
                return self._send(HTTPStatus.OK, text.encode(), metrics.CONTENT_TYPE)
            status, payload = route(settings, "GET", path, query, None, principal)
            self._send(status, payload)

        def do_POST(self):  # noqa: N802
            if not self._host_ok():
                return self._send(HTTPStatus.FORBIDDEN, {"error": "bad Host header"})
            if not self._origin_ok():
                return self._send(HTTPStatus.FORBIDDEN, {"error": "cross-site request refused"})
            path, query = self._query()
            if not auth.tokens_configured(settings):
                return self._send(HTTPStatus.FORBIDDEN, {
                    "error": "writes are off; make a token with `office_os token add NAME`"})
            principal = self._principal()
            if principal is None:
                return self._unauthorized()
            ok, body = self._read_json()
            if not ok:
                return None
            if path == "/mcp":
                return self._mcp(principal, body)
            status, payload = route(settings, "POST", path, query, body, principal)
            self._send(status, payload)

        def do_DELETE(self):  # noqa: N802
            path, _ = self._query()
            if path != "/mcp":
                return self._send(HTTPStatus.METHOD_NOT_ALLOWED, {"error": "method not allowed"})
            if not self._host_ok() or not self._origin_ok():
                return self._send(HTTPStatus.FORBIDDEN, {"error": "refused"})
            principal = self._principal()
            if principal is None:
                return self._unauthorized()
            sid = self.headers.get("Mcp-Session-Id") or ""
            if not sessions.close(sid, principal):
                return self._send(HTTPStatus.NOT_FOUND, {"error": "no such session"})
            self._send(HTTPStatus.NO_CONTENT, None)

        def _mcp(self, principal: auth.Principal, payload: Any) -> None:
            version = self.headers.get("MCP-Protocol-Version")
            if version and version not in mcp_server.SUPPORTED_VERSIONS:
                return self._send(HTTPStatus.BAD_REQUEST,
                                  {"error": f"unsupported MCP-Protocol-Version {version}"})
            messages = payload if isinstance(payload, list) else [payload]
            starting = any(isinstance(m, dict) and m.get("method") == "initialize"
                           for m in messages)
            headers: Dict[str, str] = {}
            sid = self.headers.get("Mcp-Session-Id")
            if starting:
                if len(messages) != 1:
                    return self._send(HTTPStatus.BAD_REQUEST,
                                      {"error": "initialize must be sent on its own"})
                server = mcp_server.Server(settings, principal=principal)
                headers["Mcp-Session-Id"] = sessions.open(server)
            elif sid:
                server = sessions.get(sid, principal)
                if server is None:
                    return self._send(HTTPStatus.NOT_FOUND, {"error": "session expired or unknown; "
                                                                      "initialize again"})
            else:
                return self._send(HTTPStatus.BAD_REQUEST,
                                  {"error": "missing Mcp-Session-Id; initialize first"})
            reply = mcp_server.handle_payload(server, payload)
            if reply is None:
                return self._send(HTTPStatus.ACCEPTED, None, headers=headers)
            self._send(HTTPStatus.OK, reply, headers=headers)

        def do_PUT(self):  # noqa: N802
            self._send(HTTPStatus.METHOD_NOT_ALLOWED, {"error": "method not allowed"})

        do_PATCH = do_PUT

    return Handler


def make_server(settings: Settings) -> ThreadingHTTPServer:
    check_settings(settings)
    server = ThreadingHTTPServer((settings.host, settings.port), make_handler(settings))
    server.daemon_threads = True
    return server


def serve(settings: Settings) -> None:
    server = make_server(settings)
    writes = "on" if auth.tokens_configured(settings) else "off"
    sys.stderr.write(f"office-os listening on http://{settings.host}:{server.server_port} "
                     f"(writes and /mcp {writes})\n")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
