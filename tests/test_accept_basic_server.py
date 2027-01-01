"""Basic Office: the small server, on this computer only. Fixed; skipped until it's written."""
import http.client
import json
import threading

import pytest

server = pytest.importorskip("office_os.basic.server")


@pytest.fixture
def ask():
    files = {"page.html": b"<title>Office</title>", "view.js": b"//v", "draw.js": b"//d"}
    s = server.make(lambda: {"title": "Sample office", "at": 1}, port=0, read=files.__getitem__)
    threading.Thread(target=s.serve_forever, daemon=True).start()

    def go(path, method="GET", host=None):
        c = http.client.HTTPConnection("127.0.0.1", s.server_address[1], timeout=5)
        c.request(method, path, headers={"Host": host} if host else {})
        r = c.getresponse()
        return r.status, r.getheader("Content-Type"), r.read(), dict(r.getheaders())
    go.server = s
    yield go
    s.shutdown()
    s.server_close()


def test_only_this_computer(ask):
    assert ask.server.server_address[0] == "127.0.0.1"
    assert ask("/", host="evil.example")[0] == 403 and ask("/api/state", host="evil.example:80")[0] == 403
    assert ask("/", host="localhost")[0] == 200


def test_the_page_its_scripts_and_the_board(ask):
    assert ask("/")[:3] == (200, "text/html; charset=utf-8", b"<title>Office</title>")
    assert ask("/view.js")[:3] == (200, "text/javascript; charset=utf-8", b"//v") and ask("/draw.js")[2] == b"//d"
    status, kind, body, head = ask("/api/state?x=1")
    assert (status, kind, json.loads(body)) == (200, "application/json", {"title": "Sample office", "at": 1})
    assert head["Cache-Control"] == "no-store" and head["X-Content-Type-Options"] == "nosniff"
    assert "default-src 'self'" in ask("/")[3]["Content-Security-Policy"]


def test_nothing_else(ask):
    for p in ("/page.html/..", "/../secrets", "/sample.py", "/api", "/%2e%2e/x"):
        assert ask(p)[0] == 404, p
    assert ask("/api/state", "POST")[0] in (405, 501) and ask("/", "HEAD")[0] == 200


def test_a_broken_board_is_a_plain_500(capsys):
    s = server.make(lambda: 1 / 0, port=0, read=lambda n: b"")
    threading.Thread(target=s.serve_forever, daemon=True).start()
    c = http.client.HTTPConnection("127.0.0.1", s.server_address[1], timeout=5)
    c.request("GET", "/api/state")
    r = c.getresponse()
    assert r.status == 500 and b"Traceback" not in r.read()
    s.shutdown(), s.server_close()
    assert capsys.readouterr().out == ""


def test_it_starts_at_once_and_keeps_its_port(monkeypatch):
    """Asking for this computer's name can take half a minute on a Mac, so nobody asks."""
    monkeypatch.setattr("socket.getfqdn", lambda *a: pytest.fail("looked up this computer's name"))
    first = server.make(dict, port=0, read=lambda n: b"")
    with pytest.raises(OSError):
        server.make(dict, port=first.server_address[1], read=lambda n: b"")
    first.server_close()
