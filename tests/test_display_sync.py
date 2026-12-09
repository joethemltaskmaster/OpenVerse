"""Display synchronisation guarantees after the Phase 1–3 fixes.

- Adapter clear() emits changed so QML bindings re-evaluate
- DisplayGroup isolates per-surface failures
- Both surfaces receive identical calls through the coordinator
"""
from __future__ import annotations

import os
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from content.models import (
    ManualPresentation,
    ManualSlide,
    PresentationProfile,
)
from content.session import ManualPresentationSession
from playback.controller import PlaybackController
from playback.coordinator import PresentationCoordinator
from presentation.display_group import DisplayGroup
from presentation.qml_adapter import QmlSlideAdapter


@pytest.fixture(scope="module")
def app():
    yield QApplication.instance() or QApplication([])


# ------------------------------------------------------------------ mocks
class _RaisingDisplay:
    def __init__(self, raise_on: set[str]):
        self.raise_on = raise_on
        self._current_slide = None
        self._current_event = None
        self._current_profile = PresentationProfile(name="Mock")

    def display_event(self, event, profile=None):
        if "display_event" in self.raise_on:
            raise RuntimeError("simulated display_event failure")

    def show_slide(self, slide, profile=None):
        if "show_slide" in self.raise_on:
            raise RuntimeError("simulated show_slide failure")

    def clear(self):
        if "clear" in self.raise_on:
            raise RuntimeError("simulated clear failure")


class _RecordingDisplay:
    def __init__(self):
        self.slides = []
        self.events = []
        self.clears = 0
        self._current_slide = None
        self._current_event = None
        self._current_profile = PresentationProfile(name="Mock")

    def show_slide(self, slide, profile=None):
        self.slides.append((slide, profile))
        self._current_slide = slide
        if profile is not None:
            self._current_profile = profile

    def display_event(self, event, profile=None):
        self.events.append((event, profile))
        self._current_event = event

    def clear(self):
        self.clears += 1
        self._current_slide = None
        self._current_event = None


def _slide(body="Body"):
    return ManualSlide(
        slide_id="t", title="T", body=body,
        slide_number=1, total_slides=1, kind="text",
    )


def _profile():
    return PresentationProfile(name="Test")


# ================================================================== Phase 1
def test_adapter_clear_emits_changed(app):
    a = QmlSlideAdapter()
    fired = []
    a.changed.connect(lambda: fired.append(True))
    a.clear()
    assert fired, "clear() must emit changed"


def test_adapter_clear_also_emits_cleared(app):
    a = QmlSlideAdapter()
    cleared_fired = []
    a.cleared.connect(lambda: cleared_fired.append(True))
    a.clear()
    assert cleared_fired, "clear() must emit cleared"


def test_adapter_clear_resets_state(app):
    a = QmlSlideAdapter()
    a.update(_slide("X"), _profile())
    assert a.hasSlide is True
    a.clear()
    assert a.hasSlide is False
    assert a.body == ""
    assert a.paragraphs == []


def test_adapter_clear_does_not_render_old_slide(app):
    """After clear, properties must reflect an empty state, not stale data."""
    a = QmlSlideAdapter()
    a.update(_slide("Original body"), _profile())
    a.clear()
    assert a.title == ""
    assert a.body == ""
    assert a.backgroundColor == "#0b0d10"  # default fallback


# ================================================================== Phase 2
def test_show_slide_continues_after_first_surface_fails(app):
    bad = _RaisingDisplay({"show_slide"})
    good = _RecordingDisplay()
    group = DisplayGroup(bad, good, _profile())
    group.show_slide(_slide(), _profile())
    assert len(good.slides) == 1


def test_show_continues_after_first_surface_fails(app):
    class _Event:
        book, chapter, verse = "John", 3, 16
        text = "For God so loved…"

    bad = _RaisingDisplay({"display_event"})
    good = _RecordingDisplay()
    group = DisplayGroup(bad, good, _profile())
    group.show(_Event())
    assert len(good.events) == 1


