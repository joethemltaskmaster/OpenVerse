"""Wallpaper storage, profile serialization and rendering."""
import os
import pytest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QImage, QColor, QPixmap

from content.models import PresentationProfile, ManualSlide
from content.store import ContentLibrary
from presentation.slide_renderer import SlideRenderer


@pytest.fixture(scope="module")
def app():
    a = QApplication.instance() or QApplication([])
    yield a


def test_profile_serialization_with_wallpaper():
    prof = PresentationProfile(
        name="Test", background_image="/path/to/bg.png",
        background_fit="contain", background_overlay_opacity=50
    )
    data = prof.to_dict()
    assert data["background_image"] == "/path/to/bg.png"
    assert data["background_fit"] == "contain"
    assert data["background_overlay_opacity"] == 50

    restored = PresentationProfile.from_dict(data)
    assert restored.background_image == prof.background_image
    assert restored.background_fit == prof.background_fit


def test_legacy_profile_loads():
    """Profiles from before wallpaper support should load gracefully."""
    old_data = {
        "name": "Old", "font_family": "Arial", "base_point_size": 40,
        "foreground_color": "#fff", "background_color": "#000"
    }
    prof = PresentationProfile.from_dict(old_data)
    assert prof.background_image is None
    assert prof.background_fit == "cover"


def test_wallpaper_storage_deduplication(tmp_path):
    lib = ContentLibrary(tmp_path)

    # Create a dummy image
    src1 = tmp_path / "bg1.png"
    src2 = tmp_path / "bg2.png"
    img = QImage(100, 100, QImage.Format.Format_RGB32)
    img.fill(QColor(255, 0, 0))
    img.save(str(src1))
    img.save(str(src2))

    path1 = lib.import_wallpaper(str(src1))
    path2 = lib.import_wallpaper(str(src2))

    assert path1 == path2
    assert os.path.exists(path1)
    # Ensure it's stored in the managed assets folder
    assert "assets" in path1 and "wallpapers" in path1


def test_wallpaper_rendering(app, tmp_path):
    # Create a red image
    img = QImage(100, 100, QImage.Format.Format_RGB32)
    img.fill(QColor(255, 0, 0))
    bg_path = str(tmp_path / "bg.png")
    img.save(bg_path)

    prof = PresentationProfile(
        name="Test", background_image=bg_path,
        background_overlay_opacity=0
    )
    slide = ManualSlide(slide_id="t", title="", body="", slide_number=1, total_slides=1, kind="text")

    r = SlideRenderer()
    frame = r.render_slide(slide, prof, (200, 200))

    # Center pixel should be red (from wallpaper)
    color = frame.toImage().pixelColor(100, 100)
    assert color.red() > 200
    assert color.green() < 50

    # With overlay 100, it should be dark
    prof2 = PresentationProfile(
        name="Test", background_image=bg_path,
        background_overlay_opacity=100
    )
    frame2 = r.render_slide(slide, prof2, (200, 200))
    color2 = frame2.toImage().pixelColor(100, 100)
    assert color2.red() < 50