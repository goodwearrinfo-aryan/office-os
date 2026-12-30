"""Acceptance test, written before the module. It is skipped until the module exists; the module must pass it as it is."""
import struct
import zlib

import pytest

app_icon = pytest.importorskip("office_os.app_icon")
BRAND, LIT, WHITE = (0x21, 0x38, 0xD6), (0xFF, 0xD2, 0x3F), (0xFF, 0xFF, 0xFF)


def pixels(data):
    """Read an 8-bit RGB PNG with filter 0 on every row."""
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    pos, body, size = 8, b"", None
    while pos < len(data):
        n, kind = struct.unpack(">I", data[pos:pos + 4])[0], data[pos + 4:pos + 8]
        chunk = data[pos + 8:pos + 8 + n]
        assert struct.unpack(">I", data[pos + 8 + n:pos + 12 + n])[0] == zlib.crc32(kind + chunk)
        if kind == b"IHDR":
            size = struct.unpack(">II", chunk[:8])
            assert chunk[8:] == b"\x08\x02\x00\x00\x00"
        body += chunk if kind == b"IDAT" else b""
        pos += 12 + n
    raw, (w, h) = zlib.decompress(body), size
    assert len(raw) == h * (1 + 3 * w)
    rows = [raw[y * (1 + 3 * w):(y + 1) * (1 + 3 * w)] for y in range(h)]
    assert all(r[0] == 0 for r in rows)
    return w, h, [[tuple(r[1 + 3 * x:4 + 3 * x]) for x in range(w)] for r in rows]


@pytest.mark.parametrize("size", [180, 192, 512])
def test_a_building_with_lit_windows(size):
    w, h, px = pixels(app_icon.icon(size))
    assert (w, h) == (size, size)
    flat = [p for row in px for p in row]
    assert set(flat) <= {BRAND, LIT, WHITE, app_icon.DARK}
    assert flat.count(WHITE) > 0.05 * len(flat) and flat.count(LIT) > 0.03 * len(flat) and flat.count(app_icon.DARK) > 0.02 * len(flat)


def test_phones_may_cut_the_corners():
    size = 192
    _, _, px = pixels(app_icon.icon(size))
    c = (size - 1) / 2
    for y in range(size):
        for x in range(size):
            if (x - c) ** 2 + (y - c) ** 2 > (0.4 * size) ** 2:   # outside the safe circle: plain background
                assert px[y][x] == BRAND


def test_nine_windows_five_lit():
    _, _, px = pixels(app_icon.icon(192))
    seen, groups = set(), {LIT: 0, app_icon.DARK: 0}
    for y in range(192):
        for x in range(192):
            colour = px[y][x]
            if colour not in groups or (x, y) in seen:
                continue
            groups[colour] += 1
            todo = [(x, y)]
            while todo:
                a, b = todo.pop()
                if (a, b) in seen or not (0 <= a < 192 and 0 <= b < 192) or px[b][a] != colour:
                    continue
                seen.add((a, b))
                todo += [(a + 1, b), (a - 1, b), (a, b + 1), (a, b - 1)]
    assert groups == {LIT: 5, app_icon.DARK: 4}


def test_only_known_sizes():
    for bad in (0, 64, 4096, -1):
        with pytest.raises(ValueError):
            app_icon.icon(bad)
    assert app_icon.icon(192) is app_icon.icon(192)      # drawn once, then kept
