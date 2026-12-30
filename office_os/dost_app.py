"""Dost's chat page as an app on the owner's phone: a web app manifest and its icons.

Nothing here is private: the manifest names the page and the icons are drawn by code,
so both are served without a token, like the page itself.
"""
from __future__ import annotations

import functools
import json
import struct
import zlib
from typing import Dict

SIZES = (180, 192, 512)
THEME = "#2f6fd1"
ROUTE_NAMES = frozenset(["app.webmanifest"] + [f"icon-{n}.png" for n in SIZES])


def manifest() -> bytes:
    """The web app manifest. Its URLs are relative to /dost/app.webmanifest, so a tenant's
    /t/<id>/dost/ installs as its own app."""
    return json.dumps({
        "name": "Dost",
        "short_name": "Dost",
        "description": "Talk to Dost, your office's chief of staff, and see what needs you.",
        "start_url": "./",
        "scope": "./",
        "display": "standalone",
        "background_color": "#ffffff",
        "theme_color": THEME,
        "icons": [{"src": f"icon-{n}.png", "sizes": f"{n}x{n}", "type": "image/png",
                   "purpose": "any maskable"} for n in SIZES if n != 180],
    }, indent=1).encode()


def _png(width: int, height: int, rows) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    raw = b"".join(b"\x00" + bytes(r) for r in rows)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


@functools.lru_cache(maxsize=len(SIZES))
def icon_png(size: int) -> bytes:
    """A blue square with a white speech bubble, drawn by code so no image file is needed."""
    if size not in SIZES:
        raise ValueError(f"icon sizes are {SIZES}")
    blue, white = (0x2f, 0x6f, 0xd1), (0xff, 0xff, 0xff)
    cx, cy, r = size * 0.5, size * 0.46, size * 0.28          # the bubble
    tail = (size * 0.36, size * 0.62, size * 0.30, size * 0.78)  # x0, y0, x tip, y tip
    rows = []
    for y in range(size):
        row = bytearray()
        for x in range(size):
            inside = (x - cx) ** 2 + ((y - cy) * 1.15) ** 2 <= r * r
            if not inside and tail[1] <= y <= tail[3]:
                t = (y - tail[1]) / (tail[3] - tail[1])
                left = tail[0] + (tail[2] - tail[0]) * t
                right = tail[0] + size * 0.14 * (1 - t)
                inside = left <= x <= right
            row += bytes(white if inside else blue)
        rows.append(row)
    return _png(size, size, rows)


def routes() -> Dict[str, tuple]:
    """Path under /dost/ -> (bytes, content type)."""
    out = {"app.webmanifest": (manifest(), "application/manifest+json")}
    for n in SIZES:
        out[f"icon-{n}.png"] = (icon_png(n), "image/png")
    return out
