"""Office automation suite: app install and manifest."""

from __future__ import annotations

import json
import re
from typing import Any


def manifest(office: str) -> str:
    """Return the web app manifest as JSON text.

    The office name is truncated to 45 characters.
    """
    name = office[:45]
    data: dict[str, Any] = {
        "name": name,
        "short_name": "Office",
        "id": "./",
        "start_url": "./",
        "scope": "./",
        "display": "standalone",
        "icons": [
            {"src": "icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any maskable"},
            {"src": "icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any maskable"},
        ],
        "shortcuts": [{"url": "./#approvals"}, {"url": "./#work"}],
    }
    return json.dumps(data)


def service_worker(files: list[str], version: str) -> str:
    """Return JavaScript that caches shell files and blocks office data.

    Only files that are './' or plain filenames of letters, digits, dot, dash and underscore are allowed.
    Version must consist of letters, digits, dot and dash only.
    Raises ValueError if the validation fails.
    """
    _validate_files(files)
    _validate_version(version)

    cache_name = f'office-shell-{version}'
    lines: list[str] = []
    lines.append(f'const CACHE = "{cache_name}";')
    lines.append("const FILES = [")
    for f in files:
        lines.append(f'    "{f}",')
    lines.append("];")
    lines.append("")
    lines.append("self.addEventListener('install', (event) => {")
    lines.append("  event.waitUntil(")
    lines.append("    caches.open(CACHE).then((cache) => {")
    lines.append("      cache.addAll(FILES)")
    lines.append("    })")
    lines.append("  )")
    lines.append("})")
    lines.append("")
    lines.append("self.addEventListener('activate', (event) => {")
    lines.append("  event.waitUntil(")
    lines.append("    caches.keys().then((keys) => {")
    lines.append("      Promise.all(")
    lines.append("        keys.filter((k) => k.startsWith('office-shell-') && k !== CACHE).map((k) => caches.delete(k))")
    lines.append("      )")
    lines.append("    })")
    lines.append("  )")
    lines.append("})")
    lines.append("")
    lines.append("self.addEventListener('fetch', (event) => {")
    lines.append('  if (event.request.method !== "GET") {')
    lines.append("    event.respondWith(fetch(event.request))")
    lines.append("    return")
    lines.append("  }")
    lines.append("  if (event.request.url.includes('/api/')) {")
    lines.append("    event.respondWith(fetch(event.request))")
    lines.append("    return")
    lines.append("  }")
    lines.append("  event.respondWith(")
    lines.append("    caches.match(event.request).then((resp) => {")
    lines.append("      if (resp) {")
    lines.append("        return resp")
    lines.append("      }")
    lines.append("      return fetch(event.request)")
    lines.append("    })")
    lines.append("  )")
    lines.append("})")

    return "\n".join(lines)


def device(user_agent: str) -> str:
    """Return the device type from a user agent string.

    Returns 'iphone', 'android' or 'laptop'.
    """
    if not user_agent:
        return "laptop"
    lower = user_agent.lower()
    if "iphone" in lower or "ipod" in lower:
        return "iphone"
    if "android" in lower:
        return "android"
    return "laptop"


def steps(device: str) -> str:
    """Return installation steps for the given device type.

    iPhone: open it in Safari, tap Share, then Add to Home Screen.
    Android and laptop: open it in Chrome, open the menu, choose Install.
    """
    if device == "iphone":
        return "open it in Safari, tap Share, then Add to Home Screen"
    return "open it in Chrome, open the menu, choose Install"


def _validate_files(files: list[str]) -> None:
    """Validate that every file path is safe.

    Each must be './' or a plain filename of letters, digits, dot, dash and underscore.
    """
    for f in files:
        if f == "./":
            continue
        if not re.fullmatch(r"[A-Za-z0-9._-]+", f):
            raise ValueError(f"Invalid file name: {f}")


def _validate_version(version: str) -> None:
    """Validate that the version string contains only allowed characters."""
    if not re.fullmatch(r"[A-Za-z0-9.-]+", version):
        raise ValueError(f"Invalid version: {version}")
