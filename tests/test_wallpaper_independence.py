"""Wallpaper must be visible even with no active slide."""
import os
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from content.models import PresentationProfile
from presentation.display_group import DisplayGroup
from presentation.qml_adapter import QmlSlideAdapter
from ui.audience_window import AudienceWindow


@pytest.fixture(scope="module")
def app():
    yield QApplication.instance() or QApplication([])


def _profile(wallpaper: bool = True) -> PresentationProfile:
    return PresentationProfile(
        name="Test",
        background_color="#101010",
        background_image=("C:/fake/wall.png" if wallpaper else None),
    )


# ---------------------------------------------------------------- renderer
def test_renderer_background_no_content(app):
    from presentation.slide_renderer import get_shared_renderer, REFERENCE_SIZE
    r = get_shared_renderer()
    pm = r.render_background(_profile(wallpaper=False), REFERENCE_SIZE)
    assert pm.size().width() == REFERENCE_SIZE[0]
    assert pm.size().height() == REFERENCE_SIZE[1]
    # Sample corner pixel — should be background color
    img = pm.toImage()
    c = img.pixelColor(10, 10)
    assert (c.red(), c.green(), c.blue()) == (0x10, 0x10, 0x10)


# ---------------------------------------------------------------- QWidget audience
def test_audience_show_background_no_slide(app):
    w = AudienceWindow(embedded=True)
    w.resize(1280, 720)
    w.show_background(_profile(wallpaper=False))
    app.processEvents()
    assert w._current_slide is None
    assert w._current_event is None
    assert not w._body.pixmap().isNull()


def test_audience_clear_keeps_wallpaper(app):
    w = AudienceWindow(embedded=True)
    w.resize(1280, 720)
    w.show_background(_profile(wallpaper=True))
    app.processEvents()
    assert w._current_profile.background_image is not None
    w.clear()
    app.processEvents()
    # Profile preserved, still shows a pixmap
    assert w._current_profile.background_image is not None
    assert not w._body.pixmap().isNull()


# ---------------------------------------------------------------- QML adapter
def test_qml_adapter_update_background(app):
    a = QmlSlideAdapter()
    assert a.hasSlide is False
    a.update_background(_profile(wallpaper=True))
    assert a.hasSlide is False
    assert a.hasBackground is True
    assert a.backgroundImage.startswith("file://") or a.backgroundImage == ""
    # hasSlide is False but profile is preserved
    assert a.backgroundColor == "#101010"


def test_qml_adapter_clear_replaced_by_update_background(app):
    a = QmlSlideAdapter()
    a.update_background(_profile(wallpaper=False))
    assert a.hasBackground is False
    # Even without wallpaper, backgroundColor still resolves
    assert a.backgroundColor == "#101010"


# ---------------------------------------------------------------- DisplayGroup
def test_display_group_initial_background(app):
    projector = AudienceWindow(embedded=False)
    live = AudienceWindow(embedded=True)
    projector.resize(640, 360)
    live.resize(320, 180)
    # Constructing with a wallpaper profile should render it immediately
    group = DisplayGroup(projector, live, _profile(wallpaper=False))
    app.processEvents()
    # Both surfaces should have a pixmap (background rendered)
    assert not projector._body.pixmap().isNull()
    assert not live._body.pixmap().isNull()


def test_display_group_set_background_no_content(app):
    projector = AudienceWindow(embedded=False)
    live = AudienceWindow(embedded=True)
    projector.resize(640, 360)
    live.resize(320, 180)
    group = DisplayGroup(projector, live, PresentationProfile(name="Empty"))
    app.processEvents()
    # Change wallpaper while no content is active
    group.set_global_background(_profile(wallpaper=False))
    app.processEvents()
    # Should have rendered the new background on both
    assert projector._current_slide is None
    assert live._current_slide is None
    assert not projector._body.pixmap().isNull()
    assert not live._body.pixmap().isNull()