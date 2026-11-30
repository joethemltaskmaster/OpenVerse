import pytest
from PySide6.QtCore import Qt

from ui.audience_window import AudienceWindow
from ui.preview_window import PreviewWindow
from content.models import ManualSlide, PresentationProfile


@pytest.fixture
def windows(qtbot):
    a = AudienceWindow()
    p = PreviewWindow()
    qtbot.addWidget(a)
    qtbot.addWidget(p)
    return a, p


def _slide():
    return ManualSlide(slide_id="s", title="T", body="Body text",
                       slide_number=1, total_slides=1)


def test_preview_resize_does_not_change_audience(windows):
    a, p = windows
    a.resize(1600, 900)
    before = a.size()
    p.resize(400, 300)
    assert a.size() == before


def test_preview_navigation_is_independent(windows):
    a, p = windows
    slide = _slide()
    p.show_preview(slide, PresentationProfile(name="x"))
    # Audience shows nothing yet
    assert a._body.text() == ""


def test_audience_slide_rendering(windows):
    a, p = windows
    slide = _slide()
    a.show_slide(slide, PresentationProfile(name="x"))
    assert a._body.text() == "Body text"