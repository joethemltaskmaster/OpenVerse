"""Preview and Audience share the same deterministic rendering output."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QImage, QColor

from content.models import ManualSlide, PresentationProfile
from presentation.slide_renderer import SlideRenderer


@pytest.fixture(scope="module")
def app():
    instance = QApplication.instance() or QApplication([])
    yield instance


def slide(body="For God so loved the world."):
    return ManualSlide("test", "Title", body, 1, 1)


def test_renderer_respects_requested_target_size(app):
    renderer = SlideRenderer()
    profile = PresentationProfile(name="Test")
    large = renderer.render_slide(slide(), profile, (1920, 1080))
    small = renderer.render_slide(slide(), profile, (800, 450))
    assert large.size().width() == 1920
    assert large.size().height() == 1080
    assert small.size().width() == 800
    assert small.size().height() == 450


def test_cache_hit_returns_same_pixmap_object(app):
    renderer = SlideRenderer()
    item = slide()
    profile = PresentationProfile(name="Test")
    first = renderer.render_slide(item, profile, (1920, 1080))
    second = renderer.render_slide(item, profile, (1920, 1080))
    assert first is second


def test_cache_invalidates_on_body_change(app):
    renderer = SlideRenderer()
    profile = PresentationProfile(name="Test")
    first = renderer.render_slide(slide("A"), profile)
    second = renderer.render_slide(slide("B"), profile)
    assert first is not second


def test_cache_invalidates_on_profile_change(app):
    renderer = SlideRenderer()
    item = slide("Fixed text")
    first = renderer.render_slide(item, PresentationProfile(name="A", foreground_color="#000000"))
    second = renderer.render_slide(item, PresentationProfile(name="B", foreground_color="#ffffff"))
    assert first is not second


def test_wallpaper_is_painted_before_text(app, tmp_path):
    background = QImage(100, 100, QImage.Format.Format_RGB32)
    background.fill(QColor(230, 0, 0))
    path = str(tmp_path / "red.png")
    assert background.save(path)
    profile = PresentationProfile(name="Wall", background_image=path,
                                  background_overlay_opacity=0)
    renderer = SlideRenderer()
    frame = renderer.render_slide(ManualSlide("x", "", "", 1, 1), profile, (200, 200))
    pixel = frame.toImage().pixelColor(5, 5)
    assert pixel.red() > 180 and pixel.green() < 30
