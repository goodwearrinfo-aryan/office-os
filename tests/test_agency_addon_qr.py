from __future__ import annotations

import json

import pytest

from office_os.agency import store
from office_os.agency.addons import AddonError
from office_os.agency import addon_qr
from office_os.agency.addon_qr import (
    ADDON,
    _set_settings_for_test,
    check,
    main,
    rows,
    svg,
    upi_link,
)


def test_upi_link_ok():
    """upi_link builds the documented link for the example values."""
    got = upi_link('acme@okbank', 'Acme Interiors', 118000, ref='INV-7')
    assert got == (
        'upi://pay?pa=acme@okbank&pn=Acme%20Interiors'
        '&am=1180.00&cu=INR&tn=INV-7'
    )


def test_upi_link_omits_empty_ref():
    """upi_link leaves out tn when ref is empty."""
    got = upi_link('acme@okbank', 'Acme Interiors', 118000)
    assert got == 'upi://pay?pa=acme@okbank&pn=Acme%20Interiors&am=1180.00&cu=INR'


@pytest.mark.parametrize('vpa,paise', [
    ('acmebank', 100),        # no @
    ('acme@ok@bank', 100),    # two @
    ('acme@okbank', 0),       # paise under 1
    ('acme@okbank', -5),      # negative paise
])
def test_upi_link_errors(vpa, paise):
    """upi_link rejects bad vpa and paise under 1."""
    with pytest.raises(AddonError, match='vpa|paise'):
        upi_link(vpa, 'Acme', paise)


def test_svg_from_small_rows():
    """svg draws a white background, a 4-module border and one path."""
    got = svg(['10', '01'])
    assert got.startswith('<svg ')
    assert got.endswith('</svg>')
    assert 'fill="white"' in got
    assert got.count('<path ') == 1
    # 2 modules + 8 border = 10
    assert 'width="10"' in got and 'height="10"' in got
    # black modules at (0,0) and (1,1), shifted by the 4-module border
    assert 'M4 4h1v1h-1z' in got
    assert 'M5 5h1v1h-1z' in got


def test_rows_with_fake_qrcodegen(office, tmp_path):
    """rows reads modules from the installed add-on's qrcodegen module."""
    target = store.agency_root(office) / 'addons' / ADDON.key / ADDON.commit
    (target / 'python').mkdir(parents=True)
    (target / '.ready').write_text('')
    (target / 'python' / 'qrcodegen.py').write_text(
        'class QrCode:\n'
        '    class Ecc:\n'
        '        MEDIUM = "M"\n'
        '    @staticmethod\n'
        '    def encode_text(text, ecc):\n'
        '        return QrCode()\n'
        '    def get_size(self):\n'
        '        return 2\n'
        '    def get_module(self, x, y):\n'
        '        return (x + y) % 2 == 0\n'
    )
    got = rows(office, 'test')
    assert got == ['10', '01']


def _sample_qr_payload():
    """Return 37 rows holding exactly 712 ones."""
    rows_out = []
    for i in range(37):
        ones = 20 if i < 9 else 19  # 9*20 + 28*19 = 712
        rows_out.append('1' * ones + '0' * (37 - ones))
    return rows_out


def test_check_with_fake_run_python():
    """check accepts 37 rows with 712 ones and rejects other counts."""
    payload = _sample_qr_payload()
    assert len(payload) == 37
    assert sum(r.count('1') for r in payload) == 712

    def fake_run_python(folder, code, data, **kwargs):
        return {'rows': payload, 'ones': 712}

    original = addon_qr.run_python
    addon_qr.run_python = fake_run_python
    try:
        check(__import__('pathlib').Path('.'))
    finally:
        addon_qr.run_python = original


def test_check_rejects_wrong_counts():
    """check raises when the row count or one count is wrong."""

    def fake_run_python(folder, code, data, **kwargs):
        return {'rows': ['1010'], 'ones': 2}

    original = addon_qr.run_python
    addon_qr.run_python = fake_run_python
    try:
        with pytest.raises(AddonError, match='Check failed'):
            check(__import__('pathlib').Path('.'))
    finally:
        addon_qr.run_python = original


def test_main_refuses_to_overwrite(office, tmp_path, monkeypatch):
    """main never writes over an existing output file."""
    _set_settings_for_test(office)
    out = tmp_path / 'out.svg'
    out.write_text('old')
    monkeypatch.setattr(addon_qr, 'rows', lambda settings, text: ['10', '01'])
    argv = ['acme@okbank', 'Acme Interiors', '1180.00', 'INV-7', str(out)]
    with pytest.raises(AddonError, match='exists'):
        main(argv)
    assert out.read_text() == 'old'


def test_main_writes_svg(office, tmp_path, monkeypatch):
    """main writes the SVG for a new output file."""
    _set_settings_for_test(office)
    out = tmp_path / 'out.svg'
    monkeypatch.setattr(addon_qr, 'rows', lambda settings, text: ['10', '01'])
    argv = ['acme@okbank', 'Acme Interiors', '1180.00', 'INV-7', str(out)]
    main(argv)
    assert out.read_text() == svg(['10', '01'])
