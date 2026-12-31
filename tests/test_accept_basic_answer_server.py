"""Basic Office approvals: the one address that takes a press. Fixed; skipped until server.make takes answer."""
import http.client
import inspect
import json
import threading

import pytest

server = pytest.importorskip("office_os.basic.server")
if "answer" not in inspect.signature(server.make).parameters:
    pytest.skip("the server takes no answers yet", allow_module_level=True)


@pytest.fixture
def post():
    got = []

    def answer(i, yes):
        if i == "gone":
            raise KeyError(i)
        if i == "twice":
            raise ValueError("answered")
        got.append((i, yes))
    s = server.make(lambda: {}, port=0, read=lambda n: b"", answer=answer)
    threading.Thread(target=s.serve_forever, daemon=True).start()

    def go(body, path="/api/answer", **head):
        h = {"Content-Type": "application/json", "X-Office": "1"}
        h.update({k.replace("_", "-"): v for k, v in head.items()})
        c = http.client.HTTPConnection("127.0.0.1", s.server_address[1], timeout=5)
        c.request("POST", path, body if isinstance(body, (bytes, str)) else json.dumps(body), {k: v for k, v in h.items() if v})
        r = c.getresponse()
        return r.status, r.read()
    go.got = got
    yield go
    s.shutdown(), s.server_close()


def test_a_press(post):
    assert post({"id": "a1", "yes": True})[0] == 200 and post({"id": "a2", "yes": False})[0] == 200
    assert post.got == [("a1", True), ("a2", False)]
    assert post({"id": "gone", "yes": True})[0] == 404 and post({"id": "twice", "yes": True})[0] == 409


def test_another_website_can_not_press(post):
    ok = {"id": "a1", "yes": True}
    assert post(ok, X_Office=None)[0] == 403 and post(ok, Origin="https://evil.example")[0] == 403
    assert post(ok, Host="evil.example")[0] == 403 and post(ok, Content_Type="text/plain")[0] == 403
    assert post.got == []


def test_only_a_real_yes_counts(post):
    for bad in ("nope", "[1]", {"id": "a1"}, {"id": "a1", "yes": "true"}, {"id": 5, "yes": True}, {"id": "a1", "yes": 1}):
        assert post(bad)[0] == 400, bad
    assert post({"id": "a" * 5000, "yes": True})[0] in (400, 413)
    assert post({"id": "a1", "yes": True}, path="/api/state")[0] == 405 and post.got == []


def test_a_page_without_answers_takes_none():
    s = server.make(lambda: {}, port=0, read=lambda n: b"")
    threading.Thread(target=s.serve_forever, daemon=True).start()
    c = http.client.HTTPConnection("127.0.0.1", s.server_address[1], timeout=5)
    c.request("POST", "/api/answer", "{}", {"X-Office": "1", "Content-Type": "application/json"})
    assert c.getresponse().status == 405
    s.shutdown(), s.server_close()
