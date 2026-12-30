from __future__ import annotations

import os
import zipfile
from xml.sax.saxutils import escape

_CT = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
    '</Types>'
)

_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
    '</Relationships>'
)

_DOC_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '</Relationships>'
)

_W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


class DocError(RuntimeError):
    """Raised when the path escapes the root or the doc cannot be written."""


def _esc(text: str) -> str:
    """Escape &, < and > in text."""
    return escape(str(text))


def _run(text: str) -> str:
    """One text run."""
    return '<w:r><w:t xml:space="preserve">%s</w:t></w:r>' % _esc(text)


def _para(text: str) -> str:
    """One paragraph holding a run."""
    return '<w:p>%s</w:p>' % _run(text)


def _heading(text: str) -> str:
    """A heading paragraph."""
    return '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr>%s</w:p>' % _run(text)


def _bullet(text: str) -> str:
    """A bulleted list item paragraph."""
    return (
        '<w:p><w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr></w:pPr>'
        '%s</w:p>' % _run(text)
    )


def _table(rows) -> str:
    """A table from a list of rows of cells."""
    out = ['<w:tbl><w:tblPr><w:tblBorders>'
           '<w:top w:val="single" w:sz="4"/><w:left w:val="single" w:sz="4"/>'
           '<w:bottom w:val="single" w:sz="4"/><w:right w:val="single" w:sz="4"/>'
           '</w:tblBorders></w:tblPr>']
    for row in rows:
        out.append('<w:tr>')
        for cell in row:
            out.append('<w:tc><w:tcPr/><w:p>%s</w:p></w:tc>' % _run(cell))
        out.append('</w:tr>')
    out.append('</w:tbl>')
    return ''.join(out)


def blocks_to_xml(blocks, title: str = '') -> str:
    """Convert block dicts to the body XML for document.xml."""
    parts = [_heading(title)] if title else []
    for b in blocks:
        if 'h' in b:
            parts.append(_heading(b['h']))
        elif 'p' in b:
            parts.append(_para(b['p']))
        elif 'ul' in b:
            parts.extend(_bullet(item) for item in b['ul'])
        elif 'table' in b:
            parts.append(_table(b['table']))
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document %s><w:body>%s'
        '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/></w:sectPr>'
        '</w:body></w:document>' % (_W, ''.join(parts))
    )


def _resolve(path: str, root: str) -> str:
    """Resolve path inside root or raise DocError."""
    root_abs = os.path.abspath(root)
    target = os.path.abspath(os.path.join(root_abs, path))
    if os.path.commonpath([root_abs, target]) != root_abs:
        raise DocError('path escapes the Office folder: %s' % path)
    return target


def doc_maker(path: str, title: str, blocks, root: str | None = None) -> str:
    """Write a minimal valid .docx under root; return the written path."""
    root = root if root is not None else os.getcwd()
    target = _resolve(path, root)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    body = blocks_to_xml(blocks, title)
    with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', _CT)
        z.writestr('_rels/.rels', _RELS)
        z.writestr('word/_rels/document.xml.rels', _DOC_RELS)
        z.writestr('word/document.xml', body)
    return target
