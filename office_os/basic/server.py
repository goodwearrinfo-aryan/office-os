"""Basic Office server: localhost only, no external deps."""
import json
import os
import pkgutil
import socketserver
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from typing import Callable, Optional, Dict, Any


class _Server(ThreadingHTTPServer):
    """A server that is ready at once, on every system."""

    daemon_threads = True
    allow_reuse_address = os.name != "nt"  # on Windows, reuse would let two offices share one port

    def server_bind(self) -> None:
        """Bind without asking the network for this computer's name, which can take half a minute on a Mac."""
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


def make(board: Callable[[], Dict[str, Any]], port: int = 0,
         read: Optional[Callable[[str], bytes]] = None,
         answer: Optional[Callable[[str, bool], None]] = None) -> ThreadingHTTPServer:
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

        def _check_answer_origin(self) -> bool:
            """Return True if all answer endpoint checks pass."""
            host = self.headers.get("Host", "")
            host_no_port = host.split(":")[0].lower()
            if host_no_port not in ("127.0.0.1", "localhost", "[::1]"):
                return False
            if self.headers.get("X-Office") != "1":
                return False
            if self.headers.get("Content-Type") != "application/json":
                return False
            origin = self.headers.get("Origin")
            if origin is not None:
                if origin != "http://" + host:
                    return False
            return True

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

        def _handle_get_head(self) -> None:
            """Handle GET and HEAD requests."""
            if not self._check_host():
                self._forbidden()
                return

            path = self.path.split("?")[0]
            if path == "/":
                body = read("page.html")
                self._respond(200, "text/html; charset=utf-8", body)
            elif path == "/view.js":
                body = read("view.js")
                self._respond(200, "text/javascript; charset=utf-8", body)
            elif path == "/draw.js":
                body = read("draw.js")
                self._respond(200, "text/javascript; charset=utf-8", body)
            elif path == "/api/state":
                try:
                    data = board()
                    body = json.dumps(data, separators=(",", ":")).encode("utf-8")
                    self._respond(200, "application/json", body)
                except Exception:
                    self._server_error()
            else:
                self._not_found()

        def do_GET(self) -> None:
            """Handle GET requests."""
            self._handle_get_head()

        def do_HEAD(self) -> None:
            """Handle HEAD requests."""
            self._handle_get_head()

        def do_POST(self) -> None:
            """Handle POST requests."""
            if not self._check_host():
                self._forbidden()
                return

            if self.path == "/api/answer" and answer is not None:
                if not self._check_answer_origin():
                    self._forbidden()
                    return

                content_length = int(self.headers.get("Content-Length", 0))
                if content_length > 1024:
                    # Read and drop up to 64 KB
                    self.rfile.read(min(content_length, 64 * 1024))
                    self._respond(413, "text/plain; charset=utf-8", b"Payload Too Large")
                    return

                try:
                    body = self.rfile.read(content_length).decode("utf-8")
                    payload = json.loads(body)
                except Exception:
                    self._respond(400, "text/plain; charset=utf-8", b"Bad Request")
                    return

                if not isinstance(payload, dict):
                    self._respond(400, "text/plain; charset=utf-8", b"Bad Request")
                    return
                id_val = payload.get("id")
                yes_val = payload.get("yes")
                if not isinstance(id_val, str) or not isinstance(yes_val, bool):
                    self._respond(400, "text/plain; charset=utf-8", b"Bad Request")
                    return

                try:
                    answer(id_val, yes_val)
                except KeyError:
                    self._respond(404, "text/plain; charset=utf-8", b"Not Found")
                    return
                except ValueError:
                    self._respond(409, "text/plain; charset=utf-8", b"Conflict")
                    return
                except Exception:
                    self._server_error()
                    return

                self._respond(200, "application/json", b"{}")
            else:
                self._method_not_allowed()

    # Attach answer to the handler class so it's accessible in do_POST
    Handler.answer = answer

    return _Server(("127.0.0.1", port), Handler)
