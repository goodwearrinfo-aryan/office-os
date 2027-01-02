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
  /api/dost/board, /api/dost/tasks/<id>, /api/dost/drafts?status=, /api/dost/outbox
Write endpoints (POST, JSON body, need `Authorization: Bearer <token>` with the
`submit` scope; see auth.py):
  /api/brain/tasks         {"title", "body"?, "category"?}
  /api/mini/tasks          {"prompt", "type"?, "priority"?, "repeat"?, "chain"?}
  /api/approvals/<id>/approve, /api/approvals/<id>/decline
                           {"owner_said"}, needs the `approve` scope
  /api/dost/tasks, /api/dost/tasks/<id>/<action>, /api/dost/drafts/<id>/<action>,
  /api/dost/outbox/ack, /api/dost/sync-brain   (see docs/DOST.md; owner decisions
                           need the `approve` scope and owner_said)
MCP over streamable HTTP (needs a bearer token; its scopes pick the tools):
  POST /mcp                JSON-RPC message or batch; replies as JSON
  DELETE /mcp              ends the session named in Mcp-Session-Id
  GET /mcp                 405: this server sends no server-initiated stream
Other:
  /healthz                 liveness only, no office data, no sign-in
  /                        the dashboard
  /dost                    Dost's chat page (talking needs a token with the approve scope)
  /dost/app.webmanifest    and its icons, so the page installs as an app on a phone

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
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, unquote, urlsplit

from . import dost_app
from . import __version__, audit, auth, identity, mcp_server, metrics, tenants, tools, upgrades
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
    if settings.host not in LOOPBACK and not auth.auth_configured(settings):
        raise ConfigError(
            f"refusing to listen on {settings.host} without a token or single sign-on; "
            "use 127.0.0.1, make a token with `office_os token add NAME`, or set OFFICE_OS_SSO=proxy")


def reads_need_sign_in(settings: Settings) -> bool:
    """Off loopback, with single sign-on on, or for any tenant, every /api read
    needs a principal. Tenants share a host, so loopback is no proof of who."""
    return settings.host not in LOOPBACK or settings.sso is not None or settings.tenant is not None


def _parse_time(value: Optional[str]) -> Optional[float]:
    """A Unix time or an ISO date/time (UTC if no zone) from a query string."""
    if value in (None, ""):
        return None
    try:
        return float(value)
    except ValueError:
        pass
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(f"not a time: {value!r} (use Unix seconds or ISO 8601)")
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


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

    def get(self, sid: str, principal: auth.Principal,
            tenant: Optional[str] = None) -> Optional["mcp_server.Server"]:
        with self._lock:
            item = self._items.get(sid)
            if (not item or item[0] != principal.name or item[2].settings.tenant != tenant
                    or time.time() - item[1] >= SESSION_TTL):
                return None
            server = item[2]
        server.principal = principal  # scopes follow the token as it is now
        return server

    def close(self, sid: str, principal: auth.Principal, tenant: Optional[str] = None) -> bool:
        with self._lock:
            item = self._items.get(sid)
            if not item or item[0] != principal.name or item[2].settings.tenant != tenant:
                return False
            del self._items[sid]
            return True


def _dashboard_html() -> bytes:
    return resources.files("office_os").joinpath("dashboard.html").read_bytes()


def _dost_html() -> bytes:
    """Dost's chat page: talk to Dost and get its messages, from any browser that can reach Office OS."""
    return resources.files("office_os").joinpath("dost.html").read_bytes()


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

    if parts[:2] == ["api", "dost"]:
        from . import dost_api
        return dost_api.route(run, method, parts[2:], query, body, principal)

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
        if parts == ["api", "me"]:
            who = principal or tools.SYSTEM
            return HTTPStatus.OK, {"name": who.name, "via": who.via,
                                   "scopes": sorted(who.scopes)}
        if parts == ["api", "audit", "verify"]:
            if principal is not None and not principal.can(auth.ADMIN):
                return HTTPStatus.FORBIDDEN, {"error": "verifying the audit log needs the admin scope"}
            return HTTPStatus.OK, audit.verify(settings)
        if parts == ["api", "upgrades"]:
            return HTTPStatus.OK, upgrades.status(settings)
        if parts[:2] == ["api", "agency"]:
            from .agency import web as agency_web
            return agency_web.route(settings, "GET", parts, query, None, principal)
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
        if len(parts) == 4 and parts[:2] == ["api", "approvals"] and parts[3] in ("approve", "decline"):
            # The dashboard's buttons: the same tools MCP clients use, so the same rules
            # hold (approve scope, the person's own words, still pending) and it's audited.
            return run(f"{parts[3]}_request", {"id": parts[2], "owner_said": body.get("owner_said")})
        if parts[:2] == ["api", "upgrades"]:
            return _upgrade_route(settings, parts[2:], body, principal)
        if parts[:2] == ["api", "agency"]:
            from .agency import web as agency_web
            return agency_web.route(settings, "POST", parts, query, body, principal)
        return HTTPStatus.NOT_FOUND, {"error": "not found"}

    return HTTPStatus.METHOD_NOT_ALLOWED, {"error": "method not allowed"}


