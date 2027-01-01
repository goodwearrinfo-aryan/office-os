from __future__ import annotations

import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from office_os.agency.doc_maker import DocError, docx


def test_docx_creates_valid_file(tmp_path: Path, office) -> None:
    root = tmp_path / "store"
    root.mkdir()
    out = root / "doc.docx"

    blocks = [
        {"h": "Section One"},
        {"p": "Hello world"},
        {"ul": ["Item A", "Item B"]},
        {"table": [["Cell 1", "Cell 2"], ["Cell 3", "Cell 4"]]},
    ]

    docx(out, "My Title", blocks, root)

    assert out.exists()

    with zipfile.ZipFile(out) as zf:
        names = zf.namelist()
        assert "[Content_Types].xml" in names
        assert "_rels/.rels" in names
        assert "word/document.xml" in names
        assert "word/_rels/document.xml.rels" in names

        doc_xml = zf.read("word/document.xml")

    root_el = ET.fromstring(doc_xml)
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}

    # Collect all text nodes
    texts = []
    for elem in root_el.iter():
        if elem.tag == f"{{{ns['w']}}}t" and elem.text:
            texts.append(elem.text)

    assert "My Title" in texts
    assert "Section One" in texts
    assert "Hello world" in texts
    assert "Item A" in texts
    assert "Item B" in texts
    assert "Cell 1" in texts
    assert "Cell 2" in texts
    assert "Cell 3" in texts
    assert "Cell 4" in texts


def test_path_outside_root_raises_doc_error(tmp_path: Path, office) -> None:
    root = tmp_path / "store"
    root.mkdir()
    outside = tmp_path / "outside.docx"

    with pytest.raises(DocError):
        docx(outside, "Title", [], root)


def test_escaping_special_chars(tmp_path: Path, office) -> None:
    root = tmp_path / "store"
    root.mkdir()
    out = root / "escaped.docx"

    blocks = [{"p": "A & B < C > D"}]
    docx(out, "Title", blocks, root)

    with zipfile.ZipFile(out) as zf:
        doc_xml = zf.read("word/document.xml")

    root_el = ET.fromstring(doc_xml)
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}

    texts = []
    for elem in root_el.iter():
        if elem.tag == f"{{{ns['w']}}}t" and elem.text:
            texts.append(elem.text)

    # The escaped text should appear in the XML
    assert any("A &amp; B &lt; C &gt; D" in t for t in texts)


def test_empty_blocks_creates_minimal_docx(tmp_path: Path, office) -> None:
    root = tmp_path / "store"
    root.mkdir()
    out = root / "empty.docx"

    docx(out, "Only Title", [], root)

    assert out.exists()
    with zipfile.ZipFile(out) as zf:
        names = zf.namelist()
        assert "[Content_Types].xml" in names
        assert "_rels/.rels" in names
        assert "word/document.xml" in names
        assert "word/_rels/document.xml.rels" in names


def test_single_cell_table(tmp_path: Path, office) -> None:
    root = tmp_path / "store"
    root.mkdir()
    out = root / "single.docx"

    blocks = [{"table": [["Only Cell"]]}]
    docx(out, "Title", blocks, root)

    with zipfile.ZipFile(out) as zf:
        doc_xml = zf.read("word/document.xml")

    root_el = ET.fromstring(doc_xml)
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}

    texts = []
    for elem in root_el.iter():
        if elem.tag == f"{{{ns['w']}}}t" and elem.text:
            texts.append(elem.text)

    assert "Only Cell" in texts


def test_multi_row_table(tmp_path: Path, office) -> None:
    root = tmp_path / "store"
    root.mkdir()
    out = root / "multi.docx"

    blocks = [{"table": [["A", "B"], ["C", "D"], ["E", "F"]]}]
    docx(out, "Title", blocks, root)

    with zipfile.ZipFile(out) as zf:
        doc_xml = zf.read("word/document.xml")

    root_el = ET.fromstring(doc_xml)
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}

    texts = []
    for elem in root_el.iter():
        if elem.tag == f"{{{ns['w']}}}t" and elem.text:
            texts.append(elem.text)

    for expected in ["A", "B", "C", "D", "E", "F"]:
        assert expected in texts
