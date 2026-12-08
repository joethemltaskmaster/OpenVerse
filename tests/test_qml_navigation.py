"""Coordinator drives QmlAudienceWindow through the real presentation path."""
import os
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from content.models import (
    ManualPresentation, ManualSlide, PresentationProfile,
)
from content.session import ManualPresentationSession
from playback.controller import PlaybackController
from playback.coordinator import PresentationCoordinator
from presentation.display_group import DisplayGroup
from presentation.qml_audience import QmlAudienceWindow


@pytest.fixture(scope="module")
def app():
    yield QApplication.instance() or QApplication([])


def _presentation(n=5):
    slides = tuple(
        ManualSlide(
            slide_id=f"s{i}", title=f"Verse {i + 1}",
            body=f"Line {i + 1}", slide_number=i + 1,
            total_slides=n, kind="text",
        )
        for i in range(n)
    )
    return ManualPresentation(
        id="test", title="Test", content_type="presentation",
        slides=slides, profile=PresentationProfile(name="T"),
    )


@pytest.fixture
def rig(app):
    controller = PlaybackController()
    qml = QmlAudienceWindow()
    # DisplayGroup has both projector and live_monitor slots — pass the
    # same window twice for this test so we don't need a second surface.
    group = DisplayGroup(qml, qml, PresentationProfile(name="Global"))
    coord = PresentationCoordinator(controller, group, enforce_thread=False)
    return coord, qml, controller


# ------------------------------------------------------------------ present
def test_present_shows_first_slide(rig):
    coord, qml, _ = rig
    session = ManualPresentationSession(_presentation(5))
    coord.present_manual(session)
    assert qml._current_slide is not None
    assert qml._current_slide.slide_number == 1
    assert qml.adapter.title == "Verse 1"
    assert qml.adapter.body == "Line 1"


def test_next_advances(rig):
    coord, qml, _ = rig
    coord.present_manual(ManualPresentationSession(_presentation(5)))
    coord.next()
    assert qml._current_slide.slide_number == 2
    coord.next()
    assert qml._current_slide.slide_number == 3


def test_previous_goes_back(rig):
    coord, qml, _ = rig
    coord.present_manual(ManualPresentationSession(_presentation(5)))
    coord.next()
    coord.next()
    coord.previous()
    assert qml._current_slide.slide_number == 2


def test_next_at_end_stays_on_last(rig):
    coord, qml, _ = rig
    coord.present_manual(ManualPresentationSession(_presentation(3)))
    coord.next()
    coord.next()
    # At slide 3 of 3. `next` returns False but display does not change.
    coord.next()
    assert qml._current_slide.slide_number == 3


def test_end_manual_clears_or_restores(rig):
    coord, qml, _ = rig
    coord.present_manual(ManualPresentationSession(_presentation(3)))
    coord.end_manual()
    # No bible events were ever shown, so end_manual clears.
    assert qml._current_slide is None
    assert qml._current_event is None
    assert qml.adapter.hasSlide is False


# ------------------------------------------------------------------ present-selected
def test_present_selected_at_index(rig):
    coord, qml, _ = rig
    session = ManualPresentationSession(_presentation(5), start_index=2)
    coord.present_manual(session)
    assert qml._current_slide.slide_number == 3


# ------------------------------------------------------------------ update-live
def test_update_manual_slide_refreshes_current(rig):
    coord, qml, _ = rig
    presentation = _presentation(3)
    session = ManualPresentationSession(presentation)
    coord.present_manual(session)
    # Edit the current slide and push through update_manual_slide
    new_body = "Edited line 1"
    updated = ManualSlide(
        slide_id=presentation.slides[0].slide_id,
        title=presentation.slides[0].title,
        body=new_body,
        slide_number=1, total_slides=3, kind="text",
    )
    assert coord.update_manual_slide(updated, presentation.profile) is True
    assert qml._current_slide.body == new_body
    assert qml.adapter.body == new_body


# ------------------------------------------------------------------ clear
def test_clear_display_clears_qml(rig):
    coord, qml, _ = rig
    coord.present_manual(ManualPresentationSession(_presentation(3)))
    coord.clear_display()
    assert qml._current_slide is None
    assert qml._current_event is None
    assert qml.adapter.hasSlide is False


# ------------------------------------------------------------------ state only
def test_qml_adapter_never_receives_coordinator_commands(rig):
    """QML must never implement navigation — the coordinator does all of it."""
    coord, qml, _ = rig
    # Confirm QmlAudienceWindow has no navigation methods — the coordinator
    # would crash if we had accidentally added one and it won a method lookup.
    assert not hasattr(qml, "next_slide")
    assert not hasattr(qml, "previous_slide")
    assert not hasattr(qml, "restart")
    assert not hasattr(qml, "present")