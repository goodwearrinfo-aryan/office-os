from __future__ import annotations

import functools
import struct
import zlib

# Colours
BRAND = (0x21, 0x38, 0xD6)
LIT = (0xFF, 0xD2, 0x3F)
WHITE = (0xFF, 0xFF, 0xFF)
DARK = (0x16, 0x25, 0x9A)

ALLOWED_SIZES = {180, 192, 512}

# Building rectangle in normalized coordinates (0..1)
BUILDING_LEFT = 0.28
BUILDING_RIGHT = 0.72
BUILDING_TOP = 0.24
BUILDING_BOTTOM = 0.76

# Pre-compute window rectangles in normalized coordinates
_building_width = BUILDING_RIGHT - BUILDING_LEFT
_building_height = BUILDING_BOTTOM - BUILDING_TOP
_margin_x = _building_width * 0.1
_margin_y = _building_height * 0.1
_grid_left = BUILDING_LEFT + _margin_x
_grid_right = BUILDING_RIGHT - _margin_x
_grid_top = BUILDING_TOP + _margin_y
_grid_bottom = BUILDING_BOTTOM - _margin_y
_grid_width = _grid_right - _grid_left
_grid_height = _grid_bottom - _grid_top
_cell_width = _grid_width / 3
_cell_height = _grid_height / 3
_window_width = _cell_width * 0.8
_window_height = _cell_height * 0.8

_WINDOWS = []
for row in range(3):
    for col in range(3):
        cell_left = _grid_left + col * _cell_width
        cell_top = _grid_top + row * _cell_height
        win_left = cell_left + (_cell_width - _window_width) / 2
        win_right = win_left + _window_width
        win_top = cell_top + (_cell_height - _window_height) / 2
        win_bottom = win_top + _window_height
        # Checkerboard pattern: 5 lit, 4 dark
        if (row + col) % 2 == 0:
            colour = LIT
        else:
            colour = DARK
        _WINDOWS.append((win_left, win_right, win_top, win_bottom, colour))


def _pixel_colour(x: int, y: int, size: int) -> tuple[int, int, int]:
    """Return the colour of the pixel at (x, y) for the given size."""
    u = (x + 0.5) / size
    v = (y + 0.5) / size
    dx = u - 0.5
    dy = v - 0.5
    if dx * dx + dy * dy > 0.16:  # 0.4^2
        return BRAND
    if BUILDING_LEFT <= u <= BUILDING_RIGHT and BUILDING_TOP <= v <= BUILDING_BOTTOM:
        for wl, wr, wt, wb, col in _WINDOWS:
            if wl <= u <= wr and wt <= v <= wb:
                return col
        return WHITE
    return BRAND


def _png_bytes(width: int, height: int, rows: list[list[tuple[int, int, int]]]) -> bytes:
    """Encode an 8-bit RGB PNG with filter 0 on every row."""
    # PNG signature
    out = [b"\x89PNG\r\n\x1a\n"]

    # IHDR chunk
    ihdr_data = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    out.append(_chunk(b"IHDR", ihdr_data))

    # IDAT chunk: compress scanlines
    scanlines = bytearray()
    for row in rows:
        scanlines.append(0)  # filter type 0
        for r, g, b in row:
            scanlines.extend((r, g, b))
    compressed = zlib.compress(bytes(scanlines))
    out.append(_chunk(b"IDAT", compressed))

    # IEND chunk
    out.append(_chunk(b"IEND", b""))

    return b"".join(out)


def _chunk(chunk_type: bytes, data: bytes) -> bytes:
    """Return a PNG chunk (length, type, data, crc)."""
    length = struct.pack(">I", len(data))
    crc = struct.pack(">I", zlib.crc32(chunk_type + data) & 0xFFFFFFFF)
    return length + chunk_type + data + crc


@functools.lru_cache(maxsize=None)
def icon(size: int) -> bytes:
    """Return the app icon as PNG bytes for the given size (180, 192, or 512)."""
    if size not in ALLOWED_SIZES:
        raise ValueError(f"Unsupported icon size: {size}")
    # Build pixel grid
    rows = []
    for y in range(size):
        row = []
        for x in range(size):
            row.append(_pixel_colour(x, y, size))
        rows.append(row)
    return _png_bytes(size, size, rows)
