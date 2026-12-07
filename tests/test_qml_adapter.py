import os
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from dataclasses import replace
from PySide6.QtWidgets import QApplication

from content.models import ManualSlide, PresentationProfile, SourceBlock
from presentation.qml_adapter import QmlSlideAdapter


@pytest.fixture(scope="module")
def app():
    yield QApplication.instance() or QApplication([])


def _slide(body="Line one\nLine two", title="Test", kind="text", blocks=()):
    return ManualSlide(
        slide_id="s1", title=title, body=body,
        slide_number=1, total_slides=1, kind=kind, blocks=blocks,
    )


def _profile(**overrides):
    base = PresentationProfile(name="Test")
    return replace(base, **overrides) if overrides else base


def test_adapter_starts_empty(app):
    a = QmlSlideAdapter()
    assert a.hasSlide is False
    assert a.title == ""
    assert a.body == ""
    assert a.paragraphs == []


def test_adapter_accepts_slide_and_profile(app):
    a = QmlSlideAdapter()
    a.update(_slide(), _profile())
    assert a.hasSlide is True
    assert a.title == "Test"
    assert a.body == "Line one\nLine two"


def test_adapter_paragraphs_stanza_spacing(app):
    s1 = SourceBlock(kind="stanza", text="A\nB", source_index=0)
    s2 = SourceBlock(kind="stanza", text="C\nD", source_index=1)
    slide = _slide(body="A\nB\n\nC\nD", blocks=(s1, s2))
    a = QmlSlideAdapter()
    a.update(slide, _profile(stanza_spacing=30))
    assert len(a.paragraphs) == 2
    assert a.paragraphs[0]["spacingAbove"] == 0
    assert a.paragraphs[1]["spacingAbove"] == 30


def test_adapter_paragraph_vs_stanza_spacing(app):
    s1 = SourceBlock(kind="paragraph", text="first", source_index=0)
    s2 = SourceBlock(kind="stanza", text="second", source_index=1)
    slide = _slide(body="first\n\nsecond", blocks=(s1, s2))
    a = QmlSlideAdapter()
    a.update(slide, _profile(paragraph_spacing=10, stanza_spacing=30))
    assert a.paragraphs[1]["spacingAbove"] == 30


def test_adapter_reflects_profile(app):
    a = QmlSlideAdapter()
    a.update(_slide(), _profile(
        font_family="Arial", weight=700,
        foreground_color="#ff0000", background_color="#00ff00",
    ))
    assert a.fontFamily == "Arial"
    assert a.fontWeight == 700
    assert a.foregroundColor == "#ff0000"
    assert a.backgroundColor == "#00ff00"


def test_adapter_clears(app):
    a = QmlSlideAdapter()
    a.update(_slide(), _profile())
    a.clear()
    assert a.hasSlide is False


def test_adapter_auto_font_reduces_long_text(app):
    short = _slide(body="Short")
    long = _slide(body="word " * 500)
    profile = _profile(base_point_size=100, min_font_point_size=20,
                       auto_font_reduction=True)
    a = QmlSlideAdapter()
    a.update(short, profile)
    short_pt = a._effective_pt
    a.update(long, profile)
    long_pt = a._effective_pt
    assert 20 <= long_pt <= short_pt <= 100
    assert long_pt < short_pt


def test_adapter_auto_font_off_uses_base(app):
    a = QmlSlideAdapter()
    a.update(
        _slide(body="word " * 500),
        _profile(base_point_size=48, auto_font_reduction=False),
    )
    assert a._effective_pt == 48


def test_adapter_image_slide_exposes_file_url(app, tmp_path):
    from PySide6.QtGui import QColor, QImage
    img = tmp_path / "x.png"
    QImage(10, 10, QImage.Format.Format_RGB32).fill(QColor(1, 2, 3))
    QImage(10, 10, QImage.Format.Format_RGB32).save(str(img))

    a = QmlSlideAdapter()
    a.update(
        ManualSlide(slide_id="img", title="", body="",
                    slide_number=1, total_slides=1, kind="image",
                    image_path=str(img)),
        _profile(),
    )
    assert a.kind == "image"
    assert a.imagePath.startswith("file://")
    assert "x.png" in a.imagePath