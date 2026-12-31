from __future__ import annotations

import zipfile
import xml.etree.ElementTree as ET
import pytest

from office_os.agency.doc_maker import (
    doc_maker,
    DocError,
    blocks_to_xml,
    _esc,
)


_W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _read_docx_texts(docx_path: str) -> list[str]:
    """Extract all text from w:t elements in word/document.xml."""
    with zipfile.ZipFile(docx_path) as z:
        with z.open("word/document.xml") as f:
            tree = ET.parse(f)
    root = tree.getroot()
    texts = []
    for elem in root.iter(f"{{{_W_NS}}}t"):
        if elem.text:
            texts.append(elem.text)
    return texts


def _assert_parts_exist(docx_path: str) -> None:
    """Check that the required parts exist in the .docx."""
    with zipfile.ZipFile(docx_path) as z:
        names = z.namelist()
        assert "[Content_Types].xml" in names
        assert "_rels/.rels" in names
        assert "word/document.xml" in names
        assert "word/_rels/document.xml.rels" in names


def test_doc_maker_heading(office, tmp_path):
    """Heading from title and block appear in document."""
    path = tmp_path / "heading.docx"
    doc_maker(str(path), "Main Title", [{"h": "Section"}], root=str(tmp_path))
    _assert_parts_exist(str(path))
    texts = _read_docx_texts(str(path))
    assert "Main Title" in texts
    assert "Section" in texts


def test_doc_maker_paragraph(office, tmp_path):
    """Paragraph text appears in document."""
    path = tmp_path / "para.docx"
    doc_maker(str(path), "", [{"p": "Body text"}], root=str(tmp_path))
    _assert_parts_exist(str(path))
    texts = _read_docx_texts(str(path))
    assert "Body text" in texts


def test_doc_maker_list(office, tmp_path):
    """Bullet list items appear in document."""
    path = tmp_path / "list.docx"
    doc_maker(str(path), "", [{"ul": ["item1", "item2"]}], root=str(tmp_path))
    _assert_parts_exist(str(path))
    texts = _read_docx_texts(str(path))
    assert "item1" in texts
    assert "item2" in texts


def test_doc_maker_table(office, tmp_path):
    """Table cell texts appear in document."""
    path = tmp_path / "table.docx"
    doc_maker(str(path), "", [{"table": [["a", "b"], ["c", "d"]]}], root=str(tmp_path))
    _assert_parts_exist(str(path))
    texts = _read_docx_texts(str(path))
    for expected in ("a", "b", "c", "d"):
        assert expected in texts


def test_doc_maker_escape(office, tmp_path):
    """Special characters are escaped in XML."""
    path = tmp_path / "escape.docx"
    doc_maker(str(path), "", [{"p": "A & B < C > D"}], root=str(tmp_path))
    _assert_parts_exist(str(path))
    texts = _read_docx_texts(str(path))
    # The text stored in XML should be escaped, but ElementTree returns unescaped text.
    # So we check the raw XML contains escaped entities.
    with zipfile.ZipFile(str(path)) as z:
        with z.open("word/document.xml") as f:
            raw = f.read().decode("utf-8")
    assert "A &amp; B &lt; C &gt; D" in raw


def test_doc_maker_path_escape(office, tmp_path):
    """Path traversal raises DocError."""
    with pytest.raises(DocError):
        doc_maker("../etc/poc.docx", "", [], root=str(tmp_path))


def test_doc_maker_empty_blocks(office, tmp_path):
    """Empty blocks list produces minimal valid document."""
    path = tmp_path / "empty.docx"
    doc_maker(str(path), "Only Title", [], root=str(tmp_path))
    _assert_parts_exist(str(path))
    texts = _read_docx_texts(str(path))
    assert "Only Title" in texts


def test_doc_maker_unicode(office, tmp_path):
    """Unicode characters are preserved and valid XML."""
    path = tmp_path / "unicode.docx"
    doc_maker(str(path), "", [{"p": "नमस्ते 😊"}], root=str(tmp_path))
    _assert_parts_exist(str(path))
    texts = _read_docx_texts(str(path))
    assert "नमस्ते 😊" in texts


def test_doc_maker_single_cell_table(office, tmp_path):
    """Table with single row and single column works."""
    path = tmp_path / "single.docx"
    doc_maker(str(path), "", [{"table": [["only"]]}], root=str(tmp_path))
    _assert_parts_exist(str(path))
    texts = _read_docx_texts(str(path))
    assert "only" in texts
