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
        "shortcuts": [{"name": "Approvals", "url": "./#approvals"}, {"name": "Work", "url": "./#work"}],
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

    names = json.dumps(files)
    return f"""const CACHE = "office-shell-{version}";
const FILES = {names};

self.addEventListener("install", event => {{
  event.waitUntil(caches.open(CACHE).then(cache => cache.addAll(FILES)).then(() => self.skipWaiting()));
}});

self.addEventListener("activate", event => {{
  event.waitUntil(caches.keys()
    .then(keys => Promise.all(keys.filter(k => k.startsWith("office-shell-") && k !== CACHE).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
}});

// Office's data always comes from the network and is never kept on the device.
// The app's own files come from the network first, and from the cache when there's no signal.
self.addEventListener("fetch", event => {{
  const request = event.request;
  if (request.method !== "GET" || request.url.includes("/api/")) return;
  event.respondWith(fetch(request).catch(() => caches.match(request).then(kept => kept || Response.error())));
}});
"""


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
        return "Open Office in Safari, tap Share, then Add to Home Screen."
    return "Open Office in Chrome, open its menu, then choose Install."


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