def test_clear_continues_after_first_surface_fails(app):
    bad = _RaisingDisplay({"clear"})
    good = _RecordingDisplay()
    group = DisplayGroup(bad, good, _profile())
    group.clear()
    assert good.clears == 1


def test_set_global_background_continues_after_first_surface_fails(app):
    class _BackgroundRaising(_RaisingDisplay):
        def show_slide(self, slide, profile=None):
            raise RuntimeError("simulated background re-render failure")

    bad = _BackgroundRaising(set())
    bad._current_slide = _slide()
    good = _RecordingDisplay()
    good._current_slide = _slide()
    group = DisplayGroup(bad, good, _profile())
    new_prof = PresentationProfile(
        name="New", background_color="#222222"
    )
    group.set_global_background(new_prof)
    # Good surface still got the re-render
    assert len(good.slides) == 1


# ================================================================== Both surfaces
def test_show_slide_sends_identical_data_to_both_surfaces(app):
    a = _RecordingDisplay()
    b = _RecordingDisplay()
    group = DisplayGroup(a, b, _profile())
    slide = _slide("Shared body")
    profile = PresentationProfile(name="Shared", foreground_color="#ff0000")
    group.show_slide(slide, profile)
    assert len(a.slides) == 1 and len(b.slides) == 1
    slide_a, prof_a = a.slides[0]
    slide_b, prof_b = b.slides[0]
    assert slide_a is slide
    assert slide_b is slide
    assert prof_a.to_dict() == prof_b.to_dict()


def test_clear_sends_clear_to_both_surfaces(app):
    a = _RecordingDisplay()
    b = _RecordingDisplay()
    group = DisplayGroup(a, b, _profile())
    group.clear()
    assert a.clears == 1
    assert b.clears == 1


# ================================================================== Coordinator
def _presentation(n=3):
    slides = tuple(
        ManualSlide(
            slide_id=f"s{i}", title=f"Slide {i + 1}",
            body=f"Body {i + 1}", slide_number=i + 1,
            total_slides=n, kind="text",
        )
        for i in range(n)
    )
    return ManualPresentation(
        id="t", title="T", content_type="presentation",
        slides=slides, profile=PresentationProfile(name="T"),
    )


def test_coordinator_sends_identical_state_to_both_surfaces(app):
    a = _RecordingDisplay()
    b = _RecordingDisplay()
    group = DisplayGroup(a, b, _profile())
    controller = PlaybackController()
    coord = PresentationCoordinator(
        controller, group, enforce_thread=False
    )

    session = ManualPresentationSession(_presentation(3))
    coord.present_manual(session)

    # Both got slide 1
    assert len(a.slides) == 1 and len(b.slides) == 1
    assert a.slides[0][0].slide_id == b.slides[0][0].slide_id

    # Next → both got slide 2
    coord.next()
    assert len(a.slides) == 2 and len(b.slides) == 2
    assert a.slides[-1][0].slide_number == 2
    assert b.slides[-1][0].slide_number == 2

    # Previous → both got slide 1 again
    coord.previous()
    assert a.slides[-1][0].slide_number == 1
    assert b.slides[-1][0].slide_number == 1

    # Clear → both cleared
    coord.clear_display()
    assert a.clears == 1 and b.clears == 1


def test_coordinator_isolates_surface_failure(app):
    """Even if the projector surface raises on every call, the live
    monitor must keep receiving updates."""
    bad = _RaisingDisplay({"show_slide", "clear"})
    good = _RecordingDisplay()
    group = DisplayGroup(bad, good, _profile())
    controller = PlaybackController()
    coord = PresentationCoordinator(
        controller, group, enforce_thread=False
    )

    session = ManualPresentationSession(_presentation(2))
    coord.present_manual(session)   # bad raises internally, but caught
    coord.next()                    # bad raises, good still updates
    coord.clear_display()           # bad raises, good still clears

    # Good surface received all three operations
    assert len(good.slides) >= 2    # present + next
    assert good.clears == 1