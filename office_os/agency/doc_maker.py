from __future__ import annotations

import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any


class DocError(RuntimeError):
    """Raised when a document cannot be written."""


def _escape(text: str) -> str:
    """Escape &, <, > for XML text nodes."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _content_types_xml() -> bytes:
    """Return [Content_Types].xml as bytes."""
    root = ET.Element(
        "{http://schemas.openxmlformats.org/package/2006/content-types}Types"
    )
    for ext, ctype in [
        ("rels", "application/vnd.openxmlformats-package.relationships+xml"),
        ("xml", "application/xml"),
        ("docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"),
    ]:
        ET.SubElement(root, "Default", Extension=ext, ContentType=ctype)
    ET.SubElement(
        root,
        "Override",
        PartName="/word/document.xml",
        ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml",
    )
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _rels_xml() -> bytes:
    """Return _rels/.rels as bytes."""
    root = ET.Element(
        "{http://schemas.openxmlformats.org/package/2006/relationships}Relationships"
    )
    ET.SubElement(
        root,
        "Relationship",
        Id="rId1",
        Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument",
        Target="word/document.xml",
    )
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _document_rels_xml() -> bytes:
    """Return word/_rels/document.xml.rels as bytes."""
    root = ET.Element(
        "{http://schemas.openxmlformats.org/package/2006/relationships}Relationships"
    )
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _build_document_xml(title: str, blocks: list[dict[str, Any]]) -> bytes:
    """Build word/document.xml content."""
    ns = {
        "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
        "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    }
    for prefix, uri in ns.items():
        ET.register_namespace(prefix, uri)

    w = lambda tag: f"{{{ns['w']}}}{tag}"
    r = lambda tag: f"{{{ns['r']}}}{tag}"

    document = ET.Element(w("document"))
    body = ET.SubElement(document, w("body"))

    # Title as Heading1
    _add_heading(body, title, "Heading1", w)

    for block in blocks:
        if "h" in block:
            _add_heading(body, block["h"], "Heading2", w)
        elif "p" in block:
            _add_paragraph(body, block["p"], w)
        elif "ul" in block:
            for item in block["ul"]:
                _add_bullet(body, item, w)
        elif "table" in block:
            _add_table(body, block["table"], w)

    return ET.tostring(document, encoding="utf-8", xml_declaration=True)


def _add_heading(body: ET.Element, text: str, style: str, w: callable) -> None:
    p = ET.SubElement(body, w("p"))
    pPr = ET.SubElement(p, w("pPr"))
    ET.SubElement(pPr, w("pStyle"), {w("val"): style})
    r = ET.SubElement(p, w("r"))
    t = ET.SubElement(r, w("t"))
    t.text = _escape(text)


def _add_paragraph(body: ET.Element, text: str, w: callable) -> None:
    p = ET.SubElement(body, w("p"))
    r = ET.SubElement(p, w("r"))
    t = ET.SubElement(r, w("t"))
    t.text = _escape(text)


def _add_bullet(body: ET.Element, text: str, w: callable) -> None:
    p = ET.SubElement(body, w("p"))
    pPr = ET.SubElement(p, w("pPr"))
    ET.SubElement(pPr, w("numPr"))
    r = ET.SubElement(p, w("r"))
    t = ET.SubElement(r, w("t"))
    t.text = _escape(text)


def _add_table(body: ET.Element, rows: list[list[str]], w: callable) -> None:
    tbl = ET.SubElement(body, w("tbl"))
    tblPr = ET.SubElement(tbl, w("tblPr"))
    ET.SubElement(tblPr, w("tblStyle"), {w("val"): "TableGrid"})
    tblGrid = ET.SubElement(tbl, w("tblGrid"))
    max_cols = max(len(row) for row in rows) if rows else 0
    for _ in range(max_cols):
        ET.SubElement(tblGrid, w("gridCol"), {w("w"): "2000"})

    for row_cells in rows:
        tr = ET.SubElement(tbl, w("tr"))
        for cell_text in row_cells:
            tc = ET.SubElement(tr, w("tc"))
            tcPr = ET.SubElement(tc, w("tcPr"))
            ET.SubElement(tcPr, w("tcW"), {w("w"): "2000", w("type"): "dxa"})
            p = ET.SubElement(tc, w("p"))
            r = ET.SubElement(p, w("r"))
            t = ET.SubElement(r, w("t"))
            t.text = _escape(cell_text)


def docx(path: Path, title: str, blocks: list[dict[str, Any]], root: Path) -> None:
    """
    Write a .docx file at `path` with the given `title` and `blocks`.
    `path` must be inside `root`; otherwise raises DocError.
    """
    try:
        path.resolve().relative_to(root.resolve())
    except ValueError:
        raise DocError("path must be inside root folder")

    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", _content_types_xml())
        zf.writestr("_rels/.rels", _rels_xml())
        zf.writestr("word/document.xml", _build_document_xml(title, blocks))
        zf.writestr("word/_rels/document.xml.rels", _document_rels_xml())
