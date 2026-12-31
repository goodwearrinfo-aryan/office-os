"""Acceptance test, written before the module. It is skipped until the module exists; the module must pass it as it is."""
import re

import pytest

app_shell = pytest.importorskip("office_os.app_shell")


def test_page_joins_every_screen():
    html = app_shell.page("Acme office", "owner", current="work", waiting=2)
    assert html.startswith("<!doctype html>")
    assert app_shell.SCREENS == ("chat", "work", "approvals", "results", "schedules", "settings")
    for name in app_shell.SCREENS:
        assert f'href="#{name}"' in html and f'<section id="{name}"' in html
    assert html.count('aria-current="page"') == 1
    assert '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">' in html
    assert re.search(r'id="waiting"[^>]*>2<', html)


def test_names_are_escaped_and_nothing_loads_from_outside():
    html = app_shell.page("<b>x</b> & co", '"owner"', current="chat", waiting=0)
    assert "<b>x</b>" not in html and "&lt;b&gt;x&lt;/b&gt; &amp; co" in html
    assert "http://" not in html and "https://" not in html
    assert not re.search(r'(href|src)="/', html)          # relative, so it also works under /t/<id>/app/
    assert not re.search(r"<script(?![^>]*\ssrc=)", html)  # no inline scripts
    assert " onclick=" not in html and "<style" not in html
    for part in ('href="layout.css"', 'href="app.webmanifest"', 'src="client.js"'):
        assert part in html


def test_headers_lock_the_page_down():
    h = app_shell.headers()
    csp = h["Content-Security-Policy"]
    for rule in ("default-src 'none'", "script-src 'self'", "style-src 'self'", "connect-src 'self'",
                 "img-src 'self' data:", "manifest-src 'self'", "worker-src 'self'", "frame-ancestors 'none'",
                 "base-uri 'none'", "form-action 'self'"):
        assert rule in csp
    assert "unsafe" not in csp
    assert h["X-Content-Type-Options"] == "nosniff" and h["Referrer-Policy"] == "no-referrer"


def test_unknown_screen_opens_chat():
    assert app_shell.page("a", "owner", current="nope", waiting=0) == app_shell.page("a", "owner", current="chat", waiting=0)
