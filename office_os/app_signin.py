from __future__ import annotations

import html

ERRORS = {
    "code": "That code doesn't work. Ask for a new invite.",
    "passkey": "That didn't work. Try again.",
    "locked": "Too many tries. Wait 15 minutes.",
}


def message(kind: str) -> str:
    """Return error text for kind, or passkey text for unknown kinds."""
    return ERRORS.get(kind, ERRORS["passkey"])


def passkey_sentence() -> str:
    """Return the passkey explanation sentence."""
    return "A passkey is your fingerprint, face or screen lock. There's no password to steal."


def _window_div(lit: bool) -> str:
    """Return a window div with a glass span and an SVG rect, lit or dark."""
    color = "#ffd23f" if lit else "#16259a"
    svg = (
        '<svg viewBox="0 0 60 44" aria-hidden="true">'
        f'<rect width="60" height="44" fill="{color}"/>'
        "</svg>"
    )
    return f'<div class="win"><span class="glass" aria-hidden="true">{svg}</span></div>'


def _building_html() -> str:
    """Return the building HTML with 12 windows, 4 lit and 8 dark."""
    windows = "".join(_window_div(i < 4) for i in range(12))
    return (
        '<div class="building" aria-hidden="true">'
        f'<div class="floors">{windows}</div>'
        "</div>"
    )


def page(office: str, error: str = "") -> str:
    """Return the complete sign-in page HTML for the given office and optional error."""
    safe_office = html.escape(office, quote=True)
    safe_error = html.escape(error, quote=True) if error else ""

    alert_html = f'<p role="alert">{safe_error}</p>' if error else ""

    return (
        "<!doctype html>"
        '<html lang="en">'
        "<head>"
        '<meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        "<title>Sign in to Office</title>"
        '<link rel="stylesheet" href="layout.css">'
        '<link rel="stylesheet" href="look.css">'
        '<script src="signin.js" defer></script>'
        "</head>"
        "<body>"
        '<main class="sign-in">'
        f"<h1>{safe_office}</h1>"
        f"{alert_html}"
        '<button type="button" class="btn go" id="passkey">Sign in with a passkey</button>'
        f"<p>{passkey_sentence()}</p>"
        '<form method="post" action="join">'
        '<label for="code">Invite code</label>'
        '<input type="text" id="code" name="code" autocomplete="one-time-code" maxlength="64" required spellcheck="false">'
        '<button type="submit">Join</button>'
        "</form>"
        f"{_building_html()}"
        "</main>"
        "</body>"
        "</html>"
    )
