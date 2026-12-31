"""The Gemini key check keeps one word and the time, and nothing of the key or the error."""
import json

from office_os.agency import gemini_check as g
from office_os.agency.store import agency_root

KEY = "AIza" + "x" * 35


def _env():
    return {"GEMINI_API_KEY": KEY}


def _answer(status, body, seen=None):
    def get(url, headers):
        if seen is not None:
            seen.append((url, headers))
        return status, body
    return get


def _kept(office):
    return (agency_root(office) / g.FILE).read_text()


def test_works_with_the_key_in_a_header_only(office):
    seen = []
    assert g.check(office, _env(), get=_answer(200, '{"models": []}', seen), now=5.0) == g.WORKS
    url, headers = seen[0]
    assert KEY not in url and headers["x-goog-api-key"] == KEY
    assert g.last(office) == {"result": g.WORKS, "at": 5.0}


def test_key_refused(office):
    body = '{"error": {"code": 400, "message": "API key not valid. Please pass a valid API key.", "status": "INVALID_ARGUMENT"}}'
    assert g.check(office, _env(), get=_answer(400, body)) == g.REFUSED


def test_quota_or_billing_message(office):
    assert g.check(office, _env(), get=_answer(429, '{"error": {"status": "RESOURCE_EXHAUSTED"}}')) == g.QUOTA
    office_two = office
    (agency_root(office_two) / g.FILE).unlink()
    assert g.check(office_two, _env(), get=_answer(403, "Billing is not enabled for this project")) == g.QUOTA


def test_couldnt_reach_google(office):
    def get(url, headers):
        raise OSError("Name or service not known")
    assert g.check(office, _env(), get=get) == g.UNREACHABLE


def test_a_raw_error_with_a_key_like_string_is_never_kept(office):
    leak = f"error for key {KEY} and AIza{'y' * 35}"
    def get(url, headers):
        raise RuntimeError(leak)
    g.check(office, _env(), get=get)
    kept = _kept(office)
    assert KEY not in kept and "AIza" not in kept and "error for" not in kept
    g.check(office, {"GEMINI_API_KEY": KEY + "z"}, get=_answer(500, leak))
    kept = _kept(office)
    assert KEY not in kept and "AIza" not in kept and json.loads(kept)["result"] == g.UNREACHABLE


def test_checks_once_and_again_only_when_the_key_changes(office):
    calls = []
    get = _answer(200, "{}", calls)
    g.check(office, _env(), get=get)
    assert g.check(office, _env(), get=get) is None and len(calls) == 1
    assert g.check(office, {"GEMINI_API_KEY": KEY + "z"}, get=get) == g.WORKS and len(calls) == 2


def test_no_key_does_nothing(office):
    assert g.check(office, {}, get=_answer(200, "{}")) is None and g.last(office) == {}