def _upgrade_route(settings: Settings, rest: List[str], body: Dict[str, Any],
                   principal: auth.Principal) -> Tuple[int, Any]:
    """Upgrades: approving needs the approve scope; everything else needs admin."""
    need = auth.APPROVE if len(rest) == 2 and rest[1] in ("approve", "refuse") else auth.ADMIN
    if not principal.can(need):
        audit.record(settings, principal.name, principal.via, "upgrade_" + (rest[-1] if rest else ""),
                     {}, False, f"needs the {need} scope")
        return HTTPStatus.FORBIDDEN, {"error": f"this needs the '{need}' scope"}
    who, via = principal.name, principal.via
    try:
        if rest == ["check"]:
            return HTTPStatus.OK, upgrades.check(settings, who, via)
        if rest == ["policy"]:
            return HTTPStatus.OK, upgrades.set_policy(settings, who, via, **body)
        if rest == ["apply"]:
            return HTTPStatus.OK, upgrades.apply(settings, who, via, pid=body.get("id"),
                                                 ignore_window=bool(body.get("ignore_window")))
        if rest == ["rollback"]:
            return HTTPStatus.OK, upgrades.rollback(settings, who, via,
                                                    reason=str(body.get("reason", "")))
        if len(rest) == 2 and rest[1] in ("approve", "refuse"):
            return HTTPStatus.OK, upgrades.decide(settings, rest[0], rest[1] == "approve", who, via,
                                                  note=str(body.get("note", "")))
    except upgrades.UpgradeError as exc:
        return HTTPStatus.CONFLICT, {"error": str(exc)}
    return HTTPStatus.NOT_FOUND, {"error": "not found"}


