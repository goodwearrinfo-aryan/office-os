import http.server
import json
import pkgutil


def make(board, port=0, read=None):
    """Return a ThreadingHTTPServer bound to 127.0.0.1:port."""
    if read is None:
        read = lambda name: pkgutil.get_data(__package__, name)

    class Handler(http.server.BaseHTTPRequestHandler):
        """Handle Basic Office HTTP requests."""

        def _host_ok(self):
            """Return True if Host is 127.0.0.1 or localhost."""
            host = self.headers.get("Host", "")
            hostname = host.split(":")[0]
            return hostname in ("127.0.0.1", "localhost")

        def _send_standard_headers(self, body_len):
            """Send required headers for every response."""
            self.send_header("Content-Length", str(body_len))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'",
            )

        def _send_error(self, status, body=b""):
            """Send error response with standard headers."""
            self.send_response(status)
            self._send_standard_headers(len(body))
            self.end_headers()
            if body:
                self.wfile.write(body)

        def _serve_static(self, path, content_type):
            """Serve a static file (GET or HEAD)."""
            data = read(path)
            if data is None:
                self._send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self._send_standard_headers(len(data))
            self.end_headers()
            if self.command == "GET":
                self.wfile.write(data)

        def do_GET(self):
            """Handle GET requests."""
            if not self._host_ok():
                self._send_error(403)
                return

            path = self.path.split("?")[0]

            if path == "/":
                self._serve_static("page.html", "text/html; charset=utf-8")
            elif path == "/view.js":
                self._serve_static("view.js", "text/javascript; charset=utf-8")
            elif path == "/draw.js":
                self._serve_static("draw.js", "text/javascript; charset=utf-8")
            elif path == "/api/state":
                try:
                    state = board()
                    body = json.dumps(state).encode("utf-8")
                except Exception:
                    self._send_error(500)
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self._send_standard_headers(len(body))
                self.end_headers()
                self.wfile.write(body)
            else:
                self._send_error(404)

        def do_HEAD(self):
            """Handle HEAD requests (same headers as GET, no body)."""
            if not self._host_ok():
                self._send_error(403)
                return

            path = self.path.split("?")[0]

            if path == "/":
                self._serve_static("page.html", "text/html; charset=utf-8")
            elif path == "/view.js":
                self._serve_static("view.js", "text/javascript; charset=utf-8")
            elif path == "/draw.js":
                self._serve_static("draw.js", "text/javascript; charset=utf-8")
            elif path == "/api/state":
                # HEAD for /api/state: just headers, no body
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self._send_standard_headers(0)
                self.end_headers()
            else:
                self._send_error(404)

        def do_POST(self):
            """Handle POST requests (only /api/state allowed, returns 405)."""
            if not self._host_ok():
                self._send_error(403)
                return

            path = self.path.split("?")[0]

            if path == "/api/state":
                self._send_error(405)
            else:
                self._send_error(404)

        def log_message(self, format, *args):
            """Override to print nothing."""
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    return server


def read(name):
    """Return the bytes of a resource file; defaults to pkgutil.get_data."""
    return pkgutil.get_data(__package__, name)
