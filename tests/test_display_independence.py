"""Preview and Live are independent, but both use the shared renderer."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from ui.audience_window import AudienceWindow
from ui.preview_window import PreviewWindow
from content.models import ManualSlide, PresentationProfile


@pytest.fixture(scope="module")
def app():
    instance = QApplication.instance() or QApplication([])
    yield instance


@pytest.fixture
def windows(app, qtbot):
    audience = AudienceWindow()
    preview = PreviewWindow()
    qtbot.addWidget(audience)
    qtbot.addWidget(preview)
    return audience, preview


def _slide():
    return ManualSlide(
        slide_id="s", title="T", body="Body text",
        slide_number=1, total_slides=1,
    )


def test_preview_resize_does_not_change_audience(windows):
    audience, preview = windows
    audience.resize(1600, 900)
    before = audience.size()
    preview.resize(400, 300)
    assert audience.size() == before


def test_preview_navigation_is_independent(windows):
    audience, preview = windows
    slide = _slide()
    preview.show_preview(slide, PresentationProfile(name="x"))
    assert audience._current_slide is None
    assert preview._current_slide is slide


def test_audience_slide_uses_shared_renderer(windows):
    audience, _preview = windows
    slide = _slide()
    audience.show_slide(slide, PresentationProfile(name="x"))
    assert audience._current_slide is slide
    assert audience._renderer.last_layout_result is not None