def make_handler(settings: Settings, sessions: Optional[Sessions] = None):
    sessions = sessions or Sessions()
    base = settings

    class Handler(BaseHTTPRequestHandler):
        server_version = "office-os"
        sys_version = ""
        s = base   # this request's office: the base one, or a tenant's (see _tenant)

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
            if self.s.host not in LOOPBACK and not self.s.allowed_hosts:
                return True  # sign-in required for every read and write in that mode
            host = (self.headers.get("Host") or "").strip().lower()
            if host.startswith("["):
                name = host[1:host.find("]")] if "]" in host else host
            else:
                name = host.rsplit(":", 1)[0]
            if self.s.host not in LOOPBACK and name == self.s.host:
                return True
            return name in LOOPBACK or name in self.s.allowed_hosts

        def _origin_ok(self) -> bool:
            origin = (self.headers.get("Origin") or "").strip().lower()
            if not origin or origin == "null":
                # A browser signed in through the proxy always sends Origin on a
                # POST; one without it is a script, which must use a token.
                return not origin and not self._sso_attempt()
            host = urlsplit(origin).hostname or ""
            return host in LOOPBACK or host in self.s.allowed_hosts

        def _sso_attempt(self) -> bool:
            return self.s.sso is not None and bool(self.headers.get(self.s.sso.user_header))

        def _principal(self) -> Optional[auth.Principal]:
            if self._sso_attempt():
                principal, reason = identity.sso_principal(
                    self.s, self.headers, self.client_address[0])
                if principal is None:
                    sys.stderr.write(f"office-os: single sign-on refused: {reason}\n")
                    audit.record(self.s, "anonymous", "sso", "sign_in",
                                 {"user": self.headers.get(self.s.sso.user_header),
                                  "from": self.client_address[0]}, False, reason)
                return principal
            try:
                return auth.verify(self.s, auth.bearer(self.headers.get("Authorization")))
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

        def _tenant(self, path: str) -> Optional[str]:
            """Pick this request's office from a /t/<id>/ prefix. None means 404 sent."""
            self.s = base
            tenant_id, rest = tenants.split_path(path)
            if tenant_id is None:
                if base.tenants_only and path != "/healthz":
                    self._send(HTTPStatus.NOT_FOUND, {"error": "not found"})
                    return None
                return path
            try:
                tenant = tenants.settings_for(base, tenant_id)
            except tenants.TenantError as exc:
                sys.stderr.write(f"office-os: {exc}\n")
                tenant = None
            if tenant is None:
                # The same answer for a tenant that doesn't exist and one you
                # can't see, so ids can't be probed.
                self._send(HTTPStatus.NOT_FOUND, {"error": "not found"})
                return None
            self.s = tenant
            return rest

        def _query(self) -> Tuple[str, Dict[str, str]]:
            split = urlsplit(self.path)
            q = {k: v[-1] for k, v in parse_qs(split.query).items()}
            return split.path, q

        # --- verbs ---
        def do_GET(self):  # noqa: N802
            if not self._host_ok():
                return self._send(HTTPStatus.FORBIDDEN, {"error": "bad Host header"})
            path, query = self._query()
            path = self._tenant(path)
            if path is None:
                return None
            if path == "/healthz":
                return self._send(HTTPStatus.OK, {"ok": True, "version": __version__})
            if path == "/mcp":
                return self._send(HTTPStatus.METHOD_NOT_ALLOWED,
                                  {"error": "no server stream; POST JSON-RPC to /mcp"},
                                  headers={"Allow": "POST, DELETE"})
            if path in ("/", "/index.html"):
                return self._send(HTTPStatus.OK, _dashboard_html(), "text/html; charset=utf-8")
            if path in ("/agency", "/agency/"):
                from .agency import web as agency_web
                return self._send(HTTPStatus.OK, agency_web.page(), "text/html; charset=utf-8")
            if path in ("/agency/editor/", "/agency/editor/index.html", "/agency/editor/editor.js"):
                from .agency import web as agency_web
                name = "editor.js" if path.endswith(".js") else "index.html"
                return self._send(HTTPStatus.OK, agency_web.editor_file(name),
                                  "text/javascript" if name.endswith(".js") else "text/html; charset=utf-8")
            if path in ("/dost", "/dost/"):
                return self._send(HTTPStatus.OK, _dost_html(), "text/html; charset=utf-8")
            if path.startswith("/dost/") and path[len("/dost/"):] in dost_app.ROUTE_NAMES:
                data, kind = dost_app.routes()[path[len("/dost/"):]]
                return self._send(HTTPStatus.OK, data, kind)
            principal = None
            if reads_need_sign_in(self.s):
                # Beyond this Mac, or with SSO on, reading needs a signed-in principal.
                principal = self._principal()
                if principal is None:
                    return self._unauthorized()
                if not principal.can(auth.READ):
                    return self._send(HTTPStatus.FORBIDDEN, {"error": "this token can't read"})
            if path == "/api/audit/export":
                return self._export(principal, query)
            if path == "/metrics":
                try:
                    text = metrics.render(self.s)
                except Exception as exc:  # the scrape should say why, not drop the socket
                    return self._send(HTTPStatus.SERVICE_UNAVAILABLE, {"error": str(exc)})
                return self._send(HTTPStatus.OK, text.encode(), metrics.CONTENT_TYPE)
            status, payload = route(self.s, "GET", path, query, None, principal)
            self._send(status, payload)

        def do_POST(self):  # noqa: N802
            if not self._host_ok():
                return self._send(HTTPStatus.FORBIDDEN, {"error": "bad Host header"})
            if not self._origin_ok():
                return self._send(HTTPStatus.FORBIDDEN, {"error": "cross-site request refused"})
            path, query = self._query()
            path = self._tenant(path)
            if path is None:
                return None
            if not auth.auth_configured(self.s):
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
            status, payload = route(self.s, "POST", path, query, body, principal)
            self._send(status, payload)

        def do_DELETE(self):  # noqa: N802
            path, _ = self._query()
            path = self._tenant(path)
            if path is None:
                return None
            if path != "/mcp":
                return self._send(HTTPStatus.METHOD_NOT_ALLOWED, {"error": "method not allowed"})
            if not self._host_ok() or not self._origin_ok():
                return self._send(HTTPStatus.FORBIDDEN, {"error": "refused"})
            principal = self._principal()
            if principal is None:
                return self._unauthorized()
            sid = self.headers.get("Mcp-Session-Id") or ""
            if not sessions.close(sid, principal, self.s.tenant):
                return self._send(HTTPStatus.NOT_FOUND, {"error": "no such session"})
            self._send(HTTPStatus.NO_CONTENT, None)

        def _export(self, principal: Optional[auth.Principal], query: Dict[str, str]) -> None:
            """The audit log for a SIEM or an auditor. Admin only, and itself audited."""
            who = principal or tools.SYSTEM
            if not who.can(auth.ADMIN):
                return self._send(HTTPStatus.FORBIDDEN,
                                  {"error": "exporting the audit log needs the admin scope"})
            fmt = (query.get("format") or "jsonl").lower()
            try:
                body = audit.export(self.s, fmt, since=_parse_time(query.get("since")),
                                    until=_parse_time(query.get("until")),
                                    tool=query.get("tool") or None, who=query.get("who") or None)
            except ValueError as exc:
                return self._send(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            audit.record(self.s, who.name, who.via, "audit_export",
                         {k: v for k, v in query.items() if k in ("format", "since", "until", "tool", "who")},
                         True)
            ctype = "text/csv; charset=utf-8" if fmt == "csv" else "application/x-ndjson"
            self._send(HTTPStatus.OK, body.encode(), ctype, headers={
                "Content-Disposition": f'attachment; filename="office-os-audit.{fmt}"'})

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
                server = mcp_server.Server(self.s, principal=principal)
                headers["Mcp-Session-Id"] = sessions.open(server)
            elif sid:
                server = sessions.get(sid, principal, self.s.tenant)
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
    writes = "on" if auth.auth_configured(settings) else "off"
    sys.stderr.write(f"office-os listening on http://{settings.host}:{server.server_port} "
                     f"(writes and /mcp {writes})\n")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
