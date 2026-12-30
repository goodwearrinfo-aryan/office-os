from __future__ import annotations

"""Office sheet_maker: write a small .xlsx using only the standard library.

Writes only inside the Office agency root folder. Nothing here sends,
pays, deletes or merges; it only makes a local file for a person to open.
"""

import re
import zipfile
from pathlib import Path


class SheetError(RuntimeError):
    """Raised for a bad path or bad sheet data."""


def _col_letter(index: int) -> str:
    """Return the 1-based column letters, e.g. 1 -> A, 27 -> AA."""
    letters = ""
    while index > 0:
        index, rem = divmod(index - 1, 26)
        letters = chr(ord("A") + rem) + letters
    return letters


def _clean_name(name: str) -> str:
    """Strip forbidden characters and cut the sheet name to 31 chars."""
    cleaned = re.sub(r"[\[\]:*?/\\]", "", name)
    return cleaned[:31]


def _cell_xml(value, ref: str) -> str:
    """Return the XML for one cell."""
    if isinstance(value, str) and value.startswith("="):
        formula = value[1:]
        return '<c r="%s"><f>%s</f></c>' % (ref, _escape(formula))
    if isinstance(value, bool):
        return '<c r="%s" t="inlineStr"><is><t>%s</t></is></c>' % (
            ref, _escape(str(value)))
    if isinstance(value, (int, float)):
        return '<c r="%s"><v>%s</v></c>' % (ref, value)
    return '<c r="%s" t="inlineStr"><is><t>%s</t></is></c>' % (
        ref, _escape(str(value)))


def _escape(text: str) -> str:
    """Escape XML special characters."""
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _sheet_xml(rows) -> str:
    """Return the XML for one worksheet."""
    lines = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>']
    lines.append(
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
    )
    lines.append("<sheetData>")
    for r, row in enumerate(rows, start=1):
        lines.append('<row r="%d">' % r)
        for c, value in enumerate(row, start=1):
            ref = "%s%d" % (_col_letter(c), r)
            lines.append(_cell_xml(value, ref))
        lines.append("</row>")
    lines.append("</sheetData>")
    lines.append("</worksheet>")
    return "".join(lines)


def _workbook_xml(names) -> str:
    """Return workbook.xml listing the sheets."""
    parts = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>']
    parts.append(
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
    )
    parts.append("<sheets>")
    for i, name in enumerate(names, start=1):
        parts.append(
            '<sheet name="%s" sheetId="%d" r:id="rId%d"/>' % (_escape(name), i, i)
        )
    parts.append("</sheets>")
    parts.append("</workbook>")
    return "".join(parts)


_CONTENT_TYPES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
    '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
    "</Types>"
)

_ROOT_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
    "</Relationships>"
)

_WORKBOOK_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
    "</Relationships>"
)


def sheet_maker(path: str, sheets: dict, root: str | None = None) -> None:
    """Write a valid .xlsx at path with {name: rows}; path must be inside root."""
    if root is None:
        try:
            from office_os.agency import store

            root = str(store.agency_root(store.get_settings()))
        except Exception:
            raise SheetError("no agency root available; pass root=")
    target = Path(path).resolve()
    root_path = Path(root).resolve()
    if root_path not in target.parents and target != root_path:
        raise SheetError("path is outside the Office agency root: %s" % path)
    if not sheets:
        raise SheetError("sheets must not be empty")

    names = [_clean_name(name) for name in sheets]
    workbook = _workbook_xml(names)
    first_rows = next(iter(sheets.values()))
    sheet_xml = _sheet_xml(first_rows)

    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", _CONTENT_TYPES)
        zf.writestr("_rels/.rels", _ROOT_RELS)
        zf.writestr("xl/workbook.xml", workbook)
        zf.writestr("xl/_rels/workbook.xml.rels", _WORKBOOK_RELS)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)
