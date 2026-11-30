from content.analysis import split_preserving_stanzas, detect_dominant_structure


def test_stanza_preservation():
    text = "Line one\nLine two\nLine three\n\nNext stanza here\nAnother line"
    blocks = split_preserving_stanzas(text)
    assert len(blocks) == 2
    assert all(b.kind == "stanza" for b in blocks)
    assert blocks[0].text == "Line one\nLine two\nLine three"
    assert blocks[1].text == "Next stanza here\nAnother line"


def test_heading_detection():
    text = "# Title\n\nParagraph here."
    blocks = split_preserving_stanzas(text)
    assert blocks[0].kind == "heading"
    assert blocks[0].level == 1
    assert blocks[0].text == "Title"


def test_paragraph_preserved():
    text = "First para. Another sentence.\n\nSecond para."
    blocks = split_preserving_stanzas(text)
    assert [b.kind for b in blocks] == ["paragraph", "paragraph"]


def test_blank_lines_repeated_not_duplicated():
    text = "A\n\n\n\nB"
    blocks = split_preserving_stanzas(text)
    assert len(blocks) == 2


def test_dominant_structure_poetry():
    blocks = split_preserving_stanzas("a\nb\nc\n\nd\ne\nf")
    assert detect_dominant_structure(blocks) == "poetry"