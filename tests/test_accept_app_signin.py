"""Acceptance test, written before the module. It is skipped until the module exists; the module must pass it as it is."""
import re

import pytest

app_signin = pytest.importorskip("office_os.app_signin")


def test_the_page():
    html = app_signin.page("Acme office")
    assert html.startswith("<!doctype html>") and '<html lang="en">' in html
    assert "<h1>Acme office</h1>" in html
    assert re.search(r'<button[^>]*id="passkey"[^>]*>Sign in with a passkey</button>', html)
    assert "A passkey is your fingerprint, face or screen lock. There's no password to steal." in html
    assert 'href="layout.css"' in html and 'href="look.css"' in html and 'src="signin.js" defer' in html


def test_the_invite_form():
    html = app_signin.page("Acme office")
    form = re.search(r"<form.*?</form>", html, re.S).group(0)
    assert 'method="post"' in form and 'action="join"' in form
    assert re.search(r'<label for="code">Invite code</label>', form)
    box = re.search(r'<input[^>]*id="code"[^>]*>', form).group(0)
    for part in ('name="code"', 'autocomplete="one-time-code"', 'maxlength="64"', "required", 'spellcheck="false"'):
        assert part in box
    assert "password" not in form.lower()


def test_words_are_escaped_and_nothing_is_inline():
    html = app_signin.page('<img src=x onerror="a">', error="<b>no</b>")
    assert "<img" not in html and "<b>no</b>" not in html and "&lt;b&gt;no&lt;/b&gt;" in html
    assert '<p role="alert">' in html
    assert not re.search(r"<script(?![^>]*\ssrc=)", html) and "<style" not in html and " style=" not in html
    assert "http://" not in html and "https://" not in html and not re.search(r'(href|src|action)="/', html)
    assert 'role="alert"' not in app_signin.page("Acme")


def test_the_same_answer_for_every_wrong_code():
    assert app_signin.ERRORS == {"code": "That code doesn't work. Ask for a new invite.",
                                 "passkey": "That didn't work. Try again.",
                                 "locked": "Too many tries. Wait 15 minutes."}
    assert app_signin.message("code") == app_signin.ERRORS["code"] and app_signin.message("anything else") == app_signin.ERRORS["passkey"]


def test_the_building_is_on_the_page():
    html = app_signin.page("Acme")
    assert 'class="building"' in html and html.count('class="win"') == 12
    assert html.count("#ffd23f") >= 4 and 'aria-hidden="true"' in html
