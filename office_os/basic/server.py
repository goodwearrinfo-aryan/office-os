"""Basic Office server: read-only, localhost only, no external deps."""
import json
import pkgutil
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from typing import Callable, Optional, Dict, Any


def make(board: Callable[[], Dict[str, Any]], port: int = 0,
         read: Optional[Callable[[str], bytes]] = None) -> ThreadingHTTPServer:
    """Create a ThreadingHTTPServer bound to 127.0.0.1:port serving board and static files."""
    if read is None:
        def read(name: str) -> bytes:
            data = pkgutil.get_data(__package__, name)
            return data if data is not None else b""

    class Handler(BaseHTTPRequestHandler):
        """Request handler for Basic Office server."""

        def log_message(self, format: str, *args: Any) -> None:
            """Suppress request logging."""
            pass

        def _check_host(self) -> bool:
            """Return True if Host header is localhost or 127.0.0.1."""
            host = self.headers.get("Host", "")
            host = host.split(":")[0].lower()
            return host in ("127.0.0.1", "localhost")

        def _send_headers(self, content_type: str, body: bytes) -> None:
            """Send standard headers and Content-Length."""
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                             "frame-ancestors 'none'; base-uri 'none'")

        def _respond(self, status: int, content_type: str, body: bytes) -> None:
            """Send response with standard headers."""
            self.send_response(status)
            self._send_headers(content_type, body)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _forbidden(self) -> None:
            """Send 403 response."""
            self._respond(403, "text/plain; charset=utf-8", b"Forbidden")

        def _not_found(self) -> None:
            """Send 404 response."""
            self._respond(404, "text/plain; charset=utf-8", b"Not Found")

        def _method_not_allowed(self) -> None:
            """Send 405 response."""
            self._respond(405, "text/plain; charset=utf-8", b"Method Not Allowed")

        def _server_error(self) -> None:
            """Send 500 response."""
            self._respond(500, "text/plain; charset=utf-8", b"Internal Server Error")

        def do_GET(self) -> None:
            """Handle GET requests."""
            if not self._check_host():
                self._forbidden()
                return

            if self.path == "/":
                body = read("page.html")
                self._respond(200, "text/html; charset=utf-8", body)
            elif self.path == "/view.js":
                body = read("view.js")
                self._respond(200, "text/javascript; charset=utf-8", body)
            elif self.path == "/draw.js":
                body = read("draw.js")
                self._respond(200, "text/javascript; charset=utf-8", body)
            elif self.path.startswith("/api/state"):
                try:
                    data = board()
                    body = json.dumps(data, separators=(",", ":")).encode("utf-8")
                    self._respond(200, "application/json", body)
                except Exception:
                    self._server_error()
            else:
                self._not_found()

        def do_HEAD(self) -> None:
            """Handle HEAD requests like GET but without body."""
            if not self._check_host():
                self._forbidden()
                return

            if self.path == "/":
                body = read("page.html")
                self._respond(200, "text/html; charset=utf-8", body)
            elif self.path == "/view.js":
                body = read("view.js")
                self._respond(200, "text/javascript; charset=utf-8", body)
            elif self.path == "/draw.js":
                body = read("draw.js")
                self._respond(200, "text/javascript; charset=utf-8", body)
            elif self.path.startswith("/api/state"):
                try:
                    data = board()
                    body = json.dumps(data, separators=(",", ":")).encode("utf-8")
                    self._respond(200, "application/json", body)
                except Exception:
                    self._server_error()
            else:
                self._not_found()

        def do_POST(self) -> None:
            """Reject POST requests."""
            if not self._check_host():
                self._forbidden()
                return
            self._method_not_allowed()

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    return server
