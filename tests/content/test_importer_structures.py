from pathlib import Path
import pytest

from content.importer import import_content_file


def test_txt_preserves_stanzas(tmp_path: Path):
    f = tmp_path / "hymn.txt"
    f.write_text("Line one\nLine two\nLine three\n\nStanza two\nhere.\n",
                 encoding="utf-8")
    item = import_content_file(str(f))
    assert item.kind == "text"
    assert len(item.blocks) == 2
    assert item.blocks[0].text == "Line one\nLine two\nLine three"
    assert item.blocks[1].text == "Stanza two\nhere."


def test_docx_preserves_paragraphs(tmp_path: Path):
    docx = pytest.importorskip("docx")
    f = tmp_path / "doc.docx"
    d = docx.Document()
    d.add_heading("Title", level=1)
    d.add_paragraph("Paragraph one.")
    d.add_paragraph("Paragraph two.")
    d.save(str(f))
    item = import_content_file(str(f))
    assert any(b.kind == "heading" and b.text == "Title" for b in item.blocks)
    assert any(b.text == "Paragraph one." for b in item.blocks)


def test_empty_txt_rejected(tmp_path: Path):
    f = tmp_path / "empty.txt"
    f.write_text("   \n\n  ", encoding="utf-8")
    with pytest.raises(ValueError):
        import_content_file(str(f))