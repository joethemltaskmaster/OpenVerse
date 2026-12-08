"""QmlAudienceWindow must satisfy the display contract every surface in
DisplayGroup satisfies. Verified by duck-typing; no QML rendering check.
"""
import os
import inspect
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from content.models import ManualSlide, PresentationProfile
from presentation.qml_audience import QmlAudienceWindow


@pytest.fixture(scope="module")
def app():
    yield QApplication.instance() or QApplication([])


def _fake_event(book="John", chapter=3, verse=16, text="For God so loved…"):
    class _E:
        pass
    e = _E()
    e.book = book
    e.chapter = chapter
    e.verse = verse
    e.text = text
    return e


def _slide(body="Body"):
    return ManualSlide(
        slide_id="t", title="Title", body=body,
        slide_number=1, total_slides=1, kind="text",
    )


# ------------------------------------------------------------------ contract
def test_has_show_slide_with_profile(app):
    w = QmlAudienceWindow()
    sig = inspect.signature(w.show_slide)
    assert "slide" in sig.parameters
    assert "profile" in sig.parameters
    assert sig.parameters["profile"].default is None


def test_has_display_event_with_profile(app):
    w = QmlAudienceWindow()
    sig = inspect.signature(w.display_event)
    assert "event" in sig.parameters
    assert "profile" in sig.parameters
    assert sig.parameters["profile"].default is None


def test_has_clear(app):
    w = QmlAudienceWindow()
    assert callable(w.clear)


def test_has_state_attributes(app):
    w = QmlAudienceWindow()
    assert hasattr(w, "_current_slide")
    assert hasattr(w, "_current_event")
    assert hasattr(w, "_current_profile")


# ------------------------------------------------------------------ behaviour
def test_show_slide_stores_state(app):
    w = QmlAudienceWindow()
    slide = _slide()
    profile = PresentationProfile(name="T", foreground_color="#ff0000")
    w.show_slide(slide, profile)
    assert w._current_slide is slide
    assert w._current_event is None
    assert w._current_profile is profile
    assert w.adapter.hasSlide is True
    assert w.adapter.body == "Body"


def test_display_event_derives_slide_from_event(app):
    w = QmlAudienceWindow()
    profile = PresentationProfile(name="T")
    event = _fake_event()
    w.display_event(event, profile)
    assert w._current_event is event
    assert w._current_slide is not None
    assert w._current_slide.title == "John 3:16"
    assert w._current_slide.body == "For God so loved…"
    assert w._current_profile is profile
    assert w.adapter.title == "John 3:16"


def test_clear_empties_state(app):
    w = QmlAudienceWindow()
    w.show_slide(_slide(), PresentationProfile(name="T"))
    w.clear()
    assert w._current_slide is None
    assert w._current_event is None
    assert w.adapter.hasSlide is False


def test_diagnostics_disabled_for_projector(app):
    w = QmlAudienceWindow()
    assert w.adapter.showDiagnostics is False