"""Office app install module: manifest, service worker, device detection, install steps."""

from __future__ import annotations

import json
import re
from typing import List


def manifest(office: str) -> str:
    """Return the web app manifest as JSON text.

    name is the office's name cut to 45 characters.
    short_name is 'Office'.
    id, start_url, scope are './'.
    display is 'standalone'.
    icons are icon-192.png and icon-512.png with type image/png and purpose any maskable.
    shortcuts are ./#approvals and ./#work in that order.
    """
    name = office[:45]
    manifest_data = {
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
        "shortcuts": [
            {"url": "./#approvals"},
            {"url": "./#work"},
        ],
    }
    return json.dumps(manifest_data)


def service_worker(files: List[str], version: str) -> str:
    """Return JavaScript that caches shell files and never keeps office data.

    files must be './' or plain file names of letters, digits, dot, - and _.
    version must be letters, digits, dot and - only.
    Raises ValueError if validation fails.
    """
    _validate_files(files)
    _validate_version(version)

    cache_name = f"office-shell-{version}"
    # Use json.dumps for each file to get double-quoted strings
    files_json = ", ".join(json.dumps(f) for f in files)
    lines: list[str] = []
    lines.append("self.addEventListener('install', event => {")
    lines.append(f"  event.waitUntil(")
    lines.append(f"    caches.open(\"{cache_name}\").then(")
    lines.append(f"      cache => {{")
    lines.append(f"        cache.addAll([{files_json}])")
    lines.append(f"      }})")
    lines.append(f"    ))")
    lines.append("  })")
    lines.append("")
    lines.append("self.addEventListener('activate', event => {")
    lines.append(f"  event.waitUntil(")
    lines.append(f"    caches.keys().then(")
    lines.append(f"      keys => {{")
    lines.append(f"        keys.filter(")
    lines.append(f"          key => !key.startsWith('office-shell-')")
    lines.append(f"        )).then(")
    lines.append(f"          keys_to_delete => {{")
    lines.append(f"            keys_to_delete.forEach(")
    lines.append(f"              key => caches.delete(key)")
    lines.append(f"            )")
    lines.append(f"          }})")
    lines.append(f"        ))")
    lines.append("  })")
    lines.append("")
    lines.append("self.addEventListener('fetch', event => {")
    lines.append(f"  if (event.request.method !== \"GET\") {{")
    lines.append(f"    event.respondWith(fetch(event.request))")
    lines.append(f"    return")
    lines.append(f"  }}")
    lines.append(f"  if (event.request.url.includes('/api/')) {{")
    lines.append(f"    event.respondWith(fetch(event.request))")
    lines.append(f"    return")
    lines.append(f"  }}")
    lines.append(f"  event.respondWith(")
    lines.append(f"    caches.match(event.request).then(")
    lines.append(f"      response => {{")
    lines.append(f"        if (response) {{")
    lines.append(f"          return response")
    lines.append(f"        }}")
    lines.append(f"        return fetch(event.request)")
    lines.append(f"      }})")
    lines.append(f"    ))")
    lines.append("  })")
    return "\n".join(lines)


def device(user_agent: str) -> str:
    """Return 'iphone', 'android' or 'laptop' from a user-agent string."""
    if not user_agent:
        return "laptop"
    lower = user_agent.lower()
    if "iphone" in lower:
        return "iphone"
    if "android" in lower:
        return "android"
    return "laptop"


def steps(device: str) -> str:
    """Return install sentences for the given device type.

    iPhone: open it in Safari, tap Share, then Add to Home Screen.
    Android and laptop: open it in Chrome, open the menu, choose Install.
    """
    if device == "iphone":
        return "open it in Safari, tap Share, then Add to Home Screen"
    return "open it in Chrome, open the menu, choose Install"


def _validate_files(files: List[str]) -> None:
    """Validate that every file is './' or a plain file name of letters, digits, dot, - and _."""
    for f in files:
        if f == "./":
            continue
        if not re.fullmatch(r"[A-Za-z0-9._-]+", f):
            raise ValueError(f"Invalid file name: {f}")


def _validate_version(version: str) -> None:
    """Validate that version is letters, digits, dot and - only."""
    if not re.fullmatch(r"[A-Za-z0-9.-]+", version):
        raise ValueError(f"Invalid version: {version}")
