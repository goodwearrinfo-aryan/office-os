from __future__ import annotations

import html

SCREENS = ("chat", "work", "approvals", "results", "schedules", "settings")


def page(office: str, role: str, current: str = "chat", waiting: int = 0) -> str:
    """Return the complete HTML document for the app shell."""
    safe_office = html.escape(office, quote=True)
    safe_role = html.escape(role, quote=True)
    safe_current = current if current in SCREENS else "chat"

    parts = [
        "<!doctype html>",
        "<html lang=\"en\">",
        _head(safe_office),
        "<body>",
        _header(safe_office, safe_role),
        _nav(safe_current, waiting),
        _main(safe_current),
        _aria_live(),
        '<script src="client.js" defer></script>',
        "</body>",
        "</html>",
    ]
    return "\n".join(parts)


def _head(title: str) -> str:
    """Return the head element with meta, links, and title."""
    return "\n".join([
        "<head>",
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">',
        f"<title>{title}</title>",
        '<link rel="stylesheet" href="layout.css">',
        '<link rel="manifest" href="app.webmanifest" crossorigin="use-credentials">',
        '<link rel="icon" href="icon.svg">',
        "</head>",
    ])


def _header(office: str, role: str) -> str:
    """Return the header with office name and role."""
    return f"<header><h1>{office}</h1><p>{role}</p></header>"


def _nav(current: str, waiting: int) -> str:
    """Return the navigation with links for each screen."""
    links = []
    for screen in SCREENS:
        aria = ' aria-current="page"' if screen == current else ""
        href = f'#{screen}'
        label = screen.capitalize()
        if screen == "approvals" and waiting > 0:
            label = f'Approvals <span id="waiting">{waiting}</span>'
        links.append(f'<a{aria} href="{href}">{label}</a>')
    nav_inner = "\n".join(links)
    return f'<nav id="nav" aria-label="Main">\n{nav_inner}\n</nav>'


def _main(current: str) -> str:
    """Return the main element with sections for each screen."""
    sections = []
    for screen in SCREENS:
        heading_id = f"{screen}-heading"
        aria_labelledby = f' aria-labelledby="{heading_id}"'
        hidden = " hidden" if screen != current else ""
        heading = f'<h2 id="{heading_id}">{screen.capitalize()}</h2>'
        div = '<div></div>'
        sections.append(f'<section id="{screen}"{aria_labelledby}{hidden}>\n{heading}\n{div}\n</section>')
    main_inner = "\n".join(sections)
    return f"<main>\n{main_inner}\n</main>"


def _aria_live() -> str:
    """Return the polite aria-live region."""
    return '<div aria-live="polite" aria-atomic="true" class="sr-only"></div>'


def headers() -> dict[str, str]:
    """Return security headers for the app shell."""
    csp = (
        "default-src 'none'; "
        "script-src 'self'; "
        "style-src 'self'; "
        "connect-src 'self'; "
        "img-src 'self' data:; "
        "manifest-src 'self'; "
        "worker-src 'self'; "
        "frame-ancestors 'none'; "
        "base-uri 'none'; "
        "form-action 'self'"
    )
    return {
        "Content-Security-Policy": csp,
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
    }
