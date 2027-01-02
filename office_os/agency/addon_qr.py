from __future__ import annotations

import re
import sys
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List, Optional

from office_os.agency.addons import Addon, AddonError, need, run_python

ADDON = Addon(
    key='qr',
    name='QR-Code-generator',
    line='UPI payment QR codes for bills and quotes',
    repo='nayuki/QR-Code-generator',
    commit='720f62bddb7226106071d4728c292cb1df519ceb',
    version='1.8.0',
    licence='MIT',
    notice='Copyright (c) Project Nayuki',
    keep=('Readme.markdown', 'python/qrcodegen.py'),
    digest='68fb594b5c5bf8fe5337d89f3d57ac42c29678449f53f8842e9e84c043e0d8ea',
)

_VPA_RE = re.compile(r'^[^@\s]+@[^@\s]+$')

_ROWS_CODE = (
    "import json, sys\n"
    "sys.path.insert(0, sys.argv[1] + '/python')\n"
    "from qrcodegen import QrCode\n"
    "q = QrCode.encode_text(DATA['text'], QrCode.Ecc.MEDIUM)\n"
    "rows = [''.join('1' if q.get_module(x, y) else '0'\n"
    "        for x in range(q.get_size()))\n"
    "        for y in range(q.get_size())]\n"
    "print(json.dumps({'rows': rows, 'ones': sum(r.count('1') for r in rows)}))\n"
)

_SETTINGS = None


def _set_settings_for_test(settings) -> None:
    """Install a settings object for tests."""
    global _SETTINGS
    _SETTINGS = settings


def _get_settings():
    """Return the current settings object."""
    if _SETTINGS is None:
        raise AddonError("Settings not set")
    return _SETTINGS


def upi_link(vpa: str, name: str, paise: int, ref: str = '') -> str:
    """Build a UPI payment link for a bill or quote."""
    if not isinstance(vpa, str) or not _VPA_RE.match(vpa):
        raise AddonError("vpa must look like name@bank")
    if not isinstance(paise, int) or isinstance(paise, bool) or paise < 1:
        raise AddonError("paise must be a whole number of at least 1")
    safe = lambda v: urllib.parse.quote(str(v), safe='@.-')
    parts = [
        'pa=' + safe(vpa),
        'pn=' + safe(name),
        'am=' + safe(f'{paise / 100:.2f}'),
        'cu=INR',
    ]
    if ref:
        parts.append('tn=' + safe(ref))
    return 'upi://pay?' + '&'.join(parts)


def rows(settings, text: str) -> List[str]:
    """Return QR modules as one string of 0 and 1 per row."""
    target = need(settings, ADDON)
    result = run_python(target, _ROWS_CODE, {'text': text})
    return result['rows']


def svg(rows: List[str]) -> str:
    """Render QR rows as an SVG with a white background and one path."""
    size = len(rows) + 8  # 4-module border on each side
    rects = []
    for y, row in enumerate(rows):
        for x, bit in enumerate(row):
            if bit == '1':
                rects.append(f'M{x + 4} {y + 4}h1v1h-1z')
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" '
        f'height="{size}" viewBox="0 0 {size} {size}">'
        f'<rect width="{size}" height="{size}" fill="white"/>'
        f'<path d="{"".join(rects)}" fill="black"/>'
        '</svg>'
    )


def check(folder: Path) -> None:
    """Verify the installed add-on encodes the sample link correctly."""
    text = upi_link('acme@okbank', 'Acme Interiors', 118000, ref='INV-7')
    result = run_python(folder, _ROWS_CODE, {'text': text})
    got_rows = result.get('rows') or []
    ones = sum(row.count('1') for row in got_rows)
    if len(got_rows) != 37 or ones != 712:
        raise AddonError(f"Check failed: got {len(got_rows)} rows, {ones} ones")


def main(argv: Optional[List[str]] = None) -> None:
    """Write a UPI QR SVG: vpa, name, rupees, ref, out.svg."""
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 5:
        raise AddonError("usage: qr VPA NAME RUPEES REF OUT.SVG")
    vpa, name, rupees, ref, out = argv
    paise = int(round(float(rupees) * 100))
    settings = _get_settings()
    text = upi_link(vpa, name, paise, ref=ref)
    dest = Path(out)
    if dest.exists():
        raise AddonError(f"Output file exists: {dest}")
    dest.write_text(svg(rows(settings, text)), encoding='utf-8')
