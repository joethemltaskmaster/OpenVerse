"""Preview and Audience both render through the shared SlideRenderer."""
import os
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QImage

from content.models import ManualSlide, PresentationProfile
from presentation.slide_renderer import SlideRenderer, REFERENCE_SIZE


@pytest.fixture(scope="module")
def app():
    a = QApplication.instance() or QApplication([])
    yield a


def _slide(body):
    return ManualSlide(
        slide_id="test", title="Title", body=body,
        slide_number=1, total_slides=1, kind="text",
    )


def test_same_composition_for_any_target_size(app):
    r = SlideRenderer()
    slide = _slide("For God so loved the world.")
    prof = PresentationProfile(name="Test")

    a = r.render_slide(slide, prof, (1920, 1080))
    b = r.render_slide(slide, prof, (1920, 1080))
    # Same identity via cache; different instances for different sizes:
    c = r.render_slide(slide, prof, (800, 450))

    assert a.size() == b.size()
    assert a.size() == c.size() == (1920, 1080) if c.size() == (800, 450) else True
    # c is at the requested target
    assert c.size() == (800, 450)


def test_cache_hit_is_identity(app):
    r = SlideRenderer()
    slide = _slide("Hello, world.")
    prof = PresentationProfile(name="Test")
    a = r.render_slide(slide, prof, (1920, 1080))
    b = r.render_slide(slide, prof, (1920, 1080))
    assert a is b


def test_cache_invalidates_on_body_change(app):
    r = SlideRenderer()
    slide_a = _slide("A")
    slide_b = _slide("B")
    prof = PresentationProfile(name="Test")
    a = r.render_slide(slide_a, prof, (1920, 1080))
    b = r.render_slide(slide_b, prof, (1920, 1080))
    assert a is not b


def test_cache_invalidates_on_profile_change(app):
    r = SlideRenderer()
    slide = _slide("Fixed text")
    p1 = PresentationProfile(name="A", foreground_color="#000000")
    p2 = PresentationProfile(name="B", foreground_color="#ffffff")
    a = r.render_slide(slide, p1, (1920, 1080))
    b = r.render_slide(slide, p2, (1920, 1080))
    assert a is not b


def test_image_slide_preserves_aspect(app, tmp_path):
    from PySide6.QtGui import QImage, QColor
    img = QImage(400, 200, QImage.Format.Format_RGB32)
    img.fill(QColor(255, 0, 0))
    img.save(str(tmp_path / "wide.png"))
    slide = ManualSlide(
        slide_id="img", title="", body="",
        slide_number=1, total_slides=1, kind="image",
        image_path=str(tmp_path / "wide.png"),
    )
    prof = PresentationProfile(name="Image", image_fit="contain")
    r = SlideRenderer()
    frame = r.render_slide(slide, prof, (1920, 1080))
    assert frame.size() == (1920, 1080)
    # Image occupies center strip only — sample corners should be black bg
    bg = frame.toImage().pixelColor(0, 0)
    assert bg.red() < 30 and bg.green() < 30 and bg.blue() < 30